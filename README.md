# GeoVision AI

Python-based GIS analysis toolkit for village data quality, accessibility, and site suitability — built for Himachal Pradesh and similar regional datasets.

Uses only the Python standard library plus free public APIs (OSRM, Open-Meteo, Overpass/OSM).

## Modules

| Module | Script | Purpose |
|--------|--------|---------|
| **1 — Data Quality** | `work/geovision_stage1/gis_quality_checker.py` | Validate village CSV/XLSX/SHP datasets |
| **2 — Accessibility** | `work/geovision_stage2/accessibility_analyzer.py` | Nearest facilities, road distance, travel time, terrain |
| **3 — Site Suitability** | `work/geovision_stage3/site_suitability_analyzer.py` | Rank optimal sites for hospitals, schools, veterinary centres, telecom towers |

## Quick start

```powershell
# Module 1 — quality check
python work/geovision_stage1/gis_quality_checker.py work/geovision_stage1/sample_villages.csv

# Module 2 — accessibility
python work/geovision_stage2/accessibility_analyzer.py work/geovision_stage1/sample_villages.csv --facilities work/geovision_stage2/sample_facilities.csv --types hospital,school

# Module 3 — site suitability
python work/geovision_stage3/site_suitability_analyzer.py work/geovision_stage1/sample_villages.csv --facilities work/geovision_stage2/sample_facilities.csv --types hospital,school,veterinary,telecom_tower
```

## Requirements

- Python 3.10+
- Internet access for elevation and routing APIs (Modules 2 and 3)

## Project structure

```text
work/
  geovision_stage1/   # GIS data quality checker
  geovision_stage2/   # Accessibility analysis
  geovision_stage3/   # Site suitability analysis
outputs/              # Sample run reports (JSON, CSV, GeoJSON)
```

See each module's `README.md` for detailed usage.
