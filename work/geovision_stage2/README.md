# GeoVision AI - Module 2: Accessibility Analysis

This module calculates village accessibility to key facilities using Module 1 village datasets.

## What it calculates

- **Nearest facilities** — closest facility per type (hospital, school, etc.)
- **Road distance** — driving distance via OSRM (Open Source Routing Machine)
- **Travel time** — estimated driving time in minutes via OSRM
- **DEM-based terrain difficulty** — elevation from Open-Meteo DEM, slope % and difficulty class

## Terrain difficulty classes

| Class | Average slope along route |
|-------|---------------------------|
| easy | below 5% |
| moderate | 5% to 12% |
| difficult | 12% to 20% |
| very_difficult | above 20% |

Slope is estimated from elevation difference between village and facility divided by road distance.

## Quick start (sample facilities)

```powershell
python work/geovision_stage2/accessibility_analyzer.py work/geovision_stage1/sample_villages.csv --facilities work/geovision_stage2/sample_facilities.csv --types hospital,school --output outputs/stage2_sample_accessibility.json --export-csv outputs/stage2_sample_accessibility.csv
```

## Run with LGD Himachal Pradesh data

Use a small `--limit` first because OSRM routing is rate-limited on the public server.

```powershell
python work/geovision_stage2/accessibility_analyzer.py "C:\Users\HP\Desktop\LGD Village Database of Himachal Pradesh\Village_location.xlsx" --facilities work/geovision_stage2/sample_facilities.csv --types hospital,school --limit 10 --output outputs/stage2_lgd_accessibility.json
```

## Fetch facilities from OpenStreetMap

```powershell
python work/geovision_stage2/accessibility_analyzer.py "C:\Users\HP\Desktop\LGD Village Database of Himachal Pradesh\Village_location.xlsx" --fetch-osm --cache-facilities outputs/hp_osm_facilities.geojson --types hospital,school --limit 5 --output outputs/stage2_lgd_osm_accessibility.json
```

## Fast mode (no road routing)

```powershell
python work/geovision_stage2/accessibility_analyzer.py work/geovision_stage1/sample_villages.csv --facilities work/geovision_stage2/sample_facilities.csv --skip-routing --output outputs/stage2_fast_accessibility.json
```

## Facilities file format

CSV columns:

```text
name,type,latitude,longitude
```

Supported OSM types with `--fetch-osm`:

`hospital`, `clinic`, `doctors`, `pharmacy`, `school`, `college`, `university`, `marketplace`, `police`, `fire_station`, `bank`, `bus_station`

## External services used

- **OSRM** — road distance and travel time
- **Open-Meteo Elevation API** — DEM elevation lookup
- **Overpass API** — optional OpenStreetMap facility download

Internet access is required unless you provide a local facilities file and use `--skip-routing`.
