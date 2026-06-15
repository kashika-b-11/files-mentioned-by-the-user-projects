# GeoVision AI Dataset Notes

You shared these ArcGIS Living Atlas links:

1. `https://livingatlas.arcgis.com/landcoverexplorer/#mapCenter=-62.54228%2C-33.91918%2C11.00&mode=step&timeExtent=2017%2C2025&year=2025`
2. `https://livingatlas.arcgis.com/en/browse/?q=HP#q=HP&d=2`

## How they fit into GeoVision AI

### Sentinel-2 Land Cover Explorer

This is a land-use/land-cover raster dataset viewer. It is excellent for later modules:

- Site suitability analysis
- Environmental/terrain screening
- Land-cover change analytics
- Map/report generation

It is not the best input for Stage 1's village data quality checker because Stage 1 needs tabular or vector village records.

### Living Atlas search for HP

This is a search result page, not a single dataset. To use it in Stage 1, open one result and copy the actual layer URL or item URL.

The best Stage 1 dataset type is a point or polygon feature layer with village fields, such as:

- village name
- population
- latitude
- longitude
- geometry

## Stage 1 usable inputs

The current checker supports CSV files with:

```text
village,population,latitude,longitude,geometry
```

For ArcGIS Living Atlas data, export or download the selected layer as CSV/GeoJSON first, then run:

```powershell
python work/geovision_stage1/gis_quality_checker.py path\to\village_dataset.csv --output outputs/stage1_quality_report.json
```

## What we should use next

For Stage 1, choose one specific village/settlement layer from the HP Living Atlas search results.

For later stages, keep the Sentinel-2 Land Cover Explorer dataset for site suitability scoring.

