"""Shared setup for the QGIS pipeline.

Every step imports this module. It
  * starts QGIS (when the script runs outside the QGIS desktop) and its Processing framework,
  * holds the paths, years and thresholds of the project,
  * provides two tiny helpers: run() for a QGIS Processing tool and read()/write() for rasters.

Run the steps with the Python that ships with QGIS:
    "C:\\Program Files\\QGIS 4.4.0\\bin\\python-qgis.bat" scripts\\run_all.py
"""
import atexit
import json
import os
import sys
from pathlib import Path

import numpy as np
from osgeo import gdal

ROOT = Path(__file__).resolve().parents[1]
_LIBS = ROOT / ".qgis_pylibs"  # scikit-learn, mgwr, PySAL, python-pptx (see requirements-qgis.txt)
if _LIBS.exists() and str(_LIBS) not in sys.path:
    sys.path.append(str(_LIBS))
    # parallel worker processes (mgwr / PySAL use joblib) must find the packages too
    os.environ["PYTHONPATH"] = os.pathsep.join(p for p in (os.environ.get("PYTHONPATH"), str(_LIBS)) if p)

RAW = ROOT / "data" / "raw"
PROC = ROOT / "data" / "processed"
TMP = PROC / "tmp"
MAPS = ROOT / "outputs" / "maps"
TABLES = ROOT / "outputs" / "tables"
QOUT = ROOT / "outputs" / "qgis"
for _d in (RAW, PROC, TMP, MAPS, TABLES, QOUT):
    _d.mkdir(parents=True, exist_ok=True)

# ------------------------------------------------------------------ project settings
WARDS_URL = "https://raw.githubusercontent.com/datameet/Municipal_Spatial_Data/master/Bangalore/BBMP.geojson"
WARDS_RAW = RAW / "BBMP_wards.geojson"        # 243 wards, 2022 delimitation (KGIS via Datameet)
WARDS = PROC / "wards_fixed_utm.gpkg"         # after Fix geometries + Reproject layer
BOUNDARY = PROC / "bbmp_boundary.gpkg"        # after Dissolve
MASK = PROC / "bbmp_mask.tif"                 # 1 = inside BBMP
GRID = PROC / "grid.json"                     # the common 30 m grid
GPKG = QOUT / "uhi_bengaluru.gpkg"            # all vector results

CRS = "EPSG:32643"          # WGS 84 / UTM zone 43N (native Landsat projection here)
PIXEL = 30
PX_KM2 = PIXEL * PIXEL / 1e6
BUFFER_M = 1000
YEARS = [2015, 2020, 2025]
SEASON = ("03-01", "04-30")  # pre-monsoon
MAX_SCENE_CLOUD = 20         # % cloud cover allowed per scene
BANDS = ["green", "red", "nir", "swir1", "swir2"]
LANDSAT_ASSETS = {"green": "green", "red": "red", "nir08": "nir", "swir16": "swir1", "swir22": "swir2",
                  "lwir11": "st", "trad": "trad", "qa_pixel": "qa"}
CLASSES = {1: "Built-up", 2: "Vegetation", 3: "Water", 4: "Bare soil"}
CLASS_COLORS = {1: "#d6604d", 2: "#1b7837", 3: "#2166ac", 4: "#dfc27d"}
CVA_THRESHOLD = 0.2

# ------------------------------------------------------------------ start QGIS
from qgis.core import QgsApplication, QgsRasterLayer  # noqa: E402

if QgsApplication.instance() is None:  # running outside the QGIS desktop
    _prefix = os.environ.get("QGIS_PREFIX_PATH", r"C:/Program Files/QGIS 4.4.0/apps/qgis")
    QgsApplication.setPrefixPath(_prefix, True)
    _app = QgsApplication([], True)
    _app.initQgis()
    sys.path.append(os.path.join(_prefix, "python", "plugins"))
    atexit.register(_app.exitQgis)
from processing.core.Processing import Processing  # noqa: E402

Processing.initialize()
import processing  # noqa: E402


def run(alg, params):
    """Run one QGIS Processing tool and return its outputs (raises an error if it fails)."""
    return processing.run(alg, params)


def grid():
    return json.loads(GRID.read_text())


def extent_str():
    g = grid()
    return f"{g['xmin']},{g['xmax']},{g['ymin']},{g['ymax']} [{CRS}]"


def layer(path, name):
    """Raster layer with a chosen name (used in Raster Calculator expressions as "name@1")."""
    lyr = QgsRasterLayer(str(path), name)
    if not lyr.isValid():
        raise RuntimeError(f"cannot open {path}")
    return lyr


def read(path, band=1):
    ds = gdal.Open(str(path))
    b = ds.GetRasterBand(band)
    a = b.ReadAsArray().astype("float64")
    nd = b.GetNoDataValue()
    if nd is not None and not np.isnan(nd):
        a[a == nd] = np.nan
    return a


def write(path, arr, like=MASK, dtype=gdal.GDT_Float32, nodata=-9999, colors=None):
    """Write a numpy array on the project grid (used only for the Random Forest output)."""
    ref = gdal.Open(str(like))
    drv = gdal.GetDriverByName("GTiff")
    ds = drv.Create(str(path), ref.RasterXSize, ref.RasterYSize, 1, dtype, ["COMPRESS=DEFLATE"])
    ds.SetGeoTransform(ref.GetGeoTransform())
    ds.SetProjection(ref.GetProjection())
    b = ds.GetRasterBand(1)
    b.SetNoDataValue(nodata)
    if colors:  # a colour table must be set before the pixels are written
        set_colors_on_band(b, colors)
    b.WriteArray(np.where(np.isnan(arr), nodata, arr) if np.issubdtype(np.asarray(arr).dtype, np.floating) else arr)
    ds = None


def set_colors_on_band(band, colors):
    ct = gdal.ColorTable()
    for v, h in colors.items():
        ct.SetColorEntry(int(v), tuple(int(h[i:i + 2], 16) for i in (1, 3, 5)) + (255,))
    band.SetRasterColorTable(ct)


def set_colors(path, colors):
    ds = gdal.Open(str(path), gdal.GA_Update)
    set_colors_on_band(ds.GetRasterBand(1), colors)
    ds = None


def unique_values(path):
    """QGIS 'Raster layer unique values report' -> {value: pixel count}."""
    from qgis.core import QgsVectorLayer
    out = run("native:rasterlayeruniquevaluesreport", {"INPUT": str(path), "BAND": 1,
                                                        "OUTPUT_TABLE": "TEMPORARY_OUTPUT"})["OUTPUT_TABLE"]
    tbl = out if not isinstance(out, str) else QgsVectorLayer(out, "uv", "ogr")
    return {int(f["value"]): int(f["count"]) for f in tbl.getFeatures()}


def zonal_by_raster(values, zones):
    """QGIS 'Raster layer zonal statistics' -> {zone: (count, mean)}."""
    from qgis.core import QgsVectorLayer
    out = run("native:rasterlayerzonalstats", {"INPUT": str(values), "BAND": 1, "ZONES": str(zones),
                                                "ZONES_BAND": 1, "REF_LAYER": 1,
                                                "OUTPUT_TABLE": "TEMPORARY_OUTPUT"})["OUTPUT_TABLE"]
    tbl = out if not isinstance(out, str) else QgsVectorLayer(out, "zs", "ogr")
    return {int(f["zone"]): (int(f["count"]), float(f["mean"])) for f in tbl.getFeatures()}


def raster_stats(path):
    """QGIS 'Raster layer statistics' -> dict with MEAN, STD_DEV, MIN, MAX ..."""
    return run("native:rasterlayerstatistics", {"INPUT": str(path), "BAND": 1,
                                                 "OUTPUT_HTML_FILE": "TEMPORARY_OUTPUT"})


def gdal_calc(out, formula, inputs, rtype=5, nodata=-9999):
    """GDAL Raster calculator (Processing > GDAL > Raster miscellaneous > Raster calculator).
    inputs: dict like {"A": path, "B": path}; formula uses numpy syntax."""
    p = {"FORMULA": formula, "NO_DATA": nodata, "RTYPE": rtype, "EXTENT_OPT": 0,
         "CREATION_OPTIONS": "COMPRESS=DEFLATE", "OUTPUT": str(out)}
    for k, v in inputs.items():
        p[f"INPUT_{k}"] = str(v)
        p[f"BAND_{k}"] = 1
    return run("gdal:rastercalculator", p)["OUTPUT"]
