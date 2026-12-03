"""Step 3 - Random Forest land-cover classification (Built-up, Vegetation, Water, Bare soil).

Training / validation points come from ESA WorldCover 2020 (10 m):
  * "Pure" pixels only: all nine 10 m WorldCover cells inside a 30 m Landsat pixel have the same class.
  * WorldCover classes are grouped into our 4 classes and checked against the spectral indices
    of the year being classified (so e.g. a dry, fallow field is labelled bare soil, not vegetation):
        Built-up   : WorldCover 50 (built-up)                      and NDVI < 0.30
        Vegetation : WorldCover 10/20/30/40/90 (tree..cropland)    and NDVI >= 0.35
        Water      : WorldCover 80 (water)                         and MNDWI > 0
        Bare soil  : WorldCover 60, or 30/40 (grass, crop)         and NDVI < 0.25
  * For 2015 and 2025 we only reuse a 2020 label where the pixel looks the same as in 2020
    (|change| < 0.1 in NDVI, NDBI and MNDWI), so land that changed is not given a wrong label.
Up to 1500 points per class and year are drawn; 70 % train ONE Random Forest (200 trees) shared by
all three years (so the years are classified consistently), 30 % are held out for the accuracy
assessment of each year (overall accuracy, kappa). LST is NOT used as a feature, so the later
LST analysis is not circular. Output: data/processed/<year>/landcover_raw.tif (step 4 cleans it).

QGIS equivalent: Semi-Automatic Classification Plugin (SCP) / dzetsaka -> Random Forest,
which use the same scikit-learn classifier; Processing > Raster layer unique values report for areas.
"""
import json

import numpy as np
import pandas as pd
import rasterio
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import accuracy_score, cohen_kappa_score, confusion_matrix, f1_score
from sklearn.model_selection import train_test_split

import config as C

N_PER_CLASS = 1500
SEED = 42
FEATURES = ["green", "red", "nir", "swir1", "swir2", "ndvi", "ndbi", "mndwi"]
WC_TO_CLASS = {50: 1, 10: 2, 20: 2, 30: 2, 40: 2, 90: 2, 80: 3, 60: 4}


def load_year(year):
    d = C.PROC / str(year)
    with rasterio.open(d / "reflectance.tif") as src:
        refl = src.read()
        profile = src.profile
    feats = {b: refl[i] for i, b in enumerate(["green", "red", "nir", "swir1", "swir2"])}
    for k in ("ndvi", "ndbi", "mndwi"):
        with rasterio.open(d / f"{k}.tif") as src:
            feats[k] = src.read(1)
    return feats, profile


def worldcover_pure():
    with rasterio.open(C.RAW / "worldcover_2020_10m.tif") as src:
        wc = src.read(1)
    h, w = wc.shape[0] // 3, wc.shape[1] // 3
    blocks = wc[:h * 3, :w * 3].reshape(h, 3, w, 3).transpose(0, 2, 1, 3).reshape(h, w, 9)
    pure = (blocks == blocks[..., :1]).all(-1)
    codes = np.array([10, 20, 30, 40, 50, 60, 70, 80, 90, 95, 100])
    counts = np.stack([(blocks == c).sum(-1) for c in codes], -1)
    majority = codes[counts.argmax(-1)]
    return blocks[..., 0], pure, majority


def reference_labels(wc_first, pure, f, f2020=None):
    ndvi, mndwi = f["ndvi"], f["mndwi"]
    lab = np.zeros(ndvi.shape, dtype=np.uint8)
    p = pure & np.isfinite(ndvi)
    lab[p & (wc_first == 50) & (ndvi < 0.30)] = 1
    lab[p & np.isin(wc_first, [10, 20, 30, 40, 90]) & (ndvi >= 0.35)] = 2
    lab[p & (wc_first == 80) & (mndwi > 0)] = 3
    lab[p & (np.isin(wc_first, [60]) | np.isin(wc_first, [30, 40])) & (ndvi < 0.25) & (mndwi < 0)] = 4
    if f2020 is not None:  # keep only spectrally stable pixels
        stable = np.ones_like(lab, dtype=bool)
        for k in ("ndvi", "ndbi", "mndwi"):
            stable &= np.abs(f[k] - f2020[k]) < 0.1
        lab[~stable] = 0
    return lab


def write_landcover(path, lc, profile):
    p = profile.copy()
    p.update(count=1, dtype="uint8", nodata=0, compress="deflate")
    with rasterio.open(path, "w", **p) as dst:
        dst.write(lc, 1)
        dst.write_colormap(1, {c: tuple(int(C.CLASS_COLORS[c][i:i + 2], 16) for i in (1, 3, 5)) + (255,)
                               for c in C.CLASSES})


def main():
    wc_first, pure, wc_major = worldcover_pure()
    with rasterio.open(C.PROC / "bbmp_mask.tif") as src:
        inside = src.read(1) == 1
    rng = np.random.default_rng(SEED)
    f2020, _ = load_year(2020)

    # 1. reference points for every year, split 70/30
    data = {}
    for year in C.YEARS:
        f, profile = load_year(year)
        lab = reference_labels(wc_first, pure, f, None if year == 2020 else f2020)
        lab[~inside] = 0
        X_all = np.stack([f[k] for k in FEATURES], -1)
        idx = np.concatenate([rng.choice(np.flatnonzero(lab.ravel() == c),
                                         size=min(N_PER_CLASS, int((lab == c).sum())), replace=False)
                              for c in C.CLASSES])
        X, y = X_all.reshape(-1, len(FEATURES))[idx], lab.ravel()[idx]
        Xtr, Xte, ytr, yte = train_test_split(X, y, test_size=0.3, stratify=y, random_state=SEED)
        data[year] = dict(X_all=X_all, profile=profile, Xtr=Xtr, ytr=ytr, Xte=Xte, yte=yte,
                          n_ref={C.CLASSES[c]: int((lab == c).sum()) for c in C.CLASSES})

    # 2. one Random Forest trained on the pooled training points
    rf = RandomForestClassifier(n_estimators=200, random_state=SEED, n_jobs=-1)
    rf.fit(np.concatenate([d["Xtr"] for d in data.values()]),
           np.concatenate([d["ytr"] for d in data.values()]))
    imp = pd.Series(rf.feature_importances_, index=FEATURES).round(3).sort_values(ascending=False)
    imp.to_csv(C.TABLES / "rf_feature_importance.csv", header=["importance"])
    print("Feature importance:", imp.to_dict())

    # 3. accuracy per year on the held-out 30 % and classification of every pixel
    acc_rows, area_rows, cms = [], [], {}
    px_km2 = (C.PIXEL ** 2) / 1e6
    for year, d in data.items():
        pred = rf.predict(d["Xte"])
        oa, kappa = accuracy_score(d["yte"], pred), cohen_kappa_score(d["yte"], pred)
        f1 = f1_score(d["yte"], pred, average=None, labels=list(C.CLASSES))
        cms[year] = confusion_matrix(d["yte"], pred, labels=list(C.CLASSES)).tolist()
        valid = inside & np.isfinite(d["X_all"]).all(-1)
        lc = np.zeros(inside.shape, dtype=np.uint8)
        lc[valid] = rf.predict(d["X_all"][valid])
        write_landcover(C.PROC / str(year) / "landcover_raw.tif", lc, d["profile"])

        row = {"year": year, "train_points": len(d["ytr"]), "test_points": len(d["yte"]),
               "overall_accuracy_%": round(100 * oa, 1), "kappa": round(kappa, 3)}
        row |= {f"F1_{C.CLASSES[c]}": round(float(v), 3) for c, v in zip(C.CLASSES, f1)}
        row |= {f"n_ref_{k}": v for k, v in d["n_ref"].items()}
        if year == 2020:  # independent check: agreement with WorldCover majority class on all pixels
            wc4 = np.zeros_like(wc_major, dtype=np.uint8)
            for code, cls in WC_TO_CLASS.items():
                wc4[wc_major == code] = cls
            m = valid & (wc4 > 0)
            row["agreement_with_WorldCover_all_pixels_%"] = round(100 * float((lc[m] == wc4[m]).mean()), 1)
        acc_rows.append(row)
        print(row)
        for c, name in C.CLASSES.items():
            area_rows.append({"year": year, "class": name, "area_km2": round((lc == c).sum() * px_km2, 2)})

    pd.DataFrame(acc_rows).to_csv(C.TABLES / "classification_accuracy.csv", index=False)
    (C.TABLES / "confusion_matrices.json").write_text(json.dumps(
        {"labels": list(C.CLASSES.values()), "rows=reference, cols=predicted": cms}, indent=1))
    areas = pd.DataFrame(area_rows)
    areas.to_csv(C.TABLES / "landcover_area_raw.csv", index=False)
    print(areas.pivot(index="class", columns="year", values="area_km2"))


if __name__ == "__main__":
    main()
