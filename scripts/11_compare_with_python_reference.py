"""Step 11 - Cross-check: QGIS pipeline vs an independent pure-Python implementation.

scripts/python_reference/ contains a first version of the whole analysis written with rasterio /
GeoPandas instead of QGIS tools; its result tables are in outputs/python_reference/tables/.
Two independent implementations giving the same numbers is a strong check that the method is coded correctly.
Output: outputs/tables/qgis_vs_python_reference.csv
"""
import qgis_common as C  # noqa: F401  (paths)

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

REF = C.ROOT / "outputs" / "python_reference" / "tables"


def both(name, **kw):
    return pd.read_csv(C.TABLES / name, **kw), pd.read_csv(REF / name, **kw)


def main():
    rows = []

    def add(check, q, p, tol):
        rows.append({"check": check, "qgis": q, "python_reference": p,
                     "difference": round(abs(float(q) - float(p)), 4), "match": abs(float(q) - float(p)) <= tol})

    q, p = both("uhi_intensity_by_year.csv", index_col="year")
    for y in C.YEARS:
        add(f"City mean LST {y} (°C)", q.loc[y, "city_mean_LST_C"], p.loc[y, "city_mean_LST_C"], 0.01)
    q, p = both("classification_accuracy.csv", index_col="year")
    for y in C.YEARS:
        add(f"Overall accuracy {y} (%)", q.loc[y, "overall_accuracy_%"], p.loc[y, "overall_accuracy_%"], 0.1)
    q, p = both("landcover_area.csv")
    d = (q.set_index(["year", "class"])["area_km2"] - p.set_index(["year", "class"])["area_km2"]).abs()
    add("Land-cover areas, largest difference (km²)", d.max(), 0, 0.05)
    q, p = both("transition_2015_2025.csv", index_col=0)
    add("Vegetation → built-up 2015-2025 (km²)", q.loc["Vegetation", "Built-up"], p.loc["Vegetation", "Built-up"], 0.05)
    q, p = both("ward_stats.csv")
    m = q.merge(p, on="ward_no", suffixes=("_q", "_p"))
    add("Ward mean LST 2025: correlation", round(np.corrcoef(m["LST_2025_q"], m["LST_2025_p"])[0, 1], 5), 1, 0.001)
    add("Ward mean LST 2025: largest difference (°C)", round((m["LST_2025_q"] - m["LST_2025_p"]).abs().max(), 3), 0, 0.05)
    q, p = both("regression_ols_vs_gwr.csv", index_col="year")
    for y in C.YEARS:
        add(f"OLS R² {y}", q.loc[y, "OLS_R2"], p.loc[y, "OLS_R2"], 0.005)
        add(f"GWR R² {y}", q.loc[y, "GWR_R2"], p.loc[y, "GWR_R2"], 0.005)
    q, p = both("hotspot_counts.csv", index_col=0)
    for y in C.YEARS:
        hq = q.loc[["Hot spot (95%)", "Hot spot (99%)"], str(y)].sum()
        hp = p.loc[["Hot spot (95%)", "Hot spot (99%)"], str(y)].sum()
        add(f"Hot-spot wards {y} (95 %+)", hq, hp, 0)
    out = pd.DataFrame(rows)
    out.to_csv(C.TABLES / "qgis_vs_python_reference.csv", index=False)
    print(out.to_string(index=False))
    print("all match:", bool(out["match"].all()))


if __name__ == "__main__":
    main()
