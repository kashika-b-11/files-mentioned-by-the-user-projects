"""Module 5: Report Generator for GeoVision AI.

Generates summary reports from Module 3 / Module 4 output files in PDF, Word, and PowerPoint formats.
"""

from __future__ import annotations

import argparse
import csv
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from docx import Document
from docx.enum.text import WD_PARAGRAPH_ALIGNMENT
from docx.shared import Inches
from fpdf import FPDF
from pptx import Presentation
from pptx.enum.text import PP_ALIGN
from pptx.util import Inches as PptInches

SUPPORTED_EXTENSIONS = {".json", ".csv"}


def load_json_report(path: Path) -> dict[str, Any]:
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def load_csv_report(path: Path) -> dict[str, Any]:
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        recommendations = [dict(row) for row in reader]

    facility_type = None
    if recommendations:
        facility_type = recommendations[0].get("facility_type")

    return {
        "module": "csv_recommendations",
        "query": None,
        "facility_type": facility_type,
        "recommendations": recommendations,
        "summary": {},
        "generated_at": datetime.utcnow().isoformat() + "Z",
    }


def resolve_report(path: Path) -> dict[str, Any]:
    suffix = path.suffix.lower()
    if suffix == ".json":
        return load_json_report(path)
    if suffix == ".csv":
        return load_csv_report(path)
    raise ValueError(f"Unsupported report format: {suffix}")


def normalize_report(report: dict[str, Any]) -> dict[str, Any]:
    facility_type = report.get("facility_type")
    if not facility_type:
        facility_type = report.get("module")

    recommendations = report.get("recommendations") or report.get("results") or []
    if isinstance(recommendations, dict):
        recommendations = [recommendations]

    if not facility_type and recommendations:
        first_type = recommendations[0].get("facility_type")
        if all(item.get("facility_type") == first_type for item in recommendations):
            facility_type = first_type

    return {
        "title": report.get("title") or "GeoVision AI Report",
        "generated_at": report.get("generated_at") or datetime.now(timezone.utc).isoformat(),
        "source": report.get("module", "unknown"),
        "query": report.get("query"),
        "facility_type": facility_type or "mixed",
        "village_count": report.get("villages_evaluated") or report.get("village_count") or None,
        "existing_facility_count": report.get("existing_facility_count"),
        "top_n": report.get("top_per_type") or report.get("recommendations") or len(recommendations),
        "summary": report.get("summary", {}),
        "recommendations": recommendations,
    }


def humanize_field(value: Any) -> str:
    if value is None:
        return "N/A"
    if isinstance(value, (int, float)):
        return str(value)
    return str(value)


def latin1_safe(value: Any) -> str:
    text = humanize_field(value)
    return text.encode("latin-1", "replace").decode("latin-1")


def build_pdf(path: Path, report: dict[str, Any], max_rows: int) -> None:
    pdf = FPDF()
    pdf.add_page()
    pdf.set_auto_page_break(auto=True, margin=15)
    pdf.set_font("Arial", "B", 16)
    pdf.cell(0, 11, latin1_safe(report["title"]), ln=True)
    pdf.set_font("Arial", size=10)
    pdf.cell(0, 8, latin1_safe(f"Generated: {report['generated_at']}"), ln=True)
    pdf.cell(0, 8, latin1_safe(f"Facility type: {report['facility_type']}"), ln=True)
    if report["query"]:
        pdf.multi_cell(0, 8, latin1_safe(f"Prompt: {report['query']}"))
    pdf.ln(4)

    pdf.set_font("Arial", "B", 12)
    pdf.cell(0, 8, "Summary", ln=True)
    pdf.set_font("Arial", size=10)
    pdf.cell(0, 6, f"Module source: {report['source']}", ln=True)
    if report["village_count"] is not None:
        pdf.cell(0, 6, f"Villages evaluated: {report['village_count']}", ln=True)
    if report["existing_facility_count"] is not None:
        pdf.cell(0, 6, f"Existing facilities: {report['existing_facility_count']}", ln=True)
    if report["summary"]:
        for key, value in report["summary"].items():
            label = key.replace("_", " ").title()
            pdf.multi_cell(0, 6, latin1_safe(f"{label}: {humanize_field(value)}"))
    pdf.ln(4)

    pdf.set_font("Arial", "B", 12)
    pdf.cell(0, 8, f"Top {max_rows} Recommendations", ln=True)
    pdf.set_font("Arial", size=10)

    table_cols = ["Rank", "Village", "Score", "Recommendation"]
    widths = [14, 70, 24, 82]
    for col, width in zip(table_cols, widths):
        pdf.cell(width, 7, col, border=1)
    pdf.ln()

    for item in report["recommendations"][:max_rows]:
        row = [
            latin1_safe(item.get("rank") or item.get("Rank") or "-"),
            latin1_safe(item.get("village") or item.get("Village") or item.get("village_name") or "-"),
            latin1_safe(item.get("suitability_score") or item.get("score") or "-"),
            latin1_safe(item.get("recommendation") or item.get("Recommendation") or "-"),
        ]
        for value, width in zip(row, widths):
            pdf.cell(width, 7, value, border=1)
        pdf.ln()

    path.parent.mkdir(parents=True, exist_ok=True)
    pdf.output(str(path))


def build_docx(path: Path, report: dict[str, Any], max_rows: int) -> None:
    document = Document()
    document.add_heading(report["title"], level=1)
    subtitle = document.add_paragraph()
    subtitle.add_run(f"Generated: {report['generated_at']}").italic = True
    subtitle.alignment = WD_PARAGRAPH_ALIGNMENT.LEFT

    document.add_paragraph(f"Facility type: {report['facility_type']}")
    if report["query"]:
        document.add_paragraph(f"Prompt: {report['query']}")

    document.add_heading("Summary", level=2)
    summary = document.add_paragraph()
    summary.add_run(f"Module source: {report['source']}")
    if report["village_count"] is not None:
        summary.add_run(f"\nVillages evaluated: {report['village_count']}")
    if report["existing_facility_count"] is not None:
        summary.add_run(f"\nExisting facilities: {report['existing_facility_count']}")
    if report["summary"]:
        for key, value in report["summary"].items():
            summary.add_run(f"\n{key.replace('_', ' ').title()}: {humanize_field(value)}")

    document.add_heading(f"Top {max_rows} Recommendations", level=2)
    table = document.add_table(rows=1, cols=4)
    hdr_cells = table.rows[0].cells
    hdr_cells[0].text = "Rank"
    hdr_cells[1].text = "Village"
    hdr_cells[2].text = "Score"
    hdr_cells[3].text = "Recommendation"

    for item in report["recommendations"][:max_rows]:
        row_cells = table.add_row().cells
        row_cells[0].text = humanize_field(item.get("rank") or item.get("Rank") or "-")
        row_cells[1].text = humanize_field(item.get("village") or item.get("Village") or item.get("village_name") or "-")
        row_cells[2].text = humanize_field(item.get("suitability_score") or item.get("score") or "-")
        row_cells[3].text = humanize_field(item.get("recommendation") or item.get("Recommendation") or "-")

    document.add_page_break()
    document.save(str(path))


def build_pptx(path: Path, report: dict[str, Any], max_rows: int) -> None:
    prs = Presentation()
    title_slide_layout = prs.slide_layouts[0]
    slide = prs.slides.add_slide(title_slide_layout)
    title = slide.shapes.title
    subtitle = slide.placeholders[1]
    title.text = report["title"]
    subtitle.text = (
        f"Generated: {report['generated_at']}\n"
        f"Facility type: {report['facility_type']}\n"
        f"Source: {report['source']}"
    )

    bullet_slide_layout = prs.slide_layouts[1]
    summary_slide = prs.slides.add_slide(bullet_slide_layout)
    summary_slide.shapes.title.text = "Summary"
    body = summary_slide.shapes.placeholders[1].text_frame
    body.text = f"Facility type: {report['facility_type']}"
    if report["query"]:
        p = body.add_paragraph()
        p.text = f"Prompt: {report['query']}"
        p.level = 1
    if report["village_count"] is not None:
        p = body.add_paragraph()
        p.text = f"Villages evaluated: {report['village_count']}"
        p.level = 1
    if report["existing_facility_count"] is not None:
        p = body.add_paragraph()
        p.text = f"Existing facilities: {report['existing_facility_count']}"
        p.level = 1

    if report["summary"]:
        for key, value in report["summary"].items():
            p = body.add_paragraph()
            p.text = f"{key.replace('_', ' ').title()}: {humanize_field(value)}"
            p.level = 1

    details_slide = prs.slides.add_slide(bullet_slide_layout)
    details_slide.shapes.title.text = f"Top {max_rows} Recommendations"
    body = details_slide.shapes.placeholders[1].text_frame
    for item in report["recommendations"][:max_rows]:
        text = (
            f"#{humanize_field(item.get('rank') or item.get('Rank') or '-')}: "
            f"{humanize_field(item.get('village') or item.get('Village') or item.get('village_name') or '-')}")
        p = body.add_paragraph()
        p.text = text
        p.level = 0
        p.alignment = PP_ALIGN.LEFT
        score_text = f"Score: {humanize_field(item.get('suitability_score') or item.get('score') or '-')}, Recommendation: {humanize_field(item.get('recommendation') or item.get('Recommendation') or '-') }"
        p = body.add_paragraph()
        p.text = score_text
        p.level = 1

    prs.save(str(path))


def build_reports(
    input_path: Path,
    pdf_path: Path | None,
    word_path: Path | None,
    pptx_path: Path | None,
    max_rows: int,
    title: str | None,
) -> int:
    if input_path.suffix.lower() not in SUPPORTED_EXTENSIONS:
        print(f"Unsupported input format: {input_path.suffix}")
        return 1

    report = resolve_report(input_path)
    normalized = normalize_report(report)
    if title:
        normalized["title"] = title

    if pdf_path:
        build_pdf(pdf_path, normalized, max_rows)
        print(f"PDF report generated: {pdf_path}")
    if word_path:
        build_docx(word_path, normalized, max_rows)
        print(f"Word report generated: {word_path}")
    if pptx_path:
        build_pptx(pptx_path, normalized, max_rows)
        print(f"PowerPoint report generated: {pptx_path}")

    return 0


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Generate PDF, Word, and PowerPoint reports from GeoVision Module 3 or Module 4 output."
    )
    parser.add_argument("input", help="Path to a JSON or CSV recommendations report.")
    parser.add_argument("--pdf", help="Output PDF file path.")
    parser.add_argument("--word", help="Output Word .docx file path.")
    parser.add_argument("--pptx", help="Output PowerPoint .pptx file path.")
    parser.add_argument("--title", help="Custom report title.")
    parser.add_argument("--top", type=int, default=5, help="Number of top recommendations to include.")
    args = parser.parse_args()

    input_path = Path(args.input)
    if not input_path.exists():
        print(f"Input file not found: {input_path}")
        return 1

    if not (args.pdf or args.word or args.pptx):
        base = input_path.with_suffix("")
        args.pdf = str(base.with_suffix(".pdf"))
        args.word = str(base.with_suffix(".docx"))
        args.pptx = str(base.with_suffix(".pptx"))

    return build_reports(
        input_path=input_path,
        pdf_path=Path(args.pdf) if args.pdf else None,
        word_path=Path(args.word) if args.word else None,
        pptx_path=Path(args.pptx) if args.pptx else None,
        max_rows=args.top,
        title=args.title,
    )


if __name__ == "__main__":
    raise SystemExit(main())
