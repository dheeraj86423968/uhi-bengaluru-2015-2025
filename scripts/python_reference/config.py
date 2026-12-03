"""Shared settings for the Bengaluru Urban Heat Island project.

Every script imports this file, so paths, years and thresholds live in one place.
"""
from pathlib import Path

# Independent pure-Python version of the analysis (rasterio / GeoPandas instead of QGIS tools).
# Kept only as a cross-check of the QGIS pipeline; it writes to its own folders so it never
# overwrites the main results.
ROOT = Path(__file__).resolve().parents[2]
RAW = ROOT / "data" / "raw"                                   # same input data as the QGIS pipeline
PROC = ROOT / "data" / "python_reference_processed"
MAPS = ROOT / "outputs" / "python_reference" / "maps"
TABLES = ROOT / "outputs" / "python_reference" / "tables"
QGIS_OUT = ROOT / "outputs" / "python_reference" / "qgis"
for _d in (RAW, PROC, MAPS, TABLES, QGIS_OUT):
    _d.mkdir(parents=True, exist_ok=True)

# Study area: BBMP ward boundaries (2022 delimitation, 243 wards) from KGIS via Datameet
WARDS_URL = "https://raw.githubusercontent.com/datameet/Municipal_Spatial_Data/master/Bangalore/BBMP.geojson"
WARDS_FILE = RAW / "BBMP_wards.geojson"

# All rasters are stored on one 30 m grid in WGS 84 / UTM zone 43N (the native Landsat projection here)
CRS = "EPSG:32643"
PIXEL = 30
BUFFER_M = 1000  # extra margin around the BBMP boundary when downloading

YEARS = [2015, 2020, 2025]
SEASON = ("03-01", "04-30")  # pre-monsoon: March-April
MAX_SCENE_CLOUD = 20  # % cloud cover allowed for a scene to enter the composite

# Landsat bands used (Planetary Computer asset names -> short names)
LANDSAT_ASSETS = {
    "green": "green",    # B3
    "red": "red",        # B4
    "nir08": "nir",      # B5
    "swir16": "swir1",   # B6
    "swir22": "swir2",   # B7
    "lwir11": "st",      # ST_B10 - surface temperature (Level-2 product)
    "trad": "trad",      # thermal radiance of B10 (used for the single-channel cross-check)
    "qa_pixel": "qa",    # cloud / shadow flags
}

# Land-cover classes used in the project
CLASSES = {1: "Built-up", 2: "Vegetation", 3: "Water", 4: "Bare soil"}
CLASS_COLORS = {1: "#d6604d", 2: "#1b7837", 3: "#2166ac", 4: "#dfc27d"}


def load_wards():
    """BBMP wards in UTM 43N with invalid geometries repaired.

    Six wards in the source file are invalid (self-intersections, and detached parts stored as
    'holes outside the shell'). make_valid(method='structure') keeps those parts as polygons.
    QGIS equivalent: Processing Toolbox > Vector geometry > Fix geometries.
    """
    import geopandas as gpd
    import shapely
    wards = gpd.read_file(WARDS_FILE).to_crs(CRS)
    wards["geometry"] = shapely.make_valid(wards.geometry.values, method="structure", keep_collapsed=False)
    return wards
