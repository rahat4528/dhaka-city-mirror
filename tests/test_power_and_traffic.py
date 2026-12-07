"""Stage 3 Unit Tests: Power thresholds (0.3m & 0.5m), LightGBM loads, Traffic coupling, Dengue SEIR."""

from __future__ import annotations

import numpy as np

from simulation.dengue_model import get_dengue_model
from simulation.flood_model import get_flood_model
from simulation.power_model import classify_substation_status, get_power_model
from simulation.traffic_sumo import get_traffic_model


def test_substation_thresholds() -> None:
    """Section 9 unit test: substation status boundaries at 0.30m (at-risk) and 0.50m (down)."""
    assert classify_substation_status(0.0) == "normal"
    assert classify_substation_status(0.30) == "normal"
    assert classify_substation_status(0.31) == "at-risk"
    assert classify_substation_status(0.50) == "at-risk"
    assert classify_substation_status(0.51) == "down"
    # Plinth height shifts effective depth
    assert classify_substation_status(0.60, plinth_bonus_m=0.25) == "at-risk"
    assert classify_substation_status(0.0, manually_down=True) == "down"


def test_power_lightgbm_load_and_feeder_cascade() -> None:
    """LightGBM load forecast predicts plausible MW and substation failure stops linked WASA pumps."""
    pm = get_power_model()
    loads = pm.predict_hourly_loads(hour=18, temperature_c=31.0, day_type=0)
    assert len(loads) == len(pm.substations)
    assert all(4.0 <= mw <= 65.0 for mw in loads.values())

    # Trip Kazipara substation (SUB_KZP_01) with 0.70m flood
    res = pm.evaluate_step({"SUB_KZP_01": 0.75}, hour=18, temperature_c=31.0)
    assert "SUB_KZP_01" in res.substations_down
    assert res.people_without_power > 20000
    assert "PMP_MIRPUR10" in res.stopped_pumps
    assert "PMP_MIRPUR10" not in res.powered_pump_ids


def test_traffic_flood_coupling_increases_eta() -> None:
    """Gate 3a: Flooded roads measurably increase corridor travel time and Mirpur->DMCH ambulance ETA."""
    fm = get_flood_model()
    tm = get_traffic_model()

    dry = np.zeros(len(fm.road_ids), dtype=np.float32)
    flood_100 = fm.run(rain_mm=100.0, duration_hours=3.0, river_level_m=5.8)

    res_dry = tm.evaluate(dry, hour=18, rain_mm=0.0)
    res_wet = tm.evaluate(flood_100.road_max_depths, hour=18, rain_mm=100.0)

    assert res_wet.travel_time_increase_pct > res_dry.travel_time_increase_pct
    assert res_wet.mirpur_to_dmch_eta_min > res_dry.mirpur_to_dmch_eta_min
    assert len(res_wet.ambulance_route_coords) >= 2
    assert res_wet.traffic_engine


def test_dengue_seir_responds_to_rain_and_standing_water() -> None:
    """Dengue SEIR model projects elevated 7–14d risk when rain and standing water rise."""
    dm = get_dengue_model()
    dry = dm.predict_ward_risk(rain_mm=0.0, ward_standing_water_m={"W01": 0.0, "W06": 0.0}, temperature_c=29.0)
    wet = dm.predict_ward_risk(rain_mm=100.0, ward_standing_water_m={"W01": 0.18, "W06": 0.14}, temperature_c=29.0)
    assert wet["total_projected_cases_day14"] > dry["total_projected_cases_day14"]
    assert wet["hotspot_ward_count"] >= dry["hotspot_ward_count"]
