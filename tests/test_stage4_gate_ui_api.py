"""Stage 4 Gate Tests: Slider update <5s, Baseline vs Scenario deltas exact, UI bundle checks."""

from __future__ import annotations

import time
from pathlib import Path

from fastapi.testclient import TestClient

from backend.main import app

client = TestClient(app)


def test_gate4_slider_change_under_5s_and_comparison_deltas_correct() -> None:
    """Gate 4: Arbitrary slider change completes in <5s and Baseline vs Scenario deltas match."""
    # Baseline 6 PM
    r_base = client.post(
        "/api/scenario/run",
        json={"rain_mm": 0.0, "duration_hours": 3.0, "river_level_m": 4.2, "start_time": "18:00"},
    )
    assert r_base.status_code == 200
    base = r_base.json()

    # Interactive slider change to custom uncached rainfall (85mm)
    t0 = time.perf_counter()
    r_custom = client.post(
        "/api/scenario/run",
        json={"rain_mm": 85.0, "duration_hours": 3.0, "river_level_m": 5.5, "start_time": "18:00"},
    )
    elapsed_custom = time.perf_counter() - t0
    assert r_custom.status_code == 200
    assert elapsed_custom < 5.0, f"Slider update took {elapsed_custom:.2f}s (target < 5.0s)"
    custom = r_custom.json()

    # Verify Baseline vs Scenario comparison deltas
    r_cmp = client.get(
        f"/api/compare?baseline_id={base['scenario_id']}&scenario_id={custom['scenario_id']}"
    )
    assert r_cmp.status_code == 200
    cmp_data = r_cmp.json()

    by_metric = {m["metric"]: m for m in cmp_data["metrics"]}
    expected_impact_delta = round(
        custom["summary"]["impact_index"] - base["summary"]["impact_index"], 2
    )
    assert by_metric["impact_index"]["delta"] == expected_impact_delta
    assert by_metric["flooded_road_km"]["direction"] == "deteriorated"
    assert by_metric["mirpur_to_dmch_eta_min"]["delta"] > 0


def test_frontend_command_centre_components_present() -> None:
    """Verify all required Stage 4 UI command-centre components exist and include R2/R8 labels."""
    src_dir = Path("frontend/src")
    required = [
        "App.tsx",
        "components/TopBar.tsx",
        "components/MapCanvas.tsx",
        "components/ControlPanel.tsx",
        "components/ImpactDashboard.tsx",
        "components/CascadePanel.tsx",
        "components/ComparisonView.tsx",
        "components/TimelineScrubber.tsx",
        "components/FooterAttribution.tsx",
    ]
    for rel in required:
        assert (src_dir / rel).exists(), f"Missing frontend component: {rel}"

    top_bar = (src_dir / "components/TopBar.tsx").read_text(encoding="utf-8")
    assert "Simulated / Synthetic Data" in top_bar

    footer = (src_dir / "components/FooterAttribution.tsx").read_text(encoding="utf-8")
    assert "OpenStreetMap contributors" in footer
    assert "Open-Meteo" in footer

    map_canvas = (src_dir / "components/MapCanvas.tsx").read_text(encoding="utf-8")
    assert "showed the city what to do 6 hours early" in map_canvas
