# Urban Heat Island Dynamics of Bengaluru (2015–2025)

GIS course project: how land surface temperature (LST) in Bengaluru (BBMP, 243 wards) changed between the
pre-monsoon seasons (March–April) of 2015, 2020 and 2025, and how much of that is explained by the loss of
vegetation and water and the growth of built-up area. **Done in QGIS 4.4.**

**Team:** Taral Sanka (IMT2023588) · Dheeraj Muppiri (IMT2023598) · Saiganesh (IMT2023525) · Bharat Kumar (IMT2023504)

| | |
|---|---|
| Presentation | [`presentation/UHI_Bengaluru_2015_2025.pptx`](presentation/UHI_Bengaluru_2015_2025.pptx) (+ [PDF](presentation/UHI_Bengaluru_2015_2025.pdf)) – 21 slides, speaker notes on every slide |
| Presentation, all figures from QGIS | [`presentation/UHI_Bengaluru_2015_2025_QGIS_figures.pptx`](presentation/UHI_Bengaluru_2015_2025_QGIS_figures.pptx) (+ [PDF](presentation/UHI_Bengaluru_2015_2025_QGIS_figures.pdf)) – maps **and charts** are QGIS print layouts (Chart layout item) |
| QGIS project | [`outputs/qgis/UHI_Bengaluru.qgz`](outputs/qgis/UHI_Bengaluru.qgz) – all layers styled + 10 print layouts (QGIS 4.4) |
| How to show it in QGIS | [`docs/QGIS_GUIDE.md`](docs/QGIS_GUIDE.md) |
| Viva preparation | [`docs/VIVA_NOTES.md`](docs/VIVA_NOTES.md) |

## Key results

| | |
|---|---|
| Built-up area inside BBMP | 361.9 → 375.3 km² (+13.4 km², +3.7 %) |
| Vegetation | 288.0 → 266.6 km² (−21.3 km², −7.4 %) |
| Warming where vegetation became built-up / bare soil | +1.0 / +1.7 °C relative to the city mean |
| Cooling where land became greener or water | −1.1 to −2.1 °C relative to the city mean |
| Built-up minus vegetation LST (UHI intensity) | 1.4 / 1.1 / 1.3 °C (2015 / 2020 / 2025) |
| OLS vs GWR (ward LST ~ NDBI + MNDWI) | R² 0.62 / 0.77 / 0.81 → 0.83 / 0.88 / 0.90 |
| Persistent hotspot wards (Gi*, 95 %) | 13 – Peenya industrial belt, Begur–Gottigere; 12 new in 2025 (Nagavara–Hennur) |
| Classification accuracy | 95.1 / 95.1 / 91.8 %, kappa 0.93 / 0.93 / 0.89 |

## Data (all free)

| Dataset | Source | Use |
|---|---|---|
| Landsat 8/9 Collection 2 Level-2, path/row 144/051, 13 scenes (Mar–Apr, cloud < 20 %) | USGS, via Microsoft Planetary Computer | LST (ST_B10) and reflectance bands |
| ESA WorldCover 2020 (10 m) | ESA | training / test labels |
| BBMP ward boundaries, 243 wards (2022 delimitation) | KGIS via [Datameet](https://github.com/datameet/Municipal_Spatial_Data) | study area, ward statistics |
| OpenStreetMap lakes (≥ 1 ha) | Overpass API | water-class check, map context |

Sentinel-2 was not used: no Sentinel-2 images exist for March–April 2015 (Sentinel-2A launched June 2015).

## What was done in QGIS

| Phase | QGIS tools |
|---|---|
| Study area | Fix geometries · Reproject layer · Dissolve · Rasterize (vector to raster) |
| Landsat / WorldCover | GDAL Warp – only the Bengaluru window of each cloud-optimised file, on one 30 m UTM 43N grid |
| Cloud mask, LST, reflectance | GDAL Raster calculator: `where(bitwise_and(QA,31)==0, ST*0.00341802+149-273.15, NoData)` |
| Seasonal composite | Cell statistics (Median, ignore NoData) |
| NDVI, NDBI, MNDWI | Raster Calculator |
| Clip to BBMP | Raster calculator with the rasterised BBMP mask (keeps the grid; *Clip raster by mask layer* shifts it by half a pixel) |
| Land cover | Random Forest (scikit-learn, run in QGIS's Python – the engine of the SCP / dzetsaka plugins) |
| Change detection | Raster calculator (change-vector filter, transition codes) · Raster layer unique values report · Raster layer statistics · Raster layer zonal statistics |
| Ward statistics | Zonal statistics · Zonal histogram |
| Regression, hotspots | OLS (numpy), GWR (mgwr), Getis-Ord Gi* (PySAL – the library of the *Hotspot Analysis* plugin), all in QGIS's Python |
| Maps & charts | 10 map layouts (map, legend, scale bar, north arrow) + 3 chart layouts (QGIS Chart item: bar / scatter), saved in the project and exported as PNG |

## Repository layout

```
scripts/
  qgis_common.py, qgis_styles.py      start QGIS + settings + helpers; .qml style generators
  01_study_area_and_data.py           wards, grid, BBMP mask, Landsat / WorldCover / OSM lakes   -> data/raw
  02_lst_and_indices.py               cloud mask, median, LST, indices, clip                     -> data/processed
  03_landcover_classification.py      Random Forest + accuracy + reference points layer
  04_change_detection.py              CVA-filtered change, transition matrices, LST effect, UHI intensity
  05_ward_statistics.py               zonal statistics per ward
  06_regression_ols_gwr.py            OLS vs GWR, Moran's I of residuals
  07_hotspots_gistar.py               Getis-Ord Gi*, persistent / new hotspots
  08_validation.py                    LST cross-check, OSM lakes, sensitivity analysis
  09_qgis_project.py                  outputs/qgis/UHI_Bengaluru.qgz (styled layers)
  10_map_layouts.py                   print layouts -> outputs/maps/*.png (+ 2 matplotlib charts)
  11_compare_with_python_reference.py cross-check with the independent Python version
  12_build_presentation.py            the PowerPoint, built from outputs/tables
  run_all.py                          runs 01-12
  python_reference/                   independent pure-Python version (cross-check only)
outputs/tables/   every number used in the slides (CSV / XLSX)
outputs/maps/     figures (QGIS layouts, PNG)
outputs/qgis/     UHI_Bengaluru.qgz, uhi_bengaluru.gpkg, rasters/ (+ .qml), styles/
outputs/python_reference/tables/   results of the Python version (for step 11)
```

## How to reproduce (Windows, QGIS 4.4)

1. Install QGIS 4.4 (OSGeo4W). Everything runs with the Python that ships with QGIS.
2. One-time: add the four extra libraries QGIS does not include (Random Forest, GWR, PySAL, PowerPoint)
   to a project-local folder – no admin rights needed, QGIS itself is not changed:
   ```bat
   "C:\Program Files\QGIS 4.4.0\bin\python-qgis.bat" -m pip install --no-deps --target .qgis_pylibs -r requirements-qgis.txt
   ```
3. Run the pipeline (~10 min; the first run downloads ~250 MB):
   ```bat
   "C:\Program Files\QGIS 4.4.0\bin\python-qgis.bat" scripts\run_all.py
   ```
4. Open `outputs\qgis\UHI_Bengaluru.qgz` in QGIS.

Note: the public Overpass (OSM) servers are sometimes busy; step 1 tries four mirrors. The lakes are only used for
validation and map context.

## Cross-check

The analysis was also written independently in plain Python (`scripts/python_reference`, rasterio / GeoPandas).
Step 11 compares the two: all 19 checks are identical (`outputs/tables/qgis_vs_python_reference.csv`) – city
mean LST, classification accuracy, land-cover areas, transitions, ward means, OLS / GWR R² and hotspot counts.

## Limitations

Daytime (~10:30 am) images only; 3–7 images per season; 30 m mixed pixels; training labels from WorldCover 2020
rather than field data; two of the three 2020 images fall in the COVID-19 lockdown; 2022 ward map (BBMP has since
been reorganised under the Greater Bengaluru Authority).
