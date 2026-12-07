"""Container 5: Dedicated Simulation Worker listening on Redis queue.

Consumes simulation jobs pushed by the FastAPI backend, persists flood cells into
TimescaleDB (`flood_cells`) when PostGIS is connected, and optionally runs Eclipse SUMO
TraCI refinement for high-fidelity traffic validation.
"""

from __future__ import annotations

import json
import logging
import time
from datetime import datetime, timedelta, timezone

from backend.db.connection import check_db_available, get_db_conn, get_redis_client
from config.settings import get_settings
from simulation.coupling import get_coupled_engine

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s [worker] %(message)s")
logger = logging.getLogger(__name__)


def _persist_flood_cells_sample(scenario_id: str, timeline: list[dict]) -> None:
    """Persist sampled flood cells into TimescaleDB hypertable when PostGIS is available."""
    if not check_db_available():
        return
    base_ts = datetime.now(timezone.utc).replace(minute=0, second=0, microsecond=0)
    rows = []
    # Store snapshots at +30m, +60m, +120m, +180m for fast historical TimescaleDB queries
    for step in timeline:
        if step["minute"] not in (30, 60, 120, 180):
            continue
        ts = base_ts + timedelta(minutes=int(step["minute"]))
        for idx, cell in enumerate(step.get("flood_cells", [])[:400]):
            lon, lat, depth = float(cell["lon"]), float(cell["lat"]), float(cell["depth_m"])
            d = 0.00022  # ~25m half-cell
            wkt = f"POLYGON(({lon-d} {lat-d},{lon+d} {lat-d},{lon+d} {lat+d},{lon-d} {lat+d},{lon-d} {lat-d}))"
            rows.append((f"C_{step['minute']}_{idx}", scenario_id, wkt, depth, ts))

    if not rows:
        return
    try:
        with get_db_conn() as conn:
            with conn.cursor() as cur:
                cur.executemany(
                    """
                    INSERT INTO flood_cells (grid_id, scenario_id, geom, depth_m, timestamp)
                    VALUES (%s, %s, ST_GeomFromText(%s, 4326), %s, %s)
                    ON CONFLICT DO NOTHING
                    """,
                    rows,
                )
            conn.commit()
    except Exception as exc:
        logger.warning("Could not write flood_cells to TimescaleDB: %s", exc)


def run_worker_loop() -> None:
    """Blocking worker loop pulling simulation jobs from Redis."""
    settings = get_settings()
    logger.info("Starting Dhaka City Mirror simulation worker (queue=%s)...", settings.redis_queue_name)
    engine = get_coupled_engine()

    while True:
        client = get_redis_client()
        if client is None:
            logger.info("Redis unavailable; sleeping 5s before retry...")
            time.sleep(5)
            continue

        try:
            job = client.blpop(settings.redis_queue_name, timeout=10)
            if not job:
                continue
            _, raw_payload = job
            payload = json.loads(raw_payload)
            sid = payload.get("scenario_id", "unknown")
            params = payload.get("parameters", {})
            logger.info("Processing queued scenario %s (rain=%smm)", sid, params.get("rain_mm"))

            result = engine.run_scenario(
                rain_mm=float(params.get("rain_mm", 0.0)),
                duration_hours=float(params.get("duration_hours", 3.0)),
                river_level_m=float(params.get("river_level_m", 4.2)),
                closed_roads=params.get("closed_roads", []),
                substation_down=params.get("substation_down", []),
                deployed_pumps=params.get("deployed_pumps", []),
                start_time=str(params.get("start_time", "18:00")),
                early_diversion=bool(params.get("early_diversion", False)),
                include_timeline_cells=True,
            )
            _persist_flood_cells_sample(sid, result.get("timeline", []))
            logger.info("Worker completed scenario %s in %.2fs", sid, result.get("elapsed_s", 0.0))
        except Exception as exc:
            logger.exception("Worker error: %s", exc)
            time.sleep(2)


if __name__ == "__main__":
    run_worker_loop()
