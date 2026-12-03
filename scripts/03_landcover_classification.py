"""Step 3 - Random Forest land-cover classification (Built-up, Vegetation, Water, Bare soil).

Runs inside QGIS's Python with scikit-learn - the same classifier engine used by the QGIS
Semi-Automatic Classification Plugin (SCP) and the dzetsaka plugin.

Reference (training / test) points from ESA WorldCover 2020 (10 m):
  * "pure" pixels only - all nine 10 m cells inside a 30 m Landsat pixel have the same class
  * checked against the indices of the year being classified:
        Built-up   : WorldCover 50                 and NDVI < 0.30
        Vegetation : WorldCover 10/20/30/40/90     and NDVI >= 0.35
        Water      : WorldCover 80                 and MNDWI > 0
        Bare soil  : WorldCover 60, or 30/40       and NDVI < 0.25 (dry / fallow)
  * for 2015 and 2025 a 2020 label is reused only where the pixel looks the same as in 2020
    (|change| < 0.1 in NDVI, NDBI and MNDWI)
Up to 1500 points per class and year; 70 % train ONE Random Forest (200 trees) for all years,
30 % test it. Features: 5 reflectance bands + NDVI, NDBI, MNDWI (LST is not used).
Outputs: data/processed/<year>/landcover_raw.tif, the reference points as a QGIS layer
("reference_points" in outputs/qgis/uhi_bengaluru.gpkg) and the accuracy tables.
"""
import json

import qgis_common as C  # first: starts QGIS and adds the extra packages (scikit-learn) to the path

import geopandas as gpd  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from sklearn.ensemble import RandomForestClassifier  # noqa: E402
from sklearn.metrics import accuracy_score, cohen_kappa_score, confusion_matrix, f1_score  # noqa: E402
from sklearn.model_selection import train_test_split  # noqa: E402

N_PER_CLASS = 1500
SEED = 42
FEATURES = ["green", "red", "nir", "swir1", "swir2", "ndvi", "ndbi", "mndwi"]
WC_TO_CLASS = {50: 1, 10: 2, 20: 2, 30: 2, 40: 2, 90: 2, 80: 3, 60: 4}


def load_year(year):
    d = C.PROC / str(year)
    f = {b: C.read(d / f"refl_{b}.tif") for b in C.BANDS}
    for k in ("ndvi", "ndbi", "mndwi"):
        f[k] = C.read(d / f"{k}.tif")
    return f


def worldcover_pure():
    wc = C.read(C.RAW / "worldcover_2020_10m.tif")
    wc = np.nan_to_num(wc, nan=0).astype(np.int32)
    h, w = wc.shape[0] // 3, wc.shape[1] // 3
    blocks = wc[:h * 3, :w * 3].reshape(h, 3, w, 3).transpose(0, 2, 1, 3).reshape(h, w, 9)
    pure = (blocks == blocks[..., :1]).all(-1)
    codes = np.array([10, 20, 30, 40, 50, 60, 70, 80, 90, 95, 100])
    majority = codes[np.stack([(blocks == c).sum(-1) for c in codes], -1).argmax(-1)]
    return blocks[..., 0], pure, majority


def reference_labels(wc_first, pure, f, f2020=None):
    ndvi, mndwi = f["ndvi"], f["mndwi"]
    lab = np.zeros(ndvi.shape, dtype=np.uint8)
    p = pure & np.isfinite(ndvi)
    lab[p & (wc_first == 50) & (ndvi < 0.30)] = 1
    lab[p & np.isin(wc_first, [10, 20, 30, 40, 90]) & (ndvi >= 0.35)] = 2
    lab[p & (wc_first == 80) & (mndwi > 0)] = 3
    lab[p & np.isin(wc_first, [60, 30, 40]) & (ndvi < 0.25) & (mndwi < 0)] = 4
    if f2020 is not None:
        stable = np.ones_like(lab, dtype=bool)
        for k in ("ndvi", "ndbi", "mndwi"):
            stable &= np.abs(f[k] - f2020[k]) < 0.1
        lab[~stable] = 0
    return lab


def main():
    wc_first, pure, wc_major = worldcover_pure()
    inside = C.read(C.MASK) == 1
    g = C.grid()
    rng = np.random.default_rng(SEED)
    f2020 = load_year(2020)

    data, pts = {}, []
    for year in C.YEARS:
        f = load_year(year)
        lab = reference_labels(wc_first, pure, f, None if year == 2020 else f2020)
        lab[~inside] = 0
        X_all = np.stack([f[k] for k in FEATURES], -1)
        idx = np.concatenate([rng.choice(np.flatnonzero(lab.ravel() == c),
                                         size=min(N_PER_CLASS, int((lab == c).sum())), replace=False)
                              for c in C.CLASSES])
        X, y = X_all.reshape(-1, len(FEATURES))[idx], lab.ravel()[idx]
        i_tr, i_te = train_test_split(np.arange(len(y)), test_size=0.3, stratify=y, random_state=SEED)
        data[year] = dict(X_all=X_all, Xtr=X[i_tr], ytr=y[i_tr], Xte=X[i_te], yte=y[i_te],
                          n_ref={C.CLASSES[c]: int((lab == c).sum()) for c in C.CLASSES})
        rows, cols = np.unravel_index(idx, lab.shape)
        split = np.where(np.isin(np.arange(len(y)), i_tr), "train", "test")
        pts.append(pd.DataFrame({"year": year, "class_id": y, "class": [C.CLASSES[v] for v in y], "split": split,
                                 "x": g["xmin"] + (cols + 0.5) * C.PIXEL, "y": g["ymax"] - (rows + 0.5) * C.PIXEL}))

    rf = RandomForestClassifier(n_estimators=200, random_state=SEED, n_jobs=-1)
    rf.fit(np.concatenate([d["Xtr"] for d in data.values()]), np.concatenate([d["ytr"] for d in data.values()]))
    imp = pd.Series(rf.feature_importances_, index=FEATURES).round(3).sort_values(ascending=False)
    imp.to_csv(C.TABLES / "rf_feature_importance.csv", header=["importance"])
    print("Feature importance:", imp.to_dict())

    acc_rows, area_rows, cms = [], [], {}
    for year, d in data.items():
        pred = rf.predict(d["Xte"])
        cms[year] = confusion_matrix(d["yte"], pred, labels=list(C.CLASSES)).tolist()
        valid = inside & np.isfinite(d["X_all"]).all(-1)
        lc = np.zeros(inside.shape, dtype=np.uint8)
        lc[valid] = rf.predict(d["X_all"][valid])
        C.write(C.PROC / str(year) / "landcover_raw.tif", lc, dtype=C.gdal.GDT_Byte, nodata=0, colors=C.CLASS_COLORS)
        row = {"year": year, "train_points": len(d["ytr"]), "test_points": len(d["yte"]),
               "overall_accuracy_%": round(100 * accuracy_score(d["yte"], pred), 1),
               "kappa": round(cohen_kappa_score(d["yte"], pred), 3)}
        row |= {f"F1_{C.CLASSES[c]}": round(float(v), 3)
                for c, v in zip(C.CLASSES, f1_score(d["yte"], pred, average=None, labels=list(C.CLASSES)))}
        row |= {f"n_ref_{k}": v for k, v in d["n_ref"].items()}
        if year == 2020:  # independent check: agreement with the WorldCover majority class on all pixels
            wc4 = np.zeros_like(wc_major, dtype=np.uint8)
            for code, cls in WC_TO_CLASS.items():
                wc4[wc_major == code] = cls
            m = valid & (wc4 > 0)
            row["agreement_with_WorldCover_all_pixels_%"] = round(100 * float((lc[m] == wc4[m]).mean()), 1)
        acc_rows.append(row)
        print(row)
        for c, n in C.CLASSES.items():
            area_rows.append({"year": year, "class": n, "area_km2": round((lc == c).sum() * C.PX_KM2, 2)})

    pd.DataFrame(acc_rows).to_csv(C.TABLES / "classification_accuracy.csv", index=False)
    (C.TABLES / "confusion_matrices.json").write_text(json.dumps(
        {"labels": list(C.CLASSES.values()), "rows=reference, cols=predicted": cms}, indent=1))
    pd.DataFrame(area_rows).to_csv(C.TABLES / "landcover_area_raw.csv", index=False)
    pts = pd.concat(pts, ignore_index=True)
    gpd.GeoDataFrame(pts, geometry=gpd.points_from_xy(pts.x, pts.y), crs=C.CRS) \
        .to_file(C.GPKG, layer="reference_points", driver="GPKG")
    print(pd.DataFrame(area_rows).pivot(index="class", columns="year", values="area_km2"))


if __name__ == "__main__":
    main()
