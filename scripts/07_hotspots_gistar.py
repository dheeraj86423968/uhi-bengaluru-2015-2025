"""Step 7 - Ward-level heat hotspots with Getis-Ord Gi*.

Gi* compares the mean LST of each ward AND its neighbours (wards sharing a border, "queen"
contiguity) with the city average. A high positive z-score means a cluster of hot wards.
    z >  2.58 -> Hot spot 99 %   | z >  1.96 -> Hot spot 95 %   | z >  1.65 -> Hot spot 90 %
    z < -1.65 -> Cold spot 90 %  | ...                             (otherwise not significant)
Persistent hotspot = hot spot (>= 95 %) in 2015, 2020 AND 2025.
New hotspot        = hot spot (>= 95 %) in 2025 but not in 2015.

Runs in QGIS's Python with PySAL esda.G_Local - the same library the QGIS "Hotspot Analysis" plugin uses
(Plugins > Manage and Install Plugins > Hotspot Analysis).
"""
import qgis_common as C  # first: starts QGIS and adds PySAL to the path

import geopandas as gpd  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from esda.getisord import G_Local  # noqa: E402
from libpysal.weights import Queen  # noqa: E402


def gi_class(z):
    if z > 2.58: return "Hot spot (99%)"
    if z > 1.96: return "Hot spot (95%)"
    if z > 1.65: return "Hot spot (90%)"
    if z < -2.58: return "Cold spot (99%)"
    if z < -1.96: return "Cold spot (95%)"
    if z < -1.65: return "Cold spot (90%)"
    return "Not significant"


def main():
    wards = gpd.read_file(C.GPKG, layer="ward_stats")
    w = Queen.from_dataframe(wards, use_index=False)
    print("Neighbours per ward: min", min(w.cardinalities.values()), "max", max(w.cardinalities.values()),
          "| islands:", w.islands)
    out = wards[["ward_no", "ward_name", "area_km2", "geometry"]].copy()
    zs = {}
    for y in C.YEARS:
        g = G_Local(wards[f"LST_{y}"].values, w, transform="B", star=True, permutations=999, seed=1)
        zs[y] = g.Zs  # unrounded z-scores are used for every classification below
        out[f"LST_{y}"] = wards[f"LST_{y}"].round(2)
        out[f"Gi_z_{y}"] = np.round(g.Zs, 2)
        out[f"Gi_class_{y}"] = [gi_class(z) for z in g.Zs]
    hot = {y: pd.Series(zs[y] > 1.96, index=out.index) for y in C.YEARS}
    cold = {y: pd.Series(zs[y] < -1.96, index=out.index) for y in C.YEARS}
    out["persistent_hotspot"] = (hot[2015] & hot[2020] & hot[2025]).astype(int)
    out["new_hotspot_2025"] = (hot[2025] & ~hot[2015]).astype(int)
    out["persistent_coldspot"] = (cold[2015] & cold[2020] & cold[2025]).astype(int)
    out["status"] = np.select(
        [out.persistent_hotspot == 1, out.new_hotspot_2025 == 1, hot[2025],
         out.persistent_coldspot == 1, cold[2025]],
        ["Persistent hotspot", "New hotspot (2025)", "Hotspot 2015 & 2025",
         "Persistent cold spot", "Cold spot (2025)"], default="Not significant")
    out["LSTanom_change_15_25"] = wards["LSTanom_change_15_25"]
    out["veg_change_15_25"] = wards["veg_change_15_25"]
    out["pct_built_2025"] = wards["pct_built_2025"]
    out["pct_veg_2025"] = wards["pct_veg_2025"]
    out.to_file(C.GPKG, layer="hotspots_gistar", driver="GPKG")

    summary = pd.DataFrame({y: out[f"Gi_class_{y}"].value_counts() for y in C.YEARS}).fillna(0).astype(int)
    summary.to_csv(C.TABLES / "hotspot_counts.csv")
    print(summary)
    print(out["status"].value_counts())

    # ranked list: persistent / 2025 hotspots ordered by Gi* z-score in 2025
    rank = out[hot[2025]].sort_values("Gi_z_2025", ascending=False)
    cols = ["ward_no", "ward_name", "LST_2015", "LST_2020", "LST_2025", "Gi_z_2025", "status",
            "pct_built_2025", "pct_veg_2025", "veg_change_15_25", "LSTanom_change_15_25"]
    rank[cols].to_csv(C.TABLES / "hotspot_wards_ranked.csv", index=False)
    print(rank[cols].head(15).to_string(index=False))
    # wards that warmed most relative to the city
    warm = out.sort_values("LSTanom_change_15_25", ascending=False)
    warm[["ward_no", "ward_name", "LSTanom_change_15_25", "veg_change_15_25", "LST_2025", "status"]] \
        .head(15).to_csv(C.TABLES / "wards_warmed_most.csv", index=False)
    print(warm[["ward_no", "ward_name", "LSTanom_change_15_25", "veg_change_15_25", "status"]].head(10).to_string(index=False))


if __name__ == "__main__":
    main()
