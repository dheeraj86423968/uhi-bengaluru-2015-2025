# Viva notes

## Concepts to know

**Remote sensing & data**
- Bands: Green, Red, NIR (vegetation reflects strongly), SWIR (moisture / built-up), TIR (thermal = heat).
- Landsat 8/9: OLI + TIRS sensors, 30 m pixels (thermal collected at 100 m, delivered at 30 m), WRS-2 path/row
  (Bengaluru = 144/051), 16-day revisit (8 days with both satellites), overpass ≈ 10:30 am local time.
- Collection 2 Level-2 = atmospherically corrected surface reflectance + surface temperature.
  Scale factors: reflectance = DN × 0.0000275 − 0.2; ST (K) = DN × 0.00341802 + 149.0.
- QA_PIXEL bit flags: bit 0 fill, 1 dilated cloud, 2 cirrus, 3 cloud, 4 cloud shadow → keep pixels where bits 0–4 = 0.
- Median composite: per-pixel median of all clear scenes → robust to leftover clouds and odd days.
- STAC catalogue + Cloud-Optimised GeoTIFF: only the Bengaluru window is downloaded.

**LST & urban heat island**
- Brightness temperature (what the sensor sees) vs LST (corrected for emissivity / atmosphere) vs air temperature.
- Emissivity: how efficiently a surface emits heat (vegetation ≈ 0.99, bare soil ≈ 0.97).
- Single-channel check: BT = K2 / ln(K1/L + 1); ε from NDVI; LST = BT / (1 + (λ·BT/ρ)·ln ε). Reads 6–8 °C lower
  than the USGS product because it ignores the atmosphere – pattern still matches (r = 0.80–0.98).
- Surface UHI (from satellites, daytime) vs canopy/air UHI (weather stations, strongest at night).
- Drivers: impervious surfaces, low albedo, little evapotranspiration, heat storage, waste heat.
- Daytime "cool island": in dry March–April, bare / fallow land (40–42 °C) is hotter than the built-up core.
- LST anomaly = LST − city mean: removes the weather difference between image dates.

**Indices**
- NDVI = (NIR − Red)/(NIR + Red): vegetation (−1…1; dense trees > 0.5).
- NDBI = (SWIR1 − NIR)/(SWIR1 + NIR): built-up / dry surfaces (positive).
- MNDWI = (Green − SWIR1)/(Green + SWIR1): open water (positive); SWIR separates water from buildings better than NDWI.

**Classification & accuracy**
- Supervised classification; Random Forest = many decision trees on bootstrap samples (bagging) with random
  feature subsets; class = majority vote; feature importance = how much each input helps (NDVI highest).
- Training labels: pure ESA WorldCover pixels + spectral checks; 70 % train / 30 % test, stratified by class.
- Confusion matrix → overall accuracy, producer's / user's accuracy, F1, Cohen's kappa
  κ = (p_o − p_e)/(1 − p_e) (agreement beyond chance).
- Our 92–95 % is optimistic (pure test pixels); 74 % agreement with WorldCover on all pixels is the stricter number.

**Change detection**
- Post-classification comparison → transition matrix (from-to areas in km²); errors of both maps add up.
- Change Vector Analysis magnitude √(ΔNDVI² + ΔNDBI² + ΔMNDWI²); change accepted only if ≥ 0.2 → removes
  false change from mixed pixels and greenness differences. Sensitivity tested at 0.15 / 0.20 / 0.25.

**GIS / QGIS**
- CRS: EPSG:4326 (degrees) vs UTM 43N, EPSG:32643 (metres) – areas and distances need a projected CRS.
- Raster vs vector, resolution, NoData, resampling (nearest neighbour for categories), grid alignment
  (*Clip raster by mask layer* snaps to a shifted grid → we masked with the Raster calculator instead).
- Invalid geometries (self-intersection, holes outside shell) → *Fix geometries*.
- Zonal statistics (pixel-centre rule), zonal histogram; MAUP – results depend on the zone boundaries.
- Print layout elements: title, map, legend, scale bar, north arrow, source note.

**Statistics**
- OLS: coefficients, R² / adjusted R², p-values, assumptions (linear, independent errors, constant variance).
- Multicollinearity / VIF = 1/(1 − R²ⱼ); VIF > 10 is a problem. With NDVI + NDBI + MNDWI together the VIFs are 27–94
  (NDVI 68–94), so the model uses NDBI + MNDWI (VIF ≈ 1.0).
- AIC / AICc: fit vs complexity, lower is better; a drop > 3 is meaningful.
- Tobler's first law; spatial weights (queen = shares an edge or corner, rook = edge only), row standardisation.
- Moran's I (global spatial autocorrelation, −1…1) with a permutation test.
- GWR: a regression per location using nearby wards, bisquare kernel, adaptive bandwidth (47–49 neighbours, chosen
  by AICc), local R² and local coefficients, non-stationarity, multiple-testing-corrected t-values.
- Getis-Ord Gi*: sum of a ward and its neighbours vs the city total → z-score; |z| > 1.65 / 1.96 / 2.58 =
  90 / 95 / 99 %. Gi* includes the ward itself (Gi does not). Local Moran's I (LISA) also finds outliers (high-low).

## Numbers to remember

| | |
|---|---|
| Study area | 243 wards, 717 km², 13 Landsat scenes (3 / 3 / 7) |
| City mean LST | 38.8 / 40.6 / 38.7 °C (2015 / 2020 / 2025) |
| Built-up / vegetation change | +13.4 km² (+3.7 %) / −21.3 km² (−7.4 %) |
| LST effect | veg → built-up +1.0 °C, veg → bare +1.7 °C, greening −1.1 to −1.3 °C, new water −2.1 °C |
| UHI intensity | built-up − vegetation = 1.1–1.4 °C; water ≈ 8 °C cooler than built-up |
| Hot zone | 91–97 km² (≈ 13 % of the city) every year |
| Regression 2025 | OLS R² 0.81 → GWR 0.90; AICc 319 → 242; residual Moran's I 0.36 → 0.11 |
| Hotspots | 25 / 34 / 29 hot-spot wards; 13 persistent (Peenya, Begur–Gottigere); 12 new (Nagavara–Hennur) |
| Accuracy | 95.1 / 95.1 / 91.8 %, kappa 0.93 / 0.93 / 0.89 |

## Likely questions (short answers)

- **Why March–April?** Clear pre-monsoon skies and the hottest season; same season every year so years compare.
- **Why not compare raw LST between years?** Each date has different weather; we use LST relative to the city mean.
- **Why is 2020 hotter?** The image dates were hotter (and two fall in the COVID lockdown) – not a trend.
- **Why is bare land hotter than buildings?** Dry soil has no evaporation and heats fast in daytime; buildings,
  trees and shade in the core keep surface temperature lower at 10:30 am.
- **Why drop NDVI from the regression?** The three indices share bands (NDVI's VIF 68–94); coefficients flip sign.
  NDVI's effect is shown with its correlation (r = −0.60) and in the change analysis.
- **Why GWR?** OLS errors are clustered (Moran's I 0.36) → relationships differ across the city; GWR fits local
  relationships and removes most of the clustering.
- **What does Gi* add over a hot map?** It tests whether a hot cluster is statistically significant, not just hot.
- **How do you know your code is right?** Physical order of temperatures is correct every year; LST pattern matches
  an independent formula; an independent pure-Python version gives identical results on all 19 checks.
- **Limitations?** Daytime only, few images, 30 m mixed pixels, labels from WorldCover not field data, lakes under weeds.
