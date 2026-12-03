"""Step 1 - Download the input data, clipped to Bengaluru.

* BBMP ward boundaries (KGIS, via Datameet GitHub)
* Landsat 8/9 Collection 2 Level-2 scenes for March-April 2015, 2020 and 2025
  (cloud cover < 20 %), from the Microsoft Planetary Computer STAC catalogue.
  This is the same USGS product the proposal planned to read through Google Earth Engine.
* ESA WorldCover 2020 (10 m) - used only as reference labels for training/validation
* OpenStreetMap lakes (Overpass API) - used for map context and a water check

Only the window covering Bengaluru is read from each cloud-optimised GeoTIFF, so the
whole download is ~100 MB.

QGIS equivalent: download the scenes from USGS EarthExplorer, then
Raster > Extraction > Clip Raster by Extent.
"""
import json

import geopandas as gpd
import numpy as np
import planetary_computer
import pystac_client
import rasterio
import requests
from rasterio.enums import Resampling
from rasterio.transform import from_origin
from rasterio.vrt import WarpedVRT

import config as C

STAC = "https://planetarycomputer.microsoft.com/api/stac/v1"


def get_wards():
    if not C.WARDS_FILE.exists():
        r = requests.get(C.WARDS_URL, timeout=120)
        r.raise_for_status()
        C.WARDS_FILE.write_bytes(r.content)
    return gpd.read_file(C.WARDS_FILE)


def target_grid(wards):
    """30 m grid in UTM 43N covering BBMP + buffer, aligned to the Landsat pixel grid."""
    xmin, ymin, xmax, ymax = wards.to_crs(C.CRS).total_bounds
    b = C.BUFFER_M
    # Landsat C2 pixel edges sit on multiples of 15 m (odd multiple of 15 for this path/row)
    xmin = np.floor((xmin - b) / 30) * 30 + 15
    ymax = np.ceil((ymax + b) / 30) * 30 + 15
    width = int(np.ceil((xmax + b - xmin) / 30))
    height = int(np.ceil((ymax - (ymin - b)) / 30))
    return from_origin(xmin, ymax, 30, 30), width, height


def read_to_grid(href, transform, width, height, resampling=Resampling.nearest):
    with rasterio.open(href) as src:
        with WarpedVRT(src, crs=C.CRS, transform=transform, width=width, height=height,
                       resampling=resampling) as vrt:
            return vrt.read(1), src.nodata


def save(path, arr, transform, nodata=None, dtype=None):
    profile = dict(driver="GTiff", height=arr.shape[0], width=arr.shape[1], count=1,
                   dtype=dtype or arr.dtype, crs=C.CRS, transform=transform,
                   compress="deflate", nodata=nodata)
    with rasterio.open(path, "w", **profile) as dst:
        dst.write(arr.astype(profile["dtype"]), 1)


def download_landsat(catalog, bbox, transform, width, height):
    meta = []
    for year in C.YEARS:
        search = catalog.search(
            collections=["landsat-c2-l2"], bbox=bbox,
            datetime=f"{year}-{C.SEASON[0]}/{year}-{C.SEASON[1]}",
            query={"platform": {"in": ["landsat-8", "landsat-9"]},
                   "eo:cloud_cover": {"lt": C.MAX_SCENE_CLOUD}})
        items = sorted(search.items(), key=lambda i: i.datetime)
        print(f"{year}: {len(items)} scenes")
        for it in items:
            out_dir = C.RAW / "landsat" / str(year) / it.id
            out_dir.mkdir(parents=True, exist_ok=True)
            scales = {}
            for asset, short in C.LANDSAT_ASSETS.items():
                a = it.assets[asset]
                rb = (a.extra_fields.get("raster:bands") or [{}])[0]
                scales[short] = {"scale": rb.get("scale", 1.0), "offset": rb.get("offset", 0.0)}
                f = out_dir / f"{short}.tif"
                if not f.exists():
                    arr, nodata = read_to_grid(a.href, transform, width, height)
                    save(f, arr, transform, nodata=nodata)
            # thermal constants K1/K2 for band 10 (needed for brightness temperature)
            mtl = requests.get(it.assets["mtl.json"].href, timeout=60).json()
            mtl = mtl.get("LANDSAT_METADATA_FILE", mtl)
            k = mtl.get("LEVEL1_THERMAL_CONSTANTS", {})
            info = {"id": it.id, "date": it.datetime.strftime("%Y-%m-%d"),
                    "platform": it.properties["platform"],
                    "cloud_cover": it.properties["eo:cloud_cover"],
                    "sun_elevation": it.properties.get("view:sun_elevation"),
                    "K1": float(k.get("K1_CONSTANT_BAND_10", "nan")),
                    "K2": float(k.get("K2_CONSTANT_BAND_10", "nan")),
                    "scales": scales}
            (out_dir / "meta.json").write_text(json.dumps(info, indent=2))
            meta.append({k2: v for k2, v in info.items() if k2 != "scales"} | {"year": year})
            print("  ", it.id, info["date"], info["platform"], f"cloud {info['cloud_cover']}%")
    return meta


def download_worldcover(catalog, bbox, transform, width, height):
    """WorldCover 2020 read at 10 m on a grid nested in the 30 m grid (3x3 sub-pixels)."""
    out = C.RAW / "worldcover_2020_10m.tif"
    if out.exists():
        return
    items = list(catalog.search(collections=["esa-worldcover"], bbox=bbox,
                                query={"esa_worldcover:product_version": {"eq": "1.0.0"}}).items())
    t10 = from_origin(transform.c, transform.f, 10, 10)
    mosaic = np.zeros((height * 3, width * 3), dtype=np.uint8)
    for it in items:
        arr, _ = read_to_grid(it.assets["map"].href, t10, width * 3, height * 3)
        mosaic = np.where(mosaic == 0, arr, mosaic)
    save(out, mosaic, t10, nodata=0)
    print("WorldCover 2020 tiles:", [i.id for i in items])


def download_osm_lakes(wards):
    out = C.RAW / "osm_lakes.geojson"
    if out.exists():
        return
    s, w, n, e = wards.total_bounds[[1, 0, 3, 2]]
    q = f"""[out:json][timeout:120];
    (way["natural"="water"]({s},{w},{n},{e}); relation["natural"="water"]({s},{w},{n},{e}););
    out geom;"""
    r = requests.post("https://overpass-api.de/api/interpreter", data={"data": q}, timeout=180,
                      headers={"User-Agent": "uhi-bengaluru-course-project"})
    r.raise_for_status()
    from shapely.geometry import Polygon, MultiPolygon
    geoms, names = [], []
    for el in r.json()["elements"]:
        if el["type"] == "way" and len(el.get("geometry", [])) >= 4:
            ring = [(p["lon"], p["lat"]) for p in el["geometry"]]
            if ring[0] == ring[-1]:
                geoms.append(Polygon(ring)); names.append(el.get("tags", {}).get("name"))
        elif el["type"] == "relation":
            polys = []
            for m in el.get("members", []):
                if m.get("role") == "outer" and len(m.get("geometry", [])) >= 4:
                    ring = [(p["lon"], p["lat"]) for p in m["geometry"]]
                    if ring[0] == ring[-1]:
                        polys.append(Polygon(ring))
            if polys:
                geoms.append(MultiPolygon(polys)); names.append(el.get("tags", {}).get("name"))
    lakes = gpd.GeoDataFrame({"name": names}, geometry=geoms, crs="EPSG:4326")
    lakes = lakes[lakes.is_valid]
    lakes["area_ha"] = lakes.to_crs(C.CRS).area / 1e4
    lakes = lakes[lakes.area_ha >= 1]  # keep water bodies of at least 1 hectare
    lakes.to_file(out, driver="GeoJSON")
    print("OSM lakes >= 1 ha:", len(lakes))


def main():
    wards = get_wards()
    print("Wards:", len(wards))
    transform, width, height = target_grid(wards)
    print("Grid:", width, "x", height, "pixels at 30 m")
    bbox = list(wards.total_bounds)
    catalog = pystac_client.Client.open(STAC, modifier=planetary_computer.sign_inplace)
    meta = download_landsat(catalog, bbox, transform, width, height)
    (C.TABLES / "landsat_scenes_used.json").write_text(json.dumps(meta, indent=2))
    download_worldcover(catalog, bbox, transform, width, height)
    download_osm_lakes(wards)


if __name__ == "__main__":
    main()
