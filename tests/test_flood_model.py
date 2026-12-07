"""Stage 2 Unit & Gate Tests: Mass conservation, road thresholds, Mirpur-10 & Dhanmondi 27 flooding, <2s speed."""

from __future__ import annotations

import numpy as np
from fastapi.testclient import TestClient

from backend.main import app
from config.settings import get_settings
from simulation.flood_model import (
    build_design_hyetograph,
    classify_road_status,
    compute_backwater_efficiency,
    d8_route_mass_conserving,
    get_flood_model,
)

client = TestClient(app)


def test_d8_mass_conservation_exact() -> None:
    """Section 9 unit test: D8 routing must strictly conserve total water volume."""
    rng = np.random.default_rng(42)
    elev = rng.uniform(5.0, 18.0, size=(60, 60)).astype(np.float32)
    depth = rng.uniform(0.0, 0.8, size=(60, 60)).astype(np.float32)

    initial_sum = float(np.sum(depth, dtype=np.float64))
    cur = depth.copy()
    for _ in range(15):
        cur = d8_route_mass_conserving(cur, elev, flow_fraction=0.42)
        assert float(np.min(cur)) >= 0.0, "Negative flood depth produced!"

    final_sum = float(np.sum(cur, dtype=np.float64))
    assert abs(final_sum - initial_sum) < 1e-3, f"Mass conservation violated: {initial_sum} vs {final_sum}"


def test_hyetograph_conserves_total_rainfall() -> None:
    """Design storm hyetograph must sum exactly to requested rain_mm."""
    hyeto = build_design_hyetograph(rain_mm=100.0, duration_hours=3.0, num_steps=36, step_min=10)
    assert abs(float(np.sum(hyeto)) - 100.0) < 1e-3
    assert float(np.sum(hyeto[18:])) == 0.0


def test_road_status_thresholds() -> None:
    """Section 9 unit test: road status boundaries at 0.05m, 0.20m, and 0.50m."""
    assert classify_road_status(0.0) == "open"
    assert classify_road_status(0.04) == "open"
    assert classify_road_status(0.05) == "slow"
    assert classify_road_status(0.19) == "slow"
    assert classify_road_status(0.20) == "flooded"
    assert classify_road_status(0.50) == "flooded"
    assert classify_road_status(0.51) == "closed"
    assert classify_road_status(0.0, manually_closed=True) == "closed"


def test_backwater_reduces_outfall_efficiency() -> None:
    """High Buriganga/Turag river level must reduce drainage outfall efficiency."""
    eff_base = compute_backwater_efficiency(4.2)
    eff_high = compute_backwater_efficiency(6.5)
    assert eff_base == 1.0
    assert 0.15 <= eff_high < eff_base


def test_gate2_100mm_floods_mirpur10_and_dhanmondi27_under_2s() -> None:
    """Gate 2: 100mm/3h floods Mirpur-10 and Dhanmondi 27; runs in <2s; returns +30/+60/+120 min road depths."""
    settings = get_settings()
    model = get_flood_model()
    out = model.run(rain_mm=100.0, duration_hours=3.0, river_level_m=5.8)

    assert out.elapsed_s < 2.0, f"6-hour flood run took {out.elapsed_s}s (must be < 2.0s)"
    assert out.hotspot_max_depths["mirpur_10"] >= settings.road_flooded_depth_m, (
        f"Mirpur-10 did not flood: {out.hotspot_max_depths['mirpur_10']}m"
    )
    assert out.hotspot_max_depths["dhanmondi_27"] >= settings.road_flooded_depth_m, (
        f"Dhanmondi 27 did not flood: {out.hotspot_max_depths['dhanmondi_27']}m"
    )
    assert set(out.road_depths_snapshots.keys()) == {30, 60, 120}
    assert out.mass_balance_error_m3 < 50.0  # negligible float32 rounding over 28,676 cells * 36 steps


def test_unpowered_pump_worsens_flooding() -> None:
    """Stopping the Mirpur-10/Kazipara pump must measurably worsen Mirpur-10 flood depth."""
    model = get_flood_model()
    all_pumps = {str(p["id"]) for p in model.pumps}
    with_pumps = model.run(rain_mm=100.0, duration_hours=3.0, river_level_m=5.8, powered_pump_ids=all_pumps)
    without_mirpur_pumps = model.run(
        rain_mm=100.0,
        duration_hours=3.0,
        river_level_m=5.8,
        powered_pump_ids=all_pumps - {"PMP_MIRPUR10", "PMP_AGARGAON"},
    )
    assert without_mirpur_pumps.hotspot_max_depths["mirpur_10"] > with_pumps.hotspot_max_depths["mirpur_10"]


def test_flood_api_endpoint_returns_snapshots() -> None:
    """Gate 2 API test: POST /api/flood/simulate returns +30m, +60m, +120m road depths & peak cells."""
    resp = client.post("/api/flood/simulate", json={"rain_mm": 100.0, "duration_hours": 3.0, "river_level_m": 5.8})
    assert resp.status_code == 200
    data = resp.json()
    assert data["elapsed_s"] < 2.0
    assert data["hotspot_max_depths_m"]["mirpur_10"] >= 0.20
    assert data["hotspot_max_depths_m"]["dhanmondi_27"] >= 0.20
    assert "+30m" in data["road_snapshots_summary"]
    assert "+60m" in data["road_snapshots_summary"]
    assert "+120m" in data["road_snapshots_summary"]
    assert data["peak_flood_cell_count"] > 20
