"""QGIS layer styles (.qml) used by the project (step 9) and the map layouts (step 10).

A .qml file is QGIS's own style format: Layer Properties > Symbology > Style > Load Style.
For rasters, QGIS loads "<name>.qml" next to "<name>.tif" automatically.
"""
from xml.sax.saxutils import escape

import numpy as np

HEAD = "<!DOCTYPE qgis PUBLIC 'http://mrcc.com/qgis.dtd' 'SYSTEM'>\n<qgis version=\"4.4.0\" styleCategories=\"AllStyleCategories\">\n"
MINMAX = ("<minMaxOrigin><limits>None</limits><extent>WholeRaster</extent><statAccuracy>Estimated</statAccuracy>"
          "<cumulativeCutLower>0.02</cumulativeCutLower><cumulativeCutUpper>0.98</cumulativeCutUpper>"
          "<stdDevFactor>2</stdDevFactor></minMaxOrigin>")
TAIL = ('<brightnesscontrast brightness="0" contrast="0" gamma="1"/>'
        '<huesaturation saturation="0" grayscaleMode="0" colorizeOn="0" colorizeRed="255" colorizeGreen="128" '
        'colorizeBlue="128" colorizeStrength="100" invertColors="0"/><rasterresampler maxOversampling="2"/>'
        "</pipe>\n<blendMode>0</blendMode>\n</qgis>\n")

RAMPS = {  # light -> dark (sequential) or cool -> warm (diverging)
    "YlOrRd": ["#ffffcc", "#fed976", "#fd8d3c", "#e31a1c", "#800026"],
    "RdBu_r": ["#2166ac", "#92c5de", "#f7f7f7", "#f4a582", "#b2182b"],
    "YlGn": ["#ffffe5", "#d9f0a3", "#78c679", "#238443", "#004529"],
    "OrRd": ["#fff7ec", "#fdd49e", "#fc8d59", "#d7301f", "#7f0000"],
    "Blues": ["#f7fbff", "#c6dbef", "#6baed6", "#2171b5", "#08306b"],
    "Blues_r": ["#08306b", "#2171b5", "#6baed6", "#c6dbef", "#f7fbff"],
    "Purples": ["#fcfbfd", "#dadaeb", "#9e9ac8", "#6a51a3", "#3f007d"],
    "Oranges": ["#fff5eb", "#fdd0a2", "#fd8d3c", "#d94801", "#7f2704"],
}
HOT_CLASSES = [("Hot spot (99%)", "#b2182b"), ("Hot spot (95%)", "#ef8a62"), ("Hot spot (90%)", "#fddbc7"),
               ("Not significant", "#f3f4f6"), ("Cold spot (90%)", "#d1e5f0"), ("Cold spot (95%)", "#67a9cf"),
               ("Cold spot (99%)", "#2166ac")]
STATUS = [("Persistent hotspot", "#b2182b"), ("Hotspot 2015 & 2025", "#d6604d"), ("New hotspot (2025)", "#f4a582"),
          ("Not significant", "#f3f4f6"), ("Cold spot (2025)", "#92c5de"), ("Persistent cold spot", "#2166ac")]


def pseudocolor_qml(vmin, vmax, ramp, precision=1):
    cols = RAMPS[ramp]
    vals = np.linspace(vmin, vmax, len(cols))
    items = "".join(f'<item alpha="255" value="{v:.4f}" label="{v:.{precision}f}" color="{c}"/>'
                    for v, c in zip(vals, cols))
    return (HEAD + "<pipe>\n"
            f'<rasterrenderer type="singlebandpseudocolor" band="1" opacity="1" alphaBand="-1" '
            f'classificationMin="{vmin}" classificationMax="{vmax}" nodataColor="">'
            f"<rasterTransparency/>{MINMAX}<rastershader>"
            f'<colorrampshader colorRampType="INTERPOLATED" classificationMode="1" clip="0" '
            f'minimumValue="{vmin}" maximumValue="{vmax}" labelPrecision="{precision}">{items}'
            '<rampLegendSettings minimumLabel="" maximumLabel="" prefix="" suffix="" direction="0" '
            'useContinuousLegend="1" orientation="2"/></colorrampshader>'
            "</rastershader></rasterrenderer>\n" + TAIL)


def paletted_qml(entries):
    items = "".join(f'<paletteEntry value="{v}" color="{c}" alpha="255" label="{escape(l)}"/>' for v, c, l in entries)
    return (HEAD + "<pipe>\n"
            '<rasterrenderer type="paletted" band="1" opacity="1" alphaBand="-1" nodataColor="">'
            f"<rasterTransparency/>{MINMAX}<colorPalette>{items}</colorPalette></rasterrenderer>\n" + TAIL)


def _rgb(h):
    return ",".join(str(int(h[i:i + 2], 16)) for i in (1, 3, 5)) + ",255"


def fill_symbol(name, color, outline="#9ca3af", width="0.1", brush="solid"):
    props = {"color": _rgb(color), "outline_color": _rgb(outline), "outline_style": "solid",
             "outline_width": width, "outline_width_unit": "MM", "style": brush, "joinstyle": "bevel"}
    opt = "".join(f'<Option name="{k}" type="QString" value="{v}"/>' for k, v in props.items())
    prop = "".join(f'<prop k="{k}" v="{v}"/>' for k, v in props.items())
    return (f'<symbol type="fill" name="{name}" alpha="1" clip_to_extent="1" force_rhr="0">'
            f'<layer class="SimpleFill" enabled="1" locked="0" pass="0"><Option type="Map">{opt}</Option>{prop}'
            "</layer></symbol>")


def single_fill_qml(color, outline, width="0.1", brush="solid"):
    return (HEAD + '<renderer-v2 type="singleSymbol" symbollevels="0" forceraster="0" enableorderby="0"><symbols>'
            + fill_symbol("0", color, outline, width, brush) + "</symbols></renderer-v2>\n</qgis>\n")


def categorized_qml(attr, cats, labels=None):
    labels = labels or [v for v, _ in cats]
    c = "".join(f'<category value="{escape(v)}" symbol="{i}" label="{escape(lb)}" render="true"/>'
                for i, ((v, _), lb) in enumerate(zip(cats, labels)))
    s = "".join(fill_symbol(str(i), col) for i, (_, col) in enumerate(cats))
    return (HEAD + f'<renderer-v2 type="categorizedSymbol" attr="{attr}" symbollevels="0" forceraster="0" '
            f'enableorderby="0"><categories>{c}</categories><symbols>{s}</symbols></renderer-v2>\n</qgis>\n')


def graduated_qml(attr, breaks, colors, precision=2, outline="#ffffff"):
    """Graduated (choropleth) style with explicit class breaks."""
    n = len(breaks) - 1
    r = "".join(f'<range lower="{breaks[i]:.4f}" upper="{breaks[i + 1]:.4f}" symbol="{i}" '
                f'label="{breaks[i]:.{precision}f} – {breaks[i + 1]:.{precision}f}" render="true"/>' for i in range(n))
    s = "".join(fill_symbol(str(i), colors[i], outline=outline) for i in range(n))
    return (HEAD + f'<renderer-v2 type="graduatedSymbol" attr="{attr}" graduatedMethod="GraduatedColor" '
            f'symbollevels="0" forceraster="0" enableorderby="0"><ranges>{r}</ranges><symbols>{s}</symbols>'
            '</renderer-v2>\n</qgis>\n')


def quantile_breaks(values, n=6):
    return list(np.quantile(np.asarray(values, dtype=float), np.linspace(0, 1, n + 1)))


def ramp_colors(ramp, n):
    """n colours spread evenly along a ramp (linear interpolation between its stops)."""
    stops = np.array([[int(h[i:i + 2], 16) for i in (1, 3, 5)] for h in RAMPS[ramp]], dtype=float)
    out = []
    for p in np.linspace(0, len(stops) - 1, n):
        i = min(int(p), len(stops) - 2)
        c = stops[i] + (stops[i + 1] - stops[i]) * (p - i)
        out.append("#" + "".join(f"{int(round(v)):02x}" for v in c))
    return out
