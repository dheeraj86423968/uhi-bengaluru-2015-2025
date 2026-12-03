"""Step 4 - Land-cover change detection and the temperature effect of each change.

1. Clean the raw classifications (temporal consistency check):
   A pixel keeps its class from the previous date UNLESS both
     (a) the Random Forest gives it a different class, and
     (b) its spectral indices really changed: sqrt(dNDVI^2 + dNDBI^2 + dMNDWI^2) >= 0.2
         (Change Vector Analysis; about the top 10-15 % of pixels).
   This removes false "changes" caused by mixed pixels and year-to-year greenness.
   Applied in sequence 2015 -> 2020 -> 2025.
2. Post-classification change detection: transition matrices (km2).
3. LST anomaly = pixel LST - mean LST of BBMP in that year. Using the anomaly cancels out
   weather differences between the image dates. For each transition we report the mean change
   in anomaly between 2015 and 2025, i.e. how much the pixel warmed relative to the city.
4. UHI intensity per year = mean LST of built-up - mean LST of vegetation;
   hot-zone extent = area with LST more than 1 standard deviation above the city mean.

QGIS equivalent: Raster Calculator ("lc2015" * 10 + "lc2025" gives a transition code),
Processing > Raster layer unique values report (pixel counts -> km2),
Processing > Zonal statistics (mean LST anomaly per transition code).
"""
import numpy as np
import pandas as pd
import rasterio

import config as C

CVA_THRESHOLD = 0.2
PX_KM2 = (C.PIXEL ** 2) / 1e6
# simplified change map for the slides / QGIS
CHANGE_CODES = {0: ("No change", "#f0f0f0"), 1: ("Vegetation -> Built-up", "#b2182b"),
                2: ("Bare soil -> Built-up", "#fc8d59"), 3: ("Built-up/Bare -> Vegetation", "#41ab5d"),
                4: ("Water lost", "#6a51a3"), 5: ("Water gained", "#2171b5"), 6: ("Other change", "#bdbdbd")}


def read(path):
    with rasterio.open(path) as src:
        return src.read(1), src.profile


def write(path, arr, profile, dtype, nodata, colormap=None):
    p = profile.copy()
    p.update(count=1, dtype=dtype, nodata=nodata, compress="deflate")
    with rasterio.open(path, "w", **p) as dst:
        dst.write(arr.astype(dtype), 1)
        if colormap:
            dst.write_colormap(1, colormap)


def hex_rgba(h):
    return tuple(int(h[i:i + 2], 16) for i in (1, 3, 5)) + (255,)


def transition_matrix(a, b, inside):
    names = list(C.CLASSES.values())
    m = pd.DataFrame(0.0, index=names, columns=names)
    for i, ni in C.CLASSES.items():
        for j, nj in C.CLASSES.items():
            m.loc[ni, nj] = round(((a == i) & (b == j) & inside).sum() * PX_KM2, 2)
    m.index.name = "from \\ to (km2)"
    return m


def main():
    inside = read(C.PROC / "bbmp_mask.tif")[0] == 1
    raw, idx, lst, anom = {}, {}, {}, {}
    for y in C.YEARS:
        raw[y], profile = read(C.PROC / str(y) / "landcover_raw.tif")
        idx[y] = {k: read(C.PROC / str(y) / f"{k}.tif")[0] for k in ("ndvi", "ndbi", "mndwi")}
        lst[y] = read(C.PROC / str(y) / "lst.tif")[0]
        anom[y] = lst[y] - np.nanmean(lst[y][inside])
        write(C.PROC / str(y) / "lst_anomaly.tif", np.where(inside, anom[y], np.nan), profile, "float32", np.nan)

    # 1. temporal consistency (sequential)
    final = {C.YEARS[0]: raw[C.YEARS[0]].copy()}
    for prev, cur in zip(C.YEARS[:-1], C.YEARS[1:]):
        mag = np.sqrt(sum((idx[cur][k] - idx[prev][k]) ** 2 for k in ("ndvi", "ndbi", "mndwi")))
        changed = (raw[cur] != final[prev]) & (mag >= CVA_THRESHOLD) & (raw[cur] > 0)
        final[cur] = np.where(changed, raw[cur], final[prev]).astype(np.uint8)
        print(f"{prev}->{cur}: raw class changes {((raw[cur] != final[prev]) & inside).sum() * PX_KM2:.1f} km2, "
              f"kept after CVA filter {(changed & inside).sum() * PX_KM2:.1f} km2")
    cmap = {c: hex_rgba(C.CLASS_COLORS[c]) for c in C.CLASSES}
    area_rows = []
    for y in C.YEARS:
        write(C.PROC / str(y) / "landcover.tif", final[y], profile, "uint8", 0, cmap)
        for c, n in C.CLASSES.items():
            area_rows.append({"year": y, "class": n, "area_km2": round((final[y] == c).sum() * PX_KM2, 2),
                              "share_%": round(100 * (final[y] == c).sum() / (final[y] > 0).sum(), 2)})
    areas = pd.DataFrame(area_rows)
    areas.to_csv(C.TABLES / "landcover_area.csv", index=False)
    print(areas.pivot(index="class", columns="year", values="area_km2"))

    # 2. transition matrices
    with pd.ExcelWriter(C.TABLES / "transition_matrices.xlsx") as xl:
        for a, b in [(2015, 2020), (2020, 2025), (2015, 2025)]:
            m = transition_matrix(final[a], final[b], inside)
            m.to_csv(C.TABLES / f"transition_{a}_{b}.csv")
            m.to_excel(xl, sheet_name=f"{a}-{b}")
            if (a, b) == (2015, 2025):
                print(f"\nTransition matrix {a} -> {b} (km2)\n", m)

    # 3. LST effect of each 2015 -> 2025 transition
    a, b = final[2015], final[2025]
    d_anom = anom[2025] - anom[2015]
    rows = []
    for i, ni in C.CLASSES.items():
        for j, nj in C.CLASSES.items():
            m = (a == i) & (b == j) & inside & np.isfinite(d_anom)
            if m.sum() * PX_KM2 < 0.5:
                continue
            rows.append({"transition": f"{ni} -> {nj}" if i != j else f"{ni} (stable)",
                         "area_km2": round(m.sum() * PX_KM2, 2),
                         "mean_anomaly_2015_C": round(float(np.nanmean(anom[2015][m])), 2),
                         "mean_anomaly_2025_C": round(float(np.nanmean(anom[2025][m])), 2),
                         "change_relative_to_city_C": round(float(np.nanmean(d_anom[m])), 2)})
    eff = pd.DataFrame(rows).sort_values("change_relative_to_city_C", ascending=False)
    eff.to_csv(C.TABLES / "lst_change_by_transition.csv", index=False)
    print("\nLST change by transition 2015->2025\n", eff.to_string(index=False))

    # simplified change map 2015 -> 2025
    ch = np.zeros(a.shape, np.uint8)
    ch[(a != b) & inside] = 6
    ch[(a == 2) & (b == 1)] = 1
    ch[(a == 4) & (b == 1)] = 2
    ch[np.isin(a, [1, 4]) & (b == 2)] = 3
    ch[(a == 3) & (b != 3)] = 4
    ch[(a != 3) & (b == 3)] = 5
    ch[~inside] = 255
    write(C.PROC / "change_2015_2025.tif", ch, profile, "uint8", 255,
          {k: hex_rgba(v[1]) for k, v in CHANGE_CODES.items()})
    pd.DataFrame([{"code": k, "change": v[0], "area_km2": round((ch == k).sum() * PX_KM2, 2)}
                  for k, v in CHANGE_CODES.items()]).to_csv(C.TABLES / "change_map_legend.csv", index=False)

    # 4. UHI intensity per year
    rows = []
    for y in C.YEARS:
        r = {"year": y, "city_mean_LST_C": round(float(np.nanmean(lst[y][inside])), 2)}
        for c, n in C.CLASSES.items():
            r[f"mean_LST_{n}_C"] = round(float(np.nanmean(lst[y][(final[y] == c) & inside])), 2)
        r["UHI_intensity_builtup_minus_vegetation_C"] = round(r["mean_LST_Built-up_C"] - r["mean_LST_Vegetation_C"], 2)
        sd = float(np.nanstd(lst[y][inside]))  # hot zone = pixels more than 1 SD above the city mean
        r["LST_std_C"] = round(sd, 2)
        r["hot_zone_km2_(LST>mean+1SD)"] = round(float(((anom[y] > sd) & inside).sum() * PX_KM2), 1)
        r["hot_zone_share_%"] = round(100 * float(((anom[y] > sd) & inside).sum() / inside.sum()), 1)
        rows.append(r)
    uhi = pd.DataFrame(rows)
    uhi.to_csv(C.TABLES / "uhi_intensity_by_year.csv", index=False)
    print("\n", uhi.to_string(index=False))


if __name__ == "__main__":
    main()
