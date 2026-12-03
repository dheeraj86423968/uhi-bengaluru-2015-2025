"""Step 5 - Ward-level zonal statistics.

For each of the 243 BBMP wards and each year: mean LST, mean LST anomaly, mean NDVI / NDBI /
MNDWI and the % of the ward in each land-cover class. A pixel belongs to a ward if its centre
falls inside the ward polygon.

QGIS equivalent: Processing Toolbox > Raster analysis > Zonal statistics (mean) for the
continuous rasters, and Zonal histogram for the land-cover classes.
Output: outputs/qgis/uhi_bengaluru.gpkg (layer "ward_stats") + outputs/tables/ward_stats.csv
"""
import geopandas as gpd
import numpy as np
import pandas as pd
import rasterio
from rasterio.features import rasterize

import config as C


def main():
    wards = C.load_wards()
    wards = wards.rename(columns={"KGISWardNo": "ward_no", "KGISWardName": "ward_name"})
    wards["ward_no"] = wards["ward_no"].astype(int)
    wards["area_km2"] = (wards.area / 1e6).round(2)
    with rasterio.open(C.PROC / "bbmp_mask.tif") as src:
        profile = src.profile
    zones = rasterize(((g, i + 1) for i, g in enumerate(wards.geometry)),
                      out_shape=(profile["height"], profile["width"]),
                      transform=profile["transform"], fill=0, dtype="int32")
    n = len(wards)
    flat_z = zones.ravel()

    def zonal_mean(arr):
        v = arr.ravel()
        ok = (flat_z > 0) & np.isfinite(v)
        s = np.bincount(flat_z[ok], weights=v[ok], minlength=n + 1)
        c = np.bincount(flat_z[ok], minlength=n + 1)
        with np.errstate(invalid="ignore"):
            return (s / c)[1:]

    wards["n_pixels"] = np.bincount(flat_z, minlength=n + 1)[1:]
    for y in C.YEARS:
        d = C.PROC / str(y)
        for k, name in (("lst", "LST"), ("lst_anomaly", "LSTanom"), ("ndvi", "NDVI"),
                        ("ndbi", "NDBI"), ("mndwi", "MNDWI")):
            with rasterio.open(d / f"{k}.tif") as src:
                wards[f"{name}_{y}"] = zonal_mean(src.read(1)).round(3)
        with rasterio.open(d / "landcover.tif") as src:
            lc = src.read(1)
        for c, cname in C.CLASSES.items():
            short = {"Built-up": "built", "Vegetation": "veg", "Water": "water", "Bare soil": "bare"}[cname]
            wards[f"pct_{short}_{y}"] = (100 * zonal_mean((lc == c).astype("float32"))).round(2)
    wards["LST_change_15_25"] = (wards["LST_2025"] - wards["LST_2015"]).round(2)
    wards["LSTanom_change_15_25"] = (wards["LSTanom_2025"] - wards["LSTanom_2015"]).round(2)
    wards["veg_change_15_25"] = (wards["pct_veg_2025"] - wards["pct_veg_2015"]).round(2)
    wards["built_change_15_25"] = (wards["pct_built_2025"] - wards["pct_built_2015"]).round(2)

    keep = ["ward_no", "ward_name", "area_km2", "n_pixels"] + [c for c in wards.columns if c[-4:].isdigit()
                                                               or c.endswith("15_25")]
    wards = wards[keep + ["geometry"]]
    wards.to_file(C.QGIS_OUT / "uhi_bengaluru.gpkg", layer="ward_stats", driver="GPKG")
    wards.drop(columns="geometry").to_csv(C.TABLES / "ward_stats.csv", index=False)
    print(wards.drop(columns="geometry").describe().T[["mean", "std", "min", "max"]].round(2).to_string())
    print("smallest ward pixels:", wards.n_pixels.min())


if __name__ == "__main__":
    main()
