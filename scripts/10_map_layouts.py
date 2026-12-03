"""Step 10 - Map figures as QGIS print layouts (Project > Layout Manager in the .qgz) exported to PNG.

Every map in the presentation is a QGIS print layout with title, legend, scale bar and north arrow
(Project > New Print Layout > Add Map / Legend / Scale Bar / North Arrow > Export as Image).
The two charts (scatter plots, LST cross-check) are drawn with matplotlib from QGIS's Python.
"""
import qgis_common as C  # first: starts QGIS

import geopandas as gpd  # noqa: E402
import matplotlib  # noqa: E402

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from qgis.core import (Qgis, QgsFillSymbol, QgsLayoutExporter, QgsLayoutItemLabel, QgsLayoutItemLegend,  # noqa: E402
                       QgsLayoutItemMap, QgsLayoutItemPicture, QgsLayoutItemScaleBar, QgsLayoutPoint, QgsLayoutSize,
                       QgsLegendRenderer, QgsLegendStyle, QgsMapLayerLegendUtils, QgsNullSymbolRenderer,
                       QgsPalLayerSettings, QgsPrintLayout,
                       QgsProject, QgsTextBufferSettings, QgsTextFormat, QgsVectorLayer,
                       QgsVectorLayerSimpleLabeling)
from qgis.PyQt.QtCore import Qt  # noqa: E402
from qgis.PyQt.QtGui import QColor, QFont  # noqa: E402

QGZ = C.QOUT / "UHI_Bengaluru.qgz"
STY = C.QOUT / "styles"
MM = Qgis.LayoutUnit.Millimeters
INK, MUTED, DARK = "#1f2937", "#6b7280", "#111827"
DPI = 200

proj = QgsProject.instance()
proj.read(str(QGZ))
L = lambda name: proj.mapLayersByName(name)[0]  # noqa: E731
EXTENT = L("BBMP boundary").extent()
EXTENT.grow(800)
STYLE = QgsLegendStyle.Style if hasattr(QgsLegendStyle, "Style") else QgsLegendStyle


# ------------------------------------------------------------------ helpers
def helper_layer(layer, name, style):
    """Extra copy of a layer with another style, kept in a hidden 'Layout helpers' group."""
    found = proj.mapLayersByName(name)
    if found:
        return found[0]
    lyr = QgsVectorLayer(f"{C.GPKG}|layername={layer}", name, "ogr")
    lyr.loadNamedStyle(str(STY / style))
    grp = proj.layerTreeRoot().findGroup("Layout helpers") or proj.layerTreeRoot().addGroup("Layout helpers")
    proj.addMapLayer(lyr, False)
    grp.addLayer(lyr).setItemVisibilityChecked(False)
    return lyr


def fmt(size, bold=False, color=INK):
    f = QgsTextFormat()
    font = QFont("Arial")
    font.setBold(bold)
    f.setFont(font)
    f.setSize(size)
    f.setColor(QColor(color))
    return f


def new_layout(name, w, h, bg=None):
    mgr = proj.layoutManager()
    old = mgr.layoutByName(name)
    if old:
        mgr.removeLayout(old)
    lay = QgsPrintLayout(proj)
    lay.initializeDefaults()
    lay.setName(name)
    lay.pageCollection().page(0).setPageSize(QgsLayoutSize(w, h, MM))
    if bg:
        lay.pageCollection().setPageStyleSymbol(QgsFillSymbol.createSimple({"color": bg, "outline_style": "no"}))
    mgr.addLayout(lay)
    return lay


def place(item, x, y, w=None, h=None):
    item.attemptMove(QgsLayoutPoint(x, y, MM))
    if w is not None:
        item.attemptResize(QgsLayoutSize(w, h, MM))


def add_map(lay, x, y, w, h, layers):
    mp = QgsLayoutItemMap(lay)
    lay.addLayoutItem(mp)
    place(mp, x, y, w, h)
    mp.setLayers(layers)  # first = drawn on top
    mp.setKeepLayerSet(True)
    mp.setFrameEnabled(False)
    mp.setBackgroundEnabled(False)
    mp.zoomToExtent(EXTENT)
    return mp


def add_label(lay, text, x, y, w, h, size=12, bold=True, color=INK, align=Qt.AlignmentFlag.AlignHCenter):
    lb = QgsLayoutItemLabel(lay)
    lb.setText(text)
    lb.setTextFormat(fmt(size, bold, color))
    lb.setHAlign(align)
    lb.setVAlign(Qt.AlignmentFlag.AlignVCenter)
    lb.setBackgroundEnabled(False)
    lay.addLayoutItem(lb)
    place(lb, x, y, w, h)
    return lb


def add_north(lay, x, y, w=7, h=11):
    pic = QgsLayoutItemPicture(lay)
    pic.setPicturePath(":/images/north_arrows/layout_default_north_arrow.svg")
    pic.setBackgroundEnabled(False)
    lay.addLayoutItem(pic)
    place(pic, x, y, w, h)


def add_scalebar(lay, mp, x, y, size=8):
    sb = QgsLayoutItemScaleBar(lay)
    sb.setStyle("Single Box")
    sb.setLinkedMap(mp)
    sb.setUnits(Qgis.DistanceUnit.Kilometers)
    sb.setUnitLabel("km")
    sb.setUnitsPerSegment(5)
    sb.setNumberOfSegments(2)
    sb.setNumberOfSegmentsLeft(0)
    sb.setHeight(1.8)
    sb.setTextFormat(fmt(size))
    sb.setBackgroundEnabled(False)
    lay.addLayoutItem(sb)
    sb.update()
    place(sb, x, y)


def add_legend(lay, mp, entries, x, y, title="", size=9, cols=1, symbol_h=4):
    """entries: list of (layer, hide_layer_title). The automatic "Band 1 (...)" line of rasters is removed."""
    lg = QgsLayoutItemLegend(lay)
    lay.addLayoutItem(lg)
    lg.setLinkedMap(mp)
    try:
        lg.setSyncMode(Qgis.LegendSyncMode.Manual)
    except AttributeError:
        lg.setAutoUpdateModel(False)
    root = lg.model().rootGroup()
    root.clear()
    for lyr, hide in entries:
        node = root.addLayer(lyr)
        if hide:
            QgsLegendRenderer.setNodeLegendStyle(node, STYLE.Hidden)
        items = lg.model().layerLegendNodes(node)
        keep = [i for i, n in enumerate(items)
                if not str(n.data(Qt.ItemDataRole.DisplayRole) or "").startswith("Band ")]
        if len(keep) < len(items):
            QgsMapLayerLegendUtils.setLegendNodeOrder(node, keep)
            lg.model().refreshLayerLegend(node)
    lg.setTitle(title)
    lg.setColumnCount(cols)
    lg.setSplitLayer(True)
    lg.setBackgroundEnabled(False)
    for st, sz, bold in ((STYLE.Title, size + 1, True), (STYLE.Group, size, True), (STYLE.Subgroup, size, False),
                         (STYLE.SymbolLabel, size, False)):
        s = lg.style(st)
        s.setTextFormat(fmt(sz, bold))
        lg.setStyle(st, s)
    lg.setSymbolWidth(6)
    lg.setSymbolHeight(symbol_h)
    place(lg, x, y)
    lg.adjustBoxSize()
    lg.refresh()
    return lg


def export(lay, name):
    s = QgsLayoutExporter.ImageExportSettings()
    s.dpi = DPI
    res = QgsLayoutExporter(lay).exportToImage(str(C.MAPS / name), s)
    print(("saved " if res == QgsLayoutExporter.ExportResult.Success else f"FAILED ({res}) ") + name)


# ------------------------------------------------------------------ layouts
def title_map(wards_white, boundary_white):
    lay = new_layout("Fig 0 - Title LST 2025", 160, 156, bg=DARK)
    add_map(lay, 2, 2, 156, 152, [boundary_white, L("LST 2025 (°C)")])
    export(lay, "fig00_title_lst_2025.png")


def study_area(wards_white):
    lay = new_layout("Fig 1 - Study area", 170, 166)
    mp = add_map(lay, 1, 1, 168, 164, [L("BBMP boundary"), wards_white, L("False colour 2025 (SWIR1-NIR-Red)")])
    add_north(lay, 154, 6)
    add_scalebar(lay, mp, 118, 152)
    export(lay, "fig01_study_area_fcc_2025.png")


def lst_maps(uhi):
    lay = new_layout("Fig 2 - LST 2015-2025", 330, 108)
    for i, y in enumerate(C.YEARS):
        x = 2 + i * 96
        add_label(lay, f"{y}  (city mean {uhi.loc[y, 'city_mean_LST_C']:.1f} °C)", x, 1, 94, 8, size=15)
        mp = add_map(lay, x, 10, 94, 96, [L("BBMP boundary"), L(f"LST {y} (°C)")])
        if i == 0:
            add_north(lay, x + 82, 12)
            add_scalebar(lay, mp, x + 58, 99)
    add_legend(lay, mp, [(L("LST 2025 (°C)"), True)], 297, 22, title="LST (°C)", size=13, symbol_h=55)
    export(lay, "fig02_lst_2015_2020_2025.png")


def indices():
    lay = new_layout("Fig 3 - Indices 2025", 330, 112)
    for i, (k, title) in enumerate([("NDVI", "NDVI (vegetation)"), ("NDBI", "NDBI (built-up / dry)"),
                                    ("MNDWI", "MNDWI (water)")]):
        x = 2 + i * 110
        add_label(lay, f"{title} – 2025", x, 1, 88, 8, size=15)
        mp = add_map(lay, x, 10, 88, 100, [L("BBMP boundary"), L(f"{k} 2025")])
        add_legend(lay, mp, [(L(f"{k} 2025"), True)], x + 89, 30, size=12, symbol_h=45)
        if i == 0:
            add_north(lay, x + 76, 12)
            add_scalebar(lay, mp, x + 52, 103)
    export(lay, "fig03_indices_2025.png")


def landcover(areas):
    lay = new_layout("Fig 4 - Land cover 2015-2025", 330, 131)
    for i, y in enumerate(C.YEARS):
        x = 2 + i * 109
        b = areas.loc[(y, "Built-up")]
        v = areas.loc[(y, "Vegetation")]
        add_label(lay, f"{y}\nbuilt-up {b:.0f} · vegetation {v:.0f} km²", x, 1, 106, 13, size=14)
        mp = add_map(lay, x, 15, 106, 100, [L("BBMP boundary"), L(f"Land cover {y}")])
        if i == 0:
            add_north(lay, x + 92, 17)
            add_scalebar(lay, mp, x + 68, 108)
    add_legend(lay, mp, [(L("Land cover 2025"), True)], 90, 118, size=14, cols=4)
    export(lay, "fig04_landcover_2015_2020_2025.png")


def change(legend_df):
    lay = new_layout("Fig 5 - Change 2015-2025", 250, 158)
    lyr = L("Change 2015-2025")
    r = lyr.renderer()
    for _, row in legend_df.iterrows():
        r.setLabel(int(row["code"]), f"{row['change'].replace('->', '→')} ({row['area_km2']:.1f} km²)")
    mp = add_map(lay, 2, 2, 150, 154, [L("BBMP boundary"), L("BBMP wards (243)"), lyr])
    add_north(lay, 140, 6)
    add_scalebar(lay, mp, 114, 146)
    add_legend(lay, mp, [(lyr, True)], 155, 10, title="Change 2015 → 2025", size=13)
    export(lay, "fig05_change_2015_2025.png")


def ward_warming():
    lay = new_layout("Fig 6 - Ward warming", 150, 172)
    lyr = L("Ward warming 2015-2025 (vs city)")
    mp = add_map(lay, 2, 2, 146, 136, [L("BBMP boundary"), lyr])
    add_north(lay, 136, 4)
    add_scalebar(lay, mp, 100, 128)
    add_legend(lay, mp, [(lyr, True)], 4, 139, title="Ward LST change vs city mean, 2015 → 2025 (°C)",
               size=13, cols=3)
    export(lay, "fig06_ward_warming_2015_2025.png")


def gwr():
    lay = new_layout("Fig 8 - GWR 2025", 330, 138)
    panels = [("Local R² (fit of the model)", "GWR local R²", None),
              ("NDBI effect (°C per unit NDBI)", "GWR NDBI effect", "NDBI effect not significant"),
              ("MNDWI effect (°C per unit MNDWI)", "GWR MNDWI effect", "MNDWI effect not significant")]
    for i, (title, name, ns) in enumerate(panels):
        x = 2 + i * 110
        add_label(lay, title, x, 1, 106, 8, size=15)
        layers = [L("BBMP boundary")] + ([L(ns)] if ns else []) + [L(name)]
        mp = add_map(lay, x, 10, 106, 86, layers)
        ents = [(L(name), True)] + ([(L(ns), False)] if ns and L(ns).featureCount() > 0 else [])
        add_legend(lay, mp, ents, x + 6, 98, size=12, cols=2)
        if i == 0:
            add_north(lay, x + 94, 12)
            add_scalebar(lay, mp, x + 70, 89)
    export(lay, "fig08_gwr_2025.png")


def gistar(hot):
    lay = new_layout("Fig 9 - Gi* hotspots by year", 330, 132)
    for i, y in enumerate(C.YEARS):
        x = 2 + i * 109
        n = int(hot[f"Gi_class_{y}"].isin(["Hot spot (95%)", "Hot spot (99%)"]).sum())
        add_label(lay, f"{y}\n{n} hot-spot wards (95 %+)", x, 1, 106, 13, size=14)
        mp = add_map(lay, x, 15, 106, 98, [L("BBMP boundary"), L(f"Gi* {y}")])
        if i == 0:
            add_north(lay, x + 92, 17)
            add_scalebar(lay, mp, x + 68, 106)
    add_legend(lay, mp, [(L("Gi* 2025"), True)], 55, 114, size=13, cols=4)
    export(lay, "fig09_gistar_hotspots.png")


def hotspot_status():
    lab = L("Cluster labels")
    s = QgsPalLayerSettings()
    s.fieldName = "name"
    try:
        s.placement = Qgis.LabelPlacement.OverPoint
    except AttributeError:
        s.placement = QgsPalLayerSettings.OverPoint
    tf = fmt(11, True)
    buf = QgsTextBufferSettings()
    buf.setEnabled(True)
    buf.setSize(1.2)
    buf.setColor(QColor("white"))
    tf.setBuffer(buf)
    s.setFormat(tf)
    lab.setLabeling(QgsVectorLayerSimpleLabeling(s))
    lab.setLabelsEnabled(True)
    lab.setRenderer(QgsNullSymbolRenderer())
    lay = new_layout("Fig 10 - Hotspot status", 170, 172)
    status = L("Hotspot status 2015-2025")
    mp = add_map(lay, 2, 2, 166, 134, [lab, L("BBMP boundary"), status])
    add_north(lay, 156, 4)
    add_scalebar(lay, mp, 118, 128)
    add_legend(lay, mp, [(status, True)], 6, 137, title="Wards (Gi*, 95 % confidence)", size=13, cols=2)
    export(lay, "fig10_hotspot_status.png")


# ------------------------------------------------------------------ charts (matplotlib)
def charts():
    plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 12, "savefig.facecolor": "white"})
    wards = gpd.read_file(C.GPKG, layer="ward_stats")
    fig, axes = plt.subplots(1, 3, figsize=(12, 3.8), constrained_layout=True)
    for ax, k in zip(axes, ("NDVI", "NDBI", "MNDWI")):
        x, y = wards[f"{k}_2025"], wards["LST_2025"]
        ax.scatter(x, y, s=14, color="#6b7280", alpha=0.6, edgecolor="none")
        m, b = np.polyfit(x, y, 1)
        xs = np.linspace(x.min(), x.max(), 50)
        ax.plot(xs, m * xs + b, color="#c2410c", lw=2)
        ax.set_title(f"{k}   r = {np.corrcoef(x, y)[0, 1]:+.2f}", color=INK, fontsize=16, fontweight="bold")
        ax.set_xlabel(f"Ward mean {k} (2025)", color=MUTED, fontsize=14)
        ax.tick_params(labelsize=12)
        ax.grid(color="#e5e7eb", lw=0.6)
        ax.set_axisbelow(True)
        for sp in ("top", "right"):
            ax.spines[sp].set_visible(False)
    axes[0].set_ylabel("Ward mean LST 2025 (°C)", color=MUTED, fontsize=14)
    fig.savefig(C.MAPS / "fig07_scatter_indices_vs_lst_2025.png", dpi=DPI, bbox_inches="tight", pad_inches=0.08)
    plt.close(fig)
    print("saved fig07_scatter_indices_vs_lst_2025.png")

    a, b = C.read(C.PROC / "2025" / "lst.tif"), C.read(C.PROC / "2025" / "lst_sc.tif")
    m = np.isfinite(a) & np.isfinite(b)
    fig, ax = plt.subplots(figsize=(4.6, 4.2), constrained_layout=True)
    ax.hexbin(a[m], b[m], gridsize=70, cmap="Greys", mincnt=5, bins="log")
    lo, hi = np.percentile(a[m], [0.5, 99.5])
    ax.plot([lo, hi], [lo, hi], color=MUTED, lw=1, ls="--", label="1 : 1 line")
    k, c = np.polyfit(a[m], b[m], 1)
    ax.plot([lo, hi], [k * lo + c, k * hi + c], color="#c2410c", lw=2, label="fitted line")
    ax.set_title(f"2025:  r = {np.corrcoef(a[m], b[m])[0, 1]:.2f}", color=INK, fontweight="bold")
    ax.set_xlabel("USGS Level-2 surface temperature (°C)", color=MUTED)
    ax.set_ylabel("Single-channel LST, Raster calculator (°C)", color=MUTED)
    ax.legend(frameon=False, fontsize=9, loc="upper left")
    for sp in ("top", "right"):
        ax.spines[sp].set_visible(False)
    fig.savefig(C.MAPS / "fig11_lst_crosscheck_2025.png", dpi=DPI, bbox_inches="tight", pad_inches=0.08)
    plt.close(fig)
    print("saved fig11_lst_crosscheck_2025.png")


def main():
    uhi = pd.read_csv(C.TABLES / "uhi_intensity_by_year.csv").set_index("year")
    areas = pd.read_csv(C.TABLES / "landcover_area.csv").set_index(["year", "class"])["area_km2"]
    hot = gpd.read_file(C.GPKG, layer="hotspots_gistar")
    wards_white = helper_layer("ward_stats", "Wards (white outline)", "wards_outline_white.qml")
    boundary_white = helper_layer("bbmp_boundary", "BBMP boundary (white outline)", "boundary_outline_white.qml")
    title_map(wards_white, boundary_white)
    study_area(wards_white)
    lst_maps(uhi)
    indices()
    landcover(areas)
    change(pd.read_csv(C.TABLES / "change_map_legend.csv"))
    ward_warming()
    gwr()
    gistar(hot)
    hotspot_status()
    charts()
    print("project saved with layouts:", proj.write(str(QGZ)), "-", len(proj.layoutManager().layouts()), "layouts")


if __name__ == "__main__":
    main()
