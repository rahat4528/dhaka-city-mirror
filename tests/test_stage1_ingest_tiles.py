"""Stage 1 Gate Tests: OSM + DEM + Open-Meteo + Synthetic + PostGIS SQL + MVT Tiles (<3s)."""

from __future__ import annotations

import json
import time

from fastapi.testclient import TestClient

from backend.main import app
from backend.services.tiles import MVT_SQL_TEMPLATES, VALID_LAYERS
from config.settings import PILOT_WARDS, get_settings

client = TestClient(app)


def test_real_data_cached_on_disk() -> None:
    """Verify real OSM, 30m/50m DEM, Open-Meteo, and seed files exist locally."""
    settings = get_settings()
    assert (settings.osm_dir / "road_network.graphml").exists()
    assert (settings.osm_dir / "roads.parquet").exists()
    assert (settings.osm_dir / "hospitals.parquet").exists()
    assert (settings.dem_dir / "dhaka_dem_50m.tif").exists()
    assert (settings.weather_dir / "open_meteo_baseline.json").exists()
    assert (settings.synthetic_dir / "feeders.json").exists()
    for layer in ("wards", "roads", "hospitals", "substations", "pumps", "schools"):
        assert (settings.seed_dir / f"{layer}.parquet").exists()
        assert (settings.seed_dir / f"{layer}.geojson").exists()


def test_feeder_population_sums_match_wards() -> None:
    """Unit test (Section 9): Feeder population totals must exactly equal ward populations."""
    settings = get_settings()
    feeders = json.loads((settings.synthetic_dir / "feeders.json").read_text(encoding="utf-8"))
    ward_pop_map = {w["id"]: int(w["population"]) for w in PILOT_WARDS}
    breakdown = feeders["ward_feeder_breakdown"]

    total_allocated = 0
    for ward_id, expected_pop in ward_pop_map.items():
        ward_sum = sum(breakdown[ward_id].values())
        assert ward_sum == expected_pop, f"Ward {ward_id} feeder sum {ward_sum} != {expected_pop}"
        total_allocated += ward_sum

    assert total_allocated == feeders["total_pilot_population"]
    assert sum(feeders["substation_population"].values()) == total_allocated


def test_postgis_mvt_sql_templates_cover_all_layers() -> None:
    """Verify PostGIS ST_AsMVT templates exist for every map vector tile layer."""
    for layer in VALID_LAYERS:
        assert layer in MVT_SQL_TEMPLATES
        assert "ST_AsMVT" in MVT_SQL_TEMPLATES[layer]


def test_gate1_live_state_and_mvt_tiles_under_3s() -> None:
    """Gate 1: Map vector tiles (roads, wards, hospitals, substations) load in under 3 seconds."""
    t0 = time.perf_counter()

    health_resp = client.get("/health")
    assert health_resp.status_code == 200
    assert health_resp.json()["status"] == "ok"

    state_resp = client.get("/api/state/live")
    assert state_resp.status_code == 200
    state = state_resp.json()
    assert state["counts"]["roads"] > 500
    assert state["counts"]["wards"] == len(PILOT_WARDS)
    assert state["counts"]["hospitals"] >= 5
    assert state["counts"]["substations"] >= 5

    # Tile covering Mirpur-Dhanmondi-DMCH pilot corridor at zoom 12: x=3076, y=1769
    for layer in ("wards", "roads", "hospitals", "substations", "pumps"):
        resp = client.get(f"/api/tiles/{layer}/12/3076/1769.pbf")
        assert resp.status_code == 200, f"Expected MVT tile bytes for {layer}, got {resp.status_code}"
        assert resp.headers["content-type"].startswith("application/vnd.mapbox-vector-tile")
        assert len(resp.content) > 20

    elapsed = time.perf_counter() - t0
    assert elapsed < 3.0, f"Gate 1 tile load took {elapsed:.2f}s (target < 3.0s)"
