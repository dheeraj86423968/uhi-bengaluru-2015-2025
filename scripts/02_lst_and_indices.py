"""Step 2 - Cloud masking, seasonal median, LST and spectral indices (all QGIS Processing tools).

For every Landsat scene  -> GDAL Raster calculator (Processing > GDAL > Raster miscellaneous):
    cloud mask  : QA_PIXEL bits 0-4 (fill, dilated cloud, cirrus, cloud, shadow) must be 0
    reflectance : DN * 0.0000275 - 0.2
    LST (deg C) : DN * 0.00341802 + 149.0 - 273.15                      (Level-2 band ST_B10)
    LST check   : single-channel method on band-10 radiance (no atmospheric correction)
                  BT = K2 / ln(K1/L + 1);  Pv = ((NDVI-0.2)/0.3)^2;  e = 0.004 Pv + 0.986
                  LST = BT / (1 + (10.895e-6 * BT / 0.014388) * ln e) - 273.15
For every year       -> Cell statistics (Processing > Raster analysis), statistic = Median, ignore NoData
Indices              -> Raster calculator (Raster > Raster Calculator)
    NDVI = (NIR - Red)/(NIR + Red);  NDBI = (SWIR1 - NIR)/(SWIR1 + NIR);  MNDWI = (Green - SWIR1)/(Green + SWIR1)
Clip to BBMP         -> Raster calculator with the rasterised BBMP mask: where(mask == 1, value, NoData)
"""
import json

import numpy as np
import pandas as pd

import qgis_common as C

MASK_OK = "(bitwise_and({qa}, 31) == 0)"


def scene_rasters(sd, out_dir):
    """Masked reflectance, LST and single-channel LST for one scene (GDAL Raster calculator)."""
    meta = json.loads((sd / "meta.json").read_text())
    out_dir.mkdir(parents=True, exist_ok=True)
    out = {}
    for b in C.BANDS:
        out[b] = out_dir / f"{b}.tif"
        if not out[b].exists():
            C.gdal_calc(out[b], f"where({MASK_OK.format(qa='B')} & (A > 0), A * 0.0000275 - 0.2, -9999)",
                        {"A": sd / f"{b}.tif", "B": sd / "qa.tif"})
    out["lst"] = out_dir / "lst.tif"
    if not out["lst"].exists():
        C.gdal_calc(out["lst"], f"where({MASK_OK.format(qa='B')} & (A > 0), A * 0.00341802 + 149.0 - 273.15, -9999)",
                    {"A": sd / "st.tif", "B": sd / "qa.tif"})
    out["lst_sc"] = out_dir / "lst_sc.tif"
    if not out["lst_sc"].exists():
        k1, k2 = meta["K1"], meta["K2"]
        bt = f"({k2} / log({k1} / (A * 0.001) + 1))"
        red, nir = "(B * 0.0000275 - 0.2)", "(C * 0.0000275 - 0.2)"
        ndvi = f"(({nir} - {red}) / ({nir} + {red}))"
        emis = f"(0.004 * clip(({ndvi} - 0.2) / 0.3, 0, 1) ** 2 + 0.986)"
        formula = (f"where({MASK_OK.format(qa='D')} & (A != -9999) & (B > 0) & (C > 0), "
                   f"{bt} / (1 + (10.895e-6 * {bt} / 0.014388) * log({emis})) - 273.15, -9999)")
        C.gdal_calc(out["lst_sc"], formula, {"A": sd / "trad.tif", "B": sd / "red.tif", "C": sd / "nir.tif",
                                             "D": sd / "qa.tif"})
    return out, meta


def main():
    inside = C.read(C.MASK) == 1
    scene_rows = []
    for year in C.YEARS:
        ydir, tdir = C.PROC / str(year), C.TMP / str(year)
        ydir.mkdir(parents=True, exist_ok=True)
        scenes = sorted((C.RAW / "landsat" / str(year)).iterdir())
        per_var = {}
        for sd in scenes:
            out, meta = scene_rasters(sd, tdir / sd.name)
            for k, v in out.items():
                per_var.setdefault(k, []).append(str(v))
            lst = C.read(out["lst"])
            valid = np.isfinite(lst) & inside
            scene_rows.append({"year": year, "scene": meta["id"], "date": meta["date"], "platform": meta["platform"],
                               "scene_cloud_%": meta["cloud_cover"],
                               "clear_pixels_in_BBMP_%": round(100 * valid.sum() / inside.sum(), 1),
                               "mean_LST_C": round(float(np.nanmean(lst[valid])), 2)})

        # seasonal median per variable (Cell statistics) + number of clear observations
        med = {}
        for k, files in per_var.items():
            med[k] = tdir / f"{k}_median.tif"
            C.run("native:cellstatistics", {"INPUT": files, "STATISTIC": 3, "IGNORE_NODATA": True,
                                            "REFERENCE_LAYER": files[0], "OUTPUT_NODATA_VALUE": -9999,
                                            "CREATION_OPTIONS": "COMPRESS=DEFLATE", "OUTPUT": str(med[k])})
        C.run("native:cellstatistics", {"INPUT": per_var["lst"], "STATISTIC": 1, "IGNORE_NODATA": True,
                                        "REFERENCE_LAYER": per_var["lst"][0], "OUTPUT_NODATA_VALUE": -9999,
                                        "OUTPUT": str(tdir / "clear_obs_count.tif")})

        # spectral indices (QGIS Raster Calculator)
        L = {b: C.layer(med[b], b) for b in C.BANDS}
        exprs = {"ndvi": '("nir@1" - "red@1") / ("nir@1" + "red@1")',
                 "ndbi": '("swir1@1" - "nir@1") / ("swir1@1" + "nir@1")',
                 "mndwi": '("green@1" - "swir1@1") / ("green@1" + "swir1@1")'}
        for k, e in exprs.items():
            med[k] = tdir / f"{k}_median.tif"
            C.run("native:rastercalc", {"LAYERS": list(L.values()), "EXPRESSION": e,
                                        "CREATION_OPTIONS": "COMPRESS=DEFLATE", "OUTPUT": str(med[k])})

        # clip everything to the BBMP boundary with the rasterised BBMP mask (Raster calculator).
        # ("Clip raster by mask layer" would snap the output to a grid shifted by half a pixel.)
        for k, src in list(med.items()) + [("clear_obs_count", tdir / "clear_obs_count.tif")]:
            name = f"refl_{k}" if k in C.BANDS else k
            C.gdal_calc(ydir / f"{name}.tif", "where(B == 1, A, -9999)", {"A": src, "B": C.MASK})
        lst = C.read(ydir / "lst.tif")
        print(f"{year}: {len(scenes)} scenes | LST mean {np.nanmean(lst):.2f} C, "
              f"min {np.nanmin(lst):.1f}, max {np.nanmax(lst):.1f}, pixels {np.isfinite(lst).sum()}")

    df = pd.DataFrame(scene_rows)
    df.to_csv(C.TABLES / "scene_summary.csv", index=False)
    print(df.to_string(index=False))


if __name__ == "__main__":
    main()
