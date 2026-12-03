"""Step 1 - Study area and input data.

QGIS tools used
  * Processing > Vector geometry > Fix geometries        (6 of the 243 ward polygons are invalid)
  * Processing > Vector general > Reproject layer         (EPSG:4326 -> UTM 43N)
  * Processing > Vector geometry > Dissolve               (wards -> one BBMP boundary)
  * Processing > GDAL > Rasterize (vector to raster)      (BBMP mask on the 30 m grid)
  * GDAL Warp - the engine behind Raster > Projections > Warp - reads only the Bengaluru window of each
    cloud-optimised Landsat / WorldCover file and puts it on the same 30 m (10 m) UTM grid.

Data
  * BBMP ward boundaries, 243 wards (2022), KGIS via Datameet GitHub
  * Landsat 8/9 Collection 2 Level-2, path/row 144/051, March-April 2015/2020/2025, cloud < 20 %
    (USGS, served by Microsoft Planetary Computer - the same product as on Google Earth Engine)
  * ESA WorldCover 2020, 10 m (reference labels for the classifier)
  * OpenStreetMap lakes >= 1 ha (Overpass API)
"""
import json
import math

import requests
from osgeo import gdal
from qgis.core import QgsVectorLayer

import qgis_common as C

STAC = "https://planetarycomputer.microsoft.com/api/stac/v1"
gdal.UseExceptions()


# ------------------------------------------------------------------ study area (QGIS tools)
def study_area():
    if not C.WARDS_RAW.exists():
        r = requests.get(C.WARDS_URL, timeout=120)
        r.raise_for_status()
        C.WARDS_RAW.write_bytes(r.content)
    fixed = C.run("native:fixgeometries", {"INPUT": str(C.WARDS_RAW), "METHOD": 1,
                                            "OUTPUT": "TEMPORARY_OUTPUT"})["OUTPUT"]
    C.run("native:reprojectlayer", {"INPUT": fixed, "TARGET_CRS": C.CRS, "OUTPUT": str(C.WARDS)})
    C.run("native:dissolve", {"INPUT": str(C.WARDS), "OUTPUT": str(C.BOUNDARY)})
    wards = QgsVectorLayer(str(C.WARDS), "wards", "ogr")
    area = sum(f.geometry().area() for f in wards.getFeatures()) / 1e6
    invalid = sum(1 for f in wards.getFeatures() if not f.geometry().isGeosValid())
    print(f"Wards: {wards.featureCount()}  area {area:.1f} km2  invalid after fixing: {invalid}")

    # common 30 m grid: BBMP extent + 1 km, edges on the Landsat pixel grid (multiples of 30 m + 15)
    e = wards.extent()
    b = C.BUFFER_M
    xmin = math.floor((e.xMinimum() - b) / 30) * 30 + 15
    ymax = math.ceil((e.yMaximum() + b) / 30) * 30 + 15
    width = math.ceil((e.xMaximum() + b - xmin) / 30)
    height = math.ceil((ymax - (e.yMinimum() - b)) / 30)
    g = {"xmin": xmin, "ymax": ymax, "xmax": xmin + width * 30, "ymin": ymax - height * 30,
         "width": width, "height": height}
    C.GRID.write_text(json.dumps(g, indent=1))
    print(f"Grid: {width} x {height} pixels at 30 m")

    C.run("gdal:rasterize", {"INPUT": str(C.BOUNDARY), "BURN": 1, "UNITS": 1, "WIDTH": 30, "HEIGHT": 30,
                             "EXTENT": C.extent_str(), "NODATA": 0, "DATA_TYPE": 0, "INIT": 0,
                             "CREATION_OPTIONS": "COMPRESS=DEFLATE", "OUTPUT": str(C.MASK)})
    raw_wards = QgsVectorLayer(str(C.WARDS_RAW), "w", "ogr").extent()
    return [raw_wards.xMinimum(), raw_wards.yMinimum(), raw_wards.xMaximum(), raw_wards.yMaximum()]


# ------------------------------------------------------------------ data download
def stac_search(body):
    r = requests.post(f"{STAC}/search", json=body | {"limit": 100}, timeout=120)
    r.raise_for_status()
    return r.json()["features"]


def sas_token(collection):
    r = requests.get(f"https://planetarycomputer.microsoft.com/api/sas/v1/token/{collection}", timeout=60)
    r.raise_for_status()
    return r.json()["token"]


def warp_to_grid(href, out, res=30):
    """GDAL Warp of a remote COG onto the project grid (reads only the needed window)."""
    g = C.grid()
    gdal.Warp(str(out), "/vsicurl/" + href, dstSRS=C.CRS, outputBounds=(g["xmin"], g["ymin"], g["xmax"], g["ymax"]),
              xRes=res, yRes=res, resampleAlg="near", creationOptions=["COMPRESS=DEFLATE", "TILED=YES"])


def landsat(bbox):
    token = sas_token("landsat-c2-l2")
    rows = []
    for year in C.YEARS:
        items = stac_search({"collections": ["landsat-c2-l2"], "bbox": bbox,
                             "datetime": f"{year}-{C.SEASON[0]}T00:00:00Z/{year}-{C.SEASON[1]}T23:59:59Z",
                             "query": {"platform": {"in": ["landsat-8", "landsat-9"]},
                                       "eo:cloud_cover": {"lt": C.MAX_SCENE_CLOUD}}})
        items.sort(key=lambda it: it["properties"]["datetime"])
        print(f"{year}: {len(items)} scenes")
        for it in items:
            sd = C.RAW / "landsat" / str(year) / it["id"]
            sd.mkdir(parents=True, exist_ok=True)
            for asset, short in C.LANDSAT_ASSETS.items():
                out = sd / f"{short}.tif"
                if not out.exists():
                    warp_to_grid(it["assets"][asset]["href"] + "?" + token, out)
            mtl = requests.get(it["assets"]["mtl.json"]["href"] + "?" + token, timeout=60).json()
            mtl = mtl.get("LANDSAT_METADATA_FILE", mtl)
            k = mtl.get("LEVEL1_THERMAL_CONSTANTS", {})
            p = it["properties"]
            info = {"id": it["id"], "year": year, "date": p["datetime"][:10], "platform": p["platform"],
                    "cloud_cover": p["eo:cloud_cover"], "K1": float(k["K1_CONSTANT_BAND_10"]),
                    "K2": float(k["K2_CONSTANT_BAND_10"])}
            (sd / "meta.json").write_text(json.dumps(info, indent=1))
            rows.append(info)
            print("  ", it["id"], info["date"], info["platform"], f"cloud {info['cloud_cover']}%")
    (C.TABLES / "landsat_scenes_used.json").write_text(json.dumps(rows, indent=1))


def worldcover(bbox):
    out = C.RAW / "worldcover_2020_10m.tif"
    if out.exists():
        return
    token = sas_token("esa-worldcover")
    items = stac_search({"collections": ["esa-worldcover"], "bbox": bbox,
                         "query": {"esa_worldcover:product_version": {"eq": "1.0.0"}}})
    g = C.grid()
    gdal.Warp(str(out), ["/vsicurl/" + it["assets"]["map"]["href"] + "?" + token for it in items], dstSRS=C.CRS,
              outputBounds=(g["xmin"], g["ymin"], g["xmax"], g["ymax"]), xRes=10, yRes=10, resampleAlg="near",
              creationOptions=["COMPRESS=DEFLATE", "TILED=YES"])
    print("WorldCover 2020 tiles:", [it["id"] for it in items])


def osm_lakes(bbox):
    out = C.RAW / "osm_lakes.geojson"
    if out.exists():
        return
    import geopandas as gpd
    from shapely.geometry import MultiPolygon, Polygon
    w, s, e, n = bbox
    q = f"""[out:json][timeout:120];
    (way["natural"="water"]({s},{w},{n},{e}); relation["natural"="water"]({s},{w},{n},{e}););
    out geom;"""
    data, last_err = None, None
    for url in ("https://overpass-api.de/api/interpreter", "https://overpass.kumi.systems/api/interpreter",
                "https://lz4.overpass-api.de/api/interpreter", "https://overpass.private.coffee/api/interpreter"):
        try:  # public Overpass servers are sometimes busy/unreachable -> try the next mirror
            r = requests.post(url, data={"data": q}, timeout=(20, 180),
                              headers={"User-Agent": "uhi-bengaluru-course-project"})
            r.raise_for_status()
            data = r.json()
            print("OSM lakes from", url)
            break
        except Exception as e:  # noqa: BLE001
            last_err = e
            print("Overpass mirror failed:", url, type(e).__name__)
    if data is None:
        raise RuntimeError(f"all Overpass mirrors failed: {last_err}")
    geoms, names = [], []
    for el in data["elements"]:
        rings = []
        if el["type"] == "way":
            rings = [el.get("geometry", [])]
        elif el["type"] == "relation":
            rings = [m.get("geometry", []) for m in el.get("members", []) if m.get("role") == "outer"]
        polys = [Polygon([(p["lon"], p["lat"]) for p in rg]) for rg in rings
                 if len(rg) >= 4 and (rg[0]["lon"], rg[0]["lat"]) == (rg[-1]["lon"], rg[-1]["lat"])]
        if polys:
            geoms.append(polys[0] if len(polys) == 1 else MultiPolygon(polys))
            names.append(el.get("tags", {}).get("name"))
    lakes = gpd.GeoDataFrame({"name": names}, geometry=geoms, crs="EPSG:4326")
    lakes = lakes[lakes.is_valid]
    lakes["area_ha"] = lakes.to_crs(C.CRS).area / 1e4
    lakes = lakes[lakes.area_ha >= 1]
    lakes.to_file(out, driver="GeoJSON")
    print("OSM lakes >= 1 ha:", len(lakes))


if __name__ == "__main__":
    bbox = study_area()
    landsat(bbox)
    worldcover(bbox)
    osm_lakes(bbox)
