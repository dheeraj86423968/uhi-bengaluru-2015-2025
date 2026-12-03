"""Step 2 - Cloud masking, seasonal median composite, LST and spectral indices.

For every scene:
  1. Mask fill, cloud, cirrus, dilated-cloud and cloud-shadow pixels using QA_PIXEL bits 0-4.
  2. Convert digital numbers to physical values (USGS Collection 2 scale factors):
       reflectance = DN * 0.0000275 - 0.2
       LST (deg C)  = DN * 0.00341802 + 149.0 - 273.15      (ST_B10 band)
  3. Cross-check LST with the classic single-channel (NDVI-emissivity) method that is
     usually done in the QGIS Raster Calculator:
       BT  = K2 / ln(K1 / L + 1)                              (brightness temperature, K)
       Pv  = ((NDVI - 0.2) / (0.5 - 0.2))^2                   (vegetation proportion, clipped 0-1)
       e   = 0.004 * Pv + 0.986                               (emissivity)
       LST = BT / (1 + (10.895e-6 * BT / 1.4388e-2) * ln(e))  - 273.15
Then, per year, take the per-pixel MEDIAN of all clear observations and compute
  NDVI  = (NIR - Red)    / (NIR + Red)
  NDBI  = (SWIR1 - NIR)  / (SWIR1 + NIR)
  MNDWI = (Green - SWIR1)/ (Green + SWIR1)
Finally clip everything to the BBMP boundary.

QGIS equivalent: Raster > Raster Calculator (formulas above), Processing Toolbox >
Cell statistics (statistic = Median), Raster > Extraction > Clip Raster by Mask Layer.
"""
import json

import geopandas as gpd
import numpy as np
import pandas as pd
import rasterio
from rasterio.features import geometry_mask

import config as C

WAVELENGTH_B10 = 10.895e-6  # m, centre of Landsat 8/9 band 10
RHO = 1.4388e-2             # m K  (h*c/sigma)


def read(path):
    with rasterio.open(path) as src:
        return src.read(1), src.profile


def write(path, arr, profile, nodata=np.nan, dtype="float32"):
    p = profile.copy()
    p.update(dtype=dtype, nodata=nodata, count=1, compress="deflate")
    with rasterio.open(path, "w", **p) as dst:
        dst.write(arr.astype(dtype), 1)


def nd(a, b):
    with np.errstate(divide="ignore", invalid="ignore"):
        return (a - b) / (a + b)


def bbmp_mask(profile):
    wards = C.load_wards()
    inside = ~geometry_mask(wards.geometry, out_shape=(profile["height"], profile["width"]),
                            transform=profile["transform"])
    return inside


def process_scene(scene_dir, inside):
    meta = json.loads((scene_dir / "meta.json").read_text())
    qa, profile = read(scene_dir / "qa.tif")
    bad = (qa & 0b11111) != 0  # bits 0-4: fill, dilated cloud, cirrus, cloud, shadow
    out = {}
    for b in ("green", "red", "nir", "swir1", "swir2"):
        dn, _ = read(scene_dir / f"{b}.tif")
        sr = dn * 2.75e-5 - 0.2
        sr[(dn == 0) | bad] = np.nan
        out[b] = sr
    st, _ = read(scene_dir / "st.tif")
    lst = st * 0.00341802 + 149.0 - 273.15
    lst[(st == 0) | bad] = np.nan
    out["lst"] = lst

    # single-channel cross-check
    trad, _ = read(scene_dir / "trad.tif")
    L = np.where(trad == -9999, np.nan, trad * 0.001)
    with np.errstate(divide="ignore", invalid="ignore"):
        bt = meta["K2"] / np.log(meta["K1"] / L + 1.0)
        ndvi = nd(out["nir"], out["red"])
        pv = np.clip((ndvi - 0.2) / (0.5 - 0.2), 0, 1) ** 2
        emis = 0.004 * pv + 0.986
        lst_sc = bt / (1 + (WAVELENGTH_B10 * bt / RHO) * np.log(emis)) - 273.15
    lst_sc[bad] = np.nan
    out["lst_sc"] = lst_sc

    valid = np.isfinite(lst) & inside
    stats = {"year": int(scene_dir.parent.name), "scene": meta["id"], "date": meta["date"],
             "platform": meta["platform"], "scene_cloud_%": meta["cloud_cover"],
             "clear_pixels_in_BBMP_%": round(100 * valid.sum() / inside.sum(), 1),
             "mean_LST_C": round(float(np.nanmean(lst[valid])), 2) if valid.any() else None}
    return out, profile, stats


def main():
    scene_rows = []
    for year in C.YEARS:
        scenes = sorted((C.RAW / "landsat" / str(year)).iterdir())
        stacks, profile, inside = {}, None, None
        for sd in scenes:
            if inside is None:
                _, profile = read(sd / "qa.tif")
                inside = bbmp_mask(profile)
            out, profile, stats = process_scene(sd, inside)
            scene_rows.append(stats)
            for k, v in out.items():
                stacks.setdefault(k, []).append(v)

        with np.errstate(all="ignore"):
            med = {k: np.nanmedian(np.stack(v), axis=0) for k, v in stacks.items()}
            n_obs = np.isfinite(np.stack(stacks["lst"])).sum(axis=0)
        med["ndvi"] = nd(med["nir"], med["red"])
        med["ndbi"] = nd(med["swir1"], med["nir"])
        med["mndwi"] = nd(med["green"], med["swir1"])

        yd = C.PROC / str(year)
        yd.mkdir(parents=True, exist_ok=True)
        for k in ("lst", "lst_sc", "ndvi", "ndbi", "mndwi"):
            arr = np.where(inside, med[k], np.nan)
            write(yd / f"{k}.tif", arr, profile)
        # 5-band reflectance stack (input for the land-cover classifier)
        p = profile.copy()
        p.update(count=5, dtype="float32", nodata=np.nan, compress="deflate")
        with rasterio.open(yd / "reflectance.tif", "w", **p) as dst:
            for i, b in enumerate(("green", "red", "nir", "swir1", "swir2"), start=1):
                dst.write(np.where(inside, med[b], np.nan).astype("float32"), i)
                dst.set_band_description(i, b)
        write(yd / "clear_obs_count.tif", np.where(inside, n_obs, 0), profile, nodata=0, dtype="uint8")
        lst_in = med["lst"][inside]
        print(f"{year}: {len(scenes)} scenes | LST median composite mean "
              f"{np.nanmean(lst_in):.2f} C, min {np.nanmin(lst_in):.1f}, max {np.nanmax(lst_in):.1f} | "
              f"pixels with no clear obs: {(n_obs[inside] == 0).sum()}")

    write(C.PROC / "bbmp_mask.tif", inside.astype("uint8"), profile, nodata=0, dtype="uint8")
    df = pd.DataFrame(scene_rows)
    df.to_csv(C.TABLES / "scene_summary.csv", index=False)
    print(df.to_string(index=False))


if __name__ == "__main__":
    main()
