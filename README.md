# GeoVision AI

Python-based GIS analysis toolkit for village data quality, accessibility, and site suitability — built for Himachal Pradesh and similar regional datasets.

Uses only the Python standard library plus free public APIs (OSRM, Open-Meteo, Overpass/OSM).

## Modules

| Module | Script | Purpose |
|--------|--------|---------|
| **1 — Data Quality** | `work/geovision_stage1/gis_quality_checker.py` | Validate village CSV/XLSX/SHP datasets |
| **2 — Accessibility** | `work/geovision_stage2/accessibility_analyzer.py` | Nearest facilities, road distance, travel time, terrain |
| **3 — Site Suitability** | `work/geovision_stage3/site_suitability_analyzer.py` | Rank optimal sites for hospitals, schools, veterinary centres, telecom towers |
| **4 — AI Recommendations** | `work/geovision_stage4/recommendation_engine.py` | Recommend top site candidates using Module 3 suitability scores and natural language prompts |
| **5 — Report Generator** | `work/geovision_stage5/report_generator.py` | Automatically create PDF, Word, and PowerPoint reports from Module 3/4 output |
| **6 — GIS AI Assistant** | `work/geovision_stage6/gis_ai_assistant.py` | Answer service coverage questions like underserved villages and proximity queries |

## Quick start

```powershell
# Module 1 — quality check
python work/geovision_stage1/gis_quality_checker.py work/geovision_stage1/sample_villages.csv

# Module 2 — accessibility
python work/geovision_stage2/accessibility_analyzer.py work/geovision_stage1/sample_villages.csv --facilities work/geovision_stage2/sample_facilities.csv --types hospital,school

# Module 3 — site suitability
python work/geovision_stage3/site_suitability_analyzer.py work/geovision_stage1/sample_villages.csv --facilities work/geovision_stage2/sample_facilities.csv --types hospital,school,veterinary,telecom_tower
# Module 4 — AI recommendation engine
python work/geovision_stage4/recommendation_engine.py work/geovision_stage1/sample_villages.csv --query "Suggest 3 locations for a new veterinary centre." --facilities work/geovision_stage2/sample_facilities.csv
# Module 5 — report generator
python work/geovision_stage5/report_generator.py outputs/stage3_sample_suitability.json
# Module 6 — GIS AI Assistant
python work/geovision_stage6/gis_ai_assistant.py work/geovision_stage1/sample_villages.csv --facilities work/geovision_stage2/sample_facilities.csv --query "Which villages are underserved?"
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
