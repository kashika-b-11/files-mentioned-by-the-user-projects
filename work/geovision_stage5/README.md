# GeoVision AI - Module 5: Report Generator

This module generates final reports from Module 3 or Module 4 output files in:

- PDF
- Word (`.docx`)
- PowerPoint (`.pptx`)

## Requirements

- Python 3.10+
- `python-docx`
- `python-pptx`
- `fpdf`

You can install the dependencies with:

```powershell
python -m pip install python-docx python-pptx fpdf
```

## Usage

```powershell
python work/geovision_stage5/report_generator.py outputs/stage3_sample_suitability.json
```

This command generates:

- `outputs/stage3_sample_suitability.pdf`
- `outputs/stage3_sample_suitability.docx`
- `outputs/stage3_sample_suitability.pptx`

## Custom output paths

```powershell
python work/geovision_stage5/report_generator.py outputs/stage3_sample_suitability.json \
  --pdf outputs/stage5_report.pdf \
  --word outputs/stage5_report.docx \
  --pptx outputs/stage5_report.pptx
```

## Top recommendations

Use `--top` to control how many recommendations appear in each report.

```powershell
python work/geovision_stage5/report_generator.py outputs/stage3_sample_suitability.json --top 10
```

## Supported input formats

- `*.json` (Module 3 or Module 4 report output)
- `*.csv` (recommendation table)
