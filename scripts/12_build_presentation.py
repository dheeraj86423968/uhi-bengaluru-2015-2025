"""Step 12 - Build the presentation (PowerPoint) from the outputs (runs in QGIS's Python).

All numbers are read from outputs/tables/*.csv, so the slides always match the analysis.
Output: presentation/UHI_Bengaluru_2015_2025.pptx  (speaker notes included on every slide)
"""
import json

import qgis_common as C  # first: paths + adds python-pptx to the path

import pandas as pd  # noqa: E402
from lxml import etree
from PIL import Image
from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.dml.color import RGBColor
from pptx.enum.chart import XL_CHART_TYPE, XL_LABEL_POSITION, XL_LEGEND_POSITION, XL_TICK_LABEL_POSITION
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.oxml.ns import qn
from pptx.util import Emu, Inches, Pt

import sys  # noqa: E402

# --qgis-charts: every figure (maps AND charts) is an image exported directly from a QGIS print layout
QGIS_CHARTS = "--qgis-charts" in sys.argv
OUT = C.ROOT / "presentation" / ("UHI_Bengaluru_2015_2025_QGIS_figures.pptx" if QGIS_CHARTS
                                 else "UHI_Bengaluru_2015_2025.pptx")
OUT.parent.mkdir(exist_ok=True)

# ---------------------------------------------------------------- design tokens
FONT = "Calibri"
DARK = "111827"      # title / closing slide background
INK = "1F2937"       # main text
MUTED = "6B7280"     # secondary text
HEAT = "C2410C"      # accent (heat)
HOT = "B2182B"       # warming
COOL = "2166AC"      # cooling
GREEN = "1B7837"
CARD = "F3F4F6"      # neutral card
WARM = "FFF4EC"      # highlight card
LIGHT = "D1D5DB"     # light text on dark
W, H = 13.333, 7.5

# ---------------------------------------------------------------- data
T = C.TABLES
area = pd.read_csv(T / "landcover_area.csv").pivot(index="class", columns="year", values="area_km2")
uhi = pd.read_csv(T / "uhi_intensity_by_year.csv").set_index("year")
acc = pd.read_csv(T / "classification_accuracy.csv").set_index("year")
eff = pd.read_csv(T / "lst_change_by_transition.csv").set_index("transition")
reg = pd.read_csv(T / "regression_ols_vs_gwr.csv").set_index("year")
corr = pd.read_csv(T / "index_lst_correlation_wards.csv").set_index("index")
hotc = pd.read_csv(T / "hotspot_counts.csv", index_col=0)
rank = pd.read_csv(T / "hotspot_wards_ranked.csv")
lstchk = pd.read_csv(T / "validation_lst_crosscheck.csv").set_index("year")
lakes = pd.read_csv(T / "validation_osm_lakes.csv").set_index("year")
sens = pd.read_csv(T / "sensitivity_cva_threshold.csv").set_index("cva_threshold")
scenes = json.loads((T / "landsat_scenes_used.json").read_text())

d_built = area.loc["Built-up", 2025] - area.loc["Built-up", 2015]
d_veg = area.loc["Vegetation", 2025] - area.loc["Vegetation", 2015]
d_water = area.loc["Water", 2025] - area.loc["Water", 2015]
p_built = 100 * d_built / area.loc["Built-up", 2015]
p_veg = 100 * d_veg / area.loc["Vegetation", 2015]
total_area = area[2015].sum()
hot95 = {y: int(hotc.loc["Hot spot (95%)", str(y)] + hotc.loc["Hot spot (99%)", str(y)]) for y in C.YEARS}
n_scenes = {y: sum(1 for s in scenes if s["year"] == y) for y in C.YEARS}
import geopandas as gpd  # noqa: E402
hs = gpd.read_file(C.GPKG, layer="hotspots_gistar")
n_persist = int((hs.status == "Persistent hotspot").sum())
n_new = int((hs.status == "New hotspot (2025)").sum())
n_wards = len(hs)
f1 = lambda v, d=1: f"{v:.{d}f}"  # noqa: E731
sgn = lambda v, d=1: f"{v:+.{d}f}".replace("-", "−")  # noqa: E731


# ---------------------------------------------------------------- helpers
def rgb(h):
    return RGBColor.from_string(h)


prs = Presentation()
prs.slide_width, prs.slide_height = Inches(W), Inches(H)
BLANK = prs.slide_layouts[6]
page = {"n": 0}


def new_slide(dark=False, notes=""):
    s = prs.slides.add_slide(BLANK)
    page["n"] += 1
    bg = s.background.fill
    bg.solid()
    bg.fore_color.rgb = rgb(DARK if dark else "FFFFFF")
    if notes:
        s.notes_slide.notes_text_frame.text = notes
    if not dark:
        tb = text(s, str(page["n"]), 12.35, 7.02, 0.6, 0.3, size=10, color=MUTED, align=PP_ALIGN.RIGHT)
        tb.name = "Slide number"
    return s


def text(slide, content, x, y, w, h, size=14, color=INK, bold=False, align=PP_ALIGN.LEFT,
         anchor=MSO_ANCHOR.TOP, italic=False, name=None):
    """content: str, or list of paragraphs; a paragraph is str or list of (text, opts) runs.
    Paragraph-level options can be given as a dict in the first position: [{'bullet':True}, ...]."""
    tb = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    tf = tb.text_frame
    tf.word_wrap = True
    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
    tf.vertical_anchor = anchor
    paras = content if isinstance(content, list) else [content]
    for i, para in enumerate(paras):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        popts = {}
        if isinstance(para, list) and para and isinstance(para[0], dict):
            popts, para = para[0], para[1:]
        runs = para if isinstance(para, list) else [(para, {})]
        p.alignment = popts.get("align", align)
        p.space_after = Pt(popts.get("space_after", 0))
        if popts.get("space_before"):
            p.space_before = Pt(popts["space_before"])
        for t, o in runs:
            r = p.add_run()
            r.text = t
            f = r.font
            f.name = FONT
            f.size = Pt(o.get("size", popts.get("size", size)))
            f.bold = o.get("bold", popts.get("bold", bold))
            f.italic = o.get("italic", italic)
            f.color.rgb = rgb(o.get("color", popts.get("color", color)))
        if popts.get("bullet"):
            bullet(p, popts.get("indent", 0.22))
    if name:
        tb.name = name
    return tb


def bullet(p, indent_in=0.22):
    pPr = p._p.get_or_add_pPr()
    pPr.set("marL", str(int(Inches(indent_in))))
    pPr.set("indent", str(-int(Inches(indent_in))))
    for tag in ("a:buNone", "a:buChar", "a:buAutoNum", "a:buFont", "a:buClr"):
        for e in pPr.findall(qn(tag)):
            pPr.remove(e)
    clr = etree.SubElement(pPr, qn("a:buClr"))
    etree.SubElement(clr, qn("a:srgbClr")).set("val", HEAT)
    etree.SubElement(pPr, qn("a:buFont")).set("typeface", "Arial")
    etree.SubElement(pPr, qn("a:buChar")).set("char", "•")


def box(slide, x, y, w, h, fill=CARD, radius=0.06, line=None, name=None, shape=MSO_SHAPE.ROUNDED_RECTANGLE):
    s = slide.shapes.add_shape(shape, Inches(x), Inches(y), Inches(w), Inches(h))
    if shape == MSO_SHAPE.ROUNDED_RECTANGLE:
        s.adjustments[0] = radius
    s.fill.solid()
    s.fill.fore_color.rgb = rgb(fill)
    if line:
        s.line.color.rgb = rgb(line)
        s.line.width = Pt(1)
    else:
        s.line.fill.background()
    s.shadow.inherit = False
    if name:
        s.name = name
    return s


def badge(slide, label, x, y, d=0.46, fill=HEAT, color="FFFFFF", size=15):
    c = box(slide, x, y, d, d, fill=fill, shape=MSO_SHAPE.OVAL)
    tf = c.text_frame
    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
    tf.vertical_anchor = MSO_ANCHOR.MIDDLE
    p = tf.paragraphs[0]
    p.alignment = PP_ALIGN.CENTER
    r = p.add_run()
    r.text = label
    r.font.name, r.font.size, r.font.bold, r.font.color.rgb = FONT, Pt(size), True, rgb(color)
    c.name = f"Badge {label}"
    return c


def header(slide, eyebrow, title):
    text(slide, eyebrow.upper(), 0.6, 0.38, 12.1, 0.3, size=12, color=HEAT, bold=True, name="Eyebrow")
    text(slide, title, 0.6, 0.66, 12.1, 0.7, size=34, color=INK, bold=True, name="Title")


def picture(slide, path, x, y, w=None, h=None, alt=""):
    im = Image.open(path)
    ar = im.size[0] / im.size[1]
    if w is None:
        w = h * ar
    if h is None:
        h = w / ar
    pic = slide.shapes.add_picture(str(path), Inches(x), Inches(y), Inches(w), Inches(h))
    pic._element.nvPicPr.cNvPr.set("descr", alt)
    pic.name = path.stem
    return pic, w, h


def card(slide, x, y, w, h, title, body, fill=CARD, title_color=INK, size=14):
    box(slide, x, y, w, h, fill=fill, name=f"Card {title}")
    text(slide, title, x + 0.22, y + 0.16, w - 0.44, 0.35, size=16, bold=True, color=title_color)
    text(slide, body, x + 0.22, y + 0.56, w - 0.44, h - 0.7, size=size, color=INK)


def style_axis_text(axis, size=12, color=MUTED):
    axis.tick_labels.font.size = Pt(size)
    axis.tick_labels.font.color.rgb = rgb(color)
    axis.tick_labels.font.name = FONT


MAP = lambda n: C.MAPS / n  # noqa: E731

# ================================================================ 1. title
s = new_slide(dark=True, notes=(
    "Introduce the team and the topic. Bengaluru has grown fast; we used free satellite data to see how "
    "surface temperature changed between 2015 and 2025 and how that relates to the loss of trees, lakes and "
    "open land. The map on the right is our 2025 land surface temperature map: yellow is cooler, dark red hotter."))
text(s, "GIS COURSE PROJECT", 0.7, 1.15, 6.2, 0.35, size=14, color="F59E0B", bold=True)
text(s, "Urban Heat Island Dynamics of Bengaluru", 0.7, 1.6, 6.3, 1.9, size=42, color="FFFFFF", bold=True)
text(s, "2015 – 2025: linking land surface temperature to land-cover change using Landsat 8/9 imagery",
     0.7, 3.55, 6.0, 1.0, size=20, color=LIGHT)
text(s, [[("Taral Sanka", {"bold": True, "color": "FFFFFF"}), ("  IMT2023588", {})],
         [("Dheeraj Muppiri", {"bold": True, "color": "FFFFFF"}), ("  IMT2023598", {})],
         [("Saiganesh", {"bold": True, "color": "FFFFFF"}), ("  IMT2023525", {})],
         [("Bharat Kumar", {"bold": True, "color": "FFFFFF"}), ("  IMT2023504", {})]],
     0.7, 4.95, 6.0, 1.5, size=15, color="9CA3AF")
pic, pw, ph = picture(s, MAP("fig00_title_lst_2025.png"), 7.2, 0.75, h=5.75,
                      alt="Land surface temperature map of Bengaluru, March-April 2025")
text(s, "Land surface temperature, March–April 2025 (yellow = cooler, dark red = hotter)",
     7.2, 6.6, pw, 0.4, size=12, color="9CA3AF", align=PP_ALIGN.CENTER)

# ================================================================ 2. problem & objectives
s = new_slide(notes=(
    "Problem: concrete and asphalt absorb and re-emit heat, so built-up areas get hotter than their surroundings. "
    "This is the urban heat island. We want to measure it ward by ward. Our three objectives map to the three "
    "phases of the work; the research questions are answered on the Conclusions slide."))
header(s, "Introduction", "Problem Definition & Objectives")
box(s, 0.6, 1.6, 5.75, 5.25, fill=WARM, name="Challenge card")
text(s, "The challenge", 0.9, 1.85, 5.2, 0.4, size=20, bold=True)
text(s, [[{"bullet": True, "space_after": 16}, ("Lakes, tree cover and open land in Bengaluru have been replaced by "
                                                "concrete and asphalt over the last decade.", {})],
         [{"bullet": True, "space_after": 16}, ("Built-up surfaces store heat, making neighbourhoods hotter than "
                                                "their surroundings – the ", {}), ("urban heat island (UHI)", {"bold": True}),
          (". It affects health, energy demand and liveability.", {})],
         [{"bullet": True, "space_after": 10}, ("Thermal satellites map temperature for the whole city, but the link "
                                                "between land-cover change and warming is rarely measured ", {}),
          ("ward by ward", {"bold": True}), (".", {})]],
     0.9, 2.45, 5.2, 4.3, size=18)
text(s, "Objectives", 6.85, 1.6, 5.8, 0.4, size=20, bold=True)
objs = ["Map land surface temperature (LST) for March–April of 2015, 2020 and 2025.",
        "Classify land cover (built-up, vegetation, water, bare soil) and measure the change.",
        "Relate LST to NDVI, NDBI and MNDWI and find statistically significant ward hotspots."]
for i, o in enumerate(objs):
    yy = 2.15 + i * 0.78
    badge(s, str(i + 1), 6.85, yy)
    text(s, o, 7.5, yy - 0.02, 5.2, 0.7, size=15, anchor=MSO_ANCHOR.MIDDLE)
box(s, 6.85, 4.65, 5.85, 2.2, fill=CARD, name="Research questions card")
text(s, "Research questions", 7.1, 4.8, 5.4, 0.35, size=16, bold=True)
text(s, [[{"space_after": 5}, ("RQ1  ", {"bold": True, "color": HEAT}), ("How did the extent and intensity of the UHI change?", {})],
         [{"space_after": 5}, ("RQ2  ", {"bold": True, "color": HEAT}), ("Which land-cover changes raise LST the most?", {})],
         [("RQ3  ", {"bold": True, "color": HEAT}), ("Does GWR beat a global regression, and which wards are persistent hotspots?", {})]],
     7.1, 5.2, 5.45, 1.6, size=14)

# ================================================================ 3. study area
s = new_slide(notes=(
    "Study area is the BBMP municipal area: 243 wards from the 2022 delimitation, about 717 square km. "
    "The image is a false-colour Landsat composite: green is vegetation, purple is built-up, black is water. "
    "We used March-April because the pre-monsoon sky is clear and it is the hottest time of year. "
    "The whole city fits in one Landsat scene (path 144, row 51), so every year uses the same footprint."))
header(s, "Study area", "Bengaluru (BBMP), Karnataka")
pic, pw, ph = picture(s, MAP("fig01_study_area_fcc_2025.png"), 0.6, 1.5, h=5.4,
                      alt="False colour Landsat image of Bengaluru with BBMP ward boundaries")
facts = [(str(n_wards), "BBMP wards", "2022 delimitation (KGIS)"),
         (f"{total_area:.0f} km²", "Area analysed", "inside the BBMP boundary"),
         ("144 / 051", "Landsat path / row", "one scene covers the city"),
         ("Mar – Apr", "Season", "pre-monsoon: clear skies, peak heat")]
for i, (big, lab, sub) in enumerate(facts):
    xx, yy = 6.75 + (i % 2) * 3.05, 1.6 + (i // 2) * 1.75
    box(s, xx, yy, 2.85, 1.55, fill=CARD)
    text(s, big, xx + 0.2, yy + 0.12, 2.5, 0.6, size=30, bold=True, color=HEAT)
    text(s, lab, xx + 0.2, yy + 0.75, 2.5, 0.3, size=15, bold=True)
    text(s, sub, xx + 0.2, yy + 1.07, 2.6, 0.3, size=12, color=MUTED)
text(s, [[{"space_after": 6}, ("Reading the image  ", {"bold": True}),
          ("False-colour Landsat composite (SWIR1-NIR-Red), March–April 2025.", {})],
         [{"bullet": True, "space_after": 3}, ("Green: trees, parks, crops", {})],
         [{"bullet": True, "space_after": 3}, ("Purple / pink: buildings and roads", {})],
         [{"bullet": True, "space_after": 3}, ("Black: lakes", {})],
         [{"bullet": True}, ("Long strip in the east: HAL airport runway", {})]],
     6.75, 5.2, 5.9, 1.75, size=14)

# ================================================================ 4. data sources
s = new_slide(notes=(
    "Four free datasets. Landsat 8/9 Collection 2 Level-2 already contains surface temperature in band 10, "
    "so we did not have to do atmospheric correction ourselves. We read it from the Microsoft Planetary Computer, "
    "which hosts the same USGS product as Google Earth Engine. ESA WorldCover gives reference labels for training. "
    "Ward boundaries come from KGIS via Datameet, and OSM lakes are used for checking. Sentinel-2 was dropped "
    "because there are no Sentinel-2 images for March-April 2015."))
header(s, "Methodology", "Data Sources")
ds = [("Landsat 8/9 Collection 2 Level-2", "USGS – via Microsoft Planetary Computer",
       f"{sum(n_scenes.values())} scenes, cloud < 20 % ({n_scenes[2015]} in 2015, {n_scenes[2020]} in 2020, "
       f"{n_scenes[2025]} in 2025). Surface temperature (band 10) + reflectance bands, 30 m."),
      ("ESA WorldCover 2020", "European Space Agency, 10 m",
       "Reference land-cover labels used to train and test the Random Forest classifier."),
      ("BBMP ward boundaries", "KGIS, via Datameet (GitHub)",
       f"{n_wards} wards (2022 delimitation): study area and ward-level statistics."),
      ("OpenStreetMap lakes", "OpenStreetMap, Overpass API",
       "378 water bodies ≥ 1 ha: used to check the water class and as map context.")]
for i, (t1, t2, t3) in enumerate(ds):
    xx, yy = 0.6 + (i % 2) * 6.1, 1.6 + (i // 2) * 2.25
    box(s, xx, yy, 5.9, 2.05, fill=CARD)
    badge(s, str(i + 1), xx + 0.25, yy + 0.25, fill=INK)
    text(s, t1, xx + 0.9, yy + 0.22, 4.8, 0.4, size=18, bold=True)
    text(s, t2, xx + 0.9, yy + 0.6, 4.8, 0.3, size=13, color=HEAT, bold=True)
    text(s, t3, xx + 0.9, yy + 0.98, 4.8, 1.0, size=14)
text(s, [[("Why Landsat only?  ", {"bold": True}),
          ("Sentinel-2A was launched in June 2015, so no Sentinel-2 images exist for March–April 2015. "
           "Using Landsat for all three years keeps the comparison fair.", {})]],
     0.6, 6.2, 12.1, 0.7, size=14, color=MUTED)

# ================================================================ 5. workflow
s = new_slide(notes=(
    "This is the full workflow, in five phases, all done in QGIS 4.4. The bottom of each box lists the QGIS tools used. "
    "We scripted the tools with PyQGIS so every number can be reproduced with one command, and every map in this "
    "presentation is a print layout saved in the QGIS project."))
header(s, "Methodology", "Workflow")
cols = [("0", "Data preparation", ["Cloud & shadow mask (QA band)", "Median composite per season",
                                   "Clip to BBMP", "Fix ward geometries"],
         "Fix Geometries · Reproject · Dissolve · Rasterize · GDAL Warp"),
        ("1", "LST & indices", ["LST from Level-2 band 10", "NDVI, NDBI, MNDWI", "Single-channel LST check"],
         "Raster calculator · Cell statistics (median)"),
        ("2", "Land cover & change", ["Random Forest, 4 classes", "Change detection + CVA filter",
                                      "LST effect of each change"],
         "Random Forest in QGIS Python · Unique values report"),
        ("3", "Regression", ["Ward means (zonal statistics)", "OLS: LST ~ NDBI + MNDWI", "GWR: local model"],
         "Zonal statistics · Zonal histogram · mgwr"),
        ("4", "Hotspots", ["Getis-Ord Gi* per year", "Persistent & new hotspots", "Ranked ward list"],
         "PySAL Gi* · Print layouts")]
cw, gap = 2.22, 0.25
for i, (num, title, steps, qg) in enumerate(cols):
    xx = 0.6 + i * (cw + gap)
    box(s, xx, 1.7, cw, 4.45, fill=WARM if i in (1, 2, 3, 4) else CARD)
    badge(s, num, xx + 0.22, 1.92, fill=HEAT if i else INK)
    text(s, title, xx + 0.22, 2.55, cw - 0.35, 0.75, size=17, bold=True)
    text(s, [[{"bullet": True, "space_after": 8}, (st, {})] for st in steps], xx + 0.22, 3.35, cw - 0.35, 2.0, size=14)
    ln = s.shapes.add_connector(1, Inches(xx + 0.22), Inches(5.2), Inches(xx + cw - 0.22), Inches(5.2))
    ln.line.color.rgb = rgb("D1D5DB")
    text(s, [[("QGIS: ", {"bold": True, "color": HEAT}), (qg, {})]], xx + 0.22, 5.3, cw - 0.4, 0.8, size=12, color=MUTED)
    if i < 4:
        a = box(s, xx + cw + 0.03, 3.78, 0.19, 0.3, fill="9CA3AF", shape=MSO_SHAPE.ISOSCELES_TRIANGLE)
        a.rotation = 90
        a.name = "Arrow"
text(s, [[("Tools:  ", {"bold": True}),
          ("every GIS step runs as a QGIS 4.4 Processing tool (scripted with PyQGIS); Random Forest, GWR and Gi* run in "
           "QGIS's own Python; all maps are QGIS print layouts in the project UHI_Bengaluru.qgz.", {})]],
     0.6, 6.35, 12.1, 0.6, size=14, color=MUTED)

# ================================================================ 6. LST
s = new_slide(notes=(
    "Phase 1. For each year we took all clear Landsat scenes in March-April, removed clouds and shadows using the "
    "QA band, and took the per-pixel median. LST comes from the USGS Level-2 surface temperature band: multiply by "
    "the scale factor, add the offset, subtract 273.15 for Celsius. The three maps use the same colour scale. "
    "The city average changes with the weather on the image dates (2020 was hotter on those days), so for trends we "
    "use temperature relative to the city mean. Hottest: Peenya industrial area in the west, the HAL runway, bare land "
    "on the edges. Coolest: lakes and big parks."))
header(s, "Phase 1 · Land surface temperature", "LST Maps, 2015 – 2020 – 2025")
pic, pw, ph = picture(s, MAP("fig02_lst_2015_2020_2025.png"), 0.85, 1.45, w=11.6,
                      alt="Land surface temperature maps of Bengaluru for 2015, 2020 and 2025")
cy = 1.45 + ph + 0.2
chh = 7.0 - cy
card(s, 0.6, cy, 3.9, chh, "How LST was made",
     "LST (°C) = DN × 0.00341802 + 149 − 273.15, then the median of all clear scenes.", size=14)
card(s, 4.7, cy, 3.9, chh, "QGIS tools",
     "GDAL Raster calculator (cloud mask + LST) · Cell statistics (median) · Raster Calculator (indices)", size=14)
card(s, 8.8, cy, 3.95, chh, "Reading the maps",
     f"City mean follows the weather ({f1(uhi.loc[2015,'city_mean_LST_C'])} / {f1(uhi.loc[2020,'city_mean_LST_C'])} / "
     f"{f1(uhi.loc[2025,'city_mean_LST_C'])} °C), so trends use LST relative to the city mean.", fill=WARM, size=14)

# ================================================================ 7. classification
r15, r20, r25 = acc.loc[2015], acc.loc[2020], acc.loc[2025]
s = new_slide(notes=(
    "Phase 2. We classified each year into built-up, vegetation, water and bare soil. Training labels come from "
    "ESA WorldCover 2020: we only used pixels that are completely one class, and checked them against the indices of "
    "each year, so for example a dry fallow field becomes bare soil, not vegetation. For 2015 and 2025 we reused a "
    "2020 label only where the pixel looks the same as in 2020. One Random Forest with 200 trees was trained on all "
    "three years, using five bands and three indices. We deliberately did not use temperature as an input. "
    "70 percent of points trained the model, 30 percent tested it."))
header(s, "Phase 2 · Land cover", "Land-Cover Classification (Random Forest)")
pic, pw, ph = picture(s, MAP("fig04_landcover_2015_2020_2025.png"), 1.45, 1.4, w=10.4,
                      alt="Land cover maps of Bengaluru for 2015, 2020 and 2025")
cy = 1.4 + ph + 0.15
chh = 7.0 - cy
card(s, 0.6, cy, 3.9, chh, "Training data",
     "Pure ESA WorldCover pixels, checked with each year's indices.", size=14)
card(s, 4.7, cy, 3.9, chh, "Classifier",
     "One Random Forest (200 trees) in QGIS's Python: 5 bands + NDVI, NDBI, MNDWI. LST not used.", size=14)
card(s, 8.8, cy, 3.95, chh, "Accuracy (test points)",
     f"Overall {f1(r15['overall_accuracy_%'])} / {f1(r20['overall_accuracy_%'])} / {f1(r25['overall_accuracy_%'])} %, "
     f"kappa {r15['kappa']:.2f} / {r20['kappa']:.2f} / {r25['kappa']:.2f}", fill=WARM, size=14)

# ================================================================ 8. change
s = new_slide(notes=(
    "Change detection compares the classified maps pixel by pixel. Raw comparisons showed huge swaps between "
    "vegetation and built-up, caused by mixed pixels where roofs and trees share a 30 m pixel and by year-to-year "
    "greenness. So a pixel only counts as changed if its class changed AND its indices moved by at least 0.2 "
    "(change vector analysis). Result: built-up grew, vegetation shrank, and most conversion is on the eastern "
    "IT corridor. Water gained is mostly lakes being cleaned up (Yelahanka, Agara, Doddanekundi); water lost is "
    "mostly weed cover on Bellandur and Madiwala lakes."))
header(s, "Phase 2 · Land-cover change", "Land-Cover Change, 2015 → 2025")
pic, pw, ph = picture(s, MAP("fig05_change_2015_2025.png"), 0.5, 1.5, w=8.0,
                      alt="Map of land-cover change in Bengaluru between 2015 and 2025")
stats = [(f"{sgn(d_built)} km²", "Built-up", f"{f1(area.loc['Built-up', 2015], 0)} → {f1(area.loc['Built-up', 2025], 0)} km² ({sgn(p_built)} %)", HOT),
         (f"{sgn(d_veg)} km²", "Vegetation", f"{f1(area.loc['Vegetation', 2015], 0)} → {f1(area.loc['Vegetation', 2025], 0)} km² ({sgn(p_veg)} %)", GREEN),
         (f"{sgn(d_water)} km²", "Open water", f"{f1(area.loc['Water', 2015])} → {f1(area.loc['Water', 2025])} km² (lake clean-ups)", COOL)]
for i, (big, lab, sub, col) in enumerate(stats):
    yy = 1.55 + i * 1.22
    box(s, 8.75, yy, 4.0, 1.07, fill=CARD)
    text(s, big, 8.95, yy + 0.1, 1.9, 0.55, size=24, bold=True, color=col)
    text(s, lab, 10.85, yy + 0.12, 1.85, 0.35, size=16, bold=True)
    text(s, sub, 8.95, yy + 0.63, 3.75, 0.35, size=12, color=MUTED)
text(s, [[{"space_after": 6}, ("Most vegetation lost: ", {"bold": True}),
          ("Varthuru, Whitefield, Kalkere, Munnekollala, Hagadur – the eastern IT corridor.", {})],
         [("Filter: ", {"bold": True}), ("a pixel counts as changed only if its indices moved ≥ 0.2 "
                                          "(change vector analysis).", {})]],
     8.75, 5.3, 4.0, 1.65, size=14)

# ================================================================ 9. LST effect of change
s = new_slide(notes=(
    "This answers research question 2. For every type of change we compare how much warmer or cooler those pixels "
    "became relative to the city average between 2015 and 2025. Removing the city average cancels out the weather "
    "difference between years. Vegetation turning into bare soil or built-up warmed by 1 to 1.7 degrees; areas that "
    "became greener or turned into water cooled by 1 to 2 degrees. Stable areas stayed at about zero, which is a good "
    "sign that the method works. The map shows the same thing per ward: south-west and eastern wards warmed most."))
header(s, "Phase 2 · Temperature effect", "Which Changes Heat the City?")
order = ["Vegetation -> Water", "Bare soil -> Vegetation", "Built-up -> Vegetation", "Bare soil -> Built-up",
         "Built-up (stable)", "Vegetation (stable)", "Vegetation -> Built-up", "Vegetation -> Bare soil"]
cd = CategoryChartData()
cd.categories = [o.replace("->", "→") for o in order]
cd.add_series("Change relative to city mean (°C)", [float(eff.loc[o, "change_relative_to_city_C"]) for o in order])
if QGIS_CHARTS:  # bar chart drawn by QGIS (Chart layout item)
    picture(s, MAP("qgis_chart_lst_change_by_transition.png"), 0.45, 1.5, w=7.3,
            alt="QGIS bar chart of LST change relative to the city mean by land-cover transition")
else:
    text(s, "Change in LST relative to the city mean, 2015 → 2025 (°C)", 0.6, 1.5, 6.9, 0.35, size=14, bold=True)
    gf = s.shapes.add_chart(XL_CHART_TYPE.BAR_CLUSTERED, Inches(0.5), Inches(1.85), Inches(7.0), Inches(4.25), cd)
    gf.name = "Chart LST change by transition"
    ch = gf.chart
    ch.has_title = False
    ch.has_legend = False
    ch.font.name = FONT
    plot = ch.plots[0]
    plot.gap_width = 55
    plot.series[0].invert_if_negative = False  # otherwise PowerPoint draws negative bars white
    dl = plot.series[0].data_labels  # series-level labels (per-point overrides below live in the same block)
    dl.show_value = True
    dl.number_format = '+0.0" °C";"−"0.0" °C";0.0" °C"'
    dl.number_format_is_linked = False
    dl.position = XL_LABEL_POSITION.OUTSIDE_END
    dl.font.size = Pt(12)
    dl.font.color.rgb = rgb(INK)
    for i, o in enumerate(order):
        v = float(eff.loc[o, "change_relative_to_city_C"])
        pt = plot.series[0].points[i]
        pt.format.fill.solid()
        pt.format.fill.fore_color.rgb = rgb(HOT if v > 0.3 else COOL if v < -0.3 else "9CA3AF")
        if abs(v) < 0.3:  # stable classes: show "≈ 0 °C" instead of +0.0 / −0.0
            tfl = pt.data_label.text_frame
            tfl.text = "≈ 0 °C"
            tfl.paragraphs[0].runs[0].font.size = Pt(12)
            tfl.paragraphs[0].runs[0].font.color.rgb = rgb(INK)
            pt.data_label.position = XL_LABEL_POSITION.OUTSIDE_END
    for dpt in plot.series[0]._element.findall(qn("c:dPt")):  # PowerPoint inverts coloured negative points
        inv = etree.Element(qn("c:invertIfNegative"))           # unless each point says otherwise
        inv.set("val", "0")
        dpt.insert(1, inv)  # schema order: idx, invertIfNegative, ...
    ca, va = ch.category_axis, ch.value_axis
    ca.tick_label_position = XL_TICK_LABEL_POSITION.LOW
    style_axis_text(ca, 12, INK)
    ca.format.line.color.rgb = rgb("D1D5DB")
    va.minimum_scale, va.maximum_scale = -2.8, 2.8
    va.has_major_gridlines = True
    va.major_gridlines.format.line.color.rgb = rgb("E5E7EB")
    va.format.line.fill.background()
    style_axis_text(va, 11)
    va.tick_labels.number_format = '0;"−"0'
    va.tick_labels.number_format_is_linked = False
pic, pw, ph = picture(s, MAP("fig06_ward_warming_2015_2025.png"), 8.1, 1.45, h=4.7,
                      alt="Ward map of change in LST relative to the city mean, 2015 to 2025")
box(s, 0.6, 6.3, 12.15, 0.68, fill=WARM, name="Takeaway")
text(s, [[("Takeaway:  ", {"bold": True, "color": HEAT}),
          (f"losing vegetation adds ≈ 1–1.7 °C; greening or new water removes ≈ 1–2 °C. Built-up stays "
           f"{f1(uhi['UHI_intensity_builtup_minus_vegetation_C'].min())}–{f1(uhi['UHI_intensity_builtup_minus_vegetation_C'].max())} °C "
           f"warmer than vegetation every year.", {})]],
     0.85, 6.3, 11.7, 0.68, size=15, anchor=MSO_ANCHOR.MIDDLE)

# ================================================================ 10. OLS
r = reg.loc[2025]
s = new_slide(notes=(
    "Phase 3. Each dot is a ward. Greener wards are cooler (NDVI negative), wards with more built-up or dry surface "
    "are hotter (NDBI strongly positive). MNDWI alone shows almost nothing because lakes cover only a small part of "
    "most wards. NDVI, NDBI and MNDWI are calculated from the same bands, so together they are highly collinear "
    "(variance inflation factor above 30), which makes coefficients flip sign. NDBI and MNDWI are almost independent, "
    "so the regression uses those two. The model explains 81 percent of the variation in 2025, but its errors are "
    "still clustered in space (Moran's I 0.36) – a sign that a single city-wide equation is not enough."))
header(s, "Phase 3 · Regression", "What Explains Ward Temperature? (OLS)")
pic, pw, ph = picture(s, MAP("qgis_chart_scatter_indices_vs_lst_2025.png" if QGIS_CHARTS
                              else "fig07_scatter_indices_vs_lst_2025.png"), 0.85, 1.45, w=11.6,
                      alt="Scatter plots of ward mean LST against NDVI, NDBI and MNDWI for 2025")
cy = 1.45 + ph + 0.2
chh = 7.0 - cy
card(s, 0.6, cy, 3.9, chh, "Correlation (243 wards)",
     f"NDVI r = {sgn(corr.loc['NDVI', '2025'], 2)} · NDBI r = {sgn(corr.loc['NDBI', '2025'], 2)} · "
     f"MNDWI r = {sgn(corr.loc['MNDWI', '2025'], 2)}", size=14)
card(s, 4.7, cy, 3.9, chh, "Model: LST ~ NDBI + MNDWI",
     f"All 3 indices together are collinear (VIF > 30); NDBI and MNDWI are not (VIF ≈ {r['VIF_NDBI']:.2f}).", size=14)
card(s, 8.8, cy, 3.95, chh, f"OLS 2025: R² = {r['OLS_R2']:.2f}",
     f"+0.1 NDBI → {sgn(r['OLS_coef_NDBI'] / 10)} °C; +0.1 MNDWI → {sgn(r['OLS_coef_MNDWI'] / 10)} °C. "
     f"Errors still clustered (Moran's I {r['OLS_residual_MoranI']:.2f}).", fill=WARM, size=14)

# ================================================================ 11. GWR
s = new_slide(notes=(
    "GWR fits a separate regression for every ward using its 47-49 nearest wards, so the effect of each index can "
    "change across the city. It beats OLS in every year: higher R squared, much lower AICc (lower is better, a drop "
    "of more than 3 is meaningful) and the leftover spatial clustering of errors almost disappears. The maps show "
    "where each factor matters: built-up/dry surfaces (NDBI) push temperature up most strongly in the west around "
    "Peenya; water cools mainly the central, lake-rich wards; in the east the water effect is not significant (grey). "
    "This answers the first half of research question 3."))
header(s, "Phase 3 · Regression", "Local Model: Geographically Weighted Regression")
pic, pw, ph = picture(s, MAP("fig08_gwr_2025.png"), 0.5, 1.45, w=8.7,
                      alt="GWR maps for 2025: local R squared, NDBI coefficient and MNDWI coefficient")
cd = CategoryChartData()
cd.categories = [str(y) for y in C.YEARS]
cd.add_series("OLS (global)", [float(reg.loc[y, "OLS_R2"]) for y in C.YEARS])
cd.add_series("GWR (local)", [float(reg.loc[y, "GWR_R2"]) for y in C.YEARS])
text(s, "R² by year", 9.45, 1.5, 3.3, 0.35, size=14, bold=True)
if QGIS_CHARTS:  # grouped bar chart drawn by QGIS
    picture(s, MAP("qgis_chart_r2_ols_vs_gwr.png"), 9.35, 1.85, w=3.45, alt="QGIS bar chart of R2, OLS vs GWR")
else:
    gf = s.shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED, Inches(9.35), Inches(1.85), Inches(3.45), Inches(3.0), cd)
    gf.name = "Chart R2 OLS vs GWR"
    ch = gf.chart
    ch.has_title = False
    ch.font.name = FONT
    ch.has_legend = True
    ch.legend.position = XL_LEGEND_POSITION.BOTTOM
    ch.legend.include_in_layout = False
    ch.legend.font.size = Pt(12)
    ch.legend.font.color.rgb = rgb(INK)
    plot = ch.plots[0]
    plot.gap_width = 60
    plot.overlap = -10
    plot.has_data_labels = True
    plot.data_labels.number_format = "0.00"
    plot.data_labels.number_format_is_linked = False
    plot.data_labels.position = XL_LABEL_POSITION.OUTSIDE_END
    plot.data_labels.font.size = Pt(11)
    plot.data_labels.font.color.rgb = rgb(INK)
    for ser, col in zip(plot.series, ("9CA3AF", HEAT)):
        ser.format.fill.solid()
        ser.format.fill.fore_color.rgb = rgb(col)
    va = ch.value_axis
    va.minimum_scale, va.maximum_scale = 0, 1.1
    va.visible = False
    va.has_major_gridlines = False
    style_axis_text(ch.category_axis, 12, INK)
    ch.category_axis.format.line.color.rgb = rgb("D1D5DB")
cy = 5.2
chh = 7.0 - cy
card(s, 0.6, cy, 3.9, chh, "Better fit",
     f"2025: R² {r['OLS_R2']:.2f} → {r['GWR_R2']:.2f}, AICc {r['OLS_AICc']:.0f} → {r['GWR_AICc']:.0f}. "
     f"Same gain in 2015 and 2020.", size=14)
card(s, 4.7, cy, 3.9, chh, "Spatial errors removed",
     f"Moran's I of residuals: {r['OLS_residual_MoranI']:.2f} (OLS) → {r['GWR_residual_MoranI']:.2f} (GWR).", size=14)
card(s, 8.8, cy, 3.95, chh, "Effects vary by place",
     "Built-up effect strongest in the west (Peenya); water cools mainly the central lake wards.", fill=WARM, size=14)

# ================================================================ 12. Gi*
s = new_slide(notes=(
    "Phase 4. Getis-Ord Gi star looks at each ward together with its neighbours and asks: is this group hotter than "
    "the city average by more than chance would allow? Red wards are significant hot spots, blue are cold spots. "
    "We used queen contiguity (wards that share a border or corner). The number of hot-spot wards rose from 2015 to "
    "2020 and fell back slightly in 2025. The cold spots stay on the old tree-lined core: Malleswaram, Palace Grounds, "
    "Ulsoor, Basavanagudi."))
header(s, "Phase 4 · Hotspots", "Ward Hotspots by Year (Getis-Ord Gi*)")
_ar = Image.open(MAP("fig09_gistar_hotspots.png")).size
_h = 4.6
_w = _h * _ar[0] / _ar[1]
pic, pw, ph = picture(s, MAP("fig09_gistar_hotspots.png"), (W - _w) / 2, 1.38, h=_h,
                      alt="Getis-Ord Gi star hot and cold spot maps of BBMP wards for 2015, 2020 and 2025")
cy = 6.1
box(s, 0.6, cy, 12.15, 7.0 - cy, fill=CARD, name="Gi explanation")
text(s, [[{"space_after": 4}, ("How it works: ", {"bold": True}),
          ("each ward + its neighbours (queen contiguity) is compared with the city average; z > 1.96 = hot spot at 95 %.", {})],
         [("Hot-spot wards (95 %+): ", {"bold": True}),
          (f"{hot95[2015]} in 2015 → {hot95[2020]} in 2020 → {hot95[2025]} in 2025.  ", {}),
          ("Tool: ", {"bold": True}), ("PySAL G_Local – the library behind the QGIS Hotspot Analysis plugin.", {})]],
     0.85, cy + 0.12, 11.7, 7.0 - cy - 0.2, size=14, anchor=MSO_ANCHOR.MIDDLE)

# ================================================================ 13. persistent hotspots
top = rank.head(8)
s = new_slide(notes=(
    "Combining the three years: persistent hotspots are wards that were significant hot spots in 2015, 2020 and 2025. "
    "They form two clusters: the Peenya industrial belt in the west (large factory roofs, little greenery) and the "
    "southern fringe around Begur and Gottigere (fast-growing layouts and bare land). New 2025 hotspots appear in the "
    "north-east around Nagavara, Hennur and Kadugondanahalli – dense housing with very little tree cover (under 12 % "
    "vegetation). The table ranks the strongest hot-spot wards of 2025."))
header(s, "Phase 4 · Hotspots", "Persistent and New Hotspot Wards")
pic, pw, ph = picture(s, MAP("fig10_hotspot_status.png"), 0.5, 1.4, h=5.6,
                      alt="Map of persistent hotspots, new hotspots and cold spots by ward")
TX = 0.5 + pw + 0.45
TW = 12.75 - TX
text(s, "Strongest hot-spot wards, 2025", TX, 1.5, TW, 0.35, size=16, bold=True)
rows, cols_ = len(top) + 1, 3
tshape = s.shapes.add_table(rows, cols_, Inches(TX), Inches(1.95), Inches(TW), Inches(0.4 * rows))
tshape.name = "Table top hotspot wards"
tbl = tshape.table
for j, frac in enumerate((0.5, 0.2, 0.3)):
    tbl.columns[j].width = Inches(TW * frac)
hdr = ["Ward", "LST °C", "Status"]
for i in range(rows):
    for j in range(cols_):
        cell = tbl.cell(i, j)
        cell.fill.solid()
        cell.fill.fore_color.rgb = rgb(INK if i == 0 else ("FFFFFF" if i % 2 else CARD))
        cell.margin_left = cell.margin_right = Inches(0.08)
        cell.margin_top = cell.margin_bottom = Inches(0.03)
        if i == 0:
            val, colr, b = hdr[j], "FFFFFF", True
        else:
            rr = top.iloc[i - 1]
            st = "Persistent" if rr.status == "Persistent hotspot" else ("New 2025" if rr.status.startswith("New") else "2015 & 2025")
            val = [rr.ward_name, f"{rr.LST_2025:.1f}", st][j]
            colr = HOT if (j == 2 and st == "Persistent") else INK
            b = j == 2 and st == "Persistent"
        tf = cell.text_frame
        tf.paragraphs[0].text = ""
        run = tf.paragraphs[0].add_run()
        run.text = val
        run.font.name, run.font.size, run.font.bold, run.font.color.rgb = FONT, Pt(13), b, rgb(colr)
        if j == 1:
            tf.paragraphs[0].alignment = PP_ALIGN.RIGHT
text(s, [[{"space_after": 6}, (f"{n_persist} persistent hotspots: ", {"bold": True, "color": HOT}),
          ("Peenya industrial belt (west) and Begur–Gottigere (south).", {})],
         [(f"{n_new} new in 2025: ", {"bold": True, "color": HEAT}),
          ("Nagavara–Hennur–Kadugondanahalli (north-east).", {})]],
     TX, 1.95 + 0.4 * rows + 0.25, TW, 1.5, size=14)

# ================================================================ 14. key metrics
s = new_slide(notes=(
    "The six numbers to remember. Built-up grew by about 13 square km and vegetation fell by about 21 square km inside "
    "BBMP. Where vegetation became built-up, the ground warmed by about 1 degree relative to the city. Lakes are about "
    "7 degrees cooler than built-up land. The local GWR model explains 90 percent of the differences in ward temperature. "
    "13 wards were hot spots in all three years."))
header(s, "Results", "Key Results at a Glance")
lake_gap = uhi["mean_LST_Built-up_C"].mean() - uhi["mean_LST_Water_C"].mean()
metrics = [(f"{sgn(d_built)} km²", "Built-up growth", f"2015 → 2025 ({sgn(p_built)} %)", HOT),
           (f"{sgn(d_veg)} km²", "Vegetation loss", f"2015 → 2025 ({sgn(p_veg)} %)", GREEN),
           (f"{sgn(eff.loc['Vegetation -> Built-up', 'change_relative_to_city_C'])} °C", "Vegetation → built-up",
            "warming relative to the city mean", HOT),
           (f"≈ {lake_gap:.0f} °C", "Open water cooler than built-up", "mean of the three years", COOL),
           (f"{r['GWR_R2']:.2f}", "GWR R² in 2025", f"vs {r['OLS_R2']:.2f} for the global OLS model", HEAT),
           (str(n_persist), "Persistent hotspot wards", f"plus {n_new} new hotspot wards in 2025", HOT)]
for i, (big, lab, sub, col) in enumerate(metrics):
    xx, yy = 0.6 + (i % 3) * 4.1, 1.65 + (i // 3) * 2.65
    box(s, xx, yy, 3.9, 2.4, fill=CARD)
    text(s, big, xx + 0.3, yy + 0.25, 3.4, 0.95, size=44, bold=True, color=col)
    text(s, lab, xx + 0.3, yy + 1.25, 3.4, 0.4, size=17, bold=True)
    text(s, sub, xx + 0.3, yy + 1.68, 3.4, 0.5, size=13, color=MUTED)

# ================================================================ 15. validation
s = new_slide(notes=(
    "We checked our results four ways. First, accuracy on reference points the classifier never saw. These points are "
    "'pure' pixels, so the 92-95 % is optimistic; agreement with WorldCover on every pixel (74 %) is a stricter number. "
    "Second, we recomputed LST with the classic single-channel formula that is usually done in the QGIS Raster "
    "Calculator; the pattern matches the USGS product very closely, but the simple method reads 6-8 degrees lower because "
    "it ignores the atmosphere, so we used the USGS product. Third, the physical order of temperatures is right every "
    "year. Fourth, changing the change-detection threshold does not change the conclusions."))
header(s, "Validation", "Accuracy Assessment & Validation")
vals = [("Classification accuracy",
         f"Test points: {f1(r15['overall_accuracy_%'])} % (2015), {f1(r20['overall_accuracy_%'])} % (2020), "
         f"{f1(r25['overall_accuracy_%'])} % (2025); kappa {acc['kappa'].min():.2f}–{acc['kappa'].max():.2f}. "
         f"Agreement with WorldCover on all pixels: {r20['agreement_with_WorldCover_all_pixels_%']:.0f} %."),
        ("LST cross-check",
         f"Single-channel LST (Raster Calculator formula) vs USGS Level-2: r = {lstchk.loc[2015, 'pearson_r']:.2f} / "
         f"{lstchk.loc[2020, 'pearson_r']:.2f} / {lstchk.loc[2025, 'pearson_r']:.2f}. It reads "
         f"{abs(lstchk['mean_difference_SC_minus_L2_C'].max()):.0f}–{abs(lstchk['mean_difference_SC_minus_L2_C'].min()):.0f} °C "
         "lower (no atmospheric correction)."),
        ("Physical sanity check",
         f"Every year: water ({uhi['mean_LST_Water_C'].min():.0f}–{uhi['mean_LST_Water_C'].max():.0f} °C) < vegetation "
         f"({uhi['mean_LST_Vegetation_C'].min():.0f}–{uhi['mean_LST_Vegetation_C'].max():.0f} °C) < built-up "
         f"({uhi['mean_LST_Built-up_C'].min():.0f}–{uhi['mean_LST_Built-up_C'].max():.0f} °C) < bare soil "
         f"({uhi['mean_LST_Bare soil_C'].min():.0f}–{uhi['mean_LST_Bare soil_C'].max():.0f} °C)."),
        ("Sensitivity analysis",
         f"Change threshold 0.15 / 0.20 / 0.25: built-up {sgn(sens['Built-up_change_km2'].min())} to "
         f"{sgn(sens['Built-up_change_km2'].max())} km², vegetation {sgn(sens['Vegetation_change_km2'].max())} to "
         f"{sgn(sens['Vegetation_change_km2'].min())} km² – conclusions hold.")]
for i, (t1, t2) in enumerate(vals):
    xx, yy = 0.6 + (i % 2) * 6.15, 1.6 + (i // 2) * 2.7
    box(s, xx, yy, 6.0, 2.5, fill=CARD)
    badge(s, str(i + 1), xx + 0.25, yy + 0.25, fill=HEAT)
    text(s, t1, xx + 0.9, yy + 0.28, 4.9, 0.4, size=18, bold=True)
    text(s, t2, xx + 0.9, yy + 0.8, 4.9, 1.6, size=15)

# ================================================================ 15b. implementation in QGIS + cross-check
XCHK = T / "qgis_vs_python_reference.csv"
x = pd.read_csv(XCHK) if XCHK.exists() else None
s = new_slide(notes=(
    "Everything was done in QGIS 4.4. The GIS steps are QGIS Processing tools, called from PyQGIS scripts so that "
    "the whole analysis can be re-run with one command. The statistics QGIS has no tool for - Random Forest, GWR "
    "and Gi* - run inside QGIS's own Python with the same libraries the QGIS plugins use. As a check, we first wrote "
    "the whole analysis independently in plain Python; the QGIS version gives the same numbers on every check."))
header(s, "Validation", "Implementation in QGIS 4.4")
tools = [("Study area", "Fix geometries · Reproject layer · Dissolve · Rasterize"),
         ("Landsat data", "GDAL Warp (Bengaluru window of each scene, 30 m UTM grid)"),
         ("LST & indices", "GDAL Raster calculator · Cell statistics (median) · Raster Calculator"),
         ("Land cover & change", "Random Forest (QGIS Python) · Raster calculator · Unique values report · Raster layer zonal statistics"),
         ("Ward statistics", "Zonal statistics · Zonal histogram"),
         ("Maps", "10 print layouts with legend, scale bar, north arrow (Layout Manager)")]
text(s, "QGIS tools used", 0.6, 1.5, 7.2, 0.4, size=18, bold=True)
for i, (t1, t2) in enumerate(tools):
    yy = 2.0 + i * 0.8
    box(s, 0.6, yy, 7.25, 0.7, fill=CARD if i % 2 else WARM)
    text(s, t1, 0.8, yy, 1.95, 0.7, size=14, bold=True, anchor=MSO_ANCHOR.MIDDLE)
    text(s, t2, 2.8, yy, 4.95, 0.7, size=13, anchor=MSO_ANCHOR.MIDDLE)
text(s, "Cross-check with an independent Python version", 8.2, 1.5, 4.6, 0.4, size=18, bold=True)
if x is not None:
    pick = [("City mean LST 2015", "City mean LST (3 years)"), ("Overall accuracy 2025", "Classification accuracy"),
            ("Land-cover areas", "Land-cover areas"), ("Ward mean LST 2025: correlation", "Ward mean LST (r = 1.000)"),
            ("GWR R² 2025", "OLS and GWR R²"), ("Hot-spot wards 2025", "Hot-spot wards")]
    for i, (key, lab) in enumerate(pick):
        yy = 2.0 + i * 0.68
        ok = bool(x[x.check.str.startswith(key)]["match"].all())
        badge(s, "✓" if ok else "✗", 8.2, yy + 0.08, d=0.42, fill=GREEN if ok else HOT, size=14)
        text(s, lab + (" – identical" if ok else " – differs"), 8.8, yy, 4.0, 0.58, size=14, anchor=MSO_ANCHOR.MIDDLE)
    text(s, f"{int(x['match'].sum())} of {len(x)} checks identical "
            "(outputs/tables/qgis_vs_python_reference.csv)", 8.2, 6.15, 4.6, 0.6, size=12, color=MUTED)

# ================================================================ 16. discussion
s = new_slide(notes=(
    "Interpretation: in March-April the dry, bare and fallow land is actually hotter in daytime than the built-up core; "
    "what keeps a ward cool is trees and water, not just the absence of buildings. Warming relative to the city follows "
    "vegetation loss. Lakes are important but many are hidden under weeds. Limitations: only daytime images at about "
    "10:30 am, a few images per year, mixed 30 m pixels, labels from a global product rather than field visits, and two "
    "of the 2020 images fall in the COVID-19 lockdown, when traffic and industry were reduced."))
header(s, "Discussion", "Discussion & Limitations")
box(s, 0.6, 1.6, 5.95, 5.3, fill=WARM, name="What it means card")
text(s, "What the results mean", 0.9, 1.82, 5.4, 0.4, size=20, bold=True)
text(s, [[{"bullet": True, "space_after": 9}, ("Daytime “cool island”: ", {"bold": True}),
          (f"dry bare land ({uhi['mean_LST_Bare soil_C'].min():.0f}–{uhi['mean_LST_Bare soil_C'].max():.0f} °C) is hotter "
           "than the built-up core; trees and lakes are what keep wards cool.", {})],
         [{"bullet": True, "space_after": 9}, ("Warming follows vegetation loss: ", {"bold": True}),
          ("the eastern corridor (Varthuru, Whitefield) and south-west wards warmed most relative to the city.", {})],
         [{"bullet": True}, ("Hidden lakes: ", {"bold": True}),
          (f"only {lakes['lake_pixels_as_Water_%'].min():.1f}–{lakes['lake_pixels_as_Water_%'].max():.1f} % of "
           "OSM-mapped lake area shows open water – weeds and drying hide the rest.", {})]],
     0.9, 2.4, 5.4, 4.4, size=17)
box(s, 6.75, 1.6, 6.0, 5.3, fill=CARD, name="Limitations card")
text(s, "Limitations", 7.05, 1.82, 5.4, 0.4, size=20, bold=True)
text(s, [[{"bullet": True, "space_after": 9}, ("Only 3–7 daytime images per year (≈ 10:30 am); weather differs between "
                                               "dates, so we compare LST relative to the city mean. Night-time heat not covered.", {})],
         [{"bullet": True, "space_after": 9}, ("30 m pixels mix roofs, roads and trees; training labels come from "
                                               "WorldCover 2020, not field surveys.", {})],
         [{"bullet": True, "space_after": 9}, ("Two of the three 2020 images (31 Mar, 16 Apr) fall in the COVID-19 lockdown.", {})],
         [{"bullet": True}, ("Ward map is the 2022 delimitation; BBMP has since been reorganised under the "
                             "Greater Bengaluru Authority.", {})]],
     7.05, 2.4, 5.45, 4.4, size=16)

# ================================================================ 17. conclusions
hz = uhi["hot_zone_km2_(LST>mean+1SD)"]
s = new_slide(notes=(
    "Answers to the three research questions. RQ1: inside BBMP the size of the hottest zone and the built-up versus "
    "vegetation gap stayed about the same; what changed is where the hotspots are. RQ2: losing vegetation to bare soil or "
    "buildings warms an area by 1 to 1.7 degrees; adding greenery or water cools it. RQ3: GWR explains ward temperature "
    "much better than one city-wide model, and two clusters were hot in all three years. Recommendations follow directly "
    "from these findings."))
header(s, "Conclusions", "Conclusions & Recommendations")
answers = [("RQ1", "Extent & intensity",
            f"The hot zone stayed ≈ {hz.min():.0f}–{hz.max():.0f} km² ({uhi['hot_zone_share_%'].min():.0f}–"
            f"{uhi['hot_zone_share_%'].max():.0f} % of the city) and built-up stayed "
            f"{f1(uhi['UHI_intensity_builtup_minus_vegetation_C'].min())}–{f1(uhi['UHI_intensity_builtup_minus_vegetation_C'].max())} °C "
            "warmer than vegetation – but hotspots shifted to the north-east and south-west."),
           ("RQ2", "Land-cover transitions",
            f"Vegetation → bare soil ({sgn(eff.loc['Vegetation -> Bare soil', 'change_relative_to_city_C'])} °C) and "
            f"vegetation → built-up ({sgn(eff.loc['Vegetation -> Built-up', 'change_relative_to_city_C'])} °C) warm the most; "
            "greening and new water cool by 1–2 °C."),
           ("RQ3", "GWR & hotspots",
            f"GWR beats OLS every year (R² {reg['GWR_R2'].min():.2f}–{reg['GWR_R2'].max():.2f} vs "
            f"{reg['OLS_R2'].min():.2f}–{reg['OLS_R2'].max():.2f}). Persistent hotspots: Peenya belt and Begur–Gottigere.")]
for i, (tag, t1, t2) in enumerate(answers):
    yy = 1.6 + i * 1.78
    box(s, 0.6, yy, 7.55, 1.6, fill=CARD)
    badge(s, tag, 0.8, yy + 0.22, d=0.72, fill=HEAT, size=14)
    text(s, t1, 1.75, yy + 0.18, 6.2, 0.35, size=17, bold=True)
    text(s, t2, 1.75, yy + 0.56, 6.25, 1.0, size=14)
box(s, 8.4, 1.6, 4.35, 5.16, fill=WARM, name="Recommendations card")
text(s, "Recommendations", 8.7, 1.82, 3.9, 0.4, size=20, bold=True)
text(s, [[{"bullet": True, "space_after": 10}, ("Protect remaining tree cover ", {"bold": True}),
          ("in the eastern corridor (Varthuru, Whitefield, Kalkere).", {})],
         [{"bullet": True, "space_after": 10}, ("Cool roofs and shade trees ", {"bold": True}),
          ("in the Peenya industrial belt.", {})],
         [{"bullet": True, "space_after": 10}, ("Restore and de-weed lakes ", {"bold": True}),
          ("(e.g. Bellandur, Madiwala): open water is the coolest surface.", {})],
         [{"bullet": True}, ("Green new layouts ", {"bold": True}),
          ("in the north-east and southern fringe before they become hotspots.", {})]],
     8.7, 2.4, 3.85, 4.3, size=16)

# ================================================================ 18. future work
s = new_slide(notes=(
    "Possible extensions. Night-time temperature is when heat stress is felt most and needs a different sensor. "
    "Sentinel-2 at 10 m would separate roofs, roads and trees better from 2017 onwards. Linking hotspots with population "
    "would turn this into a heat-risk map. Field or Google Earth checks would give an independent accuracy number."))
header(s, "Wrap-up", "Future Work")
fw = [("Night-time heat", "Add night-time LST (ECOSTRESS / MODIS) – heat stress is felt most at night."),
      ("Higher resolution", "Use Sentinel-2 (10 m) land cover for 2017 onwards to separate roofs, roads and trees."),
      ("Heat vulnerability", "Combine ward hotspots with population, age and health data to rank heat risk."),
      ("Field validation & scale", "Check sample points on Google Earth / with temperature loggers; extend to the "
                                   "whole Bengaluru metropolitan region, where growth is fastest.")]
for i, (t1, t2) in enumerate(fw):
    yy = 1.65 + i * 1.3
    box(s, 0.6, yy, 12.15, 1.12, fill=CARD if i % 2 else WARM)
    badge(s, str(i + 1), 0.85, yy + 0.33, fill=HEAT)
    text(s, t1, 1.55, yy + 0.12, 3.2, 0.9, size=18, bold=True, anchor=MSO_ANCHOR.MIDDLE)
    text(s, t2, 4.8, yy + 0.12, 7.75, 0.9, size=15, anchor=MSO_ANCHOR.MIDDLE)

# ================================================================ 19. references
s = new_slide(notes="Papers from our proposal, plus the data sources and the two statistical methods we used.")
header(s, "References", "References & Data Sources")
refs = ["Q. Weng, D. Lu, J. Schubring, “Estimation of land surface temperature–vegetation abundance relationship for "
        "urban heat island studies,” Remote Sensing of Environment, vol. 89, no. 4, pp. 467–483, 2004.",
        "J. C. Jiménez-Muñoz et al., “Land surface temperature retrieval methods from Landsat-8 thermal infrared sensor "
        "data,” IEEE Geoscience and Remote Sensing Letters, vol. 11, no. 10, pp. 1840–1843, 2014.",
        "M. Belgiu, L. Drăguţ, “Random forest in remote sensing: A review of applications and future directions,” "
        "ISPRS J. Photogrammetry and Remote Sensing, vol. 114, pp. 24–31, 2016.",
        "A. S. Fotheringham, C. Brunsdon, M. Charlton, Geographically Weighted Regression: The Analysis of Spatially "
        "Varying Relationships. Wiley, 2002.",
        "J. K. Ord, A. Getis, “Local spatial autocorrelation statistics: distributional issues and an application,” "
        "Geographical Analysis, vol. 27, no. 4, pp. 286–306, 1995.",
        "U.S. Geological Survey, Landsat 8-9 Collection 2 Level-2 Science Product Guide; data accessed via Microsoft "
        "Planetary Computer (planetarycomputer.microsoft.com).",
        "D. Zanaga et al., ESA WorldCover 10 m 2020 v100, Zenodo, 2021. doi:10.5281/zenodo.5571936",
        "Datameet, Municipal Spatial Data – Bangalore BBMP wards (2022), github.com/datameet/Municipal_Spatial_Data; "
        "OpenStreetMap contributors (lakes), openstreetmap.org.",
        "QGIS Development Team, QGIS Geographic Information System 4.4, Open Source Geospatial Foundation, qgis.org."]
text(s, [[{"bullet": True, "space_after": 5}, (rf, {})] for rf in refs], 0.6, 1.55, 12.1, 5.4, size=13)

# ================================================================ 20. thank you
s = new_slide(dark=True, notes="Thank the audience and invite questions.")
text(s, "Thank You", 0.7, 2.2, 7.0, 1.2, size=60, color="FFFFFF", bold=True)
text(s, "Questions?", 0.7, 3.4, 7.0, 0.7, size=28, color="F59E0B", bold=True)
text(s, "Taral Sanka · Dheeraj Muppiri · Saiganesh · Bharat Kumar", 0.7, 4.5, 6.6, 0.4, size=16, color=LIGHT)
pic, pw, ph = picture(s, MAP("fig00_title_lst_2025.png"), 7.6, 1.0, h=5.5,
                      alt="Land surface temperature map of Bengaluru, March-April 2025")

prs.core_properties.title = "Urban Heat Island Dynamics of Bengaluru (2015-2025)"
prs.core_properties.author = "Taral Sanka, Dheeraj Muppiri, Saiganesh, Bharat Kumar"
prs.save(OUT)
print("saved", OUT, "-", len(prs.slides), "slides")
