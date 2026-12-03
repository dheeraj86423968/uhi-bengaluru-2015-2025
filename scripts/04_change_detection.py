"""Step 4 - Land-cover change detection and the temperature effect of each change (QGIS tools).

1. Clean the raw classifications (temporal consistency, GDAL Raster calculator):
   a pixel keeps its previous class UNLESS the classifier gives a new class AND its indices really
   changed: CVA magnitude = sqrt(dNDVI^2 + dNDBI^2 + dMNDWI^2) >= 0.2   (2015 -> 2020 -> 2025)
2. Transition code = class_2015 * 10 + class_2025 (Raster calculator) and pixel counts per code
   (Raster layer unique values report) -> transition matrices in km2.
3. LST anomaly = LST - city mean (Raster layer statistics + Raster calculator) cancels weather
   differences between years. Mean anomaly change per transition: Raster layer zonal statistics.
4. UHI intensity = mean LST of built-up - mean LST of vegetation (Raster layer zonal statistics);
   hot zone = area with LST more than 1 standard deviation above the city mean.
"""
import pandas as pd

import qgis_common as C

CHANGE_CODES = {0: ("No change", "#f0f0f0"), 1: ("Vegetation -> Built-up", "#b2182b"),
                2: ("Bare soil -> Built-up", "#fc8d59"), 3: ("Built-up/Bare -> Vegetation", "#41ab5d"),
                4: ("Water lost", "#6a51a3"), 5: ("Water gained", "#2171b5"), 6: ("Other change", "#bdbdbd")}


def consistent_landcover(threshold, out_dir):
    """Temporal consistency filter; returns {year: path of cleaned land-cover raster}."""
    out_dir.mkdir(parents=True, exist_ok=True)
    final = {C.YEARS[0]: C.PROC / str(C.YEARS[0]) / "landcover_raw.tif"}
    for prev, cur in zip(C.YEARS[:-1], C.YEARS[1:]):
        P, Q = C.PROC / str(prev), C.PROC / str(cur)
        cva = out_dir / f"cva_{prev}_{cur}.tif"
        C.gdal_calc(cva, "sqrt((A - B) ** 2 + (C - D) ** 2 + (E - F) ** 2)",
                    {"A": Q / "ndvi.tif", "B": P / "ndvi.tif", "C": Q / "ndbi.tif", "D": P / "ndbi.tif",
                     "E": Q / "mndwi.tif", "F": P / "mndwi.tif"})
        final[cur] = out_dir / f"landcover_{cur}.tif"
        C.gdal_calc(final[cur], f"where((A != B) & (C >= {threshold}) & (A > 0), A, B)",
                    {"A": Q / "landcover_raw.tif", "B": final[prev], "C": cva}, rtype=0, nodata=0)
    return final


def class_areas(path):
    counts = C.unique_values(path)
    return {n: round(counts.get(c, 0) * C.PX_KM2, 2) for c, n in C.CLASSES.items()}


def transition_matrix(a, b, out):
    C.gdal_calc(out, "A * 10 + B", {"A": a, "B": b}, rtype=0, nodata=0)
    counts = C.unique_values(out)
    names = list(C.CLASSES.values())
    m = pd.DataFrame(0.0, index=names, columns=names)
    for code, n in counts.items():
        i, j = divmod(code, 10)
        if i in C.CLASSES and j in C.CLASSES:
            m.loc[C.CLASSES[i], C.CLASSES[j]] = round(n * C.PX_KM2, 2)
    m.index.name = "from \\ to (km2)"
    return m


def main():
    # 1. cleaned land cover
    final_tmp = consistent_landcover(C.CVA_THRESHOLD, C.TMP / "change")
    final = {}
    for y in C.YEARS:
        final[y] = C.PROC / str(y) / "landcover.tif"
        C.gdal_calc(final[y], "A", {"A": final_tmp[y]}, rtype=0, nodata=0)
        C.set_colors(final[y], C.CLASS_COLORS)
    raw_change = {}
    for prev, cur in zip(C.YEARS[:-1], C.YEARS[1:]):
        c_raw = C.unique_values(C.gdal_calc(C.TMP / "change" / f"rawdiff_{cur}.tif", "A != B",
                                            {"A": C.PROC / str(cur) / "landcover_raw.tif", "B": final[prev]},
                                            rtype=0, nodata=255))
        c_kept = C.unique_values(C.gdal_calc(C.TMP / "change" / f"kept_{cur}.tif", "A != B",
                                             {"A": final[cur], "B": final[prev]}, rtype=0, nodata=255))
        raw_change[cur] = (c_raw.get(1, 0) * C.PX_KM2, c_kept.get(1, 0) * C.PX_KM2)
        print(f"{prev}->{cur}: raw class changes {raw_change[cur][0]:.1f} km2, kept after CVA filter "
              f"{raw_change[cur][1]:.1f} km2")
    rows = []
    for y in C.YEARS:
        ar = class_areas(final[y])
        tot = sum(ar.values())
        rows += [{"year": y, "class": n, "area_km2": a, "share_%": round(100 * a / tot, 2)} for n, a in ar.items()]
    areas = pd.DataFrame(rows)
    areas.to_csv(C.TABLES / "landcover_area.csv", index=False)
    print(areas.pivot(index="class", columns="year", values="area_km2"))

    # 2. transition matrices
    with pd.ExcelWriter(C.TABLES / "transition_matrices.xlsx") as xl:
        for a, b in [(2015, 2020), (2020, 2025), (2015, 2025)]:
            m = transition_matrix(final[a], final[b], C.PROC / f"transition_{a}_{b}.tif")
            m.to_csv(C.TABLES / f"transition_{a}_{b}.csv")
            m.to_excel(xl, sheet_name=f"{a}-{b}")
    print("\nTransition matrix 2015 -> 2025 (km2)\n", pd.read_csv(C.TABLES / "transition_2015_2025.csv", index_col=0))

    # 3. LST anomaly and its change per transition
    stats = {}
    for y in C.YEARS:
        st = C.raster_stats(C.PROC / str(y) / "lst.tif")
        stats[y] = st
        C.run("native:rastercalc", {"LAYERS": [C.layer(C.PROC / str(y) / "lst.tif", "lst")],
                                    "EXPRESSION": f'"lst@1" - {st["MEAN"]}', "CREATION_OPTIONS": "COMPRESS=DEFLATE",
                                    "OUTPUT": str(C.PROC / str(y) / "lst_anomaly.tif")})
    danom = C.gdal_calc(C.PROC / "lst_anomaly_change_2015_2025.tif", "A - B",
                        {"A": C.PROC / "2025" / "lst_anomaly.tif", "B": C.PROC / "2015" / "lst_anomaly.tif"})
    trans = C.PROC / "transition_2015_2025.tif"
    z_d = C.zonal_by_raster(danom, trans)
    z_15 = C.zonal_by_raster(C.PROC / "2015" / "lst_anomaly.tif", trans)
    z_25 = C.zonal_by_raster(C.PROC / "2025" / "lst_anomaly.tif", trans)
    eff = []
    for code, (n, mean_d) in z_d.items():
        i, j = divmod(code, 10)
        if i not in C.CLASSES or j not in C.CLASSES or n * C.PX_KM2 < 0.5:
            continue
        eff.append({"transition": f"{C.CLASSES[i]} -> {C.CLASSES[j]}" if i != j else f"{C.CLASSES[i]} (stable)",
                    "area_km2": round(n * C.PX_KM2, 2), "mean_anomaly_2015_C": round(z_15[code][1], 2),
                    "mean_anomaly_2025_C": round(z_25[code][1], 2), "change_relative_to_city_C": round(mean_d, 2)})
    eff = pd.DataFrame(eff).sort_values("change_relative_to_city_C", ascending=False)
    eff.to_csv(C.TABLES / "lst_change_by_transition.csv", index=False)
    print("\nLST change by transition 2015->2025\n", eff.to_string(index=False))

    # simplified change map 2015 -> 2025
    ch = C.PROC / "change_2015_2025.tif"
    C.gdal_calc(ch, "where((A == 2) & (B == 1), 1, where((A == 4) & (B == 1), 2, where(((A == 1) | (A == 4)) & (B == 2), 3,"
                    " where((A == 3) & (B != 3), 4, where((A != 3) & (B == 3), 5, where(A != B, 6, 0))))))",
                {"A": final[2015], "B": final[2025]}, rtype=0, nodata=255)
    C.set_colors(ch, {k: v[1] for k, v in CHANGE_CODES.items()})
    counts = C.unique_values(ch)
    pd.DataFrame([{"code": k, "change": v[0], "area_km2": round(counts.get(k, 0) * C.PX_KM2, 2)}
                  for k, v in CHANGE_CODES.items()]).to_csv(C.TABLES / "change_map_legend.csv", index=False)

    # 4. UHI intensity and hot-zone extent per year
    rows = []
    for y in C.YEARS:
        z = C.zonal_by_raster(C.PROC / str(y) / "lst.tif", final[y])
        r = {"year": y, "city_mean_LST_C": round(stats[y]["MEAN"], 2)}
        for c, n in C.CLASSES.items():
            r[f"mean_LST_{n}_C"] = round(z[c][1], 2)
        r["UHI_intensity_builtup_minus_vegetation_C"] = round(r["mean_LST_Built-up_C"] - r["mean_LST_Vegetation_C"], 2)
        sd = stats[y]["STD_DEV"]
        hz = C.unique_values(C.gdal_calc(C.TMP / "change" / f"hotzone_{y}.tif", f"A > {sd}",
                                         {"A": C.PROC / str(y) / "lst_anomaly.tif"}, rtype=0, nodata=255))
        r["LST_std_C"] = round(sd, 2)
        r["hot_zone_km2_(LST>mean+1SD)"] = round(hz.get(1, 0) * C.PX_KM2, 1)
        r["hot_zone_share_%"] = round(100 * hz.get(1, 0) / (hz.get(0, 0) + hz.get(1, 0)), 1)
        rows.append(r)
    uhi = pd.DataFrame(rows)
    uhi.to_csv(C.TABLES / "uhi_intensity_by_year.csv", index=False)
    print("\n", uhi.to_string(index=False))


if __name__ == "__main__":
    main()
