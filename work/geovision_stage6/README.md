# GeoVision AI - Module 6: GIS AI Assistant

This module answers spatial service questions using village and facility datasets.

## Examples

```powershell
python work/geovision_stage6/gis_ai_assistant.py work/geovision_stage1/sample_villages.csv --facilities work/geovision_stage2/sample_facilities.csv --query "Which villages are underserved?"

python work/geovision_stage6/gis_ai_assistant.py work/geovision_stage1/sample_villages.csv --facilities work/geovision_stage2/sample_facilities.csv --query "Show hospitals within 5 km."
```

## Arguments

- `villages` — path to village dataset from Module 1
- `--facilities` — optional facilities CSV or GeoJSON from Module 2
- `--accessibility` — optional accessibility report JSON or CSV from Module 2
- `--query` — natural language question (required)
- `--top` — maximum number of results to return
- `--output` — optional JSON answer export path

## Supported queries

- `Which villages are underserved?`
- `Show hospitals within 5 km.`
- `Show schools within 10 km.`
- `Which villages are underserved by veterinary centres?`

## Notes

- If you provide an accessibility report, the assistant uses recorded nearest facility distances.
- Otherwise, it calculates nearest service distances using the facility dataset.
