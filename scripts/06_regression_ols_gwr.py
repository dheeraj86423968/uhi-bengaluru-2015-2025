"""Step 6 - What explains ward temperature? Global OLS vs local GWR (runs in QGIS's Python).

Unit: the 243 wards (means from step 5).   Model: LST = b0 + b1 * NDBI + b2 * MNDWI
  * NDVI, NDBI and MNDWI come from the same bands and are strongly inter-related (VIF > 30 together),
    which makes coefficients flip sign; NDBI and MNDWI are almost independent (VIF ~ 1), so the model
    uses those two. NDVI's effect is reported with its correlation.
  * OLS = one equation for the whole city (least squares, numpy)
  * GWR = one equation per ward, fitted on its nearest wards (adaptive bisquare kernel, number of
    neighbours chosen by AICc) - mgwr package
  * Moran's I of the residuals (PySAL esda): are the errors clustered in space?
QGIS has no core GWR tool; the local results are written to the GeoPackage (layers "gwr_<year>")
and mapped in QGIS.
"""
import qgis_common as C  # first: starts QGIS and adds mgwr / PySAL to the path

import geopandas as gpd  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from esda.moran import Moran  # noqa: E402
from libpysal.weights import Queen  # noqa: E402
from mgwr.gwr import GWR  # noqa: E402
from mgwr.sel_bw import Sel_BW  # noqa: E402
from scipy import stats  # noqa: E402

PREDICTORS = ["NDBI", "MNDWI"]


def ols(y, X):
    Xc = np.column_stack([np.ones(len(y)), X])
    n, k = Xc.shape
    beta = np.linalg.lstsq(Xc, y, rcond=None)[0]
    resid = y - Xc @ beta
    rss, tss = resid @ resid, ((y - y.mean()) ** 2).sum()
    se = np.sqrt(np.diag(rss / (n - k) * np.linalg.inv(Xc.T @ Xc)))
    p = 2 * stats.t.sf(np.abs(beta / se), n - k)
    llf = -n / 2 * (np.log(2 * np.pi) + np.log(rss / n) + 1)
    aic = 2 * k - 2 * llf
    r2 = 1 - rss / tss
    vif = []
    for j in range(X.shape[1]):  # variance inflation factor of each predictor
        others = np.column_stack([np.ones(n), np.delete(X, j, axis=1)])
        rj = X[:, j] - others @ np.linalg.lstsq(others, X[:, j], rcond=None)[0]
        r2j = 1 - (rj @ rj) / ((X[:, j] - X[:, j].mean()) ** 2).sum()
        vif.append(1 / (1 - r2j))
    return dict(beta=beta, p=p, resid=resid, r2=r2, adj_r2=1 - (1 - r2) * (n - 1) / (n - k),
                aicc=aic + 2 * (k + 1) * (k + 2) / (n - k - 2), vif=vif)


def main():
    wards = gpd.read_file(C.GPKG, layer="ward_stats")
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
        o = ols(Y.ravel(), X)
        np.random.seed(1)
        mi_ols = Moran(o["resid"], w, permutations=999)
        bw = Sel_BW(coords, Y, X, kernel="bisquare", fixed=False).search(criterion="AICc")
        gwr = GWR(coords, Y, X, bw, kernel="bisquare", fixed=False).fit()
        mi_gwr = Moran(gwr.resid_response.ravel(), w, permutations=999)
        row = {"year": y, "n_wards": len(Y), "OLS_R2": round(o["r2"], 3), "OLS_adjR2": round(o["adj_r2"], 3),
               "OLS_AICc": round(o["aicc"], 1), "OLS_coef_NDBI": round(o["beta"][1], 2),
               "OLS_coef_MNDWI": round(o["beta"][2], 2), "OLS_p_NDBI": float(f"{o['p'][1]:.2g}"),
               "OLS_p_MNDWI": float(f"{o['p'][2]:.2g}"), "VIF_NDBI": round(o["vif"][0], 2),
               "VIF_MNDWI": round(o["vif"][1], 2), "OLS_residual_MoranI": round(mi_ols.I, 3),
               "OLS_residual_MoranI_p": mi_ols.p_sim, "GWR_bandwidth_neighbours": int(bw),
               "GWR_R2": round(gwr.R2, 3), "GWR_adjR2": round(gwr.adj_R2, 3), "GWR_AICc": round(gwr.aicc, 1),
               "GWR_residual_MoranI": round(mi_gwr.I, 3), "GWR_residual_MoranI_p": mi_gwr.p_sim,
               "GWR_NDBI_coef_min": round(gwr.params[:, 1].min(), 2), "GWR_NDBI_coef_max": round(gwr.params[:, 1].max(), 2),
               "GWR_MNDWI_coef_min": round(gwr.params[:, 2].min(), 2), "GWR_MNDWI_coef_max": round(gwr.params[:, 2].max(), 2)}
        rows.append(row)
        print(row)
        t = gwr.filter_tvals()  # t-values corrected for multiple testing; 0 = not significant
        out = wards[["ward_no", "ward_name", "geometry"]].copy()
        out["local_R2"] = gwr.localR2.ravel().round(3)
        out["coef_NDBI"] = gwr.params[:, 1].round(2)
        out["coef_MNDWI"] = gwr.params[:, 2].round(2)
        out["sig_NDBI"] = (t[:, 1] != 0).astype(int)
        out["sig_MNDWI"] = (t[:, 2] != 0).astype(int)
        out["ols_residual"] = o["resid"].round(2)
        out["gwr_residual"] = gwr.resid_response.ravel().round(2)
        out.to_file(C.GPKG, layer=f"gwr_{y}", driver="GPKG")
    pd.DataFrame(rows).to_csv(C.TABLES / "regression_ols_vs_gwr.csv", index=False)
    corr = pd.DataFrame(corr_rows).pivot(index="index", columns="year", values="pearson_r_with_LST")
    corr.to_csv(C.TABLES / "index_lst_correlation_wards.csv")
    print(corr)


if __name__ == "__main__":
    main()
