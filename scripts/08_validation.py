"""Step 8 - Validation and sensitivity checks.

1. LST cross-check: USGS Level-2 surface temperature vs the single-channel LST made with the
   Raster calculator in step 2 (same pattern expected; the simple method has no atmospheric correction).
2. OpenStreetMap lakes (Rasterize, vector to raster): how the land-cover maps classify mapped lakes.
3. Physical sanity check: water < vegetation < built-up < bare soil in mean LST every year.
4. Sensitivity of the change-detection threshold (CVA 0.15 / 0.20 / 0.25) - step 4 re-run.
"""
import importlib
import json

import qgis_common as C  # first: starts QGIS

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

step4 = importlib.import_module("04_change_detection")


def main():
    inside = C.read(C.MASK) == 1

    # 1. LST cross-check
    rows = []
    for y in C.YEARS:
        a, b = C.read(C.PROC / str(y) / "lst.tif"), C.read(C.PROC / str(y) / "lst_sc.tif")
        m = inside & np.isfinite(a) & np.isfinite(b)
        d = b[m] - a[m]
        rows.append({"year": y, "pearson_r": round(float(np.corrcoef(a[m], b[m])[0, 1]), 3),
                     "mean_difference_SC_minus_L2_C": round(float(d.mean()), 2),
                     "RMSE_C": round(float(np.sqrt((d ** 2).mean())), 2), "n_pixels": int(m.sum())})
    pd.DataFrame(rows).to_csv(C.TABLES / "validation_lst_crosscheck.csv", index=False)
    print(pd.DataFrame(rows).to_string(index=False))

    # 2. OSM lakes rasterised on the project grid
    lakes_utm = C.run("native:reprojectlayer", {"INPUT": str(C.RAW / "osm_lakes.geojson"), "TARGET_CRS": C.CRS,
                                                "OUTPUT": "TEMPORARY_OUTPUT"})["OUTPUT"]
    lake_r = C.TMP / "osm_lakes_30m.tif"
    C.run("gdal:rasterize", {"INPUT": lakes_utm, "BURN": 1, "UNITS": 1, "WIDTH": 30, "HEIGHT": 30,
                             "EXTENT": C.extent_str(), "NODATA": 0, "DATA_TYPE": 0, "INIT": 0, "OUTPUT": str(lake_r)})
    lake_px = (C.read(lake_r) == 1) & inside
    rows = []
    for y in C.YEARS:
        lc, lst = C.read(C.PROC / str(y) / "landcover.tif"), C.read(C.PROC / str(y) / "lst.tif")
        r = {"year": y, "lake_area_km2": round(lake_px.sum() * C.PX_KM2, 2)}
        for c, n in C.CLASSES.items():
            r[f"lake_pixels_as_{n}_%"] = round(100 * float((lc[lake_px] == c).mean()), 1)
        r["mean_LST_lakes_C"] = round(float(np.nanmean(lst[lake_px])), 2)
        r["mean_LST_city_C"] = round(float(np.nanmean(lst[inside])), 2)
        rows.append(r)
    pd.DataFrame(rows).to_csv(C.TABLES / "validation_osm_lakes.csv", index=False)
    print(pd.DataFrame(rows).to_string(index=False))

    # 3. physical order
    uhi = pd.read_csv(C.TABLES / "uhi_intensity_by_year.csv")
    ok = all(r["mean_LST_Water_C"] < r["mean_LST_Vegetation_C"] < r["mean_LST_Built-up_C"] < r["mean_LST_Bare soil_C"]
             for _, r in uhi.iterrows())

    # 4. sensitivity of the CVA threshold
    sens = []
    for thr in (0.15, 0.20, 0.25):
        final = step4.consistent_landcover(thr, C.TMP / f"sens_{thr:.2f}")
        a15, a25 = step4.class_areas(final[2015]), step4.class_areas(final[2025])
        r = {"cva_threshold": thr} | {f"{n}_change_km2": round(a25[n] - a15[n], 2) for n in C.CLASSES.values()}
        m = step4.transition_matrix(final[2015], final[2025], C.TMP / f"sens_{thr:.2f}" / "transition.tif")
        r["veg_to_built_km2"] = m.loc["Vegetation", "Built-up"]
        sens.append(r)
    pd.DataFrame(sens).to_csv(C.TABLES / "sensitivity_cva_threshold.csv", index=False)
    print(pd.DataFrame(sens).to_string(index=False))
    (C.TABLES / "validation_summary.json").write_text(json.dumps({"physical_order_water<veg<built<bare_every_year": ok},
                                                                 indent=2))
    print("physical order ok:", ok)


if __name__ == "__main__":
    main()
