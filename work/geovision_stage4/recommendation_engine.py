"""Module 4: AI Recommendation Engine for GeoVision AI.

Selects top candidate village locations for a new facility using Module 3 suitability scoring.
Supports simple natural language prompts such as:
"Suggest 3 locations for a new veterinary centre."
"Recommend 5 sites for a hospital."
"Show 2 top telecom tower candidates."
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

STAGE3_DIR = Path(__file__).resolve().parent.parent / "geovision_stage3"
if str(STAGE3_DIR) not in sys.path:
    sys.path.insert(0, str(STAGE3_DIR))

from site_suitability_analyzer import (
    FACILITY_ALIASES,
    FACILITY_PROFILES,
    SUPPORTED_FACILITY_TYPES,
    analyze_site_suitability,
    deduplicate_villages,
    export_results_csv,
    export_results_geojson,
    load_facilities,
    load_villages,
    normalize_facility_type,
)

DEFAULT_FACILITY_TYPE = "veterinary"
DEFAULT_RECOMMENDATIONS = 3


def normalize_query_facility(query: str) -> str | None:
    normalized_query = query.lower()
    mapping: dict[str, str] = {}

    for facility_type in SUPPORTED_FACILITY_TYPES:
        mapping[facility_type.replace("_", " ")] = facility_type
        mapping[FACILITY_PROFILES[facility_type]["label"].lower()] = facility_type

    for alias, normalized in FACILITY_ALIASES.items():
        mapping[alias.replace("_", " ")] = normalized

    for phrase in sorted(mapping.keys(), key=len, reverse=True):
        if phrase in normalized_query:
            return mapping[phrase]
    return None


def parse_query(query: str) -> tuple[int | None, str | None]:
    number_match = re.search(r"\b(\d+)\b", query)
    facility = normalize_query_facility(query)
    recommendations = int(number_match.group(1)) if number_match else None
    return recommendations, facility


def format_prompt(facility_type: str, count: int) -> str:
    label = FACILITY_PROFILES[facility_type]["label"].lower()
    return f"Suggest {count} locations for a new {label}."


def print_recommendations(results: list[Any], facility_type: str, count: int, query: str | None) -> None:
    print("GeoVision AI - Module 4 Recommendation Engine")
    print("=" * 52)
    if query:
        print(f"Query: {query}")
    else:
        print(f"Using default recommendation prompt: {format_prompt(facility_type, count)}")
    print(f"Facility type: {FACILITY_PROFILES[facility_type]['label']}")
    print(f"Recommendations requested: {count}")
    print()

    if not results:
        print("No candidate locations were generated.")
        return

    for index, result in enumerate(results, start=1):
        print(
            f"#{index} {result.village} | score {result.suitability_score} | "
            f"demand {result.demand_score} | gap {result.gap_score} | "
            f"terrain {result.terrain_score} | access {result.access_score}"
        )
        print(f"    Recommendation: {result.recommendation}")
        if result.nearest_existing_name:
            print(
                f"    Nearest existing {facility_type}: {result.nearest_existing_name} "
                f"({result.nearest_existing_km} km)"
            )
        print()


def build_report(
    village_path: Path,
    facility_path: Path | None,
    facility_type: str,
    top_n: int,
    query: str | None,
    output: Path | None,
    export_csv: Path | None,
    export_geojson: Path | None,
) -> int:
    villages = deduplicate_villages(load_villages(village_path))
    if not villages:
        print("No valid village coordinates found.")
        return 1

    facilities = []
    if facility_path:
        facilities = load_facilities(facility_path)
        print(f"Loaded {len(facilities)} existing facilities from {facility_path}")

    print(f"Evaluating {len(villages)} candidate locations...")
    results = analyze_site_suitability(villages, facilities, [facility_type], top_n=top_n)
    print_recommendations(results, facility_type, top_n, query)

    if export_csv and results:
        export_results_csv(export_csv, results)
        print(f"CSV export saved to: {export_csv}")

    if export_geojson and results:
        export_results_geojson(export_geojson, results)
        print(f"GeoJSON export saved to: {export_geojson}")

    if output:
        report = {
            "module": "recommendation_engine",
            "query": query,
            "facility_type": facility_type,
            "recommendations": top_n,
            "village_count": len(villages),
            "existing_facility_count": len(facilities),
            "results": [
                {
                    "rank": item.rank,
                    "village": item.village,
                    "latitude": item.latitude,
                    "longitude": item.longitude,
                    "suitability_score": item.suitability_score,
                    "recommendation": item.recommendation,
                }
                for item in results
            ],
        }
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(json.dumps(report, indent=2), encoding="utf-8")
        print(f"JSON report saved to: {output}")

    return 0


def main() -> int:
    parser = argparse.ArgumentParser(
        description="AI-style recommendation engine for new facility siting based on Module 3 suitability analysis."
    )
    parser.add_argument("villages", help="Path to village CSV/XLSX/SHP dataset from Module 1.")
    parser.add_argument(
        "--facilities",
        help="Optional path to an existing facilities CSV or GeoJSON dataset from Module 2.",
    )
    parser.add_argument(
        "--facility-type",
        default="",
        help="Facility type to recommend (hospital, school, veterinary, telecom_tower).",
    )
    parser.add_argument(
        "--recommendations",
        type=int,
        default=DEFAULT_RECOMMENDATIONS,
        help="Number of recommended sites to return.",
    )
    parser.add_argument(
        "--query",
        help="Simple natural language prompt such as 'Suggest 3 locations for a new veterinary centre.'",
    )
    parser.add_argument("--output", help="Optional JSON report output path.")
    parser.add_argument("--export-csv", help="Optional CSV export path for recommended sites.")
    parser.add_argument("--export-geojson", help="Optional GeoJSON export path for recommended sites.")
    args = parser.parse_args()

    village_path = Path(args.villages)
    if not village_path.exists():
        print(f"Village dataset not found: {village_path}")
        return 1

    facility_type = ""
    if args.query:
        parsed_count, parsed_type = parse_query(args.query)
        if parsed_type:
            facility_type = parsed_type
        if parsed_count:
            args.recommendations = parsed_count

    if args.facility_type:
        facility_type = normalize_facility_type(args.facility_type)

    facility_type = facility_type or DEFAULT_FACILITY_TYPE
    if facility_type not in SUPPORTED_FACILITY_TYPES:
        print(f"Unsupported facility type: {facility_type}")
        print(f"Supported types: {', '.join(SUPPORTED_FACILITY_TYPES)}")
        return 1

    facility_path = Path(args.facilities) if args.facilities else None
    if facility_path and not facility_path.exists():
        print(f"Facilities file not found: {facility_path}")
        return 1

    output_path = Path(args.output) if args.output else None
    export_csv_path = Path(args.export_csv) if args.export_csv else None
    export_geojson_path = Path(args.export_geojson) if args.export_geojson else None

    return build_report(
        village_path=village_path,
        facility_path=facility_path,
        facility_type=facility_type,
        top_n=args.recommendations,
        query=args.query,
        output=output_path,
        export_csv=export_csv_path,
        export_geojson=export_geojson_path,
    )


if __name__ == "__main__":
    raise SystemExit(main())
