# GeoVision AI - Module 4: AI Recommendation Engine

This module selects top candidate village locations for a new facility using the Module 3 site suitability scoring model.

## What it does

- Accepts a village dataset from Stage 1
- Optionally loads existing facility locations from Stage 2
- Uses Module 3 scoring to rank candidate sites
- Supports a simple natural language prompt such as:
  - `Suggest 3 locations for a new veterinary centre.`
  - `Recommend 5 sites for a hospital.`
  - `Show 2 top telecom tower candidates.`

## Usage

```powershell
python work/geovision_stage4/recommendation_engine.py work/geovision_stage1/sample_villages.csv --query "Suggest 3 locations for a new veterinary centre." --facilities work/geovision_stage2/sample_facilities.csv
```

## Arguments

- `villages` — path to a village CSV/XLSX/SHP dataset
- `--facilities` — optional existing facilities CSV or GeoJSON
- `--facility-type` — one of `hospital`, `school`, `veterinary`, `telecom_tower`
- `--recommendations` — how many sites to return (default: 3)
- `--query` — natural language prompt to extract facility type and recommendation count
- `--output` — optional JSON report path
- `--export-csv` — optional CSV export path
- `--export-geojson` — optional GeoJSON export path

## Example

```powershell
python work/geovision_stage4/recommendation_engine.py work/geovision_stage1/sample_villages.csv \
  --query "Suggest 3 locations for a new veterinary centre." \
  --facilities work/geovision_stage2/sample_facilities.csv \
  --export-csv outputs/stage4_veterinary_recommendations.csv
```
