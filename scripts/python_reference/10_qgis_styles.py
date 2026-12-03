"""Step 10 - Package the results for QGIS.

outputs/qgis/
  uhi_bengaluru.gpkg      vector layers: ward_stats, hotspots_gistar, gwr_2015/2020/2025, osm_lakes
  rasters/*.tif           LST, LST anomaly, NDVI, NDBI, MNDWI, land cover (per year), change map
  rasters/*.qml           matching styles - QGIS applies a .qml with the same name automatically
  styles/*.qml            styles for the GeoPackage layers (Layer Properties > Symbology > Style > Load Style)
"""
import shutil
from xml.sax.saxutils import escape

import geopandas as gpd
import numpy as np
import pandas as pd

import config as C

RAS = C.QGIS_OUT / "rasters"
STY = C.QGIS_OUT / "styles"
RAS.mkdir(exist_ok=True)
STY.mkdir(exist_ok=True)

HEAD = "<!DOCTYPE qgis PUBLIC 'http://mrcc.com/qgis.dtd' 'SYSTEM'>\n<qgis version=\"3.34.0\" styleCategories=\"AllStyleCategories\">\n"
MINMAX = ("<minMaxOrigin><limits>None</limits><extent>WholeRaster</extent><statAccuracy>Estimated</statAccuracy>"
          "<cumulativeCutLower>0.02</cumulativeCutLower><cumulativeCutUpper>0.98</cumulativeCutUpper>"
          "<stdDevFactor>2</stdDevFactor></minMaxOrigin>")
TAIL = ('<brightnesscontrast brightness="0" contrast="0" gamma="1"/>'
        '<huesaturation saturation="0" grayscaleMode="0" colorizeOn="0" colorizeRed="255" colorizeGreen="128" '
        'colorizeBlue="128" colorizeStrength="100" invertColors="0"/><rasterresampler maxOversampling="2"/>'
        "</pipe>\n<blendMode>0</blendMode>\n</qgis>\n")

RAMPS = {  # light -> dark
    "YlOrRd": ["#ffffcc", "#fed976", "#fd8d3c", "#e31a1c", "#800026"],
    "RdBu_r": ["#2166ac", "#92c5de", "#f7f7f7", "#f4a582", "#b2182b"],
    "YlGn": ["#ffffe5", "#d9f0a3", "#78c679", "#238443", "#004529"],
    "OrRd": ["#fff7ec", "#fdd49e", "#fc8d59", "#d7301f", "#7f0000"],
    "Blues": ["#f7fbff", "#c6dbef", "#6baed6", "#2171b5", "#08306b"],
}


def pseudocolor_qml(vmin, vmax, ramp):
    cols = RAMPS[ramp]
    vals = np.linspace(vmin, vmax, len(cols))
    items = "".join(f'<item alpha="255" value="{v:.3f}" label="{v:.2f}" color="{c}"/>' for v, c in zip(vals, cols))
    return (HEAD + "<pipe>\n"
            f'<rasterrenderer type="singlebandpseudocolor" band="1" opacity="1" alphaBand="-1" '
            f'classificationMin="{vmin}" classificationMax="{vmax}" nodataColor="">'
            f"<rasterTransparency/>{MINMAX}<rastershader>"
            f'<colorrampshader colorRampType="INTERPOLATED" classificationMode="1" clip="0" '
            f'minimumValue="{vmin}" maximumValue="{vmax}" labelPrecision="2">{items}</colorrampshader>'
            "</rastershader></rasterrenderer>\n" + TAIL)


def paletted_qml(entries):
    items = "".join(f'<paletteEntry value="{v}" color="{c}" alpha="255" label="{escape(l)}"/>' for v, c, l in entries)
    return (HEAD + "<pipe>\n"
            '<rasterrenderer type="paletted" band="1" opacity="1" alphaBand="-1" nodataColor="">'
            f"<rasterTransparency/>{MINMAX}<colorPalette>{items}</colorPalette></rasterrenderer>\n" + TAIL)


def rgb(h):
    return ",".join(str(int(h[i:i + 2], 16)) for i in (1, 3, 5)) + ",255"


def fill_symbol(name, color, outline="#9ca3af"):
    props = {"color": rgb(color), "outline_color": rgb(outline), "outline_style": "solid",
             "outline_width": "0.1", "outline_width_unit": "MM", "style": "solid", "joinstyle": "bevel"}
    opt = "".join(f'<Option name="{k}" type="QString" value="{v}"/>' for k, v in props.items())
    prop = "".join(f'<prop k="{k}" v="{v}"/>' for k, v in props.items())
    return (f'<symbol type="fill" name="{name}" alpha="1" clip_to_extent="1" force_rhr="0">'
            f'<layer class="SimpleFill" enabled="1" locked="0" pass="0"><Option type="Map">{opt}</Option>{prop}'
            "</layer></symbol>")


def categorized_qml(attr, cats):
    c = "".join(f'<category value="{escape(v)}" symbol="{i}" label="{escape(v)}" render="true"/>'
                for i, (v, _) in enumerate(cats))
    s = "".join(fill_symbol(str(i), col) for i, (_, col) in enumerate(cats))
    return (HEAD + f'<renderer-v2 type="categorizedSymbol" attr="{attr}" symbollevels="0" forceraster="0" '
            f'enableorderby="0"><categories>{c}</categories><symbols>{s}</symbols></renderer-v2>\n</qgis>\n')


def graduated_qml(attr, values, ramp, n=6):
    qs = np.quantile(values, np.linspace(0, 1, n + 1))
    cols = RAMPS[ramp]
    cols = [cols[int(round(i * (len(cols) - 1) / (n - 1)))] for i in range(n)]
    r = "".join(f'<range lower="{qs[i]:.3f}" upper="{qs[i + 1]:.3f}" symbol="{i}" '
                f'label="{qs[i]:.2f} - {qs[i + 1]:.2f}" render="true"/>' for i in range(n))
    s = "".join(fill_symbol(str(i), cols[i], outline="#ffffff") for i in range(n))
    return (HEAD + f'<renderer-v2 type="graduatedSymbol" attr="{attr}" graduatedMethod="GraduatedColor" '
            f'symbollevels="0" forceraster="0" enableorderby="0"><ranges>{r}</ranges><symbols>{s}</symbols>'
            '<mode name="quantile"/></renderer-v2>\n</qgis>\n')


def main():
    # rasters + sidecar styles
    lst_lim = (33, 45)
    specs = {"lst": (lst_lim, "YlOrRd"), "lst_anomaly": ((-4, 4), "RdBu_r"), "ndvi": ((0, 0.7), "YlGn"),
             "ndbi": ((-0.25, 0.2), "OrRd"), "mndwi": ((-0.6, 0.3), "Blues")}
    for y in C.YEARS:
        for k, (lim, ramp) in specs.items():
            shutil.copy(C.PROC / str(y) / f"{k}.tif", RAS / f"{k}_{y}.tif")
            (RAS / f"{k}_{y}.qml").write_text(pseudocolor_qml(*lim, ramp))
        shutil.copy(C.PROC / str(y) / "landcover.tif", RAS / f"landcover_{y}.tif")
        (RAS / f"landcover_{y}.qml").write_text(paletted_qml(
            [(c, C.CLASS_COLORS[c], n) for c, n in C.CLASSES.items()]))
    import importlib
    codes = importlib.import_module("04_change_detection").CHANGE_CODES
    shutil.copy(C.PROC / "change_2015_2025.tif", RAS / "change_2015_2025.tif")
    (RAS / "change_2015_2025.qml").write_text(paletted_qml([(k, c, l) for k, (l, c) in codes.items()]))

    # extra vector layers
    lakes = gpd.read_file(C.RAW / "osm_lakes.geojson").to_crs(C.CRS)
    lakes.to_file(C.QGIS_OUT / "uhi_bengaluru.gpkg", layer="osm_lakes", driver="GPKG")
    wards = gpd.read_file(C.QGIS_OUT / "uhi_bengaluru.gpkg", layer="ward_stats")
    hot = gpd.read_file(C.QGIS_OUT / "uhi_bengaluru.gpkg", layer="hotspots_gistar")
    g25 = gpd.read_file(C.QGIS_OUT / "uhi_bengaluru.gpkg", layer="gwr_2025")

    # vector styles
    (STY / "ward_stats_LST_2025.qml").write_text(graduated_qml("LST_2025", wards["LST_2025"], "YlOrRd"))
    (STY / "ward_stats_LSTanom_change.qml").write_text(
        graduated_qml("LSTanom_change_15_25", wards["LSTanom_change_15_25"], "RdBu_r"))
    status = [("Persistent hotspot", "#b2182b"), ("Hotspot 2015 & 2025", "#d6604d"), ("New hotspot (2025)", "#f4a582"),
              ("Not significant", "#f3f4f6"), ("Cold spot (2025)", "#92c5de"), ("Persistent cold spot", "#2166ac")]
    (STY / "hotspots_status.qml").write_text(categorized_qml("status", status))
    gi = [("Hot spot (99%)", "#b2182b"), ("Hot spot (95%)", "#ef8a62"), ("Hot spot (90%)", "#fddbc7"),
          ("Not significant", "#f3f4f6"), ("Cold spot (90%)", "#d1e5f0"), ("Cold spot (95%)", "#67a9cf"),
          ("Cold spot (99%)", "#2166ac")]
    for y in C.YEARS:
        (STY / f"hotspots_Gi_class_{y}.qml").write_text(categorized_qml(f"Gi_class_{y}", gi))
    (STY / "gwr_2025_coef_NDBI.qml").write_text(graduated_qml("coef_NDBI", g25["coef_NDBI"], "OrRd"))
    (STY / "gwr_2025_local_R2.qml").write_text(graduated_qml("local_R2", g25["local_R2"], "Blues"))
    print("QGIS package written to", C.QGIS_OUT)
    print(sorted(p.name for p in RAS.iterdir())[:6], "...", len(list(RAS.iterdir())), "raster files")
    print(sorted(p.name for p in STY.iterdir()))


if __name__ == "__main__":
    main()
