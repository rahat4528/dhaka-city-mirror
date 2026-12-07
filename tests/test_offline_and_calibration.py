"""Stage 5 Gate Tests: Calibration validity, offline zero-network execution, and benchmarks."""

from __future__ import annotations

import json

from config.settings import get_settings, load_calibration
from scripts.benchmark import run_benchmark
from scripts.verify_offline import audit_frontend_no_external_cdn, run_offline_verification


def test_calibration_parameters_within_plausible_ranges() -> None:
    """Section 9 & Rule R4: All calibrated parameters remain inside documented plausible bounds."""
    cal = load_calibration()
    ranges = cal["plausible_ranges"]
    assert ranges["runoff_coefficient_urban"][0] <= cal["runoff_coefficient_urban"] <= ranges["runoff_coefficient_urban"][1]
    assert ranges["base_drain_capacity_mm_hr"][0] <= cal["base_drain_capacity_mm_hr"] <= ranges["base_drain_capacity_mm_hr"][1]
    assert ranges["d8_flow_fraction_per_step"][0] <= cal["d8_flow_fraction_per_step"] <= ranges["d8_flow_fraction_per_step"][1]
    for corr in cal["elevation_corrections_m"].values():
        assert ranges["elevation_correction_delta_m"][0] <= corr["delta_m"] <= ranges["elevation_correction_delta_m"][1]


def test_gate5_offline_zero_network_and_no_external_cdn() -> None:
    """Gate 5: Entire demo runs with outbound network disabled and zero external CDN references."""
    assert audit_frontend_no_external_cdn() == []
    res = run_offline_verification()
    assert res["status"] == "PASS"
    assert res["precomputed_scenarios_verified"] == 5


def test_gate5_performance_targets() -> None:
    """Section 5: Map load <3s, scenario update <5s, timeline scrubbing >=30 fps."""
    bench = run_benchmark()
    assert bench["map_load_pass"] is True
    assert bench["scenario_update_pass"] is True
    assert bench["timeline_pass"] is True


def test_calibration_report_and_sumo_caches_committed() -> None:
    """Verify calibration report and real SUMO TraCI run caches exist in /data/cache."""
    cache_dir = get_settings().cache_dir
    report_path = cache_dir / "calibration_report.json"
    assert report_path.exists()
    report = json.loads(report_path.read_text(encoding="utf-8"))
    achieved = report["achieved"]
    assert achieved["storm_substations_down"] >= 1
    assert achieved["storm_mirpur10_m"] >= 0.20
    assert achieved["storm_dhanmondi27_m"] >= 0.20
    assert achieved["mitigated_impact_drop_pct"] > 20.0

    for key in ("baseline", "rain_50mm", "rain_100mm", "rain_150mm"):
        assert (cache_dir / "sumo_runs" / f"{key}.json").exists()
