"""One-command seed loader: loads /data/seed GeoParquet/GeoJSON and /data/synthetic
time-series into PostgreSQL + PostGIS + TimescaleDB and primes Redis live state.
"""

from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import geopandas as gpd
import pandas as pd
import psycopg

from backend.db.connection import set_live_state_redis
from config.settings import get_settings

logger = logging.getLogger(__name__)


def _read_geo(seed_dir: Path, name: str) -> gpd.GeoDataFrame:
    pq = seed_dir / f"{name}.parquet"
    if pq.exists():
        return gpd.read_parquet(pq)
    gj = seed_dir / f"{name}.geojson"
    if gj.exists():
        return gpd.read_file(gj)
    return gpd.GeoDataFrame(geometry=[], crs="EPSG:4326")


def load_all_seeds(database_url: str | None = None) -> dict[str, Any]:
    """Apply PostGIS+TimescaleDB schema and load all seed layers idempotently."""
    settings = get_settings()
    dsn = database_url or settings.database_url
    schema_path = Path(__file__).resolve().parent / "schema.sql"
    seed_dir = settings.seed_dir
    syn_dir = settings.synthetic_dir

    counts: dict[str, int] = {}
    with psycopg.connect(dsn, autocommit=True) as conn:
        with conn.cursor() as cur:
            cur.execute(schema_path.read_text(encoding="utf-8"))

            # 1. Wards
            wards = _read_geo(seed_dir, "wards")
            for _, r in wards.iterrows():
                cur.execute(
                    """
                    INSERT INTO wards (id, name, zone, geom, population, imperviousness, source, is_synthetic)
                    VALUES (%s, %s, %s, ST_GeomFromText(%s, 4326), %s, %s, %s, %s)
                    ON CONFLICT (id) DO UPDATE SET
                        name = EXCLUDED.name,
                        population = EXCLUDED.population,
                        imperviousness = EXCLUDED.imperviousness,
                        geom = EXCLUDED.geom
                    """,
                    (
                        str(r["id"]),
                        str(r["name"]),
                        str(r["zone"]),
                        r.geometry.wkt,
                        int(r["population"]),
                        float(r["imperviousness"]),
                        str(r.get("source", "synthetic_bbs_estimate")),
                        bool(r.get("is_synthetic", True)),
                    ),
                )
            counts["wards"] = len(wards)

            # 2. Substations
            subs = _read_geo(seed_dir, "substations")
            for _, r in subs.iterrows():
                cur.execute(
                    """
                    INSERT INTO substations (
                        id, name, operator, ward, geom, elevation_m, plinth_bonus_m,
                        capacity_mw, load_mw, status, source, is_synthetic
                    )
                    VALUES (%s, %s, %s, %s, ST_GeomFromText(%s, 4326), %s, %s, %s, %s, %s, %s, %s)
                    ON CONFLICT (id) DO UPDATE SET
                        elevation_m = EXCLUDED.elevation_m,
                        load_mw = EXCLUDED.load_mw,
                        status = EXCLUDED.status,
                        geom = EXCLUDED.geom
                    """,
                    (
                        str(r["id"]),
                        str(r["name"]),
                        str(r.get("operator", "DESCO/DPDC")),
                        str(r["ward"]),
                        r.geometry.wkt,
                        float(r["elevation_m"]),
                        float(r.get("plinth_bonus_m", 0.0)),
                        float(r.get("capacity_mw", 45.0)),
                        float(r.get("load_mw", 30.0)),
                        str(r.get("status", "normal")),
                        str(r.get("source", "synthetic_documented")),
                        bool(r.get("is_synthetic", True)),
                    ),
                )
            counts["substations"] = len(subs)

            # 3. Roads (batch insert for speed)
            roads = _read_geo(seed_dir, "roads")
            road_rows = [
                (
                    str(r["id"]),
                    int(r["u"]),
                    int(r["v"]),
                    int(r.get("key", 0)),
                    str(r.get("osmid", "")),
                    r.geometry.wkt,
                    str(r["name"]),
                    str(r.get("highway", "residential")),
                    int(r.get("lanes", 2)),
                    float(r.get("free_flow_speed_kmh", 25.0)),
                    float(r.get("speed_kmh", 25.0)),
                    float(r.get("capacity_vph", 1200.0)),
                    float(r.get("length_m", 50.0)),
                    str(r["ward"]),
                    float(r.get("flood_depth_m", 0.0)),
                    str(r.get("status", "open")),
                    str(r.get("source", "osm_real")),
                    bool(r.get("is_synthetic", False)),
                )
                for _, r in roads.iterrows()
            ]
            if road_rows:
                cur.executemany(
                    """
                    INSERT INTO roads (
                        id, u, v, edge_key, osmid, geom, name, highway, lanes,
                        free_flow_speed_kmh, speed_kmh, capacity_vph, length_m, ward,
                        flood_depth_m, status, source, is_synthetic
                    )
                    VALUES (
                        %s, %s, %s, %s, %s, ST_GeomFromText(%s, 4326), %s, %s, %s,
                        %s, %s, %s, %s, %s, %s, %s, %s, %s
                    )
                    ON CONFLICT (id) DO UPDATE SET
                        flood_depth_m = EXCLUDED.flood_depth_m,
                        status = EXCLUDED.status,
                        speed_kmh = EXCLUDED.speed_kmh
                    """,
                    road_rows,
                )
            counts["roads"] = len(road_rows)

            # 4. Hospitals
            hospitals = _read_geo(seed_dir, "hospitals")
            for _, r in hospitals.iterrows():
                cur.execute(
                    """
                    INSERT INTO hospitals (
                        id, name, ward, geom, type, beds_est, substation_id,
                        reachable, stress_index, source, is_synthetic
                    )
                    VALUES (%s, %s, %s, ST_GeomFromText(%s, 4326), %s, %s, %s, %s, %s, %s, %s)
                    ON CONFLICT (id) DO UPDATE SET
                        reachable = EXCLUDED.reachable,
                        stress_index = EXCLUDED.stress_index,
                        substation_id = EXCLUDED.substation_id
                    """,
                    (
                        str(r["id"]),
                        str(r["name"]),
                        str(r["ward"]),
                        r.geometry.wkt,
                        str(r.get("type", "general")),
                        int(r.get("beds_est", 250)),
                        str(r.get("substation_id", "SUB_DMC_07")),
                        bool(r.get("reachable", True)),
                        float(r.get("stress_index", 0.15)),
                        str(r.get("source", "osm_real")),
                        bool(r.get("is_synthetic", False)),
                    ),
                )
            counts["hospitals"] = len(hospitals)

            # 5. Schools
            schools = _read_geo(seed_dir, "schools")
            for _, r in schools.iterrows():
                cur.execute(
                    """
                    INSERT INTO schools (id, name, ward, geom, source, is_synthetic)
                    VALUES (%s, %s, %s, ST_GeomFromText(%s, 4326), %s, %s)
                    ON CONFLICT (id) DO NOTHING
                    """,
                    (
                        str(r["id"]),
                        str(r["name"]),
                        str(r["ward"]),
                        r.geometry.wkt,
                        str(r.get("source", "osm_real")),
                        bool(r.get("is_synthetic", False)),
                    ),
                )
            counts["schools"] = len(schools)

            # 6. Pumps
            pumps = _read_geo(seed_dir, "pumps")
            for _, r in pumps.iterrows():
                cur.execute(
                    """
                    INSERT INTO pumps (
                        id, name, ward, geom, capacity_m3h, substation_id,
                        powered, status, source, is_synthetic
                    )
                    VALUES (%s, %s, %s, ST_GeomFromText(%s, 4326), %s, %s, %s, %s, %s, %s)
                    ON CONFLICT (id) DO UPDATE SET
                        powered = EXCLUDED.powered,
                        status = EXCLUDED.status
                    """,
                    (
                        str(r["id"]),
                        str(r["name"]),
                        str(r["ward"]),
                        r.geometry.wkt,
                        float(r["capacity_m3h"]),
                        str(r["substation_id"]),
                        bool(r.get("powered", True)),
                        str(r.get("status", "active")),
                        str(r.get("source", "synthetic_documented")),
                        bool(r.get("is_synthetic", True)),
                    ),
                )
            counts["pumps"] = len(pumps)

            # 7. Buildings (batch insert)
            buildings = _read_geo(seed_dir, "buildings")
            b_rows = [
                (
                    str(r["id"]),
                    str(r["ward"]),
                    str(r.get("substation_id", "SUB_KZP_01")),
                    float(r.get("area_m2", 120.0)),
                    r.geometry.wkt,
                    str(r.get("source", "osm_real")),
                    bool(r.get("is_synthetic", False)),
                )
                for _, r in buildings.iterrows()
            ]
            if b_rows:
                cur.executemany(
                    """
                    INSERT INTO buildings (id, ward, substation_id, area_m2, geom, source, is_synthetic)
                    VALUES (%s, %s, %s, %s, ST_GeomFromText(%s, 4326), %s, %s)
                    ON CONFLICT (id) DO NOTHING
                    """,
                    b_rows,
                )
            counts["buildings"] = len(b_rows)

            # 8. Feeders
            feeders_path = syn_dir / "feeders.json"
            if feeders_path.exists():
                f_data = json.loads(feeders_path.read_text(encoding="utf-8"))
                feeder_count = 0
                for ward_id, sub_map in f_data.get("ward_feeder_breakdown", {}).items():
                    for sub_id, pop_v in sub_map.items():
                        cur.execute(
                            """
                            INSERT INTO feeders (substation_id, ward_id, population, is_synthetic)
                            VALUES (%s, %s, %s, TRUE)
                            ON CONFLICT (substation_id, ward_id) DO UPDATE SET population = EXCLUDED.population
                            """,
                            (sub_id, ward_id, int(pop_v)),
                        )
                        feeder_count += 1
                counts["feeders"] = feeder_count

            # 9. Seed baseline TimescaleDB telemetry (river + latest power load sample)
            load_pq = syn_dir / "substation_loads.parquet"
            if load_pq.exists():
                load_df = pd.read_parquet(load_pq).tail(168)
                t_rows = [
                    (
                        str(r["timestamp"]),
                        "power_load",
                        str(r["substation_id"]),
                        float(r["load_mw"]),
                        "MW",
                        True,
                    )
                    for _, r in load_df.iterrows()
                ]
                cur.executemany(
                    """
                    INSERT INTO telemetry_series (timestamp, metric_type, entity_id, value, unit, is_synthetic)
                    VALUES (%s, %s, %s, %s, %s, %s)
                    ON CONFLICT (timestamp, metric_type, entity_id) DO NOTHING
                    """,
                    t_rows,
                )
                counts["telemetry_rows"] = len(t_rows)

    set_live_state_redis(
        {
            "status": "ready",
            "seeded_at_utc": datetime.now(timezone.utc).isoformat(),
            "counts": counts,
            "model_version": settings.model_version,
            "data_version": settings.data_version,
        }
    )
    logger.info("Seed load into PostGIS + TimescaleDB complete: %s", counts)
    return counts


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    print(json.dumps(load_all_seeds(), indent=2))
