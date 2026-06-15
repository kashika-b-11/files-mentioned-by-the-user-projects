# GeoVision AI - Stage 1: GIS Data Quality Checker

This first module checks a village dataset before any GIS analysis is done.

## What it checks

- Duplicate village names
- Fully duplicate records
- Missing required data
- Wrong latitude/longitude values
- Invalid point geometry

## Expected CSV columns

Required:

- `village`
- `population`
- `latitude`
- `longitude`

Optional:

- `geometry`

The `geometry` column can contain WKT point values like:

```text
POINT(77.5946 12.9716)
```

## Run with the sample dataset

```powershell
python work/geovision_stage1/gis_quality_checker.py work/geovision_stage1/sample_villages.csv
```

## Using ArcGIS Living Atlas data

See `DATA_SOURCES.md` for notes on the two Living Atlas links.

For Stage 1, use a village or settlement layer exported as CSV. The Sentinel-2 Land Cover Explorer is better for later suitability analysis, while the HP Living Atlas browse link needs one exact dataset/layer selected before the checker can process it.

## Save a JSON report

```powershell
python work/geovision_stage1/gis_quality_checker.py work/geovision_stage1/sample_villages.csv --output outputs/stage1_quality_report.json
```

## Run against the discovered HP ArcGIS layer

```powershell
python work/geovision_stage1/gis_quality_checker.py --hp --output outputs/stage1_hp_quality_report.json --export-csv outputs/stage1_hp_loaded_rows.csv
```

The discovered HP layer currently appears to be a Himachal Pradesh boundary layer, not a village dataset. The checker reports this by flagging the missing `village` and `population` fields.

## Example result

If the dataset has two records for `Village A`, the system reports:

```text
Duplicate village name found: Village A
```
