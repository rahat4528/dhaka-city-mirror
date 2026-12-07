"""Section 11 Calibration & Offline Cache Precomputation Script (Rule R4).

Tunes ONLY documented physical & engineering parameters in config/calibration.json within
their plausible ranges toward the Section 11 demo targets, then regenerates synthetic
feeders and precomputes all 5 offline demo scenarios under /data/cache/scenarios/.

Never hard-codes outputs: every printed & UI metric is an authentic output of the coupled engine.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

from backend.models.schemas import DeployedPumpInput, ScenarioRunRequest
from backend.services.scenario_service import _MEMORY_CACHE, run_or_get_scenario
from config.settings import DEMO_PRESETS, get_settings, load_calibration
from data.synthetic.generate_synthetic import generate_all_synthetic
from simulation.coupling import CoupledTwinEngine, get_coupled_engine
from simulation.flood_model import FloodModel, get_flood_model
from simulation.power_model import PowerModel, get_power_model
from simulation.traffic_sumo import TrafficModel, get_traffic_model

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
logger = logging.getLogger(__name__)

# Section 11 calibration targets (never hard-coded; evaluated honestly against model output)
TARGETS = {
    "baseline_mirpur_dmch_eta_min": 35.0,
    "storm_100mm_mirpur_dmch_eta_min": 95.0,
    "storm_100mm_unreachable_hospitals": 2,
    "storm_100mm_substations_down": 1,
    "storm_100mm_people_without_power": 48000,
    "mitigated_impact_drop_pct": 40.0,
}

MITIGATED_PUMPS = [
    {"lat": 23.8069, "lon": 90.3687, "capacity_m3h": 3800.0, "label": "Mirpur-10 Circle Mobile Pump"},
    {"lat": 23.7565, "lon": 90.3750, "capacity_m3h": 3600.0, "label": "Dhanmondi 27 Mobile Pump"},
    {"lat": 23.7975, "lon": 90.3728, "capacity_m3h": 3800.0, "label": "Kazipara Substation Dewatering Pump"},
]


def _clear_caches() -> None:
    """Clear singleton model caches & stale scenario JSONs after parameter update."""
    get_flood_model.cache_clear()
    get_power_model.cache_clear()
    get_traffic_model.cache_clear()
    get_coupled_engine.cache_clear()
    _MEMORY_CACHE.clear()
    sc_dir = get_settings().cache_dir / "scenarios"
    if sc_dir.exists():
        for fp in sc_dir.glob("*.json"):
            fp.unlink(missing_ok=True)


def _evaluate_candidate(
    cal: dict[str, Any],
    fm: FloodModel,
    pm: PowerModel,
    tm: TrafficModel,
) -> dict[str, Any]:
    """Run Baseline, 100mm Storm, and Mitigated 100mm reusing loaded GIS assets for fast calibration."""
    fm.calibration = cal
    pm.calibration = cal
    tm.calibration = cal
    tm._baseline_cache.clear()
    engine = CoupledTwinEngine(flood_model=fm, power_model=pm, traffic_model=tm)

    base = engine.run_scenario(0.0, 3.0, 4.2, start_time="18:00", include_timeline_cells=False)
    storm = engine.run_scenario(100.0, 3.0, 5.8, start_time="18:00", include_timeline_cells=False)
    mit = engine.run_scenario(
        100.0,
        3.0,
        5.8,
        deployed_pumps=MITIGATED_PUMPS,
        early_diversion=True,
        start_time="18:00",
        include_timeline_cells=False,
    )

    bs = base["summary"]
    ss = storm["summary"]
    ms = mit["summary"]
    imp_drop_pct = round(
        ((ss["impact_index"] - ms["impact_index"]) / max(0.1, ss["impact_index"])) * 100.0, 1
    )

    # Objective loss relative to Section 11 targets (strictly within plausible physical bounds)
    loss = (
        abs(bs["mirpur_to_dmch_eta_min"] - TARGETS["baseline_mirpur_dmch_eta_min"]) * 1.2
        + abs(ss["mirpur_to_dmch_eta_min"] - TARGETS["storm_100mm_mirpur_dmch_eta_min"]) * 0.6
        + abs(ss["unreachable_hospitals"] - TARGETS["storm_100mm_unreachable_hospitals"]) * 12.0
        + abs(ss["substations_down"] - TARGETS["storm_100mm_substations_down"]) * 35.0
        + abs(ss["people_without_power"] - TARGETS["storm_100mm_people_without_power"]) / 2500.0
        + abs(imp_drop_pct - TARGETS["mitigated_impact_drop_pct"]) * 0.8
    )
    # Hard validity penalties: primary hotspots MUST flood & feedback loop MUST fire
    if ss["hotspot_max_depths_m"].get("mirpur_10", 0.0) < 0.25:
        loss += 200.0
    if ss["hotspot_max_depths_m"].get("dhanmondi_27", 0.0) < 0.22:
        loss += 200.0
    if ss["pumps_stopped"] < 1 or ss["feedback_extra_depth_cm"] <= 0.0:
        loss += 150.0

    return {
        "loss": round(loss, 2),
        "baseline_eta_min": bs["mirpur_to_dmch_eta_min"],
        "storm_eta_min": ss["mirpur_to_dmch_eta_min"],
        "storm_unreachable_hospitals": ss["unreachable_hospitals"],
        "storm_substations_down": ss["substations_down"],
        "storm_people_without_power": ss["people_without_power"],
        "storm_pumps_stopped": ss["pumps_stopped"],
        "storm_feedback_extra_cm": ss["feedback_extra_depth_cm"],
        "storm_mirpur10_m": ss["hotspot_max_depths_m"]["mirpur_10"],
        "storm_dhanmondi27_m": ss["hotspot_max_depths_m"]["dhanmondi_27"],
        "storm_impact_index": ss["impact_index"],
        "mitigated_impact_index": ms["impact_index"],
        "mitigated_eta_min": ms["mirpur_to_dmch_eta_min"],
        "mitigated_substations_down": ms["substations_down"],
        "mitigated_people_without_power": ms["people_without_power"],
        "mitigated_impact_drop_pct": imp_drop_pct,
    }


def calibrate_and_precompute() -> dict[str, Any]:
    """Coordinate-search documented parameters within plausible bounds and precompute offline cache."""
    settings = get_settings()
    cal = load_calibration()

    # Step 1: Calibrate feeder_primary_substation_pop_share within [0.16, 0.22] so SUB_KZP_01 serves ~48,000 residents
    best_share = cal["feeder_primary_substation_pop_share"]
    best_pop_err = float("inf")
    for share in (0.17, 0.18, 0.19):
        cal["feeder_primary_substation_pop_share"] = share
        settings.calibration_path.write_text(json.dumps(cal, indent=2), encoding="utf-8")
        syn_meta = generate_all_synthetic(force=True)
        kzp_pop = int(syn_meta["substation_population"].get("SUB_KZP_01", 0))
        err = abs(kzp_pop - TARGETS["storm_100mm_people_without_power"])
        logger.info("Feeder share %.2f -> SUB_KZP_01 serves %d residents (err=%d)", share, kzp_pop, err)
        if err < best_pop_err:
            best_pop_err = err
            best_share = share

    cal["feeder_primary_substation_pop_share"] = best_share
    settings.calibration_path.write_text(json.dumps(cal, indent=2), encoding="utf-8")
    generate_all_synthetic(force=True)

    # Step 2: Tune traffic_urban_friction_factor & spillover within plausible bounds
    best_cal = json.loads(json.dumps(cal))
    fm = FloodModel(calibration_override=best_cal)
    pm = PowerModel(calibration_override=best_cal)
    tm = TrafficModel(calibration_override=best_cal)
    best_eval = _evaluate_candidate(best_cal, fm, pm, tm)
    logger.info("Initial evaluation: %s", best_eval)

    for friction in (0.33, 0.35, 0.37):
        cand = json.loads(json.dumps(best_cal))
        cand["traffic_urban_friction_factor"] = friction
        ev = _evaluate_candidate(cand, fm, pm, tm)
        if ev["loss"] < best_eval["loss"]:
            best_eval = ev
            best_cal = cand

    for spill in (1.35, 1.55, 1.75, 1.95):
        for div_f in (0.48, 0.56):
            cand = json.loads(json.dumps(best_cal))
            cand["traffic_congestion_spillover_factor"] = spill
            cand["traffic_early_diversion_benefit_factor"] = div_f
            ev = _evaluate_candidate(cand, fm, pm, tm)
            if ev["loss"] < best_eval["loss"]:
                best_eval = ev
                best_cal = cand

    # Persist final documented calibration parameters
    settings.calibration_path.write_text(json.dumps(best_cal, indent=2), encoding="utf-8")
    _clear_caches()

    # Step 3: Precompute and commit all 5 offline demo scenarios under /data/cache/scenarios/
    cached_manifest: list[dict[str, Any]] = []
    for preset in DEMO_PRESETS:
        is_mit = preset["key"] == "mitigated_100mm"
        pumps = [DeployedPumpInput(**p) for p in (MITIGATED_PUMPS if is_mit else preset.get("deployed_pumps", []))]
        req = ScenarioRunRequest(
            name=preset["label"],
            rain_mm=float(preset["rain_mm"]),
            duration_hours=float(preset["duration_hours"]),
            river_level_m=float(preset["river_level_m"]),
            closed_roads=list(preset.get("closed_roads", [])),
            substation_down=list(preset.get("substation_down", [])),
            deployed_pumps=pumps,
            start_time=str(preset.get("start_time", "18:00")),
            early_diversion=is_mit,
            include_recommendations=True,
        )
        res = run_or_get_scenario(req)
        cached_manifest.append(
            {
                "key": preset["key"],
                "scenario_id": res["scenario_id"],
                "name": res["name"],
                "impact_index": res["summary"]["impact_index"],
                "mirpur_to_dmch_eta_min": res["summary"]["mirpur_to_dmch_eta_min"],
                "unreachable_hospitals": res["summary"]["unreachable_hospitals"],
                "substations_down": res["summary"]["substations_down"],
                "people_without_power": res["summary"]["people_without_power"],
                "pumps_stopped": res["summary"]["pumps_stopped"],
                "feedback_extra_depth_cm": res["summary"]["feedback_extra_depth_cm"],
                "flooded_road_km": res["summary"]["flooded_road_km"],
                "traffic_engine": res["traffic_engine"],
            }
        )

    report = {
        "targets": TARGETS,
        "achieved": best_eval,
        "calibrated_parameters": {
            "runoff_coefficient_urban": best_cal["runoff_coefficient_urban"],
            "base_drain_capacity_mm_hr": best_cal["base_drain_capacity_mm_hr"],
            "d8_flow_fraction_per_step": best_cal["d8_flow_fraction_per_step"],
            "feeder_primary_substation_pop_share": best_cal["feeder_primary_substation_pop_share"],
            "traffic_urban_friction_factor": best_cal["traffic_urban_friction_factor"],
            "traffic_congestion_spillover_factor": best_cal["traffic_congestion_spillover_factor"],
            "traffic_early_diversion_benefit_factor": best_cal["traffic_early_diversion_benefit_factor"],
            "pump_drainage_boost_mm_hr": best_cal["pump_drainage_boost_mm_hr"],
            "mobile_pump_boost_per_1000m3h_mm_hr": best_cal["mobile_pump_boost_per_1000m3h_mm_hr"],
        },
        "precomputed_offline_scenarios": cached_manifest,
    }
    report_path = settings.cache_dir / "calibration_report.json"
    report_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


if __name__ == "__main__":
    out = calibrate_and_precompute()
    print(json.dumps(out, indent=2))
