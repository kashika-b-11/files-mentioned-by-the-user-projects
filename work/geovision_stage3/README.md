# GeoVision AI - Module 3: Site Suitability Analysis

This module ranks optimal locations for new infrastructure using Module 1 village datasets and optional existing facilities from Module 2.

## Supported facility types

| Type | What it optimizes for |
|------|------------------------|
| **hospital** | High population demand, large service gaps, moderate terrain |
| **school** | Local population clusters, walkable catchment, gentle slopes |
| **veterinary** | Rural livestock areas, moderate spacing from existing centres |
| **telecom_tower** | Coverage gaps, higher elevation, terrain suitable for tower construction |

## Scoring model

Each village is scored on four weighted factors (0–100):

- **Demand** — population served within the facility service radius
- **Gap** — distance from the nearest existing facility of the same type
- **Terrain** — elevation range and local slope from Open-Meteo DEM
- **Access** — nearby village density as a connectivity proxy

Sites too close to an existing facility (below minimum spacing) are penalized and marked not recommended.

## Quick start (sample villages)

```powershell
python work/geovision_stage3/site_suitability_analyzer.py work/geovision_stage1/sample_villages.csv --facilities work/geovision_stage2/sample_facilities.csv --output outputs/stage3_sample_suitability.json --export-csv outputs/stage3_sample_suitability.csv --export-geojson outputs/stage3_sample_suitability.geojson
```

## Run all four facility types on LGD Himachal Pradesh data

Use a small `--limit` first while testing.

```powershell
python work/geovision_stage3/site_suitability_analyzer.py "C:\Users\HP\Desktop\LGD Village Database of Himachal Pradesh\Village_location.xlsx" --facilities work/geovision_stage2/sample_facilities.csv --types hospital,school,veterinary,telecom_tower --limit 50 --top 10 --output outputs/stage3_lgd_suitability.json
```

## Analyze specific facility types only

```powershell
python work/geovision_stage3/site_suitability_analyzer.py work/geovision_stage1/sample_villages.csv --facilities work/geovision_stage2/sample_facilities.csv --types hospital,telecom_tower --top 3
```

## Greenfield analysis (no existing facilities file)

Omit `--facilities` to treat all villages as candidates based on demand, terrain, and access only.

```powershell
python work/geovision_stage3/site_suitability_analyzer.py work/geovision_stage1/sample_villages.csv --types school,veterinary --top 5
```

## External services used

- **Open-Meteo Elevation API** — DEM elevation and local slope estimation

Internet access is required for elevation lookup.
