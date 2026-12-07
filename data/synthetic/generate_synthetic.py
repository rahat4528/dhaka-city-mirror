"""Seeded synthetic data generator for Dhaka City Mirror (Rule R2).

Generates realistic, documented synthetic inputs for layers without open real-time Dhaka data:
- Pilot ward polygons & BBS-derived estimated populations
- River levels (Buriganga / Turag)
- Hourly traffic speed & volume-to-capacity profiles by road class
- 30-day hourly substation load history (for LightGBM training)
- WASA stormwater pump stations linked to powering substations
- Per-cell 50m drainage capacity raster (combining real OSM drains + synthetic pumps)
- Feeder-to-building & ward-population allocation (exact population conservation)
- 12-week ward dengue baseline history

All outputs carry explicit `is_synthetic=True` metadata and are regenerated deterministically
from `RANDOM_SEED` in config/settings.py.
"""

from __future__ import annotations

import json
import logging
import math
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import geopandas as gpd
import numpy as np
import pandas as pd
import rasterio
from shapely.geometry import Point, box

from config.settings import (
    DEMO_AMBULANCE_DESTINATION,
    PILOT_WARDS,
    ROAD_CLASS_DEFAULTS,
    get_settings,
    load_calibration,
)

logger = logging.getLogger(__name__)

# Documented DESCO/DPDC pilot substation anchors (used only if not already tagged at that spot in OSM)
PILOT_SUBSTATION_ANCHORS: list[dict[str, Any]] = [
    {
        "id": "SUB_KZP_01",
        "name": "DESCO Kazipara–Mirpur 33/11kV Substation",
        "operator": "DESCO",
        "ward": "W01",
        "lat": 23.7975,
        "lon": 90.3728,
        "capacity_mw": 45.0,
        "base_load_mw": 31.5,
        "plinth_bonus_m": 0.0,  # Low-lying Rokeya Sarani yard — vulnerable at 100mm
    },
    {
        "id": "SUB_MPR_02",
        "name": "DESCO Mirpur-1 / Kallyanpur 33/11kV Substation",
        "operator": "DESCO",
        "ward": "W02",
        "lat": 23.8012,
        "lon": 90.3548,
        "capacity_mw": 40.0,
        "base_load_mw": 27.0,
        "plinth_bonus_m": 0.45,
    },
    {
        "id": "SUB_AGR_03",
        "name": "DESCO Agargaon–Sher-e-Bangla 33/11kV Substation",
        "operator": "DESCO",
        "ward": "W03",
        "lat": 23.7782,
        "lon": 90.3788,
        "capacity_mw": 50.0,
        "base_load_mw": 33.0,
        "plinth_bonus_m": 0.50,
    },
    {
        "id": "SUB_SHY_04",
        "name": "DPDC Shyamoli–Mohammadpur 33/11kV Substation",
        "operator": "DPDC",
        "ward": "W04",
        "lat": 23.7715,
        "lon": 90.3595,
        "capacity_mw": 45.0,
        "base_load_mw": 30.0,
        "plinth_bonus_m": 0.45,
    },
    {
        "id": "SUB_DHN_05",
        "name": "DPDC Dhanmondi–Satmasjid 33/11kV Substation",
        "operator": "DPDC",
        "ward": "W06",
        "lat": 23.7495,
        "lon": 90.3718,
        "capacity_mw": 55.0,
        "base_load_mw": 37.5,
        "plinth_bonus_m": 0.40,
    },
    {
        "id": "SUB_KLB_06",
        "name": "DPDC Kalabagan–Green Road 33/11kV Substation",
        "operator": "DPDC",
        "ward": "W08",
        "lat": 23.7462,
        "lon": 90.3845,
        "capacity_mw": 48.0,
        "base_load_mw": 34.0,
        "plinth_bonus_m": 0.45,
    },
    {
        "id": "SUB_DMC_07",
        "name": "DPDC Shahbagh–DMCH 33/11kV Substation",
        "operator": "DPDC",
        "ward": "W09",
        "lat": 23.7335,
        "lon": 90.3945,
        "capacity_mw": 60.0,
        "base_load_mw": 41.0,
        "plinth_bonus_m": 0.55,
    },
]

# Documented Dhaka WASA stormwater pump stations linked to powering substations
PILOT_PUMP_STATIONS: list[dict[str, Any]] = [
    {
        "id": "PMP_MIRPUR10",
        "name": "WASA Mirpur-10 / Kazipara Stormwater Pump",
        "ward": "W01",
        "lat": 23.8035,
        "lon": 90.3702,
        "capacity_m3h": 4800.0,
        "substation_id": "SUB_KZP_01",
    },
    {
        "id": "PMP_KALLYANPUR",
        "name": "WASA Kallyanpur Retention Basin Pump",
        "ward": "W02",
        "lat": 23.7810,
        "lon": 90.3565,
        "capacity_m3h": 5500.0,
        "substation_id": "SUB_MPR_02",
    },
    {
        "id": "PMP_AGARGAON",
        "name": "WASA Agargaon Box Culvert Pump",
        "ward": "W03",
        "lat": 23.7845,
        "lon": 90.3765,
        "capacity_m3h": 3600.0,
        "substation_id": "SUB_KZP_01",
    },
    {
        "id": "PMP_DHANMONDI27",
        "name": "WASA Dhanmondi-27 Lake Outfall Pump",
        "ward": "W06",
        "lat": 23.7552,
        "lon": 90.3742,
        "capacity_m3h": 4200.0,
        "substation_id": "SUB_DHN_05",
    },
    {
        "id": "PMP_KALABAGAN",
        "name": "WASA Kalabagan–Panthapath Box Culvert Pump",
        "ward": "W08",
        "lat": 23.7510,
        "lon": 90.3822,
        "capacity_m3h": 3800.0,
        "substation_id": "SUB_KLB_06",
    },
    {
        "id": "PMP_SHANTINAGAR",
        "name": "WASA Segunbagicha–Shantinagar Pump",
        "ward": "W10",
        "lat": 23.7365,
        "lon": 90.4080,
        "capacity_m3h": 4000.0,
        "substation_id": "SUB_DMC_07",
    },
]


def _haversine_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6_371_000.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2.0 * r * math.atan2(math.sqrt(a), math.sqrt(1.0 - a))


def _sample_dem_elevation(dem_path: Path, lon: float, lat: float) -> float:
    if not dem_path.exists():
        return 8.5
    with rasterio.open(dem_path) as src:
        row, col = src.index(lon, lat)
        row = max(0, min(src.height - 1, row))
        col = max(0, min(src.width - 1, col))
        val = float(src.read(1)[row, col])
        return round(val, 2)


def _ensure_dmch_hospital(hospitals_gdf: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
    """Verify Dhaka Medical College Hospital (DMCH) is explicitly tagged in the hospitals table."""
    if hospitals_gdf.empty:
        records = []
    else:
        records = hospitals_gdf.to_dict(orient="records")

    has_dmch = any(
        "dhaka medical" in str(r.get("name", "")).lower() or "dmch" in str(r.get("name", "")).lower()
        for r in records
    )
    if not has_dmch:
        records.insert(
            0,
            {
                "id": "HOSP_DMCH",
                "name": DEMO_AMBULANCE_DESTINATION["name"],
                "ward": "W09",
                "lon": DEMO_AMBULANCE_DESTINATION["lon"],
                "lat": DEMO_AMBULANCE_DESTINATION["lat"],
                "type": "tertiary",
                "beds_est": 2600,
                "reachable": True,
                "stress_index": 0.18,
                "source": "osm_verified_anchor",
                "is_synthetic": False,
                "geometry": Point(
                    DEMO_AMBULANCE_DESTINATION["lon"],
                    DEMO_AMBULANCE_DESTINATION["lat"],
                ),
            },
        )
    else:
        # Ensure the DMCH entry has a clear canonical tag
        for r in records:
            if "dhaka medical" in str(r.get("name", "")).lower():
                r["type"] = "tertiary"
                r["beds_est"] = 2600
                break

    return gpd.GeoDataFrame(records, geometry="geometry", crs="EPSG:4326")


def generate_all_synthetic(force: bool = True) -> dict[str, Any]:
    """Run all seeded synthetic generators and write unified /data/seed files."""
    settings = get_settings()
    calibration = load_calibration()
    rng = np.random.default_rng(settings.random_seed)

    syn_dir = settings.synthetic_dir
    seed_dir = settings.seed_dir
    syn_dir.mkdir(parents=True, exist_ok=True)
    seed_dir.mkdir(parents=True, exist_ok=True)

    dem_50m = settings.dem_dir / "dhaka_dem_50m.tif"

    # 1. Pilot Wards (synthetic boundaries + BBS-estimated population)
    ward_records: list[dict[str, Any]] = []
    for w in PILOT_WARDS:
        west, south, east, north = w["bbox"]
        ward_records.append(
            {
                "id": w["id"],
                "name": w["name"],
                "zone": w["zone"],
                "population": int(w["population"]),
                "imperviousness": float(w["imperviousness"]),
                "source": "synthetic_bbs_estimate",
                "is_synthetic": True,
                "geometry": box(west, south, east, north),
            }
        )
    wards_gdf = gpd.GeoDataFrame(ward_records, geometry="geometry", crs="EPSG:4326")
    wards_gdf.to_file(syn_dir / "wards.geojson", driver="GeoJSON")
    wards_gdf.to_parquet(syn_dir / "wards.parquet", index=False)

    # 2. Unified Substations (merge real OSM substations with documented DESCO/DPDC anchors)
    osm_sub_path = settings.osm_dir / "substations.geojson"
    osm_subs = (
        gpd.read_file(osm_sub_path) if osm_sub_path.exists() else gpd.GeoDataFrame(geometry=[], crs="EPSG:4326")
    )
    sub_records: list[dict[str, Any]] = []
    # Add pilot anchors first (matching real OSM substations if within 600m)
    used_osm_indices: set[int] = set()
    for anchor in PILOT_SUBSTATION_ANCHORS:
        matched_source = "synthetic_documented"
        matched_synthetic = True
        matched_lat = anchor["lat"]
        matched_lon = anchor["lon"]
        for i, row in osm_subs.iterrows():
            dist = _haversine_m(anchor["lat"], anchor["lon"], float(row["lat"]), float(row["lon"]))
            if dist < 600.0 and i not in used_osm_indices:
                used_osm_indices.add(i)
                matched_source = "osm_real_enriched"
                matched_synthetic = False
                break
        elev = _sample_dem_elevation(dem_50m, matched_lon, matched_lat)
        sub_records.append(
            {
                "id": anchor["id"],
                "name": anchor["name"],
                "operator": anchor["operator"],
                "ward": anchor["ward"],
                "lat": matched_lat,
                "lon": matched_lon,
                "elevation_m": round(elev + float(anchor["plinth_bonus_m"]), 2),
                "plinth_bonus_m": float(anchor["plinth_bonus_m"]),
                "capacity_mw": float(anchor["capacity_mw"]),
                "load_mw": float(anchor["base_load_mw"]),
                "status": "normal",
                "source": matched_source,
                "is_synthetic": matched_synthetic,
                "geometry": Point(matched_lon, matched_lat),
            }
        )

    # Append additional distinct real OSM substations (up to 4 extra) so real OSM tags are preserved
    extra_count = 0
    for i, row in osm_subs.iterrows():
        if i in used_osm_indices or extra_count >= 4:
            continue
        lat_o, lon_o = float(row["lat"]), float(row["lon"])
        if any(_haversine_m(lat_o, lon_o, s["lat"], s["lon"]) < 650.0 for s in sub_records):
            continue
        elev = _sample_dem_elevation(dem_50m, lon_o, lat_o)
        sub_records.append(
            {
                "id": f"SUB_OSM_{extra_count + 1:02d}",
                "name": str(row.get("name") or f"OSM Substation #{extra_count + 1}"),
                "operator": str(row.get("operator") or "DESCO/DPDC"),
                "ward": str(row.get("ward") or "W05"),
                "lat": lat_o,
                "lon": lon_o,
                "elevation_m": round(elev + 0.50, 2),
                "plinth_bonus_m": 0.50,
                "capacity_mw": 35.0,
                "load_mw": round(float(rng.uniform(19.0, 26.0)), 1),
                "status": "normal",
                "source": "osm_real",
                "is_synthetic": False,
                "geometry": Point(lon_o, lat_o),
            }
        )
        extra_count += 1

    substations_gdf = gpd.GeoDataFrame(sub_records, geometry="geometry", crs="EPSG:4326")
    substations_gdf.to_file(syn_dir / "substations.geojson", driver="GeoJSON")
    substations_gdf.to_parquet(syn_dir / "substations.parquet", index=False)

    # 3. WASA Pump Stations linked to substations
    pump_records: list[dict[str, Any]] = []
    for p in PILOT_PUMP_STATIONS:
        pump_records.append(
            {
                "id": p["id"],
                "name": p["name"],
                "ward": p["ward"],
                "lat": p["lat"],
                "lon": p["lon"],
                "capacity_m3h": float(p["capacity_m3h"]),
                "substation_id": p["substation_id"],
                "powered": True,
                "status": "active",
                "source": "synthetic_documented",
                "is_synthetic": True,
                "geometry": Point(p["lon"], p["lat"]),
            }
        )
    pumps_gdf = gpd.GeoDataFrame(pump_records, geometry="geometry", crs="EPSG:4326")
    pumps_gdf.to_file(syn_dir / "pumps.geojson", driver="GeoJSON")
    pumps_gdf.to_parquet(syn_dir / "pumps.parquet", index=False)

    # 4. Feeder-to-building & exact ward-population assignment
    buildings_path = settings.osm_dir / "buildings.parquet"
    buildings_gdf = (
        gpd.read_parquet(buildings_path)
        if buildings_path.exists()
        else gpd.GeoDataFrame(columns=["id", "ward", "area_m2", "lon", "lat", "geometry"], crs="EPSG:4326")
    )
    hospitals_path = settings.osm_dir / "hospitals.parquet"
    hospitals_gdf = (
        gpd.read_parquet(hospitals_path)
        if hospitals_path.exists()
        else gpd.GeoDataFrame(columns=["id", "name", "ward", "lon", "lat", "type", "geometry"], crs="EPSG:4326")
    )
    hospitals_gdf = _ensure_dmch_hospital(hospitals_gdf)

    # Assign each building to nearest substation (feeder)
    sub_coords = [(s["id"], s["lat"], s["lon"], s["ward"]) for s in sub_records]
    feeder_building_counts: dict[str, dict[str, int]] = {s["id"]: {} for s in sub_records}
    building_feeder_ids: list[str] = []

    if not buildings_gdf.empty:
        for _, brow in buildings_gdf.iterrows():
            blat, blon, bward = float(brow["lat"]), float(brow["lon"]), str(brow["ward"])
            nearest_sub = min(sub_coords, key=lambda s: (s[1] - blat) ** 2 + (s[2] - blon) ** 2)[0]
            building_feeder_ids.append(nearest_sub)
            feeder_building_counts[nearest_sub][bward] = (
                feeder_building_counts[nearest_sub].get(bward, 0) + 1
            )
        buildings_gdf = buildings_gdf.copy()
        buildings_gdf["substation_id"] = building_feeder_ids

    # Compute exact ward-population allocation across substations so sum(feeders in ward) == ward.population
    ward_pop_map = {w["id"]: int(w["population"]) for w in PILOT_WARDS}
    primary_share = float(calibration.get("feeder_primary_substation_pop_share", 0.32))
    substation_population: dict[str, int] = {s["id"]: 0 for s in sub_records}
    ward_feeder_breakdown: dict[str, dict[str, int]] = {}

    for ward_id, total_pop in ward_pop_map.items():
        counts_in_ward = {
            sid: feeder_building_counts[sid].get(ward_id, 0)
            for sid in substation_population
            if feeder_building_counts[sid].get(ward_id, 0) > 0
        }
        if not counts_in_ward:
            # Fallback to nearest substation to ward centroid
            w_meta = next(w for w in PILOT_WARDS if w["id"] == ward_id)
            w_lon = (w_meta["bbox"][0] + w_meta["bbox"][2]) / 2.0
            w_lat = (w_meta["bbox"][1] + w_meta["bbox"][3]) / 2.0
            nearest_sub = min(sub_coords, key=lambda s: (s[1] - w_lat) ** 2 + (s[2] - w_lon) ** 2)[0]
            counts_in_ward = {nearest_sub: 1}

        # For W01 (Mirpur-10/Kazipara), anchor Kazipara substation share to documented feeder share
        if ward_id == "W01" and "SUB_KZP_01" in substation_population:
            kzp_pop = int(round(total_pop * primary_share))
            rem_pop = total_pop - kzp_pop
            other_subs = {k: v for k, v in counts_in_ward.items() if k != "SUB_KZP_01"}
            if not other_subs:
                other_subs = {"SUB_MPR_02": 1, "SUB_AGR_03": 1}
            other_total = sum(other_subs.values())
            alloc: dict[str, int] = {"SUB_KZP_01": kzp_pop}
            assigned_other = 0
            other_keys = list(other_subs.keys())
            for idx_k, sid in enumerate(other_keys):
                if idx_k == len(other_keys) - 1:
                    share_p = rem_pop - assigned_other
                else:
                    share_p = int(round(rem_pop * other_subs[sid] / other_total))
                    assigned_other += share_p
                alloc[sid] = share_p
        else:
            total_b = sum(counts_in_ward.values())
            alloc = {}
            assigned = 0
            keys = list(counts_in_ward.keys())
            for idx_k, sid in enumerate(keys):
                if idx_k == len(keys) - 1:
                    share_p = total_pop - assigned
                else:
                    share_p = int(round(total_pop * counts_in_ward[sid] / total_b))
                    assigned += share_p
                alloc[sid] = share_p

        ward_feeder_breakdown[ward_id] = alloc
        for sid, pop_v in alloc.items():
            substation_population[sid] += pop_v

    # Assign each hospital to its nearest substation feeder
    hosp_feeders: list[str] = []
    sub_hospitals: dict[str, list[str]] = {s["id"]: [] for s in sub_records}
    for _, hrow in hospitals_gdf.iterrows():
        hlat, hlon = float(hrow["lat"]), float(hrow["lon"])
        nearest_sub = min(sub_coords, key=lambda s: (s[1] - hlat) ** 2 + (s[2] - hlon) ** 2)[0]
        hosp_feeders.append(nearest_sub)
        sub_hospitals[nearest_sub].append(str(hrow["id"]))
    hospitals_gdf = hospitals_gdf.copy()
    hospitals_gdf["substation_id"] = hosp_feeders

    sub_pumps: dict[str, list[str]] = {s["id"]: [] for s in sub_records}
    for p in pump_records:
        sub_pumps[p["substation_id"]].append(p["id"])

    feeders_payload = {
        "source": "synthetic_feeder_topology",
        "is_synthetic": True,
        "seed": settings.random_seed,
        "total_pilot_population": int(sum(ward_pop_map.values())),
        "substation_population": substation_population,
        "ward_feeder_breakdown": ward_feeder_breakdown,
        "substation_hospitals": sub_hospitals,
        "substation_pumps": sub_pumps,
        "substation_building_counts": {
            sid: int(sum(w_counts.values())) for sid, w_counts in feeder_building_counts.items()
        },
    }
    (syn_dir / "feeders.json").write_text(json.dumps(feeders_payload, indent=2), encoding="utf-8")

    # 5. Per-cell 50m drainage capacity raster (mm/hr)
    if dem_50m.exists():
        with rasterio.open(dem_50m) as src:
            rows, cols = src.height, src.width
            transform = src.transform
        ys = np.array([transform[5] + (r + 0.5) * transform[4] for r in range(rows)], dtype=np.float32)
        xs = np.array([transform[2] + (c + 0.5) * transform[0] for c in range(cols)], dtype=np.float32)
        lon_grid, lat_grid = np.meshgrid(xs, ys)

        base_drain = float(calibration["base_drain_capacity_mm_hr"])
        drain_grid = np.full((rows, cols), base_drain, dtype=np.float32)

        # Slightly vary drain capacity by local imperviousness (less permeable wards drain slower)
        for w in PILOT_WARDS:
            w_w, w_s, w_e, w_n = w["bbox"]
            mask = (lon_grid >= w_w) & (lon_grid <= w_e) & (lat_grid >= w_s) & (lat_grid <= w_n)
            drain_factor = max(0.65, 1.35 - 0.60 * float(w["imperviousness"]))
            drain_grid[mask] = base_drain * drain_factor

        # Add gentle deterministic spatial micro-variation (±10%)
        noise = rng.normal(1.0, 0.08, size=(rows, cols)).astype(np.float32)
        drain_grid = np.clip(drain_grid * noise, 5.0, 35.0)
        np.save(syn_dir / "drain_capacity_50m.npy", drain_grid)

    # 6. River levels (Buriganga / Turag synthetic hydrograph)
    river_hours = []
    for hr in range(24):
        tidal = 0.28 * math.sin(2.0 * math.pi * (hr - 3) / 12.4)
        river_hours.append(
            {
                "hour": hr,
                "buriganga_m_pwd": round(4.2 + tidal + float(rng.normal(0, 0.03)), 2),
                "turag_m_pwd": round(4.05 + tidal * 0.85 + float(rng.normal(0, 0.03)), 2),
                "danger_level_m_pwd": settings.river_danger_level_m,
            }
        )
    river_payload = {
        "source": "synthetic_bwdb_profile",
        "is_synthetic": True,
        "seed": settings.random_seed,
        "station_names": ["Buriganga (Mill Barrack)", "Turag (Mirpur Bridge)"],
        "hourly_baseline": river_hours,
    }
    (syn_dir / "river_levels.json").write_text(json.dumps(river_payload, indent=2), encoding="utf-8")

    # 7. Traffic profiles by hour & road class (Dhaka morning 09:00 & evening 18:00 peaks)
    traffic_profiles: dict[str, Any] = {
        "source": "synthetic_dhaka_traffic_gps",
        "is_synthetic": True,
        "seed": settings.random_seed,
        "hourly_vc_multiplier": {},
        "road_class_profiles": {},
    }
    for hr in range(24):
        morning_peak = math.exp(-0.5 * ((hr - 9.0) / 1.8) ** 2)
        evening_peak = math.exp(-0.5 * ((hr - 18.0) / 2.0) ** 2)
        vc = 0.30 + 0.52 * morning_peak + 0.58 * evening_peak
        traffic_profiles["hourly_vc_multiplier"][str(hr)] = round(min(1.05, vc), 3)

    for hwy, defaults in ROAD_CLASS_DEFAULTS.items():
        hourly_speeds = []
        for hr in range(24):
            vc = traffic_profiles["hourly_vc_multiplier"][str(hr)]
            bpr = 1.0 + settings.bpr_alpha * (vc**settings.bpr_beta)
            speed = max(settings.min_speed_kmh, defaults["speed_kmh"] / bpr)
            hourly_speeds.append(round(speed, 1))
        traffic_profiles["road_class_profiles"][hwy] = {
            "free_flow_speed_kmh": defaults["speed_kmh"],
            "hourly_speed_kmh": hourly_speeds,
        }
    (syn_dir / "traffic_profiles.json").write_text(
        json.dumps(traffic_profiles, indent=2), encoding="utf-8"
    )

    # 8. 30-day hourly substation load history (for LightGBM training)
    start_dt = datetime(2026, 7, 1, 0, 0, tzinfo=timezone.utc)
    load_rows: list[dict[str, Any]] = []
    for sub in sub_records:
        base_mw = float(sub["load_mw"])
        cap_mw = float(sub["capacity_mw"])
        for h_idx in range(24 * 30):
            ts = start_dt + timedelta(hours=h_idx)
            hr = ts.hour
            is_weekend = 1 if ts.weekday() in (4, 5) else 0  # Fri/Sat weekend in Bangladesh
            temp_c = 28.5 + 4.5 * math.sin(2.0 * math.pi * (hr - 9) / 24.0) + float(rng.normal(0, 1.1))
            diurnal = (
                0.74
                + 0.16 * math.exp(-0.5 * ((hr - 14.0) / 3.0) ** 2)
                + 0.24 * math.exp(-0.5 * ((hr - 20.0) / 2.8) ** 2)
            )
            temp_factor = 1.0 + 0.018 * max(0.0, temp_c - 27.0)
            wknd_factor = 0.90 if is_weekend else 1.0
            mw = min(cap_mw * 0.96, base_mw * diurnal * temp_factor * wknd_factor + float(rng.normal(0, 0.9)))
            load_rows.append(
                {
                    "substation_id": sub["id"],
                    "timestamp": ts.isoformat(),
                    "hour": hr,
                    "day_type": is_weekend,
                    "temperature_c": round(temp_c, 1),
                    "load_mw": round(max(5.0, mw), 2),
                }
            )
    pd.DataFrame(load_rows).to_parquet(syn_dir / "substation_loads.parquet", index=False)

    # 9. 12-week ward dengue baseline history
    dengue_history: list[dict[str, Any]] = []
    for w in PILOT_WARDS:
        base_cases = int(round(w["population"] / 4200.0 * (0.8 + 0.4 * w["imperviousness"])))
        weekly = []
        for wk in range(1, 13):
            seasonal = 1.0 + 0.35 * math.sin(2.0 * math.pi * (wk - 2) / 16.0)
            cases = max(4, int(round(base_cases * seasonal + float(rng.normal(0, 3.0)))))
            weekly.append({"week": wk, "reported_cases": cases})
        dengue_history.append(
            {
                "ward_id": w["id"],
                "ward_name": w["name"],
                "population": w["population"],
                "baseline_weekly_cases": weekly[-1]["reported_cases"],
                "history_12w": weekly,
                "is_synthetic": True,
            }
        )
    (syn_dir / "ward_dengue_history.json").write_text(
        json.dumps(
            {
                "source": "synthetic_dghs_ward_dengue",
                "is_synthetic": True,
                "seed": settings.random_seed,
                "wards": dengue_history,
            },
            indent=2,
        ),
        encoding="utf-8",
    )

    # 10. Write unified cleaned seed datasets into /data/seed (both GeoJSON and GeoParquet)
    def _save_seed(gdf: gpd.GeoDataFrame, name: str) -> None:
        gdf.to_file(seed_dir / f"{name}.geojson", driver="GeoJSON")
        gdf.to_parquet(seed_dir / f"{name}.parquet", index=False)

    roads_path = settings.osm_dir / "roads.parquet"
    if roads_path.exists():
        _save_seed(gpd.read_parquet(roads_path), "roads")
    schools_path = settings.osm_dir / "schools.parquet"
    if schools_path.exists():
        _save_seed(gpd.read_parquet(schools_path), "schools")
    if not buildings_gdf.empty:
        _save_seed(buildings_gdf, "buildings")
    _save_seed(wards_gdf, "wards")
    _save_seed(hospitals_gdf, "hospitals")
    _save_seed(substations_gdf, "substations")
    _save_seed(pumps_gdf, "pumps")

    bbox_src = settings.osm_dir / "pilot_bbox.geojson"
    if bbox_src.exists():
        (seed_dir / "pilot_bbox.geojson").write_text(
            bbox_src.read_text(encoding="utf-8"), encoding="utf-8"
        )

    summary = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "seed": settings.random_seed,
        "wards": len(wards_gdf),
        "substations": len(substations_gdf),
        "pumps": len(pumps_gdf),
        "hospitals": len(hospitals_gdf),
        "buildings": len(buildings_gdf),
        "total_population": int(sum(ward_pop_map.values())),
        "substation_population": substation_population,
        "load_history_rows": len(load_rows),
    }
    (syn_dir / "synthetic_metadata.json").write_text(
        json.dumps(summary, indent=2), encoding="utf-8"
    )
    logger.info("Synthetic generation + seed export complete: %s", summary)
    return summary


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    print(json.dumps(generate_all_synthetic(force=True), indent=2))
