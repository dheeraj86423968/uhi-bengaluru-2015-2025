"""Step 9 - Map figures for the report / presentation (PNG, 200 dpi) -> outputs/maps/

QGIS equivalent: Project > New Print Layout (map, legend, scale bar, north arrow) > Export as Image.
All layers are also in outputs/qgis/ so the same maps can be rebuilt in QGIS.
"""
import geopandas as gpd
import matplotlib
import matplotlib.pyplot as plt
import matplotlib.patheffects as pe
import numpy as np
import pandas as pd
import rasterio
from matplotlib.colors import ListedColormap, TwoSlopeNorm
from matplotlib.patches import Patch

import config as C

matplotlib.use("Agg")
plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 12, "axes.titlesize": 15,
                     "axes.titleweight": "bold", "savefig.facecolor": "white"})
INK, MUTED = "#1f2937", "#6b7280"
DPI = 200

wards = gpd.read_file(C.QGIS_OUT / "uhi_bengaluru.gpkg", layer="ward_stats")
outline = wards.dissolve()
hot = gpd.read_file(C.QGIS_OUT / "uhi_bengaluru.gpkg", layer="hotspots_gistar")
XMIN, YMIN, XMAX, YMAX = outline.total_bounds
PAD = 800


def read(path, band=1):
    with rasterio.open(path) as src:
        a = src.read(band).astype("float32")
        if src.nodata is not None and not np.isnan(src.nodata):
            a[a == src.nodata] = np.nan
        b = src.bounds
        return a, (b.left, b.right, b.bottom, b.top)


def frame(ax, wards_lw=0.15, ward_color="#4b5563", north=True, scale=True):
    wards.boundary.plot(ax=ax, lw=wards_lw, color=ward_color, alpha=0.6)
    outline.boundary.plot(ax=ax, lw=0.9, color=INK)
    ax.set_xlim(XMIN - PAD, XMAX + PAD)
    ax.set_ylim(YMIN - PAD, YMAX + PAD)
    ax.set_aspect("equal")
    ax.set_xticks([]); ax.set_yticks([])
    for s in ax.spines.values():
        s.set_visible(False)
    if north:
        ax.annotate("N", xy=(0.94, 0.97), xytext=(0.94, 0.86), xycoords="axes fraction",
                    ha="center", va="center", fontsize=9, fontweight="bold", color=INK,
                    arrowprops=dict(facecolor=INK, edgecolor=INK, width=2.5, headwidth=8, headlength=7))
    if scale:  # 10 km scale bar in the empty south-east corner of the map
        x0, y0 = XMAX - 10600, YMIN + 900
        ax.plot([x0, x0 + 10000], [y0, y0], color=INK, lw=3, solid_capstyle="butt")
        ax.plot([x0 + 5000, x0 + 10000], [y0, y0], color="white", lw=1.6, solid_capstyle="butt")
        for dx, t in ((0, "0"), (5000, "5"), (10000, "10 km")):
            ax.text(x0 + dx, y0 - 600, t, ha="center", va="top", fontsize=7, color=INK)
    ax.set_xlabel("")
    ax.set_ylabel("")


def save(fig, name):
    fig.savefig(C.MAPS / name, dpi=DPI, bbox_inches="tight", pad_inches=0.08)
    plt.close(fig)
    print("saved", name)


def study_area():
    refl, ext = read(C.PROC / "2025" / "reflectance.tif", 4)
    nir, _ = read(C.PROC / "2025" / "reflectance.tif", 3)
    red, _ = read(C.PROC / "2025" / "reflectance.tif", 2)
    rgb = []
    for b in (refl, nir, red):  # SWIR1-NIR-Red false colour: vegetation green, built-up purple/pink
        lo, hi = np.nanpercentile(b, [2, 98])
        rgb.append(np.clip((b - lo) / (hi - lo), 0, 1))
    rgb = np.dstack(rgb)
    alpha = np.isfinite(refl).astype(float)
    rgb = np.dstack([np.nan_to_num(rgb), alpha])
    fig, ax = plt.subplots(figsize=(6.2, 6.2))
    ax.imshow(rgb, extent=ext)
    frame(ax, wards_lw=0.25, ward_color="white")
    save(fig, "fig01_study_area_fcc_2025.png")


def lst_maps():
    arrs = {y: read(C.PROC / str(y) / "lst.tif") for y in C.YEARS}
    allv = np.concatenate([a[0][np.isfinite(a[0])] for a in arrs.values()])
    vmin, vmax = np.percentile(allv, [2, 98])
    fig, axes = plt.subplots(1, 3, figsize=(13, 4.9), constrained_layout=True)
    for ax, y in zip(axes, C.YEARS):
        a, ext = arrs[y]
        im = ax.imshow(a, extent=ext, cmap="YlOrRd", vmin=vmin, vmax=vmax)
        frame(ax, north=(y == C.YEARS[0]), scale=(y == C.YEARS[0]))
        ax.set_title(f"{y}  (city mean {np.nanmean(a):.1f} °C)", color=INK, fontsize=16)
    cb = fig.colorbar(im, ax=axes, shrink=0.8, pad=0.01, extend="both")
    cb.set_label("Land surface temperature (°C)", color=INK, fontsize=14)
    cb.outline.set_visible(False)
    save(fig, "fig02_lst_2015_2020_2025.png")


def indices_2025():
    fig, axes = plt.subplots(1, 3, figsize=(13, 4.9), constrained_layout=True)
    for ax, (k, title, cmap, lim) in zip(axes, [("ndvi", "NDVI (vegetation)", "YlGn", (0, 0.7)),
                                                ("ndbi", "NDBI (built-up / dry surface)", "OrRd", (-0.25, 0.2)),
                                                ("mndwi", "MNDWI (water)", "Blues", (-0.6, 0.3))]):
        a, ext = read(C.PROC / "2025" / f"{k}.tif")
        im = ax.imshow(a, extent=ext, cmap=cmap, vmin=lim[0], vmax=lim[1])
        frame(ax, north=(k == "ndvi"), scale=(k == "ndvi"))
        ax.set_title(title + " – 2025", color=INK)
        cb = fig.colorbar(im, ax=ax, shrink=0.75, pad=0.01, orientation="horizontal")
        cb.outline.set_visible(False)
    save(fig, "fig03_indices_2025.png")


def landcover_maps():
    cmap = ListedColormap(["white"] + [C.CLASS_COLORS[c] for c in C.CLASSES])
    areas = pd.read_csv(C.TABLES / "landcover_area.csv")
    fig, axes = plt.subplots(1, 3, figsize=(13, 5.1), constrained_layout=True)
    for ax, y in zip(axes, C.YEARS):
        a, ext = read(C.PROC / str(y) / "landcover.tif")
        a = np.nan_to_num(a, nan=0)
        ax.imshow(np.ma.masked_equal(a, 0), extent=ext, cmap=cmap, vmin=0, vmax=4, interpolation="nearest")
        frame(ax, wards_lw=0.1, north=(y == C.YEARS[0]), scale=(y == C.YEARS[0]))
        b = areas[(areas.year == y) & (areas["class"] == "Built-up")].area_km2.iloc[0]
        v = areas[(areas.year == y) & (areas["class"] == "Vegetation")].area_km2.iloc[0]
        ax.set_title(f"{y}\nbuilt-up {b:.0f} · vegetation {v:.0f} km²", color=INK, fontsize=14)
    handles = [Patch(color=C.CLASS_COLORS[c], label=n) for c, n in C.CLASSES.items()]
    fig.legend(handles=handles, loc="lower center", ncol=4, frameon=False, fontsize=15,
               bbox_to_anchor=(0.5, -0.06))
    save(fig, "fig04_landcover_2015_2020_2025.png")


def change_map():
    import importlib
    codes = importlib.import_module("04_change_detection").CHANGE_CODES
    legend = pd.read_csv(C.TABLES / "change_map_legend.csv")
    a, ext = read(C.PROC / "change_2015_2025.tif")
    colors = [codes[k][1] for k in range(7)]
    fig, ax = plt.subplots(figsize=(6.6, 6.2))
    ax.imshow(np.ma.masked_invalid(a), extent=ext, cmap=ListedColormap(colors), vmin=-0.5, vmax=6.5,
              interpolation="nearest")
    frame(ax, wards_lw=0.1)
    handles = [Patch(color=codes[k][1], label=f"{codes[k][0].replace('->', '→')} ({legend.area_km2[k]:.1f} km²)")
               for k in (1, 2, 3, 4, 5, 6, 0)]
    ax.legend(handles=handles, loc="upper left", bbox_to_anchor=(1.0, 0.98), frameon=False, fontsize=11.5)
    save(fig, "fig05_change_2015_2025.png")


def ward_anomaly_change():
    fig, ax = plt.subplots(figsize=(6.6, 6.2))
    lim = np.ceil(np.abs(wards["LSTanom_change_15_25"]).max() * 2) / 2
    wards.plot(column="LSTanom_change_15_25", ax=ax, cmap="RdBu_r", norm=TwoSlopeNorm(0, -lim, lim),
               edgecolor="white", linewidth=0.2, legend=True,
               legend_kwds={"label": "Change in ward LST relative to city mean, 2015→2025 (°C)",
                            "shrink": 0.7, "orientation": "horizontal", "pad": 0.02})
    frame(ax, wards_lw=0)
    save(fig, "fig06_ward_warming_2015_2025.png")


def scatter():
    fig, axes = plt.subplots(1, 3, figsize=(12, 3.8), constrained_layout=True)
    for ax, k in zip(axes, ("NDVI", "NDBI", "MNDWI")):
        x, y = wards[f"{k}_2025"], wards["LST_2025"]
        ax.scatter(x, y, s=14, color="#6b7280", alpha=0.6, edgecolor="none")
        m, b = np.polyfit(x, y, 1)
        xs = np.linspace(x.min(), x.max(), 50)
        ax.plot(xs, m * xs + b, color="#c2410c", lw=2)
        r = np.corrcoef(x, y)[0, 1]
        ax.set_title(f"{k}   r = {r:+.2f}", color=INK, fontsize=16)
        ax.set_xlabel(f"Ward mean {k} (2025)", color=MUTED, fontsize=14)
        ax.tick_params(labelsize=12)
        ax.grid(color="#e5e7eb", lw=0.6); ax.set_axisbelow(True)
        for s in ("top", "right"):
            ax.spines[s].set_visible(False)
    axes[0].set_ylabel("Ward mean LST 2025 (°C)", color=MUTED, fontsize=14)
    save(fig, "fig07_scatter_indices_vs_lst_2025.png")


def gwr_maps():
    g = gpd.read_file(C.QGIS_OUT / "uhi_bengaluru.gpkg", layer="gwr_2025")
    fig, axes = plt.subplots(1, 3, figsize=(13, 5.0), constrained_layout=True)
    specs = [("local_R2", "Local R² (fit of the model)", "Purples", None),
             ("coef_NDBI", "NDBI effect (°C per unit NDBI)", "Oranges", "sig_NDBI"),
             ("coef_MNDWI", "MNDWI effect (°C per unit MNDWI)", "Blues_r", "sig_MNDWI")]
    for ax, (col, title, cmap, sig) in zip(axes, specs):
        g.plot(column=col, ax=ax, cmap=cmap, edgecolor="white", linewidth=0.15, legend=True,
               legend_kwds={"shrink": 0.7, "orientation": "horizontal", "pad": 0.02})
        if sig:
            g[g[sig] == 0].plot(ax=ax, color="#e5e7eb", edgecolor="white", linewidth=0.15)
        frame(ax, wards_lw=0, north=(col == "local_R2"), scale=(col == "local_R2"))
        ax.set_title(title, color=INK, fontsize=15)
    fig.text(0.5, -0.04, "Grey wards: coefficient not statistically significant (corrected t-test).",
             ha="center", color=MUTED, fontsize=14)
    save(fig, "fig08_gwr_2025.png")


HOT_CLASSES = [("Hot spot (99%)", "#b2182b"), ("Hot spot (95%)", "#ef8a62"), ("Hot spot (90%)", "#fddbc7"),
               ("Not significant", "#f3f4f6"), ("Cold spot (90%)", "#d1e5f0"), ("Cold spot (95%)", "#67a9cf"),
               ("Cold spot (99%)", "#2166ac")]


def hotspot_maps():
    colors = dict(HOT_CLASSES)
    fig, axes = plt.subplots(1, 3, figsize=(13, 5.1), constrained_layout=True)
    for ax, y in zip(axes, C.YEARS):
        hot.plot(ax=ax, color=hot[f"Gi_class_{y}"].map(colors), edgecolor="#9ca3af", linewidth=0.15)
        frame(ax, wards_lw=0, north=(y == C.YEARS[0]), scale=(y == C.YEARS[0]))
        n = hot[f"Gi_class_{y}"].isin(["Hot spot (95%)", "Hot spot (99%)"]).sum()
        ax.set_title(f"{y}\n{n} hot-spot wards (95%+)", color=INK, fontsize=16)
    fig.legend(handles=[Patch(facecolor=c, edgecolor="#9ca3af", label=l) for l, c in HOT_CLASSES],
               loc="lower center", ncol=4, frameon=False, fontsize=14, bbox_to_anchor=(0.5, -0.13))
    save(fig, "fig09_gistar_hotspots.png")


STATUS = [("Persistent hotspot", "#b2182b"), ("Hotspot 2015 & 2025", "#d6604d"),
          ("New hotspot (2025)", "#f4a582"), ("Not significant", "#f3f4f6"),
          ("Cold spot (2025)", "#92c5de"), ("Persistent cold spot", "#2166ac")]


def hotspot_status():
    colors = dict(STATUS)
    fig, ax = plt.subplots(figsize=(6.6, 6.2))
    hot.plot(ax=ax, color=hot["status"].map(colors), edgecolor="#9ca3af", linewidth=0.2)
    frame(ax, wards_lw=0)
    from pyproj import Transformer
    to_utm = Transformer.from_crs("EPSG:4326", C.CRS, always_xy=True)
    labels = [("Peenya\nindustrial belt", 77.503, 13.008), ("Begur–Gottigere", 77.605, 12.866),
              ("Nagavara–\nHennur", 77.640, 13.045), ("Malleswaram–\nPalace Grounds", 77.565, 13.022),
              ("Ulsoor–\nDomlur", 77.648, 12.962), ("Basavanagudi", 77.566, 12.934)]
    for text, lon, lat in labels:
        x, y = to_utm.transform(lon, lat)
        ax.text(x, y, text, ha="center", va="center", fontsize=9.5, fontweight="bold", color=INK,
                path_effects=[pe.withStroke(linewidth=2.5, foreground="white")])
    counts = hot["status"].value_counts()
    ax.legend(handles=[Patch(facecolor=c, edgecolor="#9ca3af", label=f"{l} ({counts.get(l, 0)})") for l, c in STATUS],
              loc="upper center", bbox_to_anchor=(0.5, 0.0), ncol=2, frameon=False, fontsize=12,
              title="Wards (Gi*, 95% confidence)", title_fontsize=12)
    save(fig, "fig10_hotspot_status.png")


def lst_crosscheck():
    a, _ = read(C.PROC / "2025" / "lst.tif")
    b, _ = read(C.PROC / "2025" / "lst_sc.tif")
    m = np.isfinite(a) & np.isfinite(b)
    fig, ax = plt.subplots(figsize=(4.6, 4.2), constrained_layout=True)
    hb = ax.hexbin(a[m], b[m], gridsize=70, cmap="Greys", mincnt=5, bins="log")
    lo, hi = np.percentile(a[m], [0.5, 99.5])
    ax.plot([lo, hi], [lo, hi], color=MUTED, lw=1, ls="--", label="1 : 1 line")
    k, c = np.polyfit(a[m], b[m], 1)
    ax.plot([lo, hi], [k * lo + c, k * hi + c], color="#c2410c", lw=2, label="fitted line")
    r = np.corrcoef(a[m], b[m])[0, 1]
    ax.set_title(f"2025:  r = {r:.2f}", color=INK)
    ax.set_xlabel("USGS Level-2 surface temperature (°C)", color=MUTED)
    ax.set_ylabel("Single-channel LST, Raster Calculator (°C)", color=MUTED)
    ax.legend(frameon=False, fontsize=8, loc="upper left")
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    save(fig, "fig11_lst_crosscheck_2025.png")


def title_map():
    """2025 LST map on the dark title-slide background (no map furniture)."""
    a, ext = read(C.PROC / "2025" / "lst.tif")
    vmin, vmax = np.nanpercentile(a, [2, 98])
    fig, ax = plt.subplots(figsize=(6, 6), facecolor="#111827")
    ax.imshow(a, extent=ext, cmap="YlOrRd", vmin=vmin, vmax=vmax)
    outline.boundary.plot(ax=ax, lw=0.8, color="#f9fafb")
    ax.set_xlim(XMIN - PAD, XMAX + PAD); ax.set_ylim(YMIN - PAD, YMAX + PAD)
    ax.set_aspect("equal"); ax.axis("off")
    fig.savefig(C.MAPS / "fig00_title_lst_2025.png", dpi=DPI, bbox_inches="tight", pad_inches=0.05,
                facecolor="#111827")
    plt.close(fig)
    print("saved fig00_title_lst_2025.png")


if __name__ == "__main__":
    title_map()
    study_area()
    lst_maps()
    indices_2025()
    landcover_maps()
    change_map()
    ward_anomaly_change()
    scatter()
    gwr_maps()
    hotspot_maps()
    hotspot_status()
    lst_crosscheck()
