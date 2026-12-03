"""Step 9 - Build the QGIS project outputs/qgis/UHI_Bengaluru.qgz (all layers, styled, relative paths).

outputs/qgis/
  UHI_Bengaluru.qgz       the project (step 10 adds the print layouts to it)
  uhi_bengaluru.gpkg      vector layers: ward_stats, hotspots_gistar, gwr_<year>, reference_points, osm_lakes, ...
  rasters/*.tif + .qml    LST, LST anomaly, NDVI, NDBI, MNDWI, land cover (per year), change map, false colour
  styles/*.qml            styles of the GeoPackage layers (Layer Properties > Symbology > Style > Load Style)
"""
import shutil

import qgis_common as C  # first: starts QGIS

import geopandas as gpd  # noqa: E402
import numpy as np  # noqa: E402
from osgeo import gdal  # noqa: E402
from pyproj import Transformer  # noqa: E402
from qgis.core import (QgsCategorizedSymbolRenderer, QgsCoordinateReferenceSystem, QgsMarkerSymbol,  # noqa: E402
                       QgsProject, QgsRasterLayer, QgsRendererCategory, QgsVectorLayer)

import qgis_styles as S  # noqa: E402

RAS, STY = C.QOUT / "rasters", C.QOUT / "styles"
QGZ = C.QOUT / "UHI_Bengaluru.qgz"
CHANGE_CODES = {0: ("No change", "#f0f0f0"), 1: ("Vegetation → Built-up", "#b2182b"),
                2: ("Bare soil → Built-up", "#fc8d59"), 3: ("Built-up/Bare → Vegetation", "#41ab5d"),
                4: ("Water lost", "#6a51a3"), 5: ("Water gained", "#2171b5"), 6: ("Other change", "#bdbdbd")}
RASTER_STYLES = {"lst": (33, 45, "YlOrRd", 0), "lst_anomaly": (-4, 4, "RdBu_r", 0), "ndvi": (0, 0.7, "YlGn", 1),
                 "ndbi": (-0.25, 0.2, "OrRd", 2), "mndwi": (-0.6, 0.3, "Blues", 1)}
CLUSTER_LABELS = [("Peenya industrial belt", 77.503, 13.008), ("Begur–Gottigere", 77.605, 12.866),
                  ("Nagavara–Hennur", 77.640, 13.046), ("Malleswaram–Palace Grounds", 77.566, 13.024),
                  ("Ulsoor–Domlur", 77.650, 12.962), ("Basavanagudi", 77.566, 12.934)]


def copy_rasters():
    for d in (RAS, STY):
        d.mkdir(parents=True, exist_ok=True)
    for y in C.YEARS:
        for k, (lo, hi, ramp, prec) in RASTER_STYLES.items():
            shutil.copy(C.PROC / str(y) / f"{k}.tif", RAS / f"{k}_{y}.tif")
            (RAS / f"{k}_{y}.qml").write_text(S.pseudocolor_qml(lo, hi, ramp, prec), encoding="utf-8")
        shutil.copy(C.PROC / str(y) / "landcover.tif", RAS / f"landcover_{y}.tif")
        (RAS / f"landcover_{y}.qml").write_text(
            S.paletted_qml([(c, C.CLASS_COLORS[c], n) for c, n in C.CLASSES.items()]), encoding="utf-8")
    shutil.copy(C.PROC / "change_2015_2025.tif", RAS / "change_2015_2025.tif")
    (RAS / "change_2015_2025.qml").write_text(S.paletted_qml([(k, c, l) for k, (l, c) in CHANGE_CODES.items()]),
                                              encoding="utf-8")
    # false-colour composite 2025 (SWIR1-NIR-Red, 2-98 % stretch) as an 8-bit RGB GeoTIFF
    bands = [C.read(C.PROC / "2025" / f"refl_{b}.tif") for b in ("swir1", "nir", "red")]
    ref = gdal.Open(str(C.MASK))
    ds = gdal.GetDriverByName("GTiff").Create(str(RAS / "fcc_swir1_nir_red_2025.tif"), ref.RasterXSize,
                                              ref.RasterYSize, 3, gdal.GDT_Byte, ["COMPRESS=DEFLATE", "PHOTOMETRIC=RGB"])
    ds.SetGeoTransform(ref.GetGeoTransform())
    ds.SetProjection(ref.GetProjection())
    for i, b in enumerate(bands, start=1):
        lo, hi = np.nanpercentile(b, [2, 98])
        v = np.where(np.isfinite(b), np.clip((b - lo) / (hi - lo), 0, 1) * 254 + 1, 0).astype(np.uint8)
        band = ds.GetRasterBand(i)
        band.SetNoDataValue(0)
        band.WriteArray(v)
    ds = None


def extra_vectors():
    lakes = gpd.read_file(C.RAW / "osm_lakes.geojson").to_crs(C.CRS)
    lakes.to_file(C.GPKG, layer="osm_lakes", driver="GPKG")
    gpd.read_file(C.BOUNDARY).to_file(C.GPKG, layer="bbmp_boundary", driver="GPKG")
    tr = Transformer.from_crs("EPSG:4326", C.CRS, always_xy=True)
    pts = [tr.transform(lon, lat) for _, lon, lat in CLUSTER_LABELS]
    gpd.GeoDataFrame({"name": [n for n, _, _ in CLUSTER_LABELS]}, geometry=gpd.points_from_xy(*zip(*pts)),
                     crs=C.CRS).to_file(C.GPKG, layer="map_labels", driver="GPKG")


def vector_styles():
    w = gpd.read_file(C.GPKG, layer="ward_stats")
    g25 = gpd.read_file(C.GPKG, layer="gwr_2025")
    hot = gpd.read_file(C.GPKG, layer="hotspots_gistar")
    q = lambda v, ramp, n=6, p=2: S.graduated_qml(v.name, S.quantile_breaks(v, n), S.ramp_colors(ramp, n), p)  # noqa: E731
    styles = {
        "ward_LST_2025": q(w["LST_2025"], "YlOrRd", 6, 1),
        "ward_warming": S.graduated_qml("LSTanom_change_15_25", [-2.5, -1.5, -1.0, -0.5, -0.2, 0.2, 0.5, 1.0, 1.5, 2.5],
                                        S.ramp_colors("RdBu_r", 9), 1),
        "gwr_local_R2": q(g25["local_R2"], "Purples", 6, 2),
        "gwr_coef_NDBI": q(g25["coef_NDBI"], "Oranges", 6, 1),
        "gwr_coef_MNDWI": q(g25["coef_MNDWI"], "Blues_r", 6, 1),
        "gwr_not_significant": S.single_fill_qml("#e5e7eb", "#ffffff"),
        "hotspot_status": S.categorized_qml("status", S.STATUS,
                                            [f"{l} ({(hot.status == l).sum()})" for l, _ in S.STATUS]),
        "wards_outline": S.single_fill_qml("#ffffff", "#4b5563", "0.12", "no"),
        "wards_outline_white": S.single_fill_qml("#ffffff", "#ffffff", "0.15", "no"),
        "boundary_outline": S.single_fill_qml("#ffffff", "#1f2937", "0.4", "no"),
        "boundary_outline_white": S.single_fill_qml("#ffffff", "#f9fafb", "0.4", "no"),
        "lakes_outline": S.single_fill_qml("#ffffff", "#08306b", "0.25", "no"),
    }
    for y in C.YEARS:
        styles[f"hotspots_Gi_class_{y}"] = S.categorized_qml(f"Gi_class_{y}", S.HOT_CLASSES)
    for name, qml in styles.items():
        (STY / f"{name}.qml").write_text(qml, encoding="utf-8")


def build_project():
    proj = QgsProject.instance()
    proj.clear()
    proj.setCrs(QgsCoordinateReferenceSystem(C.CRS))
    proj.setTitle("Urban Heat Island Dynamics of Bengaluru (2015-2025)")
    root = proj.layerTreeRoot()
    report = []

    def add(group, lyr, style=None, visible=False):
        if not lyr.isValid():
            raise RuntimeError(f"invalid layer {lyr.name()}")
        if style:
            msg, ok = lyr.loadNamedStyle(str(style))
            report.append((lyr.name(), ok, msg))
        proj.addMapLayer(lyr, False)
        node = group.addLayer(lyr)
        node.setItemVisibilityChecked(visible)
        node.setExpanded(False)
        return lyr

    vec = lambda layer, name, subset=None: (lambda l: (l.setSubsetString(subset) if subset else None, l)[1])(  # noqa: E731
        QgsVectorLayer(f"{C.GPKG}|layername={layer}", name, "ogr"))
    ras = lambda f, name: QgsRasterLayer(str(RAS / f), name)  # noqa: E731

    g_res, g_reg, g_lc, g_idx, g_lst, g_base = (root.addGroup(n) for n in (
        "Hotspots (Gi*)", "Regression (GWR 2025)", "Land cover & change", "Spectral indices",
        "Land surface temperature", "Base layers"))
    add(g_base, vec("map_labels", "Cluster labels"))
    add(g_base, vec("osm_lakes", "OSM lakes"), STY / "lakes_outline.qml", True)
    add(g_base, vec("bbmp_boundary", "BBMP boundary"), STY / "boundary_outline.qml", True)
    add(g_base, vec("ward_stats", "BBMP wards (243)"), STY / "wards_outline.qml", True)
    pts = add(g_base, vec("reference_points", "Reference points (WorldCover)"))
    cats = [QgsRendererCategory(n, QgsMarkerSymbol.createSimple({"name": "circle", "color": C.CLASS_COLORS[c],
                                                                 "size": "1.2", "outline_style": "no"}), n)
            for c, n in C.CLASSES.items()]
    pts.setRenderer(QgsCategorizedSymbolRenderer("class", cats))
    add(g_base, ras("fcc_swir1_nir_red_2025.tif", "False colour 2025 (SWIR1-NIR-Red)"))

    add(g_res, vec("hotspots_gistar", "Hotspot status 2015-2025"), STY / "hotspot_status.qml", True)
    for y in C.YEARS:
        add(g_res, vec("hotspots_gistar", f"Gi* {y}"), STY / f"hotspots_Gi_class_{y}.qml")
    add(g_res, vec("ward_stats", "Ward mean LST 2025"), STY / "ward_LST_2025.qml")
    add(g_res, vec("ward_stats", "Ward warming 2015-2025 (vs city)"), STY / "ward_warming.qml")
    add(g_reg, vec("gwr_2025", "GWR local R²"), STY / "gwr_local_R2.qml")
    add(g_reg, vec("gwr_2025", "GWR NDBI effect"), STY / "gwr_coef_NDBI.qml")
    add(g_reg, vec("gwr_2025", "GWR MNDWI effect"), STY / "gwr_coef_MNDWI.qml")
    add(g_reg, vec("gwr_2025", "MNDWI effect not significant", "sig_MNDWI = 0"), STY / "gwr_not_significant.qml")
    add(g_reg, vec("gwr_2025", "NDBI effect not significant", "sig_NDBI = 0"), STY / "gwr_not_significant.qml")
    add(g_lc, ras("change_2015_2025.tif", "Change 2015-2025"), RAS / "change_2015_2025.qml")
    for y in reversed(C.YEARS):
        add(g_lc, ras(f"landcover_{y}.tif", f"Land cover {y}"), RAS / f"landcover_{y}.qml")
    for y in reversed(C.YEARS):
        for k in ("ndvi", "ndbi", "mndwi"):
            add(g_idx, ras(f"{k}_{y}.tif", f"{k.upper()} {y}"), RAS / f"{k}_{y}.qml")
    for y in reversed(C.YEARS):
        add(g_lst, ras(f"lst_{y}.tif", f"LST {y} (°C)"), RAS / f"lst_{y}.qml", visible=(y == 2025))
        add(g_lst, ras(f"lst_anomaly_{y}.tif", f"LST {y} vs city mean (°C)"), RAS / f"lst_anomaly_{y}.qml")
    proj.writeEntry("Paths", "/Absolute", False)  # relative paths: the project works after cloning
    ok = proj.write(str(QGZ))
    bad = [r for r in report if not r[1]]
    print(f"project saved: {ok}  layers: {len(proj.mapLayers())}  styles loaded: {len(report) - len(bad)}/{len(report)}")
    for r in bad:
        print("STYLE FAILED", r)


if __name__ == "__main__":
    copy_rasters()
    extra_vectors()
    vector_styles()
    build_project()
