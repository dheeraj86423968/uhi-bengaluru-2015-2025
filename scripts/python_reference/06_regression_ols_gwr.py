"""Step 6 - How do the indices explain ward temperature? Global OLS vs local GWR.

Unit of analysis: the 243 wards (mean values from step 5).
Model:  LST = b0 + b1 * NDBI + b2 * MNDWI
  * NDVI, NDBI and MNDWI are built from the same Landsat bands and are strongly inter-related
    (VIF > 30 when all three are used), which makes coefficients flip sign. NDBI and MNDWI are
    almost independent (VIF ~ 1), so the model uses these two. NDVI's effect is reported with its
    simple correlation (and in the land-cover change analysis).
  * OLS  = one equation for the whole city.
  * GWR  = a separate equation for every ward, fitted on its neighbouring wards
           (adaptive bisquare kernel, number of neighbours chosen by AICc).
  * Moran's I of the residuals shows whether errors are spatially clustered.

Tools: Python statsmodels (OLS), mgwr (GWR), PySAL/esda (Moran's I).
QGIS equivalent for OLS: Processing > "Linear regression" (QGIS R provider) or the
"Statist" plugin; GWR has no core QGIS tool, so the results are written to the GeoPackage
(layer "gwr_<year>") for mapping in QGIS.
"""
import geopandas as gpd
import numpy as np
import pandas as pd
import statsmodels.api as sm
from esda.moran import Moran
from libpysal.weights import Queen
from mgwr.gwr import GWR
from mgwr.sel_bw import Sel_BW
from statsmodels.stats.outliers_influence import variance_inflation_factor

import config as C

PREDICTORS = ["NDBI", "MNDWI"]


def main():
    wards = gpd.read_file(C.QGIS_OUT / "uhi_bengaluru.gpkg", layer="ward_stats")
    w = Queen.from_dataframe(wards, use_index=False)
    w.transform = "r"
    coords = np.column_stack([wards.centroid.x, wards.centroid.y])
    rows, corr_rows = [], []
    for y in C.YEARS:
        Y = wards[f"LST_{y}"].values.reshape(-1, 1)
        X = wards[[f"{p}_{y}" for p in PREDICTORS]].values
        for v in ("NDVI", "NDBI", "MNDWI"):
            corr_rows.append({"year": y, "index": v,
                              "pearson_r_with_LST": round(wards[f"{v}_{y}"].corr(wards[f"LST_{y}"]), 3)})

        # global OLS
        Xc = sm.add_constant(X)
        ols = sm.OLS(Y.ravel(), Xc).fit()
        vif = [variance_inflation_factor(Xc, i) for i in range(1, Xc.shape[1])]
        n, k = len(Y), Xc.shape[1]
        ols_aicc = ols.aic + (2 * (k + 1) * (k + 2)) / (n - k - 2)
        np.random.seed(1)
        mi_ols = Moran(ols.resid, w, permutations=999)

        # local GWR
        bw = Sel_BW(coords, Y, X, kernel="bisquare", fixed=False).search(criterion="AICc")
        gwr = GWR(coords, Y, X, bw, kernel="bisquare", fixed=False).fit()
        mi_gwr = Moran(gwr.resid_response.ravel(), w, permutations=999)

        row = {"year": y, "n_wards": n,
               "OLS_R2": round(ols.rsquared, 3), "OLS_adjR2": round(ols.rsquared_adj, 3),
               "OLS_AICc": round(ols_aicc, 1),
               "OLS_coef_NDBI": round(ols.params[1], 2), "OLS_coef_MNDWI": round(ols.params[2], 2),
               "OLS_p_NDBI": float(f"{ols.pvalues[1]:.2g}"), "OLS_p_MNDWI": float(f"{ols.pvalues[2]:.2g}"),
               "VIF_NDBI": round(vif[0], 2), "VIF_MNDWI": round(vif[1], 2),
               "OLS_residual_MoranI": round(mi_ols.I, 3), "OLS_residual_MoranI_p": mi_ols.p_sim,
               "GWR_bandwidth_neighbours": int(bw), "GWR_R2": round(gwr.R2, 3),
               "GWR_adjR2": round(gwr.adj_R2, 3), "GWR_AICc": round(gwr.aicc, 1),
               "GWR_residual_MoranI": round(mi_gwr.I, 3), "GWR_residual_MoranI_p": mi_gwr.p_sim,
               "GWR_NDBI_coef_min": round(gwr.params[:, 1].min(), 2),
               "GWR_NDBI_coef_max": round(gwr.params[:, 1].max(), 2),
               "GWR_MNDWI_coef_min": round(gwr.params[:, 2].min(), 2),
               "GWR_MNDWI_coef_max": round(gwr.params[:, 2].max(), 2)}
        rows.append(row)
        print(row)

        # local results per ward -> GeoPackage for QGIS maps
        t = gwr.filter_tvals()  # t-values corrected for multiple testing; 0 = not significant
        out = wards[["ward_no", "ward_name", "geometry"]].copy()
        out["local_R2"] = gwr.localR2.ravel().round(3)
        out["coef_NDBI"] = gwr.params[:, 1].round(2)
        out["coef_MNDWI"] = gwr.params[:, 2].round(2)
        out["sig_NDBI"] = (t[:, 1] != 0).astype(int)
        out["sig_MNDWI"] = (t[:, 2] != 0).astype(int)
        out["ols_residual"] = ols.resid.round(2)
        out["gwr_residual"] = gwr.resid_response.ravel().round(2)
        out.to_file(C.QGIS_OUT / "uhi_bengaluru.gpkg", layer=f"gwr_{y}", driver="GPKG")

    pd.DataFrame(rows).to_csv(C.TABLES / "regression_ols_vs_gwr.csv", index=False)
    pd.DataFrame(corr_rows).pivot(index="index", columns="year", values="pearson_r_with_LST") \
        .to_csv(C.TABLES / "index_lst_correlation_wards.csv")
    print(pd.DataFrame(corr_rows).pivot(index="index", columns="year", values="pearson_r_with_LST"))


if __name__ == "__main__":
    main()
