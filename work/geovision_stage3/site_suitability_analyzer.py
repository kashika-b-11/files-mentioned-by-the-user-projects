"""Module 3: Site Suitability Analysis for GeoVision AI.

Ranks candidate village locations for new hospitals, schools, veterinary centres,
and telecom towers using population demand, service gaps, terrain, and access scores.
Uses only the Python standard library plus public APIs (Open-Meteo elevation).
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import sys
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

STAGE2_DIR = Path(__file__).resolve().parent.parent / "geovision_stage2"
if str(STAGE2_DIR) not in sys.path:
    sys.path.insert(0, str(STAGE2_DIR))

from accessibility_analyzer import (  # noqa: E402
    Facility,
    fetch_elevations,
    haversine_km,
    load_facilities,
    load_villages,
    parse_number,
)

SUPPORTED_FACILITY_TYPES = ("hospital", "school", "veterinary", "telecom_tower")

FACILITY_ALIASES = {
    "hospitals": "hospital",
    "schools": "school",
    "veterinary_centre": "veterinary",
    "veterinary_center": "veterinary",
    "veterinary_centres": "veterinary",
    "veterinary_centers": "veterinary",
    "vet": "veterinary",
    "telecom": "telecom_tower",
    "telecom_towers": "telecom_tower",
    "tower": "telecom_tower",
}

FACILITY_PROFILES: dict[str, dict[str, Any]] = {
    "hospital": {
        "label": "Hospital",
        "service_radius_km": 25.0,
        "min_spacing_km": 20.0,
        "ideal_gap_km": 35.0,
        "connectivity_radius_km": 12.0,
        "weights": {"demand": 0.35, "gap": 0.30, "terrain": 0.15, "access": 0.20},
        "elevation_range_m": (600.0, 2800.0),
        "max_slope_percent": 12.0,
        "prefer_high_elevation": False,
    },
    "school": {
        "label": "School",
        "service_radius_km": 8.0,
        "min_spacing_km": 3.0,
        "ideal_gap_km": 10.0,
        "connectivity_radius_km": 6.0,
        "weights": {"demand": 0.45, "gap": 0.25, "terrain": 0.10, "access": 0.20},
        "elevation_range_m": (400.0, 3200.0),
        "max_slope_percent": 18.0,
        "prefer_high_elevation": False,
    },
    "veterinary": {
        "label": "Veterinary centre",
        "service_radius_km": 18.0,
        "min_spacing_km": 12.0,
        "ideal_gap_km": 25.0,
        "connectivity_radius_km": 10.0,
        "weights": {"demand": 0.30, "gap": 0.25, "terrain": 0.20, "access": 0.25},
        "elevation_range_m": (500.0, 2600.0),
        "max_slope_percent": 15.0,
        "prefer_high_elevation": False,
    },
    "telecom_tower": {
        "label": "Telecom tower",
        "service_radius_km": 12.0,
        "min_spacing_km": 4.0,
        "ideal_gap_km": 15.0,
        "connectivity_radius_km": 8.0,
        "weights": {"demand": 0.30, "gap": 0.25, "terrain": 0.30, "access": 0.15},
        "elevation_range_m": (900.0, 4500.0),
        "max_slope_percent": 25.0,
        "prefer_high_elevation": True,
    },
}

EXISTING_FACILITY_TYPES = {
    "hospital": {"hospital", "clinic"},
    "school": {"school", "college", "university"},
    "veterinary": {"veterinary", "veterinary_centre", "veterinary_center", "animal_hospital"},
    "telecom_tower": {"telecom_tower", "telecom", "tower", "mast", "communications_tower"},
}


@dataclass
class SuitabilityResult:
    rank: int
    facility_type: str
    village: str
    latitude: float
    longitude: float
    population: float | None
    suitability_score: float
    demand_score: float
    gap_score: float
    terrain_score: float
    access_score: float
    population_served: float
    nearest_existing_km: float | None
    nearest_existing_name: str | None
    elevation_m: float | None
    local_slope_percent: float | None
    recommendation: str


def normalize_facility_type(value: str) -> str:
    normalized = value.strip().lower().replace(" ", "_")
    return FACILITY_ALIASES.get(normalized, normalized)


def clamp(value: float, minimum: float = 0.0, maximum: float = 100.0) -> float:
    return max(minimum, min(maximum, value))


def offset_coordinate(latitude: float, longitude: float, distance_km: float, bearing_deg: float) -> tuple[float, float]:
    bearing = math.radians(bearing_deg)
    lat1 = math.radians(latitude)
    lon1 = math.radians(longitude)
    angular_distance = distance_km / 6371.0

    lat2 = math.asin(
        math.sin(lat1) * math.cos(angular_distance)
        + math.cos(lat1) * math.sin(angular_distance) * math.cos(bearing)
    )
    lon2 = lon1 + math.atan2(
        math.sin(bearing) * math.sin(angular_distance) * math.cos(lat1),
        math.cos(angular_distance) - math.sin(lat1) * math.sin(lat2),
    )
    return math.degrees(lat2), math.degrees(lon2)


def deduplicate_villages(villages: list[dict[str, str]]) -> list[dict[str, str]]:
    seen: set[tuple[str, float, float]] = set()
    unique: list[dict[str, str]] = []

    for village in villages:
        coordinates = village_coordinates(village)
        if coordinates is None:
            continue
        latitude, longitude = coordinates
        key = (village_name(village).lower(), round(latitude, 6), round(longitude, 6))
        if key in seen:
            continue
        seen.add(key)
        unique.append(village)

    return unique


def village_population(village: dict[str, str]) -> float:
    return parse_number(village.get("population", "")) or 0.0


def village_name(village: dict[str, str]) -> str:
    return village.get("village") or village.get("village_na") or "unknown"


def village_coordinates(village: dict[str, str]) -> tuple[float, float] | None:
    latitude = parse_number(village.get("latitude", ""))
    longitude = parse_number(village.get("longitude", ""))
    if latitude is None or longitude is None:
        return None
    return latitude, longitude


def facilities_for_type(facilities: list[Facility], facility_type: str) -> list[Facility]:
    aliases = EXISTING_FACILITY_TYPES.get(facility_type, {facility_type})
    return [facility for facility in facilities if facility.facility_type in aliases]


def nearest_existing_facility(
    latitude: float,
    longitude: float,
    facilities: list[Facility],
) -> tuple[Facility | None, float | None]:
    nearest: Facility | None = None
    nearest_distance = float("inf")

    for facility in facilities:
        distance = haversine_km(latitude, longitude, facility.latitude, facility.longitude)
        if distance < nearest_distance:
            nearest = facility
            nearest_distance = distance

    if nearest is None:
        return None, None
    return nearest, nearest_distance


def population_served(
    latitude: float,
    longitude: float,
    villages: list[dict[str, str]],
    service_radius_km: float,
) -> float:
    served = 0.0
    for village in villages:
        coordinates = village_coordinates(village)
        if coordinates is None:
            continue
        village_lat, village_lon = coordinates
        distance = haversine_km(latitude, longitude, village_lat, village_lon)
        if distance > service_radius_km:
            continue
        population = village_population(village)
        if population <= 0:
            continue
        weight = 1.0 - (distance / service_radius_km) * 0.5
        served += population * weight
    return served


def normalize_demand_score(population_served_value: float, villages: list[dict[str, str]], service_radius_km: float) -> float:
    if not villages:
        return 0.0

    max_served = 0.0
    for candidate in villages:
        coordinates = village_coordinates(candidate)
        if coordinates is None:
            continue
        candidate_lat, candidate_lon = coordinates
        served = population_served(candidate_lat, candidate_lon, villages, service_radius_km)
        max_served = max(max_served, served)

    if max_served <= 0:
        return 0.0
    return clamp((population_served_value / max_served) * 100.0)


def gap_score(
    nearest_distance_km: float | None,
    ideal_gap_km: float,
    min_spacing_km: float,
) -> tuple[float, bool]:
    if nearest_distance_km is None:
        return 100.0, True

    if nearest_distance_km < min_spacing_km:
        return 0.0, False

    normalized = nearest_distance_km / ideal_gap_km
    return clamp(min(normalized, 1.25) / 1.25 * 100.0), True


def terrain_score(
    elevation_m: float | None,
    slope_percent: float | None,
    profile: dict[str, Any],
) -> float:
    if elevation_m is None:
        return 50.0

    min_elevation, max_elevation = profile["elevation_range_m"]
    max_slope = profile["max_slope_percent"]
    prefer_high = profile["prefer_high_elevation"]

    if elevation_m < min_elevation or elevation_m > max_elevation:
        elevation_component = 35.0
    elif prefer_high:
        elevation_component = clamp(((elevation_m - min_elevation) / (max_elevation - min_elevation)) * 100.0)
    else:
        midpoint = (min_elevation + max_elevation) / 2.0
        half_range = (max_elevation - min_elevation) / 2.0
        elevation_component = clamp(100.0 - (abs(elevation_m - midpoint) / half_range) * 35.0)

    if slope_percent is None:
        slope_component = 60.0
    elif slope_percent <= max_slope * 0.5:
        slope_component = 100.0
    elif slope_percent <= max_slope:
        slope_component = 80.0
    elif slope_percent <= max_slope * 1.5:
        slope_component = 45.0
    else:
        slope_component = 15.0

    return round((elevation_component * 0.55) + (slope_component * 0.45), 2)


def access_score(
    latitude: float,
    longitude: float,
    villages: list[dict[str, str]],
    connectivity_radius_km: float,
) -> float:
    nearby = 0
    for village in villages:
        coordinates = village_coordinates(village)
        if coordinates is None:
            continue
        village_lat, village_lon = coordinates
        if haversine_km(latitude, longitude, village_lat, village_lon) <= connectivity_radius_km:
            nearby += 1

    if nearby <= 1:
        return 25.0
    if nearby <= 3:
        return 55.0
    if nearby <= 6:
        return 75.0
    return clamp(75.0 + (nearby - 6) * 4.0)


def recommendation_label(
    score: float,
    eligible: bool,
    nearest_distance_km: float | None,
    profile: dict[str, Any],
) -> str:
    if not eligible:
        spacing = profile["min_spacing_km"]
        return f"Not recommended — within {spacing:g} km of an existing facility"

    if score >= 80:
        return "Highly recommended — strong demand and suitable terrain"
    if score >= 65:
        return "Recommended — good balance of demand, access, and terrain"
    if score >= 50:
        return "Moderate — viable but lower priority than top-ranked sites"
    return "Low priority — limited demand or challenging site conditions"


def estimate_local_slope(latitude: float, longitude: float, elevation_map: dict[tuple[float, float], float | None]) -> float | None:
    center = elevation_map.get((latitude, longitude))
    if center is None:
        return None

    sample_distance_km = 0.6
    bearings = (0.0, 90.0, 180.0, 270.0)
    slopes: list[float] = []

    for bearing in bearings:
        sample_lat, sample_lon = offset_coordinate(latitude, longitude, sample_distance_km, bearing)
        sample_elevation = elevation_map.get((sample_lat, sample_lon))
        if sample_elevation is None:
            continue
        elevation_delta = abs(sample_elevation - center)
        slope_percent = (elevation_delta / (sample_distance_km * 1000.0)) * 100.0
        slopes.append(slope_percent)

    if not slopes:
        return None
    return round(sum(slopes) / len(slopes), 2)


def build_elevation_map(villages: list[dict[str, str]], sample_distance_km: float = 0.6) -> dict[tuple[float, float], float | None]:
    coordinates: list[tuple[float, float]] = []
    coordinate_set: set[tuple[float, float]] = set()

    for village in villages:
        coords = village_coordinates(village)
        if coords is None:
            continue
        if coords not in coordinate_set:
            coordinate_set.add(coords)
            coordinates.append(coords)

        village_lat, village_lon = coords
        for bearing in (0.0, 90.0, 180.0, 270.0):
            sample = offset_coordinate(village_lat, village_lon, sample_distance_km, bearing)
            if sample not in coordinate_set:
                coordinate_set.add(sample)
                coordinates.append(sample)

    elevations = fetch_elevations(coordinates)
    return dict(zip(coordinates, elevations))


def weighted_score(components: dict[str, float], weights: dict[str, float]) -> float:
    total = 0.0
    for key, weight in weights.items():
        total += components[key] * weight
    return round(total, 2)


def analyze_site_suitability(
    villages: list[dict[str, str]],
    facilities: list[Facility],
    facility_types: list[str],
    top_n: int = 5,
) -> list[SuitabilityResult]:
    elevation_map = build_elevation_map(villages)
    all_results: list[SuitabilityResult] = []

    for facility_type in facility_types:
        profile = FACILITY_PROFILES[facility_type]
        existing = facilities_for_type(facilities, facility_type)
        candidates: list[SuitabilityResult] = []

        for village in villages:
            coordinates = village_coordinates(village)
            if coordinates is None:
                continue

            latitude, longitude = coordinates
            population = village_population(village)
            served = population_served(latitude, longitude, villages, profile["service_radius_km"])
            demand = normalize_demand_score(served, villages, profile["service_radius_km"])

            nearest, nearest_distance = nearest_existing_facility(latitude, longitude, existing)
            gap, eligible = gap_score(nearest_distance, profile["ideal_gap_km"], profile["min_spacing_km"])

            elevation = elevation_map.get((latitude, longitude))
            slope = estimate_local_slope(latitude, longitude, elevation_map)
            terrain = terrain_score(elevation, slope, profile)
            access = access_score(latitude, longitude, villages, profile["connectivity_radius_km"])

            components = {
                "demand": demand,
                "gap": gap,
                "terrain": terrain,
                "access": access,
            }
            score = weighted_score(components, profile["weights"])
            if not eligible:
                score = min(score, 35.0)
            score = round(score, 2)

            candidates.append(
                SuitabilityResult(
                    rank=0,
                    facility_type=facility_type,
                    village=village_name(village),
                    latitude=latitude,
                    longitude=longitude,
                    population=population if population > 0 else None,
                    suitability_score=score,
                    demand_score=round(demand, 2),
                    gap_score=round(gap, 2),
                    terrain_score=round(terrain, 2),
                    access_score=round(access, 2),
                    population_served=round(served, 1),
                    nearest_existing_km=round(nearest_distance, 3) if nearest_distance is not None else None,
                    nearest_existing_name=nearest.name if nearest else None,
                    elevation_m=round(elevation, 1) if elevation is not None else None,
                    local_slope_percent=slope,
                    recommendation=recommendation_label(score, eligible, nearest_distance, profile),
                )
            )

        candidates.sort(key=lambda item: item.suitability_score, reverse=True)
        for index, candidate in enumerate(candidates[:top_n], start=1):
            candidate.rank = index
            all_results.append(candidate)

    return all_results


def summarize_results(results: list[SuitabilityResult], facility_types: list[str]) -> dict[str, Any]:
    summary: dict[str, Any] = {}
    for facility_type in facility_types:
        type_results = [result for result in results if result.facility_type == facility_type]
        if not type_results:
            continue
        top = type_results[0]
        summary[facility_type] = {
            "label": FACILITY_PROFILES[facility_type]["label"],
            "recommended_sites": len(type_results),
            "top_site": top.village,
            "top_score": top.suitability_score,
            "avg_score": round(sum(item.suitability_score for item in type_results) / len(type_results), 2),
        }
    return summary


def print_report(results: list[SuitabilityResult], summary: dict[str, Any], village_count: int) -> None:
    print("GeoVision AI - Module 3 Site Suitability Analysis")
    print("=" * 54)
    print(f"Villages evaluated: {village_count}")
    print(f"Ranked recommendations: {len(results)}")
    print()

    if not results:
        print("No suitability results generated.")
        return

    print("Summary by facility type:")
    for facility_type, stats in summary.items():
        print(f"- {stats['label']} ({facility_type}):")
        print(f"  top site: {stats['top_site']} (score {stats['top_score']})")
        print(f"  average top-{stats['recommended_sites']} score: {stats['avg_score']}")

    print()
    print("Top recommendations:")
    for result in results:
        print(
            f"- #{result.rank} {result.facility_type}: {result.village} | score {result.suitability_score} | "
            f"served pop {result.population_served} | terrain {result.terrain_score} | "
            f"{result.recommendation}"
        )


def export_results_csv(path: Path, results: list[SuitabilityResult]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = list(asdict(results[0]).keys()) if results else []
    with path.open("w", encoding="utf-8", newline="") as csv_file:
        writer = csv.DictWriter(csv_file, fieldnames=fieldnames)
        writer.writeheader()
        for result in results:
            writer.writerow(asdict(result))


def export_results_geojson(path: Path, results: list[SuitabilityResult]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "type": "FeatureCollection",
        "features": [
            {
                "type": "Feature",
                "properties": {
                    "rank": result.rank,
                    "facility_type": result.facility_type,
                    "village": result.village,
                    "suitability_score": result.suitability_score,
                    "recommendation": result.recommendation,
                },
                "geometry": {
                    "type": "Point",
                    "coordinates": [result.longitude, result.latitude],
                },
            }
            for result in results
        ],
    }
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description="Rank optimal sites for hospitals, schools, veterinary centres, and telecom towers.")
    parser.add_argument("villages", help="Path to village CSV/XLSX/SHP dataset from Module 1.")
    parser.add_argument(
        "--facilities",
        help="Optional path to existing facilities CSV or GeoJSON from Module 2.",
    )
    parser.add_argument(
        "--types",
        default="hospital,school,veterinary,telecom_tower",
        help="Comma-separated facility types to analyze (default: all four).",
    )
    parser.add_argument("--limit", type=int, help="Evaluate only the first N valid villages.")
    parser.add_argument("--top", type=int, default=5, help="Number of ranked sites to return per facility type.")
    parser.add_argument("--output", help="Optional JSON report output path.")
    parser.add_argument("--export-csv", help="Optional CSV export path for ranked recommendations.")
    parser.add_argument("--export-geojson", help="Optional GeoJSON export path for ranked recommendations.")
    args = parser.parse_args()

    village_path = Path(args.villages)
    if not village_path.exists():
        print(f"Village dataset not found: {village_path}")
        return 1

    facility_types = [normalize_facility_type(value) for value in args.types.split(",") if value.strip()]
    unknown_types = sorted(set(facility_types) - set(SUPPORTED_FACILITY_TYPES))
    if unknown_types:
        print(f"Unsupported facility types: {', '.join(unknown_types)}")
        print(f"Supported types: {', '.join(SUPPORTED_FACILITY_TYPES)}")
        return 1

    facilities: list[Facility] = []
    if args.facilities:
        facility_path = Path(args.facilities)
        if not facility_path.exists():
            print(f"Facilities file not found: {facility_path}")
            return 1
        facilities = load_facilities(facility_path)
        print(f"Loaded {len(facilities)} existing facilities from {facility_path}")

    villages = deduplicate_villages(load_villages(village_path, limit=args.limit))
    if not villages:
        print("No valid village coordinates found.")
        return 1

    print(f"Evaluating {len(villages)} villages for site suitability...")
    results = analyze_site_suitability(villages, facilities, facility_types, top_n=args.top)
    summary = summarize_results(results, facility_types)
    print_report(results, summary, len(villages))

    report = {
        "module": "site_suitability_analysis",
        "villages_evaluated": len(villages),
        "existing_facility_count": len(facilities),
        "facility_types": facility_types,
        "top_per_type": args.top,
        "scoring_profiles": {
            facility_type: {
                "label": FACILITY_PROFILES[facility_type]["label"],
                "weights": FACILITY_PROFILES[facility_type]["weights"],
                "service_radius_km": FACILITY_PROFILES[facility_type]["service_radius_km"],
                "min_spacing_km": FACILITY_PROFILES[facility_type]["min_spacing_km"],
            }
            for facility_type in facility_types
        },
        "summary": summary,
        "recommendations": [asdict(result) for result in results],
    }

    if args.export_csv and results:
        export_results_csv(Path(args.export_csv), results)
        print()
        print(f"CSV export saved to: {args.export_csv}")

    if args.export_geojson and results:
        export_results_geojson(Path(args.export_geojson), results)
        print(f"GeoJSON export saved to: {args.export_geojson}")

    if args.output:
        output_path = Path(args.output)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
        print()
        print(f"JSON report saved to: {output_path}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
