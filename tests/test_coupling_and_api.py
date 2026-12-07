"""Stage 3 Gate & Integration Tests: Coupling feedback loop, scenario_id determinism, Full API."""

from __future__ import annotations

import time

from fastapi.testclient import TestClient

from backend.main import app
from simulation.coupling import compute_impact_index, compute_scenario_id, get_coupled_engine

client = TestClient(app)


def test_scenario_id_determinism() -> None:
    """Section 9 unit test: scenario_id is deterministic and order-invariant on list inputs."""
    p1 = {
        "rain_mm": 100.0,
        "duration_hours": 3.0,
        "river_level_m": 5.8,
        "closed_roads": ["R_00010", "R_00002"],
        "substation_down": ["SUB_KZP_01"],
        "deployed_pumps": [{"lat": 23.8069, "lon": 90.3687, "capacity_m3h": 3600.0}],
        "start_time": "18:00",
    }
    p2 = {
        "rain_mm": 100,
        "duration_hours": 3,
        "river_level_m": 5.8,
        "closed_roads": ["R_00002", "R_00010"],
        "substation_down": ["SUB_KZP_01"],
        "deployed_pumps": [{"lat": 23.8069, "lon": 90.3687, "capacity_m3h": 3600}],
        "start_time": "18:00",
    }
    p3 = dict(p1, rain_mm=105.0)
    assert compute_scenario_id(p1) == compute_scenario_id(p2)
    assert compute_scenario_id(p1) != compute_scenario_id(p3)


def test_impact_index_monotonicity() -> None:
    """Combined Impact Index decreases monotonically as hazards are reduced."""
    severe = compute_impact_index(25.0, 140.0, 2, 48000)
    mitigated = compute_impact_index(12.0, 75.0, 0, 0)
    assert 0.0 < mitigated < severe <= 100.0


def test_gate3_coupled_power_pump_feedback_loop() -> None:
    """Gate 3: Flooded substation cuts power, stops pumps, and measurably worsens flooding on next step."""
    engine = get_coupled_engine()
    res = engine.run_scenario(rain_mm=100.0, duration_hours=3.0, river_level_m=5.8, start_time="18:00")

    summary = res["summary"]
    cascade = res["cascade"]
    assert summary["substations_down"] >= 1, (
        f"Expected >=1 substation down at 100mm/3h, got depths: "
        f"{[(s['id'], s['flood_depth_m'], s['effective_flood_depth_m'], s['status']) for s in res['substations']]}"
    )
    assert summary["people_without_power"] > 20000
    assert summary["pumps_stopped"] >= 1
    assert cascade["feedback_loop_active"] is True
    assert cascade["feedback_extra_depth_cm"] > 0.0, "Pump outage must measurably worsen flood depth!"
    assert summary["travel_time_increase_pct"] > 0.0
    assert summary["mirpur_to_dmch_eta_min"] > 35.0


def test_integration_full_scenario_api_compare_and_timeline() -> None:
    """Section 9 integration test: run baseline + 100mm through API, verify cascade, compare, timeline & recommendations."""
    t0 = time.perf_counter()
    r_base = client.post(
        "/api/scenario/run",
        json={"name": "Baseline 6 PM", "rain_mm": 0.0, "duration_hours": 3.0, "river_level_m": 4.2, "start_time": "18:00"},
    )
    assert r_base.status_code == 200
    base = r_base.json()

    r_100 = client.post(
        "/api/scenario/run",
        json={"name": "100mm Cloudburst", "rain_mm": 100.0, "duration_hours": 3.0, "river_level_m": 5.8, "start_time": "18:00"},
    )
    assert r_100.status_code == 200
    s100 = r_100.json()
    elapsed = time.perf_counter() - t0
    assert elapsed < 10.0

    # Verify cascade populated & counterfactual-backed recommendations present
    assert len(s100["cascade"]["primary_chain"]) == 5
    assert len(s100["cascade"]["power_feedback_loop"]) == 3
    assert len(s100["recommendations"]) >= 2
    assert any(
        r["counterfactual_metrics"]["impact_index_reduction_pct"] > 0
        for r in s100["recommendations"]
    )

    # GET /api/impact
    r_imp = client.get(f"/api/impact?scenario_id={s100['scenario_id']}")
    assert r_imp.status_code == 200
    assert r_imp.json()["summary"]["impact_index"] == s100["summary"]["impact_index"]

    # GET /api/compare
    r_cmp = client.get(f"/api/compare?baseline_id={base['scenario_id']}&scenario_id={s100['scenario_id']}")
    assert r_cmp.status_code == 200
    cmp_data = r_cmp.json()
    assert len(cmp_data["metrics"]) >= 8
    assert cmp_data["scenario_id"] == s100["scenario_id"]

    # GET /api/timeline
    r_tl = client.get(f"/api/timeline?scenario_id={s100['scenario_id']}")
    assert r_tl.status_code == 200
    assert r_tl.json()["step_count"] == 36
