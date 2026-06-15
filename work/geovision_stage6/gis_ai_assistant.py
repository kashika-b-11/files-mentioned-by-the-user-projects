"""Module 6: GIS AI Assistant for GeoVision AI.

Answer service coverage questions using village and facility data.
Examples:
  "Which villages are underserved?"
  "Show hospitals within 5 km."
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from pathlib import Path
from typing import Any

STAGE2_DIR = Path(__file__).resolve().parent.parent / "geovision_stage2"
if str(STAGE2_DIR) not in sys.path:
    sys.path.insert(0, str(STAGE2_DIR))

from accessibility_analyzer import (
    Facility,
    find_nearest_facility,
    haversine_km,
    load_facilities,
    load_villages,
    parse_number,
)

SUPPORTED_FACILITY_TYPES = {"hospital", "school", "veterinary", "telecom_tower"}
FACILITY_ALIASES = {
    "hospitals": "hospital",
    "school": "school",
    "schools": "school",
    "veterinary": "veterinary",
    "veterinary_centre": "veterinary",
    "veterinary_center": "veterinary",
    "veterinary_centres": "veterinary",
    "veterinary_centers": "veterinary",
    "vet": "veterinary",
    "telecom": "telecom_tower",
    "telecom_towers": "telecom_tower",
    "tower": "telecom_tower",
    "tower": "telecom_tower",
    "telecom_tower": "telecom_tower",
}
DEFAULT_UNDERSERVED_THRESHOLD_KM = 12.0
DEFAULT_TOP_N = 10


def normalize_facility_type(value: str) -> str:
    normalized = value.strip().lower().replace(" ", "_")
    return FACILITY_ALIASES.get(normalized, normalized)


def parse_query(query: str) -> dict[str, Any]:
    text = query.lower()
    action = "unknown"
    facility_type = None
    radius_km = None
    top_n = None
    threshold_km = None

    if "underserved" in text or "under served" in text or "poorly served" in text:
        action = "underserved"
    if any(term in text for term in ("within", "near", "distance", "km")) and "show" in text:
        action = "within"
    if action == "unknown" and "show" in text:
        action = "within"

    for alias, normalized in FACILITY_ALIASES.items():
        if alias in text:
            facility_type = normalized
            break

    if facility_type is None:
        for facility in SUPPORTED_FACILITY_TYPES:
            if facility.replace("_", " ") in text:
                facility_type = facility
                break

    distance_match = re.search(r"(\d+(?:\.\d+)?)\s*km", text)
    if distance_match:
        radius_km = float(distance_match.group(1))
        if action == "unknown":
            action = "within"

    threshold_match = re.search(r"(\d+(?:\.\d+)?)\s*km.*underserved|underserved.*(\d+(?:\.\d+)?)\s*km", text)
    if threshold_match:
        threshold_km = float(next(group for group in threshold_match.groups() if group))

    top_match = re.search(r"top\s+(\d+)|suggest\s+(\d+)|show\s+(\d+)", text)
    if top_match:
        top_n = int(next(group for group in top_match.groups() if group))

    return {
        "action": action,
        "facility_type": facility_type,
        "radius_km": radius_km,
        "threshold_km": threshold_km,
        "top_n": top_n,
        "query": query,
    }


def load_accessibility_report(path: Path) -> list[dict[str, Any]]:
    if path.suffix.lower() == ".json":
        payload = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(payload, dict):
            return payload.get("results") or payload.get("recommendations") or []
        return payload

    if path.suffix.lower() == ".csv":
        with path.open("r", encoding="utf-8-sig", newline="") as handle:
            reader = csv.DictReader(handle)
            return [row for row in reader]

    raise ValueError(f"Unsupported accessibility report format: {path.suffix}")


def find_underserved_villages(
    villages: list[dict[str, str]],
    facilities: list[Facility] | None,
    access_report: list[dict[str, Any]] | None,
    facility_type: str,
    threshold_km: float,
    top_n: int,
) -> list[dict[str, Any]]:
    underserved: list[dict[str, Any]] = []

    if access_report:
        for record in access_report:
            if record.get("facility_type") != facility_type:
                continue
            distance = parse_number(str(record.get("road_distance_km") or record.get("straight_line_km") or ""))
            if distance is None:
                continue
            if distance >= threshold_km:
                underserved.append(
                    {
                        "village": record.get("village") or record.get("Village") or "unknown",
                        "distance_km": distance,
                        "facility": record.get("nearest_facility_name") or record.get("nearest_facility") or "unknown",
                    }
                )
    elif facilities:
        candidates = []
        for village in villages:
            lat = parse_number(village.get("latitude", ""))
            lon = parse_number(village.get("longitude", ""))
            if lat is None or lon is None:
                continue
            existing = [facility for facility in facilities if facility.facility_type == facility_type]
            if not existing:
                continue
            nearest, distance = find_nearest_facility(lat, lon, existing)
            if distance >= threshold_km:
                candidates.append(
                    {
                        "village": village.get("village") or village.get("village_na") or "unknown",
                        "distance_km": round(distance, 3),
                        "facility": nearest.name if nearest else "none",
                    }
                )
        underserved = candidates

    underserved.sort(key=lambda item: item["distance_km"], reverse=True)
    return underserved[:top_n]


def find_facilities_within(
    villages: list[dict[str, str]],
    facilities: list[Facility],
    facility_type: str,
    radius_km: float,
) -> list[dict[str, Any]]:
    results: list[dict[str, Any]] = []
    existing = [facility for facility in facilities if facility.facility_type == facility_type]
    if not existing:
        return results

    for village in villages:
        lat = parse_number(village.get("latitude", ""))
        lon = parse_number(village.get("longitude", ""))
        if lat is None or lon is None:
            continue

        matches = []
        for facility in existing:
            distance = haversine_km(lat, lon, facility.latitude, facility.longitude)
            if distance <= radius_km:
                matches.append({
                    "facility_name": facility.name,
                    "distance_km": round(distance, 3),
                    "facility_latitude": facility.latitude,
                    "facility_longitude": facility.longitude,
                })

        if matches:
            matches.sort(key=lambda item: item["distance_km"])
            results.append(
                {
                    "village": village.get("village") or village.get("village_na") or "unknown",
                    "village_latitude": lat,
                    "village_longitude": lon,
                    "facilities": matches,
                }
            )

    results.sort(key=lambda item: item["facilities"][0]["distance_km"])
    return results


def print_underserved_villages(results: list[dict[str, Any]], facility_type: str, threshold: float, top_n: int) -> None:
    print("GIS AI Assistant")
    print("=" * 16)
    print(f"Underserved villages for {facility_type} with nearest facility >= {threshold} km")
    print(f"Top {len(results)} villages")
    print()
    if not results:
        print("No underserved villages found with the provided data.")
        return

    for rank, item in enumerate(results, start=1):
        print(
            f"#{rank} {item['village']} — {item['distance_km']} km to nearest {facility_type} ({item['facility']})"
        )


def print_facilities_within(results: list[dict[str, Any]], facility_type: str, radius_km: float) -> None:
    print("GIS AI Assistant")
    print("=" * 16)
    print(f"Villages with {facility_type} within {radius_km} km")
    print(f"Matches found: {len(results)}")
    print()
    if not results:
        print("No matching village-facility pairs found with the provided data.")
        return

    for item in results:
        print(f"{item['village']} ({item['village_latitude']}, {item['village_longitude']})")
        for facility in item["facilities"]:
            print(
                f"  - {facility['facility_name']} | {facility['distance_km']} km "
                f"({facility['facility_latitude']}, {facility['facility_longitude']})"
            )
        print()


def build_answer(
    villages_path: Path,
    facilities_path: Path | None,
    accessibility_path: Path | None,
    query: str,
    top_n: int | None,
    output_path: Path | None,
) -> int:
    villages = load_villages(villages_path)
    if not villages:
        print("No valid villages loaded from the provided dataset.")
        return 1

    facilities = []
    if facilities_path:
        facilities = load_facilities(facilities_path)
        print(f"Loaded {len(facilities)} facilities from {facilities_path}")

    access_report = load_accessibility_report(accessibility_path) if accessibility_path else None
    parsed = parse_query(query)
    facility_type = parsed["facility_type"] or "hospital"
    if facility_type not in SUPPORTED_FACILITY_TYPES:
        print(f"Unsupported facility type: {facility_type}")
        return 1

    top_n = parsed["top_n"] or top_n or DEFAULT_TOP_N
    threshold_km = parsed["threshold_km"] or DEFAULT_UNDERSERVED_THRESHOLD_KM
    radius_km = parsed["radius_km"]
    action = parsed["action"]

    answer: dict[str, Any] = {
        "query": query,
        "action": action,
        "facility_type": facility_type,
        "top_n": top_n,
        "threshold_km": threshold_km,
        "radius_km": radius_km,
    }

    if action == "underserved":
        if not facilities and not access_report:
            print("Provide either --facilities or --accessibility for underserved analysis.")
            return 1
        underserved = find_underserved_villages(
            villages=villages,
            facilities=facilities if facilities else None,
            access_report=access_report,
            facility_type=facility_type,
            threshold_km=threshold_km,
            top_n=top_n,
        )
        print_underserved_villages(underserved, facility_type, threshold_km, top_n)
        answer["results"] = underserved
    elif action == "within":
        if radius_km is None:
            print("Please specify a distance in kilometers, for example 'within 5 km'.")
            return 1
        if not facilities:
            print("Provide --facilities to answer proximity queries.")
            return 1
        matches = find_facilities_within(villages, facilities, facility_type, radius_km)
        print_facilities_within(matches, facility_type, radius_km)
        answer["results"] = matches
    else:
        print("Could not understand the query. Try phrases like 'Which villages are underserved?' or 'Show hospitals within 5 km.'")
        return 1

    if output_path:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(json.dumps(answer, indent=2), encoding="utf-8")
        print(f"\nJSON answer saved to: {output_path}")

    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="GIS AI Assistant for village service coverage questions.")
    parser.add_argument("villages", help="Path to village CSV/XLSX/SHP dataset from Module 1.")
    parser.add_argument("--facilities", help="Optional path to facility CSV or GeoJSON from Module 2.")
    parser.add_argument("--accessibility", help="Optional accessibility report JSON or CSV from Module 2.")
    parser.add_argument("--query", required=True, help="Natural language question, e.g. 'Which villages are underserved?' or 'Show hospitals within 5 km.'")
    parser.add_argument("--top", type=int, help="Maximum number of results to return.")
    parser.add_argument("--output", help="Optional JSON answer output path.")
    args = parser.parse_args()

    village_path = Path(args.villages)
    if not village_path.exists():
        print(f"Village dataset not found: {village_path}")
        return 1

    facilities_path = Path(args.facilities) if args.facilities else None
    if facilities_path and not facilities_path.exists():
        print(f"Facilities file not found: {facilities_path}")
        return 1

    accessibility_path = Path(args.accessibility) if args.accessibility else None
    if accessibility_path and not accessibility_path.exists():
        print(f"Accessibility report not found: {accessibility_path}")
        return 1

    output_path = Path(args.output) if args.output else None
    return build_answer(
        villages_path=village_path,
        facilities_path=facilities_path,
        accessibility_path=accessibility_path,
        query=args.query,
        top_n=args.top,
        output_path=output_path,
    )


if __name__ == "__main__":
    raise SystemExit(main())
