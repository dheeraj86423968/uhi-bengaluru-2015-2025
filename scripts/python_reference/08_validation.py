"""Step 8 - Validation and sensitivity checks.

1. LST cross-check: USGS Level-2 surface temperature vs. the single-channel (NDVI-emissivity)
   LST computed in step 2. Pattern should agree (high r); the simple method has no
   atmospheric correction, so an offset is expected.
2. OpenStreetMap lakes: how the 2025 land-cover map classifies pixels inside mapped lakes
   (many Bengaluru lakes are partly covered by weeds, which look like vegetation).
3. Physical sanity check: water < vegetation < built-up/bare in mean LST every year.
4. Sensitivity of the change-detection threshold (CVA 0.15 / 0.20 / 0.25): net built-up and
   vegetation change 2015 -> 2025.

QGIS equivalent: Raster Calculator (difference), Processing > Zonal statistics / Zonal histogram
with the OSM lakes polygon layer.
"""
import json

import geopandas as gpd
import numpy as np
import pandas as pd
import rasterio
from rasterio.features import rasterize

import config as C

PX_KM2 = (C.PIXEL ** 2) / 1e6


def read(p):
    with rasterio.open(p) as src:
        return src.read(1), src.profile


def main():
    inside, profile = read(C.PROC / "bbmp_mask.tif")
    inside = inside == 1
    out = {}

    # 1. LST cross-check
    rows = []
    for y in C.YEARS:
        a = read(C.PROC / str(y) / "lst.tif")[0]
        b = read(C.PROC / str(y) / "lst_sc.tif")[0]
        m = inside & np.isfinite(a) & np.isfinite(b)
        r = np.corrcoef(a[m], b[m])[0, 1]
        diff = b[m] - a[m]
        rows.append({"year": y, "pearson_r": round(float(r), 3), "mean_difference_SC_minus_L2_C": round(float(diff.mean()), 2),
                     "RMSE_C": round(float(np.sqrt((diff ** 2).mean())), 2), "n_pixels": int(m.sum())})
    lst_check = pd.DataFrame(rows)
    lst_check.to_csv(C.TABLES / "validation_lst_crosscheck.csv", index=False)
    print(lst_check.to_string(index=False))

    # 2. OSM lakes
    lakes = gpd.read_file(C.RAW / "osm_lakes.geojson").to_crs(C.CRS)
    lake_px = rasterize(((g, 1) for g in lakes.geometry), out_shape=inside.shape,
                        transform=profile["transform"], fill=0, dtype="uint8") == 1
    lake_px &= inside
    lake_rows = []
    for y in C.YEARS:
        lc = read(C.PROC / str(y) / "landcover.tif")[0]
        lst = read(C.PROC / str(y) / "lst.tif")[0]
        row = {"year": y, "lake_area_km2": round(lake_px.sum() * PX_KM2, 2)}
        for c, n in C.CLASSES.items():
            row[f"lake_pixels_as_{n}_%"] = round(100 * float((lc[lake_px] == c).mean()), 1)
        row["mean_LST_lakes_C"] = round(float(np.nanmean(lst[lake_px])), 2)
        row["mean_LST_city_C"] = round(float(np.nanmean(lst[inside])), 2)
        lake_rows.append(row)
    lake_check = pd.DataFrame(lake_rows)
    lake_check.to_csv(C.TABLES / "validation_osm_lakes.csv", index=False)
    print(lake_check.to_string(index=False))

    # 3. sanity ordering (from step 4 output)
    uhi = pd.read_csv(C.TABLES / "uhi_intensity_by_year.csv")
    ok = all(r["mean_LST_Water_C"] < r["mean_LST_Vegetation_C"] < r["mean_LST_Built-up_C"] for _, r in uhi.iterrows())
    out["physical_order_water<veg<built_every_year"] = bool(ok)

    # 4. CVA threshold sensitivity
    raw = {y: read(C.PROC / str(y) / "landcover_raw.tif")[0] for y in C.YEARS}
    idx = {y: {k: read(C.PROC / str(y) / f"{k}.tif")[0] for k in ("ndvi", "ndbi", "mndwi")} for y in C.YEARS}
    sens = []
    for thr in (0.15, 0.20, 0.25):
        final = {2015: raw[2015].copy()}
        for prev, cur in ((2015, 2020), (2020, 2025)):
            mag = np.sqrt(sum((idx[cur][k] - idx[prev][k]) ** 2 for k in ("ndvi", "ndbi", "mndwi")))
            ch = (raw[cur] != final[prev]) & (mag >= thr) & (raw[cur] > 0)
            final[cur] = np.where(ch, raw[cur], final[prev])
        r = {"cva_threshold": thr}
        for c, n in C.CLASSES.items():
            r[f"{n}_change_km2"] = round(((final[2025] == c) & inside).sum() * PX_KM2
                                         - ((final[2015] == c) & inside).sum() * PX_KM2, 2)
        r["veg_to_built_km2"] = round(((final[2015] == 2) & (final[2025] == 1) & inside).sum() * PX_KM2, 2)
        sens.append(r)
    sens = pd.DataFrame(sens)
    sens.to_csv(C.TABLES / "sensitivity_cva_threshold.csv", index=False)
    print(sens.to_string(index=False))
    (C.TABLES / "validation_summary.json").write_text(json.dumps(out, indent=2))
    print(out)


if __name__ == "__main__":
    main()
