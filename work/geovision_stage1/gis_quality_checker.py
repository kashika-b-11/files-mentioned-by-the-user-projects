"""Stage 1 GIS Data Quality Checker for GeoVision AI.

This version focuses on village datasets in CSV, XLSX, or SHP format and uses only the Python
standard library so it can run without setup friction.
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import struct
import xml.etree.ElementTree as ET
import zipfile
from collections import Counter, defaultdict
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Iterable
from urllib.parse import urlencode
from urllib.request import urlopen


REQUIRED_COLUMNS = ["village", "population", "latitude", "longitude"]
ARCGIS_HP_LAYER_URL = (
    "https://services5.arcgis.com/U8xJBTiAx2RGR2e2/ArcGIS/rest/services/"
    "Map1_WFL1/FeatureServer/6"
)
POINT_WKT_RE = re.compile(
    r"^POINT\s*\(\s*(?P<longitude>[+-]?\d+(?:\.\d+)?)\s+"
    r"(?P<latitude>[+-]?\d+(?:\.\d+)?)\s*\)$",
    re.IGNORECASE,
)


@dataclass
class QualityIssue:
    row: int | None
    issue_type: str
    severity: str
    message: str
    field: str | None = None
    value: str | None = None


def normalize_header(header: str) -> str:
    return header.strip().lower().replace(" ", "_")


def load_csv(path: Path) -> tuple[list[dict[str, str]], list[str]]:
    with path.open("r", encoding="utf-8-sig", newline="") as csv_file:
        reader = csv.DictReader(csv_file)
        if reader.fieldnames is None:
            return [], []

        original_headers = reader.fieldnames
        normalized_headers = [normalize_header(header) for header in original_headers]

        rows: list[dict[str, str]] = []
        for raw_row in reader:
            row = {}
            for original, normalized in zip(original_headers, normalized_headers):
                row[normalized] = (raw_row.get(original) or "").strip()
            rows.append(row)

        return rows, normalized_headers


def _rows_from_table(headers: list[str], table_rows: list[list[str]]) -> tuple[list[dict[str, str]], list[str]]:
    normalized_headers = [normalize_header(header) for header in headers]
    rows: list[dict[str, str]] = []
    for table_row in table_rows:
        row = {}
        for index, normalized in enumerate(normalized_headers):
            value = table_row[index] if index < len(table_row) else ""
            row[normalized] = (value or "").strip()
        rows.append(row)
    return rows, normalized_headers


def load_xlsx(path: Path) -> tuple[list[dict[str, str]], list[str]]:
    namespace = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
    with zipfile.ZipFile(path) as workbook:
        shared_strings: list[str] = []
        if "xl/sharedStrings.xml" in workbook.namelist():
            shared_root = ET.fromstring(workbook.read("xl/sharedStrings.xml"))
            for shared_item in shared_root.findall(".//m:si", namespace):
                parts = [part.text or "" for part in shared_item.findall(".//m:t", namespace)]
                shared_strings.append("".join(parts))

        sheet_name = "xl/worksheets/sheet1.xml"
        if sheet_name not in workbook.namelist():
            sheet_candidates = sorted(name for name in workbook.namelist() if name.startswith("xl/worksheets/sheet"))
            if not sheet_candidates:
                raise ValueError(f"No worksheet found in workbook: {path}")
            sheet_name = sheet_candidates[0]

        sheet_root = ET.fromstring(workbook.read(sheet_name))
        table_rows: list[list[str]] = []
        for sheet_row in sheet_root.findall(".//m:sheetData/m:row", namespace):
            row_values: list[str] = []
            for cell in sheet_row.findall("m:c", namespace):
                cell_type = cell.get("t")
                value_node = cell.find("m:v", namespace)
                if value_node is None or value_node.text is None:
                    row_values.append("")
                elif cell_type == "s":
                    row_values.append(shared_strings[int(value_node.text)])
                else:
                    row_values.append(value_node.text)
            if row_values:
                table_rows.append(row_values)

    if not table_rows:
        return [], []

    headers = table_rows[0]
    return _rows_from_table(headers, table_rows[1:])


def _read_dbf_schema(data: bytes) -> tuple[int, int, list[tuple[str, str, int]]]:
    record_count = struct.unpack("<I", data[4:8])[0]
    header_length = struct.unpack("<H", data[8:10])[0]
    record_length = struct.unpack("<H", data[10:12])[0]
    fields: list[tuple[str, str, int]] = []
    position = 32
    while position < header_length - 1:
        name = data[position : position + 11].split(b"\x00")[0].decode("ascii", errors="replace")
        field_type = chr(data[position + 11])
        field_length = data[position + 16]
        fields.append((name, field_type, field_length))
        position += 32
    return record_count, record_length, fields


def _decode_dbf_field(raw_value: bytes, field_type: str) -> str:
    text = raw_value.decode("latin-1", errors="replace").strip()
    if field_type in {"N", "F"}:
        return text
    return text.strip()


def load_dbf(path: Path) -> tuple[list[dict[str, str]], list[str]]:
    data = path.read_bytes()
    record_count, record_length, fields = _read_dbf_schema(data)
    header_length = struct.unpack("<H", data[8:10])[0]
    normalized_fields = [normalize_header(name) for name, _, _ in fields]

    rows: list[dict[str, str]] = []
    offset = header_length
    for _ in range(record_count):
        record = data[offset : offset + record_length]
        offset += record_length
        if not record or record[0:1] == b"*":
            continue

        row: dict[str, str] = {}
        field_offset = 1
        for normalized, (_, field_type, field_length) in zip(normalized_fields, fields):
            raw_value = record[field_offset : field_offset + field_length]
            row[normalized] = _decode_dbf_field(raw_value, field_type)
            field_offset += field_length
        rows.append(row)

    return rows, normalized_fields


def load_shapefile_points(path: Path) -> tuple[list[dict[str, str]], list[str]]:
    dbf_path = path.with_suffix(".dbf")
    if not dbf_path.exists():
        raise FileNotFoundError(f"Shapefile DBF not found: {dbf_path}")

    rows, headers = load_dbf(dbf_path)
    shp_data = path.read_bytes()
    if len(shp_data) < 100:
        raise ValueError(f"Shapefile is too small: {path}")

    coordinates: list[tuple[float, float]] = []
    offset = 100
    while offset + 28 <= len(shp_data):
        content_words = struct.unpack(">i", shp_data[offset + 4 : offset + 8])[0]
        record_bytes = content_words * 2
        record = shp_data[offset + 8 : offset + 8 + record_bytes]
        offset += 8 + record_bytes
        if len(record) < 20:
            continue
        shape_type = struct.unpack("<i", record[0:4])[0]
        if shape_type != 1 or len(record) < 20:
            continue
        longitude, latitude = struct.unpack("<dd", record[4:20])
        coordinates.append((longitude, latitude))

    for index, row in enumerate(rows):
        if index >= len(coordinates):
            break
        longitude, latitude = coordinates[index]
        row.setdefault("longitude", str(longitude))
        row.setdefault("latitude", str(latitude))
        row.setdefault("geometry", f"POINT({longitude} {latitude})")

    return rows, sorted(set(headers) | {"latitude", "longitude", "geometry"})


def load_dataset(path: Path) -> tuple[list[dict[str, str]], list[str], str]:
    suffix = path.suffix.lower()

    if suffix == ".csv":
        rows, headers = load_csv(path)
        loader = "csv"
    elif suffix in {".xlsx", ".xlsm"}:
        rows, headers = load_xlsx(path)
        loader = "xlsx"
    elif suffix == ".shp":
        rows, headers = load_shapefile_points(path)
        loader = "shp"
    else:
        raise ValueError(f"Unsupported dataset format: {suffix}. Use CSV, XLSX, or SHP.")

    return rows, headers, loader


def load_arcgis_feature_layer(url: str, limit: int = 2000) -> tuple[list[dict[str, str]], list[str]]:
    query_url = f"{url.rstrip('/')}/query"
    params = urlencode(
        {
            "f": "json",
            "where": "1=1",
            "outFields": "*",
            "returnGeometry": "true",
            "outSR": "4326",
            "resultRecordCount": str(limit),
        }
    )

    with urlopen(f"{query_url}?{params}", timeout=30) as response:
        payload = json.loads(response.read().decode("utf-8"))

    if "error" in payload:
        error = payload["error"]
        message = error.get("message", "Unknown ArcGIS error")
        details = "; ".join(error.get("details", []))
        raise RuntimeError(f"{message}. {details}".strip())

    rows = []
    headers: set[str] = set()
    for feature in payload.get("features", []):
        attributes = feature.get("attributes") or {}
        geometry = feature.get("geometry") or {}
        row = {normalize_header(str(key)): "" if value is None else str(value) for key, value in attributes.items()}

        longitude, latitude = extract_feature_coordinates(geometry)
        if latitude is not None:
            row.setdefault("latitude", str(latitude))
        if longitude is not None:
            row.setdefault("longitude", str(longitude))
        if latitude is not None and longitude is not None:
            row.setdefault("geometry", f"POINT({longitude} {latitude})")

        headers.update(row.keys())
        rows.append(row)

    return rows, sorted(headers)


def extract_feature_coordinates(geometry: dict) -> tuple[float | None, float | None]:
    if "x" in geometry and "y" in geometry:
        longitude = parse_number(str(geometry.get("x")))
        latitude = parse_number(str(geometry.get("y")))
        return longitude, latitude

    if geometry.get("rings"):
        points = [point for ring in geometry["rings"] for point in ring if len(point) >= 2]
        if not points:
            return None, None
        longitude = sum(point[0] for point in points) / len(points)
        latitude = sum(point[1] for point in points) / len(points)
        return longitude, latitude

    if geometry.get("paths"):
        points = [point for path in geometry["paths"] for point in path if len(point) >= 2]
        if not points:
            return None, None
        longitude = sum(point[0] for point in points) / len(points)
        latitude = sum(point[1] for point in points) / len(points)
        return longitude, latitude

    return None, None


def parse_number(value: str) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def guess_village_field(headers: Iterable[str]) -> str | None:
    candidates = [
        "village",
        "village_name",
        "village_na",
        "vill_name",
        "name",
        "nam",
        "locality",
        "settlement",
    ]
    header_set = set(headers)
    return next((candidate for candidate in candidates if candidate in header_set), None)


def guess_population_field(headers: Iterable[str]) -> str | None:
    candidates = [
        "population",
        "total_popu",
        "total_population_village",
        "pop",
        "tot_pop",
        "total_pop",
        "population_2011",
        "pop2011",
    ]
    header_set = set(headers)
    return next((candidate for candidate in candidates if candidate in header_set), None)


def adapt_rows_for_stage1(rows: list[dict[str, str]], headers: list[str]) -> tuple[list[dict[str, str]], list[str], dict]:
    village_field = guess_village_field(headers)
    population_field = guess_population_field(headers)
    adapted_rows = []

    for row in rows:
        adapted = dict(row)
        if village_field and "village" not in adapted:
            adapted["village"] = row.get(village_field, "")
        if population_field and "population" not in adapted:
            adapted["population"] = row.get(population_field, "")
        adapted_rows.append(adapted)

    adapted_headers = sorted(set(headers) | set().union(*(row.keys() for row in adapted_rows), REQUIRED_COLUMNS))
    metadata = {
        "field_mapping": {
            "village": village_field or "village",
            "population": population_field or "population",
            "latitude": "latitude",
            "longitude": "longitude",
        }
    }
    return adapted_rows, adapted_headers, metadata


def check_required_columns(headers: Iterable[str]) -> list[QualityIssue]:
    header_set = set(headers)
    issues = []

    for column in REQUIRED_COLUMNS:
        if column not in header_set:
            issues.append(
                QualityIssue(
                    row=None,
                    issue_type="missing_column",
                    severity="critical",
                    field=column,
                    value=None,
                    message=f"Required column missing: {column}",
                )
            )

    return issues


def check_missing_data(rows: list[dict[str, str]]) -> list[QualityIssue]:
    issues = []

    for index, row in enumerate(rows, start=2):
        for column in REQUIRED_COLUMNS:
            if not row.get(column):
                issues.append(
                    QualityIssue(
                        row=index,
                        issue_type="missing_data",
                        severity="high",
                        field=column,
                        value=row.get(column, ""),
                        message=f"Missing data in column '{column}'",
                    )
                )

    return issues


def check_duplicate_villages(rows: list[dict[str, str]]) -> list[QualityIssue]:
    issues = []
    villages = [row.get("village", "").strip().lower() for row in rows if row.get("village")]
    duplicate_names = {name for name, count in Counter(villages).items() if count > 1}

    for index, row in enumerate(rows, start=2):
        village = row.get("village", "").strip()
        if village and village.lower() in duplicate_names:
            issues.append(
                QualityIssue(
                    row=index,
                    issue_type="duplicate_village",
                    severity="medium",
                    field="village",
                    value=village,
                    message=f"Duplicate village name found: {village}",
                )
            )

    return issues


def check_duplicate_records(rows: list[dict[str, str]]) -> list[QualityIssue]:
    issues = []
    record_rows: defaultdict[tuple[tuple[str, str], ...], list[int]] = defaultdict(list)

    for index, row in enumerate(rows, start=2):
        record_key = tuple(sorted((key, value.strip().lower()) for key, value in row.items()))
        record_rows[record_key].append(index)

    for row_numbers in record_rows.values():
        if len(row_numbers) <= 1:
            continue

        first_row = row_numbers[0]
        for row_number in row_numbers:
            issues.append(
                QualityIssue(
                    row=row_number,
                    issue_type="duplicate_record",
                    severity="medium",
                    message=f"Fully duplicate record found. Matches row {first_row}.",
                )
            )

    return issues


def check_coordinates(rows: list[dict[str, str]]) -> list[QualityIssue]:
    issues = []

    for index, row in enumerate(rows, start=2):
        latitude_value = row.get("latitude", "")
        longitude_value = row.get("longitude", "")
        latitude = parse_number(latitude_value)
        longitude = parse_number(longitude_value)

        if latitude is None:
            issues.append(
                QualityIssue(
                    row=index,
                    issue_type="wrong_coordinate",
                    severity="high",
                    field="latitude",
                    value=latitude_value,
                    message="Latitude must be a number.",
                )
            )
        elif not -90 <= latitude <= 90:
            issues.append(
                QualityIssue(
                    row=index,
                    issue_type="wrong_coordinate",
                    severity="high",
                    field="latitude",
                    value=latitude_value,
                    message="Latitude must be between -90 and 90.",
                )
            )

        if longitude is None:
            issues.append(
                QualityIssue(
                    row=index,
                    issue_type="wrong_coordinate",
                    severity="high",
                    field="longitude",
                    value=longitude_value,
                    message="Longitude must be a number.",
                )
            )
        elif not -180 <= longitude <= 180:
            issues.append(
                QualityIssue(
                    row=index,
                    issue_type="wrong_coordinate",
                    severity="high",
                    field="longitude",
                    value=longitude_value,
                    message="Longitude must be between -180 and 180.",
                )
            )

    return issues


def check_geometry(rows: list[dict[str, str]]) -> list[QualityIssue]:
    issues = []

    for index, row in enumerate(rows, start=2):
        geometry = row.get("geometry", "").strip()
        if not geometry:
            continue

        match = POINT_WKT_RE.match(geometry)
        if match is None:
            issues.append(
                QualityIssue(
                    row=index,
                    issue_type="invalid_geometry",
                    severity="high",
                    field="geometry",
                    value=geometry,
                    message="Geometry must be a valid WKT POINT(longitude latitude).",
                )
            )
            continue

        latitude = parse_number(match.group("latitude"))
        longitude = parse_number(match.group("longitude"))
        if latitude is None or longitude is None or not (-90 <= latitude <= 90 and -180 <= longitude <= 180):
            issues.append(
                QualityIssue(
                    row=index,
                    issue_type="invalid_geometry",
                    severity="high",
                    field="geometry",
                    value=geometry,
                    message="Geometry point coordinates are outside valid latitude/longitude bounds.",
                )
            )

    return issues


def build_report(dataset: str, rows: list[dict[str, str]], headers: list[str], metadata: dict | None = None) -> dict:
    issues: list[QualityIssue] = []
    issues.extend(check_required_columns(headers))

    if not any(issue.issue_type == "missing_column" for issue in issues):
        issues.extend(check_missing_data(rows))
        issues.extend(check_duplicate_villages(rows))
        issues.extend(check_duplicate_records(rows))
        issues.extend(check_coordinates(rows))
        issues.extend(check_geometry(rows))

    issue_counts = Counter(issue.issue_type for issue in issues)
    severity_counts = Counter(issue.severity for issue in issues)

    return {
        "dataset": dataset,
        "total_rows": len(rows),
        "total_issues": len(issues),
        "metadata": metadata or {},
        "columns": headers,
        "issue_counts": dict(sorted(issue_counts.items())),
        "severity_counts": dict(sorted(severity_counts.items())),
        "issues": [asdict(issue) for issue in issues],
    }


def print_report(report: dict) -> None:
    print("GeoVision AI - Stage 1 GIS Data Quality Report")
    print("=" * 52)
    print(f"Dataset: {report['dataset']}")
    print(f"Total rows: {report['total_rows']}")
    print(f"Total issues: {report['total_issues']}")
    print()

    if report["total_issues"] == 0:
        print("No data quality issues found.")
        return

    print("Issue summary:")
    for issue_type, count in report["issue_counts"].items():
        print(f"- {issue_type}: {count}")

    print()
    print("Detailed issues:")
    for issue in report["issues"]:
        row_label = f"row {issue['row']}" if issue["row"] is not None else "dataset"
        print(f"- [{issue['severity']}] {row_label}: {issue['message']}")


def main() -> int:
    parser = argparse.ArgumentParser(description="Check village GIS data quality.")
    parser.add_argument(
        "dataset",
        nargs="?",
        help="Path to a village CSV/XLSX/SHP dataset or an ArcGIS FeatureServer layer URL.",
    )
    parser.add_argument(
        "--hp",
        action="store_true",
        help="Use the discovered public Himachal Pradesh ArcGIS layer.",
    )
    parser.add_argument("--output", help="Optional path to save the JSON report.")
    parser.add_argument("--export-csv", help="Optional path to save the loaded rows as CSV.")
    args = parser.parse_args()

    dataset = ARCGIS_HP_LAYER_URL if args.hp else args.dataset
    if not dataset:
        parser.error("Provide a CSV/XLSX/SHP path, ArcGIS FeatureServer layer URL, or --hp.")

    metadata: dict = {}
    if dataset.startswith("http://") or dataset.startswith("https://"):
        try:
            rows, headers = load_arcgis_feature_layer(dataset)
            metadata = {"loader": "arcgis"}
        except Exception as error:
            print(f"Could not load ArcGIS layer: {error}")
            return 1
    else:
        dataset_path = Path(dataset)
        if not dataset_path.exists():
            print(f"Dataset not found: {dataset_path}")
            return 1
        try:
            rows, headers, loader = load_dataset(dataset_path)
        except Exception as error:
            print(f"Could not load dataset: {error}")
            return 1
        metadata = {"loader": loader}

    rows, headers, adapt_metadata = adapt_rows_for_stage1(rows, headers)
    metadata.update(adapt_metadata)
    report = build_report(dataset, rows, headers, metadata)
    print_report(report)

    if args.export_csv:
        csv_path = Path(args.export_csv)
        csv_path.parent.mkdir(parents=True, exist_ok=True)
        with csv_path.open("w", encoding="utf-8", newline="") as csv_file:
            writer = csv.DictWriter(csv_file, fieldnames=headers)
            writer.writeheader()
            writer.writerows(rows)
        print()
        print(f"Loaded rows exported to: {csv_path}")

    if args.output:
        output_path = Path(args.output)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
        print()
        print(f"JSON report saved to: {output_path}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
