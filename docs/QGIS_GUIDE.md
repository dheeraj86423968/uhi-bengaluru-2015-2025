# Showing the project in QGIS

Open `outputs/qgis/UHI_Bengaluru.qgz` (double-click, or *Project ▸ Open*). Layers are grouped:

| Group | Layers |
|---|---|
| Hotspots (Gi*) | Hotspot status 2015-2025, Gi* 2015 / 2020 / 2025, Ward mean LST 2025, Ward warming 2015-2025 |
| Regression (GWR 2025) | local R², NDBI effect, MNDWI effect, "not significant" overlays |
| Land cover & change | Change 2015-2025, Land cover 2015 / 2020 / 2025 |
| Spectral indices | NDVI / NDBI / MNDWI for each year |
| Land surface temperature | LST 2015 / 2020 / 2025 (°C) and LST relative to the city mean |
| Base layers | cluster labels, OSM lakes, BBMP boundary, BBMP wards, reference points (training data), false colour 2025 |

Tick a layer to show it. Use the *Identify* tool (i) on a ward to see all its numbers (LST per year,
% built-up / vegetation, Gi* z-score, status …).

**Print layouts** – *Project ▸ Layout Manager* lists the 10 layouts used in the slides (Fig 0 … Fig 10).
Open one and use *Layout ▸ Export as Image* to re-export it.

## Doing a step by hand (live demo)

The scripts call exactly these QGIS tools (*Processing ▸ Toolbox*, search by name):

1. **Fix geometries** – input `data/raw/BBMP_wards.geojson`, repair method *Structure* (6 of 243 wards are invalid).
2. **Reproject layer** – to *EPSG:32643 (WGS 84 / UTM zone 43N)*; then **Dissolve** for the BBMP boundary.
3. **Raster calculator (GDAL)** – cloud mask + LST for one scene: Input A = `st.tif`, Input B = `qa.tif`,
   output Float32, NoData −9999, formula
   `where((bitwise_and(B, 31) == 0) & (A > 0), A * 0.00341802 + 149.0 - 273.15, -9999)`
   (QA_PIXEL bits 0–4 = fill, dilated cloud, cirrus, cloud, shadow).
4. **Cell statistics** – all LST rasters of a year, statistic *Median*, *Ignore NoData* ticked.
5. **Raster Calculator** (*Raster ▸ Raster Calculator*) – `("nir@1" - "red@1") / ("nir@1" + "red@1")` for NDVI;
   NDBI = (SWIR1 − NIR)/(SWIR1 + NIR); MNDWI = (Green − SWIR1)/(Green + SWIR1).
6. **Rasterize (vector to raster)** – BBMP boundary, burn value 1, 30 m → the mask; clip a raster with the GDAL
   Raster calculator `where(B == 1, A, -9999)` (keeps the pixel grid exactly).
7. **Raster calculator (GDAL)** – change detection: `A * 10 + B` with A = land cover 2015, B = land cover 2025
   (21 = vegetation → built-up), then **Raster layer unique values report** for the area of each code.
8. **Zonal statistics** – input = wards, raster = LST, statistic = Mean; **Zonal histogram** for land-cover %.
9. Hotspots – the **Hotspot Analysis** plugin (needs PySAL in the QGIS Python) on `ward_stats`, field `LST_2025`,
   queen contiguity; compare its z-scores with the `Gi_z_<year>` fields of the `hotspots_gistar` layer.
10. **Print layout** – *Project ▸ New Print Layout*: Add Map, Legend, Scale Bar, North Arrow, Label ▸ Export as Image.

## Styles

Raster layers pick up the `.qml` of the same name in `outputs/qgis/rasters/` automatically. For a GeoPackage layer:
*Layer Properties ▸ Symbology ▸ Style ▸ Load Style…* and pick a file from `outputs/qgis/styles/`.
