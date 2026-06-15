"""Module 2: Accessibility Analysis for GeoVision AI.

Calculates nearest facilities, road distance, travel time, and DEM-based
terrain difficulty for village locations. Uses only the Python standard library
plus public geospatial APIs (OSRM, Open-Meteo, optional Overpass/OSM).
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import sys
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Iterable
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

STAGE1_DIR = Path(__file__).resolve().parent.parent / "geovision_stage1"
if str(STAGE1_DIR) not in sys.path:
    sys.path.insert(0, str(STAGE1_DIR))

from gis_quality_checker import adapt_rows_for_stage1, load_dataset, parse_number  # noqa: E402

HP_BBOX = {"west": 75.5, "south": 30.5, "east": 79.5, "north": 33.5}
OSRM_BASE_URL = "https://router.project-osrm.org"
ELEVATION_API_URL = "https://api.open-meteo.com/v1/elevation"
OVERPASS_API_URL = "https://overpass-api.de/api/interpreter"

OSM_AMENITY_TYPES = {
    "hospital",
    "clinic",
    "doctors",
    "pharmacy",
    "school",
    "college",
    "university",
    "marketplace",
    "police",
    "fire_station",
    "bank",
    "bus_station",
}

EARTH_RADIUS_KM = 6371.0


@dataclass
class Facility:
    name: str
    facility_type: str
    latitude: float
    longitude: float
    source: str = "file"


@dataclass
class AccessibilityResult:
    village: str
    village_latitude: float
    village_longitude: float
    facility_type: str
    nearest_facility_name: str
    nearest_facility_latitude: float
    nearest_facility_longitude: float
    straight_line_km: float
    road_distance_km: float | None
    travel_time_min: float | None
    elevation_village_m: float | None
    elevation_facility_m: float | None
    elevation_gain_m: float | None
    average_slope_percent: float | None
    terrain_difficulty: str | None
    routing_source: str


def normalize_header(header: str) -> str:
    return header.strip().lower().replace(" ", "_")


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    lat1_rad = math.radians(lat1)
    lat2_rad = math.radians(lat2)
    delta_lat = math.radians(lat2 - lat1)
    delta_lon = math.radians(lon2 - lon1)
    a = math.sin(delta_lat / 2) ** 2 + math.cos(lat1_rad) * math.cos(lat2_rad) * math.sin(delta_lon / 2) ** 2
    return 2 * EARTH_RADIUS_KM * math.asin(math.sqrt(a))


def load_facilities_csv(path: Path) -> list[Facility]:
    facilities: list[Facility] = []
    with path.open("r", encoding="utf-8-sig", newline="") as csv_file:
        reader = csv.DictReader(csv_file)
        if reader.fieldnames is None:
            return facilities

        headers = [normalize_header(name) for name in reader.fieldnames]
        header_map = dict(zip(reader.fieldnames, headers))

        for raw_row in reader:
            row = {header_map[key]: (raw_row.get(key) or "").strip() for key in reader.fieldnames}
            latitude = parse_number(row.get("latitude", ""))
            longitude = parse_number(row.get("longitude", ""))
            if latitude is None or longitude is None:
                continue

            facility_type = row.get("type") or row.get("facility_type") or row.get("amenity") or "unknown"
            name = row.get("name") or row.get("facility_name") or facility_type
            facilities.append(
                Facility(
                    name=name,
                    facility_type=facility_type.lower(),
                    latitude=latitude,
                    longitude=longitude,
                    source="csv",
                )
            )
    return facilities


def load_facilities_geojson(path: Path) -> list[Facility]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    features = payload.get("features", [])
    facilities: list[Facility] = []

    for feature in features:
        properties = feature.get("properties") or {}
        geometry = feature.get("geometry") or {}
        latitude: float | None = None
        longitude: float | None = None

        if geometry.get("type") == "Point":
            coordinates = geometry.get("coordinates") or []
            if len(coordinates) >= 2:
                longitude, latitude = float(coordinates[0]), float(coordinates[1])
        elif "lat" in properties and "lon" in properties:
            latitude = parse_number(str(properties["lat"]))
            longitude = parse_number(str(properties["lon"]))

        if latitude is None or longitude is None:
            continue

        facility_type = (
            properties.get("type")
            or properties.get("facility_type")
            or properties.get("amenity")
            or "unknown"
        )
        name = properties.get("name") or str(facility_type)
        facilities.append(
            Facility(
                name=str(name),
                facility_type=str(facility_type).lower(),
                latitude=latitude,
                longitude=longitude,
                source="geojson",
            )
        )
    return facilities


def load_facilities(path: Path) -> list[Facility]:
    suffix = path.suffix.lower()
    if suffix == ".csv":
        return load_facilities_csv(path)
    if suffix in {".geojson", ".json"}:
        return load_facilities_geojson(path)
    raise ValueError(f"Unsupported facilities format: {suffix}")


def save_facilities_cache(path: Path, facilities: list[Facility]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "type": "FeatureCollection",
        "features": [
            {
                "type": "Feature",
                "properties": {"name": facility.name, "type": facility.facility_type, "source": facility.source},
                "geometry": {"type": "Point", "coordinates": [facility.longitude, facility.latitude]},
            }
            for facility in facilities
        ],
    }
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")


def fetch_osm_facilities(facility_types: Iterable[str], bbox: dict[str, float] | None = None) -> list[Facility]:
    bbox = bbox or HP_BBOX
    selected_types = [facility_type.lower() for facility_type in facility_types]
    unknown = sorted(set(selected_types) - OSM_AMENITY_TYPES)
    if unknown:
        raise ValueError(f"Unsupported OSM facility types: {', '.join(unknown)}")

    amenity_filters = "\n".join(
        f'  node["amenity"="{facility_type}"]({bbox["south"]},{bbox["west"]},{bbox["north"]},{bbox["east"]});'
        for facility_type in selected_types
    )
    query = f"""
    [out:json][timeout:180];
    (
    {amenity_filters}
    );
    out body;
    """

    request = Request(
        OVERPASS_API_URL,
        data=f"data={query}".encode("utf-8"),
        headers={"Content-Type": "application/x-www-form-urlencoded"},
        method="POST",
    )
    with urlopen(request, timeout=180) as response:
        payload = json.loads(response.read().decode("utf-8"))

    facilities: list[Facility] = []
    for element in payload.get("elements", []):
        if element.get("type") != "node":
            continue
        tags = element.get("tags") or {}
        amenity = str(tags.get("amenity", "unknown")).lower()
        if amenity not in selected_types:
            continue
        facilities.append(
            Facility(
                name=tags.get("name") or amenity,
                facility_type=amenity,
                latitude=float(element["lat"]),
                longitude=float(element["lon"]),
                source="osm",
            )
        )
    return facilities


def fetch_elevations(coordinates: list[tuple[float, float]]) -> list[float | None]:
    if not coordinates:
        return []

    elevations: list[float | None] = [None] * len(coordinates)
    batch_size = 100
    for start in range(0, len(coordinates), batch_size):
        batch = coordinates[start : start + batch_size]
        params = urlencode(
            {
                "latitude": ",".join(str(latitude) for latitude, _ in batch),
                "longitude": ",".join(str(longitude) for _, longitude in batch),
            }
        )
        try:
            with urlopen(f"{ELEVATION_API_URL}?{params}", timeout=60) as response:
                payload = json.loads(response.read().decode("utf-8"))
        except (HTTPError, URLError, TimeoutError, json.JSONDecodeError):
            continue

        for index, value in enumerate(payload.get("elevation", [])):
            elevations[start + index] = float(value) if value is not None else None

    return elevations


def fetch_osrm_route(
    start_lat: float,
    start_lon: float,
    end_lat: float,
    end_lon: float,
    retries: int = 2,
) -> tuple[float | None, float | None]:
    coordinates = f"{start_lon},{start_lat};{end_lon},{end_lat}"
    url = f"{OSRM_BASE_URL}/route/v1/driving/{coordinates}?overview=false"

    for attempt in range(retries + 1):
        try:
            with urlopen(url, timeout=30) as response:
                payload = json.loads(response.read().decode("utf-8"))
            if payload.get("code") != "Ok":
                return None, None
            route = payload["routes"][0]
            return route["distance"] / 1000.0, route["duration"] / 60.0
        except (HTTPError, URLError, TimeoutError, KeyError, IndexError, json.JSONDecodeError):
            if attempt >= retries:
                return None, None
            time.sleep(1.0 * (attempt + 1))
    return None, None


def classify_terrain_difficulty(average_slope_percent: float | None) -> str:
    if average_slope_percent is None:
        return "unknown"
    if average_slope_percent < 5:
        return "easy"
    if average_slope_percent < 12:
        return "moderate"
    if average_slope_percent < 20:
        return "difficult"
    return "very_difficult"


def find_nearest_facility(
    latitude: float,
    longitude: float,
    facilities: list[Facility],
) -> tuple[Facility | None, float]:
    nearest: Facility | None = None
    nearest_distance = float("inf")

    for facility in facilities:
        distance = haversine_km(latitude, longitude, facility.latitude, facility.longitude)
        if distance < nearest_distance:
            nearest = facility
            nearest_distance = distance

    return nearest, nearest_distance


def load_villages(path: Path, limit: int | None = None) -> list[dict[str, str]]:
    rows, headers, _loader = load_dataset(path)
    adapted_rows, _headers, _metadata = adapt_rows_for_stage1(rows, headers)

    villages: list[dict[str, str]] = []
    for row in adapted_rows:
        latitude = parse_number(row.get("latitude", ""))
        longitude = parse_number(row.get("longitude", ""))
        if latitude is None or longitude is None:
            continue
        villages.append(row)
        if limit is not None and len(villages) >= limit:
            break
    return villages


def analyze_accessibility(
    villages: list[dict[str, str]],
    facilities: list[Facility],
    facility_types: list[str],
    skip_routing: bool = False,
    request_delay_s: float = 0.2,
) -> list[AccessibilityResult]:
    facilities_by_type: dict[str, list[Facility]] = {}
    for facility in facilities:
        if facility.facility_type not in facility_types:
            continue
        facilities_by_type.setdefault(facility.facility_type, []).append(facility)

    missing_types = [facility_type for facility_type in facility_types if not facilities_by_type.get(facility_type)]
    if missing_types:
        raise ValueError(f"No facilities found for types: {', '.join(missing_types)}")

    results: list[AccessibilityResult] = []
    elevation_coords: list[tuple[float, float]] = []
    elevation_map: dict[tuple[float, float], float | None] = {}

    for village in villages:
        village_name = village.get("village") or village.get("village_na") or "unknown"
        village_lat = parse_number(village.get("latitude", ""))
        village_lon = parse_number(village.get("longitude", ""))
        if village_lat is None or village_lon is None:
            continue

        village_coord = (village_lat, village_lon)
        if village_coord not in elevation_map:
            elevation_map[village_coord] = None
            elevation_coords.append(village_coord)

        for facility_type in facility_types:
            nearest, straight_line_km = find_nearest_facility(
                village_lat,
                village_lon,
                facilities_by_type[facility_type],
            )
            if nearest is None:
                continue

            facility_coord = (nearest.latitude, nearest.longitude)
            if facility_coord not in elevation_map:
                elevation_map[facility_coord] = None
                elevation_coords.append(facility_coord)

            road_distance_km: float | None = None
            travel_time_min: float | None = None
            routing_source = "haversine_only" if skip_routing else "osrm"

            if not skip_routing:
                road_distance_km, travel_time_min = fetch_osrm_route(
                    village_lat,
                    village_lon,
                    nearest.latitude,
                    nearest.longitude,
                )
                if road_distance_km is None:
                    routing_source = "haversine_fallback"
                    road_distance_km = straight_line_km
                time.sleep(request_delay_s)
            else:
                road_distance_km = straight_line_km

            results.append(
                AccessibilityResult(
                    village=village_name,
                    village_latitude=village_lat,
                    village_longitude=village_lon,
                    facility_type=facility_type,
                    nearest_facility_name=nearest.name,
                    nearest_facility_latitude=nearest.latitude,
                    nearest_facility_longitude=nearest.longitude,
                    straight_line_km=round(straight_line_km, 3),
                    road_distance_km=round(road_distance_km, 3) if road_distance_km is not None else None,
                    travel_time_min=round(travel_time_min, 2) if travel_time_min is not None else None,
                    elevation_village_m=None,
                    elevation_facility_m=None,
                    elevation_gain_m=None,
                    average_slope_percent=None,
                    terrain_difficulty=None,
                    routing_source=routing_source,
                )
            )

    elevations = fetch_elevations(elevation_coords)
    for coordinate, elevation in zip(elevation_coords, elevations):
        elevation_map[coordinate] = elevation

    for result in results:
        village_elevation = elevation_map.get((result.village_latitude, result.village_longitude))
        facility_elevation = elevation_map.get((result.nearest_facility_latitude, result.nearest_facility_longitude))
        result.elevation_village_m = round(village_elevation, 1) if village_elevation is not None else None
        result.elevation_facility_m = round(facility_elevation, 1) if facility_elevation is not None else None

        if village_elevation is not None and facility_elevation is not None:
            elevation_gain = abs(facility_elevation - village_elevation)
            result.elevation_gain_m = round(elevation_gain, 1)
            if result.road_distance_km and result.road_distance_km > 0:
                slope_percent = (elevation_gain / (result.road_distance_km * 1000.0)) * 100.0
                result.average_slope_percent = round(slope_percent, 2)
                result.terrain_difficulty = classify_terrain_difficulty(slope_percent)

    return results


def summarize_results(results: list[AccessibilityResult]) -> dict:
    by_type: dict[str, dict[str, float | int]] = {}
    for result in results:
        stats = by_type.setdefault(
            result.facility_type,
            {
                "records": 0,
                "avg_straight_line_km": 0.0,
                "avg_road_distance_km": 0.0,
                "avg_travel_time_min": 0.0,
                "avg_slope_percent": 0.0,
                "road_distance_samples": 0,
                "travel_time_samples": 0,
                "slope_samples": 0,
            },
        )
        stats["records"] += 1
        stats["avg_straight_line_km"] += result.straight_line_km
        if result.road_distance_km is not None:
            stats["avg_road_distance_km"] += result.road_distance_km
            stats["road_distance_samples"] += 1
        if result.travel_time_min is not None:
            stats["avg_travel_time_min"] += result.travel_time_min
            stats["travel_time_samples"] += 1
        if result.average_slope_percent is not None:
            stats["avg_slope_percent"] += result.average_slope_percent
            stats["slope_samples"] += 1

    summary: dict[str, dict[str, float | int]] = {}
    for facility_type, stats in by_type.items():
        records = stats["records"]
        summary[facility_type] = {
            "records": records,
            "avg_straight_line_km": round(stats["avg_straight_line_km"] / records, 3),
            "avg_road_distance_km": round(
                stats["avg_road_distance_km"] / stats["road_distance_samples"],
                3,
            )
            if stats["road_distance_samples"]
            else None,
            "avg_travel_time_min": round(
                stats["avg_travel_time_min"] / stats["travel_time_samples"],
                2,
            )
            if stats["travel_time_samples"]
            else None,
            "avg_slope_percent": round(
                stats["avg_slope_percent"] / stats["slope_samples"],
                2,
            )
            if stats["slope_samples"]
            else None,
        }
    return summary


def print_report(results: list[AccessibilityResult], summary: dict, village_count: int, facility_count: int) -> None:
    print("GeoVision AI - Module 2 Accessibility Analysis")
    print("=" * 52)
    print(f"Villages analyzed: {village_count}")
    print(f"Facilities available: {facility_count}")
    print(f"Accessibility records: {len(results)}")
    print()

    if not results:
        print("No accessibility results generated.")
        return

    print("Summary by facility type:")
    for facility_type, stats in summary.items():
        print(f"- {facility_type}:")
        print(f"  avg straight-line distance (km): {stats['avg_straight_line_km']}")
        print(f"  avg road distance (km): {stats['avg_road_distance_km']}")
        print(f"  avg travel time (min): {stats['avg_travel_time_min']}")
        print(f"  avg terrain slope (%): {stats['avg_slope_percent']}")

    print()
    print("Sample results:")
    for result in results[:5]:
        print(
            f"- {result.village} -> nearest {result.facility_type}: {result.nearest_facility_name} | "
            f"road {result.road_distance_km} km | travel {result.travel_time_min} min | "
            f"terrain {result.terrain_difficulty}"
        )


def export_results_csv(path: Path, results: list[AccessibilityResult]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = list(asdict(results[0]).keys()) if results else []
    with path.open("w", encoding="utf-8", newline="") as csv_file:
        writer = csv.DictWriter(csv_file, fieldnames=fieldnames)
        writer.writeheader()
        for result in results:
            writer.writerow(asdict(result))


def main() -> int:
    parser = argparse.ArgumentParser(description="Analyze village accessibility to key facilities.")
    parser.add_argument("villages", help="Path to village CSV/XLSX/SHP dataset from Module 1.")
    parser.add_argument(
        "--facilities",
        help="Path to facilities CSV or GeoJSON with name, type, latitude, longitude.",
    )
    parser.add_argument(
        "--fetch-osm",
        action="store_true",
        help="Download facilities from OpenStreetMap for Himachal Pradesh.",
    )
    parser.add_argument(
        "--cache-facilities",
        help="Optional path to save or reuse downloaded facilities GeoJSON.",
    )
    parser.add_argument(
        "--types",
        default="hospital,school",
        help="Comma-separated facility types to analyze (default: hospital,school).",
    )
    parser.add_argument("--limit", type=int, help="Analyze only the first N valid villages.")
    parser.add_argument("--skip-routing", action="store_true", help="Skip OSRM and use straight-line distance only.")
    parser.add_argument("--output", help="Optional JSON report output path.")
    parser.add_argument("--export-csv", help="Optional CSV export path for accessibility records.")
    args = parser.parse_args()

    village_path = Path(args.villages)
    if not village_path.exists():
        print(f"Village dataset not found: {village_path}")
        return 1

    facility_types = [value.strip().lower() for value in args.types.split(",") if value.strip()]
    if not facility_types:
        parser.error("Provide at least one facility type via --types.")

    facilities: list[Facility] = []
    cache_path = Path(args.cache_facilities) if args.cache_facilities else None

    if cache_path and cache_path.exists():
        facilities = load_facilities_geojson(cache_path)
        print(f"Loaded {len(facilities)} cached facilities from {cache_path}")
    elif args.facilities:
        facilities = load_facilities(Path(args.facilities))
    elif args.fetch_osm:
        print(f"Fetching OSM facilities for types: {', '.join(facility_types)}")
        facilities = fetch_osm_facilities(facility_types)
        print(f"Fetched {len(facilities)} facilities from OpenStreetMap.")
        if cache_path:
            save_facilities_cache(cache_path, facilities)
            print(f"Saved facility cache to {cache_path}")
    else:
        parser.error("Provide --facilities, --fetch-osm, or an existing --cache-facilities file.")

    villages = load_villages(village_path, limit=args.limit)
    if not villages:
        print("No valid village coordinates found.")
        return 1

    print(f"Analyzing {len(villages)} villages...")
    results = analyze_accessibility(
        villages,
        facilities,
        facility_types,
        skip_routing=args.skip_routing,
    )
    summary = summarize_results(results)
    print_report(results, summary, len(villages), len(facilities))

    report = {
        "module": "accessibility_analysis",
        "villages_analyzed": len(villages),
        "facility_count": len(facilities),
        "facility_types": facility_types,
        "summary": summary,
        "records": [asdict(result) for result in results],
    }

    if args.export_csv and results:
        export_results_csv(Path(args.export_csv), results)
        print()
        print(f"CSV export saved to: {args.export_csv}")

    if args.output:
        output_path = Path(args.output)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
        print()
        print(f"JSON report saved to: {output_path}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
