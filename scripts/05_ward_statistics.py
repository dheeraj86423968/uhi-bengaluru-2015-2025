"""Step 5 - Ward-level statistics (QGIS tools).

* Processing > Raster analysis > Zonal statistics  : mean LST, LST anomaly, NDVI, NDBI, MNDWI per ward and year
* Processing > Raster analysis > Zonal histogram   : pixels of each land-cover class per ward -> % of ward
Output: layer "ward_stats" in outputs/qgis/uhi_bengaluru.gpkg and outputs/tables/ward_stats.csv
"""
import qgis_common as C  # first: starts QGIS

import geopandas as gpd  # noqa: E402
import pandas as pd  # noqa: E402

SHORT = {1: "built", 2: "veg", 3: "water", 4: "bare"}


def main():
    cur = str(C.WARDS)
    for y in C.YEARS:
        d = C.PROC / str(y)
        for k, name in (("lst", "LST"), ("lst_anomaly", "LSTanom"), ("ndvi", "NDVI"), ("ndbi", "NDBI"),
                        ("mndwi", "MNDWI")):
            cur = C.run("native:zonalstatisticsfb", {
                "INPUT": cur, "INPUT_RASTER": str(d / f"{k}.tif"), "RASTER_BAND": 1, "COLUMN_PREFIX": f"{name}_{y}_",
                "STATISTICS": [0, 2] if (k == "lst" and y == C.YEARS[0]) else [2], "OUTPUT": "TEMPORARY_OUTPUT"})["OUTPUT"]
        cur = C.run("native:zonalhistogram", {"INPUT_RASTER": str(d / "landcover.tif"), "RASTER_BAND": 1,
                                              "INPUT_VECTOR": cur, "COLUMN_PREFIX": f"lc{y}_",
                                              "OUTPUT": "TEMPORARY_OUTPUT"})["OUTPUT"]
    names = [f.name() for f in cur.fields()]
    df = pd.DataFrame([dict(zip(names, f.attributes())) for f in cur.getFeatures()])

    out = pd.DataFrame({"KGISWardID": df["KGISWardID"], "ward_no": df["KGISWardNo"].astype(int),
                        "ward_name": df["KGISWardName"], "n_pixels": df[f"LST_{C.YEARS[0]}_count"].astype(int)})
    for y in C.YEARS:
        for name in ("LST", "LSTanom", "NDVI", "NDBI", "MNDWI"):
            out[f"{name}_{y}"] = df[f"{name}_{y}_mean"].astype(float).round(3)
        counts = pd.DataFrame({c: df.get(f"lc{y}_{c}", 0) for c in C.CLASSES}).astype(float)
        total = counts.sum(axis=1)
        for c, s in SHORT.items():
            out[f"pct_{s}_{y}"] = (100 * counts[c] / total).round(2)
    out["LST_change_15_25"] = (out["LST_2025"] - out["LST_2015"]).round(2)
    out["LSTanom_change_15_25"] = (out["LSTanom_2025"] - out["LSTanom_2015"]).round(2)
    out["veg_change_15_25"] = (out["pct_veg_2025"] - out["pct_veg_2015"]).round(2)
    out["built_change_15_25"] = (out["pct_built_2025"] - out["pct_built_2015"]).round(2)

    geo = gpd.read_file(C.WARDS)[["KGISWardID", "geometry"]]
    g = geo.merge(out, on="KGISWardID", how="left")
    g.insert(3, "area_km2", (g.area / 1e6).round(2))
    g = g.drop(columns="KGISWardID")
    g.to_file(C.GPKG, layer="ward_stats", driver="GPKG")
    g.drop(columns="geometry").to_csv(C.TABLES / "ward_stats.csv", index=False)
    print(g.drop(columns="geometry").describe().T[["mean", "std", "min", "max"]].round(2).to_string())


if __name__ == "__main__":
    main()
