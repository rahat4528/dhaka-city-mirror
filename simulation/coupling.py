"""Layer 3e: Mandatory Coupled Simulation Engine (10-Minute Feedback Loop).

Executes ONE unified connected cascade over a 6-hour horizon (36 x 10-minute steps):
  Rain -> Flood -> Road closure -> Traffic delay -> Ambulance delay -> Hospital stress
  Flood -> Substation failure -> Power loss -> Hospital stress + Pump failure -> More flooding (feedback!)

Every step logs live cascade metrics so the Command-Centre Cascade Panel & Timeline Scrubber
display exact model-computed quantities with zero hard-coded demo numbers (Rule R3 & R4).
"""

from __future__ import annotations

from functools import lru_cache
import hashlib
import json
import logging
import time
from typing import Any

import numpy as np

from config.settings import PILOT_WARDS, VALIDATION_HOTSPOTS, get_settings, load_calibration
from simulation.dengue_model import DengueModel, get_dengue_model
from simulation.flood_model import (
    FloodModel,
    build_design_hyetograph,
    compute_backwater_efficiency,
    get_flood_model,
)
from simulation.power_model import PowerModel, get_power_model
from simulation.traffic_sumo import TrafficModel, get_traffic_model

logger = logging.getLogger(__name__)


def compute_scenario_id(params: dict[str, Any]) -> str:
    """Deterministic, immutable scenario_id derived from canonical inputs + model/data versions."""
    settings = get_settings()
    canonical = {
        "rain_mm": round(float(params.get("rain_mm", 0.0)), 2),
        "duration_hours": round(float(params.get("duration_hours", 3.0)), 2),
        "river_level_m": round(float(params.get("river_level_m", 4.2)), 2),
        "closed_roads": sorted(str(r) for r in params.get("closed_roads", [])),
        "substation_down": sorted(str(s) for s in params.get("substation_down", [])),
        "deployed_pumps": sorted(
            [
                {
                    "lat": round(float(p["lat"]), 4),
                    "lon": round(float(p["lon"]), 4),
                    "capacity_m3h": round(float(p.get("capacity_m3h", 3200.0)), 1),
                }
                for p in params.get("deployed_pumps", [])
            ],
            key=lambda x: (x["lat"], x["lon"], x["capacity_m3h"]),
        ),
        "start_time": str(params.get("start_time", "18:00")),
        "early_diversion": bool(params.get("early_diversion", False)),
        "model_version": settings.model_version,
        "data_version": settings.data_version,
    }
    blob = json.dumps(canonical, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(blob).hexdigest()[:12]


def compute_impact_index(
    flooded_road_km: float,
    travel_time_increase_pct: float,
    unreachable_hospitals: int,
    people_without_power: int,
) -> float:
    """Compute documented weighted Combined Impact Index (0–100 scale, Section 11).

    Weights & normalization references come strictly from config/settings.py:
      0.30 * (flooded_km / 40) + 0.25 * (travel_increase_pct / 180)
      + 0.25 * (unreachable_hospitals / 4) + 0.20 * (people_without_power / 100,000)
    """
    s = get_settings()
    c_flood = min(1.5, max(0.0, flooded_road_km) / s.impact_ref_flooded_km)
    c_traffic = min(1.5, max(0.0, travel_time_increase_pct) / s.impact_ref_travel_increase_pct)
    c_hosp = min(1.5, max(0.0, float(unreachable_hospitals)) / s.impact_ref_unreachable_hospitals)
    c_power = min(1.5, max(0.0, float(people_without_power)) / s.impact_ref_power_outage_people)
    raw = 100.0 * (
        s.impact_weight_flooded_km * c_flood
        + s.impact_weight_travel_increase * c_traffic
        + s.impact_weight_unreachable_hospitals * c_hosp
        + s.impact_weight_power_outage * c_power
    )
    return round(min(100.0, raw), 2)


def _parse_start_hour(start_time: str) -> int:
    try:
        return int(str(start_time).split(":")[0]) % 24
    except Exception:
        return 18


class CoupledTwinEngine:
    """Orchestrates the mandatory 10-minute coupled Flood <-> Power/Pumps -> Traffic -> Hospital loop."""

    def __init__(
        self,
        flood_model: FloodModel | None = None,
        power_model: PowerModel | None = None,
        traffic_model: TrafficModel | None = None,
        dengue_model: DengueModel | None = None,
    ) -> None:
        self.settings = get_settings()
        self.flood = flood_model or get_flood_model()
        self.power = power_model or get_power_model()
        self.traffic = traffic_model or get_traffic_model()
        self.dengue = dengue_model or get_dengue_model()

    def run_scenario(
        self,
        rain_mm: float,
        duration_hours: float = 3.0,
        river_level_m: float = 4.2,
        closed_roads: list[str] | None = None,
        substation_down: list[str] | None = None,
        deployed_pumps: list[dict[str, Any]] | None = None,
        start_time: str = "18:00",
        early_diversion: bool = False,
        name: str | None = None,
        include_timeline_cells: bool = True,
    ) -> dict[str, Any]:
        """Run full 6-hour coupled disaster cascade and return complete structured twin state."""
        t0 = time.perf_counter()
        settings = self.settings
        cal = self.flood.calibration

        closed_set = set(closed_roads or [])
        forced_down_set = set(substation_down or [])
        pumps_deployed = list(deployed_pumps or [])
        start_hour = _parse_start_hour(start_time)

        params = {
            "rain_mm": rain_mm,
            "duration_hours": duration_hours,
            "river_level_m": river_level_m,
            "closed_roads": sorted(closed_set),
            "substation_down": sorted(forced_down_set),
            "deployed_pumps": pumps_deployed,
            "start_time": start_time,
            "early_diversion": early_diversion,
        }
        scenario_id = compute_scenario_id(params)

        # Load cached Open-Meteo ambient temperature for power + dengue
        temp_c = 29.8
        weather_path = settings.weather_dir / "open_meteo_baseline.json"
        if weather_path.exists():
            try:
                w_raw = json.loads(weather_path.read_text(encoding="utf-8"))
                temps = w_raw.get("hourly", {}).get("temperature_2m", [])
                if temps:
                    temp_c = float(temps[min(start_hour, len(temps) - 1)])
            except Exception:
                pass

        num_steps = settings.num_steps
        step_min = settings.simulation_step_min
        hyetograph = build_design_hyetograph(
            rain_mm=rain_mm,
            duration_hours=duration_hours,
            num_steps=num_steps,
            step_min=step_min,
            peak_position=float(cal.get("hyetograph_peak_position", 0.45)),
            peak_sharpness=float(cal.get("hyetograph_peak_sharpness", 2.2)),
        )
        mobile_boost = self.flood.build_mobile_pump_boost(pumps_deployed)
        precomputed_loads_by_hr = {
            (start_hour + h) % 24: self.power.predict_hourly_loads((start_hour + h) % 24, temp_c, 0)
            for h in range(7)
        }

        # Coupled state across 36 ten-minute steps
        depth = np.zeros((self.flood.rows, self.flood.cols), dtype=np.float32)
        depth_timeline = np.zeros((num_steps, self.flood.rows, self.flood.cols), dtype=np.float32)
        powered_pumps = set(self.power.all_pump_ids)

        # Track parallel counterfactual (no pump loss) to quantify exact feedback-loop extra depth!
        depth_no_feedback = np.zeros((self.flood.rows, self.flood.cols), dtype=np.float32)
        drain_all_pumps = self.flood.compute_drain_grid(
            set(self.power.all_pump_ids), river_level_m, mobile_boost
        )

        # Precompute initial power state (captures manually toggled substations at t=0)
        init_sub_depths = {str(s["id"]): 0.0 for s in self.power.substations}
        init_power = self.power.evaluate_step(
            init_sub_depths,
            hour=start_hour,
            temperature_c=temp_c,
            forced_down_ids=forced_down_set,
            precomputed_loads=precomputed_loads_by_hr[start_hour],
        )
        powered_pumps = set(init_power.powered_pump_ids)

        timeline_steps: list[dict[str, Any]] = []
        road_snapshots: dict[str, dict[str, Any]] = {}
        peak_step_idx = 0
        peak_flood_score = -1.0
        peak_power_res = init_power
        peak_road_depths = np.zeros(len(self.flood.road_ids), dtype=np.float32)

        # Latch down substations (once a substation floods >0.5m during the storm, it stays offline until drained)
        latched_down_subs: set[str] = set(forced_down_set)
        feedback_triggered_step: int | None = None
        cumulative_rain = 0.0

        for s in range(num_steps):
            minute = (s + 1) * step_min
            cur_hour = (start_hour + (minute // 60)) % 24
            rain_step = float(hyetograph[s])
            cumulative_rain += rain_step

            # 1. Compute active drainage from currently powered pumps + mobile pumps + backwater
            drain_grid = self.flood.compute_drain_grid(powered_pumps, river_level_m, mobile_boost)

            # 2. Advance 50m flood depth by 10 minutes
            depth = self.flood.step(depth, rain_step, drain_grid)
            depth_no_feedback = self.flood.step(depth_no_feedback, rain_step, drain_all_pumps)
            depth_timeline[s] = depth

            # 3. Sample flood depth at every substation -> evaluate Power model
            sub_depths: dict[str, float] = {}
            for sub in self.power.substations:
                sid = str(sub["id"])
                sub_depths[sid] = self.flood.sample_depth_at_point(
                    depth, float(sub["lat"]), float(sub["lon"]), radius_cells=2
                )

            power_res = self.power.evaluate_step(
                substation_flood_depths=sub_depths,
                hour=cur_hour,
                temperature_c=temp_c,
                forced_down_ids=latched_down_subs,
                precomputed_loads=precomputed_loads_by_hr[cur_hour],
            )
            latched_down_subs.update(power_res.substations_down)
            # Re-evaluate if new substations tripped so pumps stop cleanly on the very next step
            powered_pumps = set(power_res.powered_pump_ids)
            if power_res.stopped_pumps and feedback_triggered_step is None:
                feedback_triggered_step = minute

            # 4. Extract road flood depths & counts at this step
            step_road_depths = self.flood.extract_road_depths(depth)
            flooded_mask = step_road_depths >= settings.road_flooded_depth_m
            closed_mask = step_road_depths > settings.road_closed_depth_m
            step_flooded_km = round(float(np.sum(self.flood.road_lengths_m[flooded_mask]) / 1000.0), 2)
            step_closed_km = round(float(np.sum(self.flood.road_lengths_m[closed_mask]) / 1000.0), 2)

            if minute in settings.road_snapshot_minutes:
                road_snapshots[f"+{minute}m"] = {
                    "roads_flooded": int(np.sum(flooded_mask)),
                    "roads_closed": int(np.sum(closed_mask)),
                    "flooded_km": step_flooded_km,
                    "closed_km": step_closed_km,
                    "max_road_depth_m": round(float(np.max(step_road_depths)), 3),
                }

            # Feedback loop additional depth delta (pump outage worsening flooding!)
            extra_depth_grid = np.maximum(0.0, depth - depth_no_feedback)
            feedback_extra_max_cm = round(float(np.max(extra_depth_grid) * 100.0), 1)
            hotspot_step = {
                hk: round(float(np.max(depth[mask])), 3)
                for hk, mask in self.flood.hotspot_masks.items()
            }

            # Track worst combined flood + power step for full traffic/hospital cascade evaluation
            severity = step_flooded_km + 15.0 * len(power_res.substations_down)
            if severity > peak_flood_score:
                peak_flood_score = severity
                peak_step_idx = s
                peak_power_res = power_res
                peak_road_depths = step_road_depths.copy()

            step_cells = (
                self.flood.flood_cells_for_step(depth, min_depth_m=0.10)
                if include_timeline_cells
                else []
            )
            timeline_steps.append(
                {
                    "step": s + 1,
                    "minute": minute,
                    "time_label": f"{(start_hour + minute // 60) % 24:02d}:{minute % 60:02d}",
                    "rain_step_mm": round(rain_step, 2),
                    "cumulative_rain_mm": round(cumulative_rain, 1),
                    "max_depth_m": round(float(np.max(depth)), 3),
                    "hotspot_depths_m": hotspot_step,
                    "roads_flooded": int(np.sum(flooded_mask)),
                    "roads_closed": int(np.sum(closed_mask)),
                    "flooded_km": step_flooded_km,
                    "closed_km": step_closed_km,
                    "substations_down": len(power_res.substations_down),
                    "people_without_power": power_res.people_without_power,
                    "pumps_stopped": len(power_res.stopped_pumps),
                    "feedback_extra_depth_cm": feedback_extra_max_cm,
                    "flood_cells": step_cells,
                }
            )

        # 5. Run Traffic + Ambulance + Hospital Reachability at peak coupled state
        peak_hour = (start_hour + ((peak_step_idx + 1) * step_min // 60)) % 24
        traffic_res = self.traffic.evaluate(
            road_depths=peak_road_depths,
            hour=peak_hour,
            closed_roads=closed_set,
            unpowered_hospitals=set(peak_power_res.affected_hospitals),
            early_diversion=early_diversion,
            rain_mm=rain_mm,
            duration_hours=duration_hours,
            deployed_pumps_count=len(pumps_deployed),
            substation_down_manual=len(forced_down_set),
        )

        # 6. Compute Ward-Level Risk Ranking (Top 5 At-Risk Wards) & Post-Storm Dengue SEIR
        max_grid = np.max(depth_timeline, axis=0)
        final_grid = depth_timeline[-1]
        ward_standing_water: dict[str, float] = {}
        ward_risks: list[dict[str, Any]] = []

        # Aggregate people without power per ward
        ward_feeder_map = self.power.feeders.get("ward_feeder_breakdown", {})
        down_sub_set = set(peak_power_res.substations_down)

        for w in PILOT_WARDS:
            wid = str(w["id"])
            ww, ws, we, wn = w["bbox"]
            mask = (
                (self.flood.lon_grid >= ww)
                & (self.flood.lon_grid <= we)
                & (self.flood.lat_grid >= ws)
                & (self.flood.lat_grid <= wn)
            )
            w_max_depth = float(np.max(max_grid[mask])) if np.any(mask) else 0.0
            w_standing = float(np.mean(final_grid[mask])) if np.any(mask) else 0.0
            ward_standing_water[wid] = w_standing

            # Flooded roads in ward
            w_road_indices = [i for i, rw in enumerate(self.flood.road_wards) if rw == wid]
            w_flooded_km = sum(
                float(self.flood.road_lengths_m[i]) / 1000.0
                for i in w_road_indices
                if peak_road_depths[i] >= settings.road_flooded_depth_m
            )
            w_power_out = sum(
                int(pop)
                for sid, pop in ward_feeder_map.get(wid, {}).items()
                if sid in down_sub_set
            )
            risk_score = round(
                min(
                    100.0,
                    38.0 * min(1.0, w_max_depth / 0.65)
                    + 32.0 * min(1.0, w_flooded_km / 8.0)
                    + 30.0 * min(1.0, w_power_out / 50000.0),
                ),
                1,
            )
            ward_risks.append(
                {
                    "ward_id": wid,
                    "ward_name": w["name"],
                    "zone": w["zone"],
                    "population": int(w["population"]),
                    "max_flood_depth_m": round(w_max_depth, 3),
                    "flooded_road_km": round(w_flooded_km, 2),
                    "people_without_power": int(w_power_out),
                    "risk_score": risk_score,
                }
            )
        ward_risks.sort(key=lambda x: x["risk_score"], reverse=True)

        dengue_res = self.dengue.predict_ward_risk(
            rain_mm=rain_mm,
            ward_standing_water_m=ward_standing_water,
            temperature_c=temp_c,
        )

        # 7. Compute Combined Impact Index & Cascade Chain Summary
        impact_index = compute_impact_index(
            flooded_road_km=traffic_res.roads_summary["flooded_km"],
            travel_time_increase_pct=traffic_res.travel_time_increase_pct,
            unreachable_hospitals=traffic_res.unreachable_hospitals_count,
            people_without_power=peak_power_res.people_without_power,
        )

        hotspot_peaks = {
            hk: round(float(np.max(max_grid[mask])), 3)
            for hk, mask in self.flood.hotspot_masks.items()
        }
        max_feedback_cm = max(
            (st["feedback_extra_depth_cm"] for st in timeline_steps), default=0.0
        )

        # Pump live state list
        stopped_set = set(peak_power_res.stopped_pumps)
        pumps_state = [
            {
                "id": str(p["id"]),
                "name": str(p["name"]),
                "ward": str(p["ward"]),
                "lat": float(p["lat"]),
                "lon": float(p["lon"]),
                "capacity_m3h": float(p["capacity_m3h"]),
                "substation_id": str(p["substation_id"]),
                "powered": str(p["id"]) not in stopped_set,
                "status": "stopped_no_power" if str(p["id"]) in stopped_set else "active",
            }
            for p in self.power.pumps
        ]

        # Explicit Cascade Graph (Rain -> Flood -> Roads -> Traffic -> Ambulance & Power -> Pumps -> Flood)
        cascade = {
            "primary_chain": [
                {
                    "id": "rain",
                    "label": "Rainfall & River",
                    "value": f"{rain_mm:.0f}mm / {duration_hours:.0f}h",
                    "detail": f"Buriganga/Turag {river_level_m:.1f}m PWD (outfall {int(round(compute_backwater_efficiency(river_level_m)*100))}%)",
                    "severity": "critical" if rain_mm >= 100 else ("warning" if rain_mm >= 40 else "normal"),
                },
                {
                    "id": "flood",
                    "label": "50m Urban Flood",
                    "value": f"M10: {hotspot_peaks.get('mirpur_10', 0):.2f}m | D27: {hotspot_peaks.get('dhanmondi_27', 0):.2f}m",
                    "detail": f"Peak grid depth {float(np.max(max_grid)):.2f}m at +{(peak_step_idx + 1) * step_min}m",
                    "severity": "critical" if hotspot_peaks.get("mirpur_10", 0) >= 0.45 else ("warning" if hotspot_peaks.get("mirpur_10", 0) >= 0.20 else "normal"),
                },
                {
                    "id": "roads",
                    "label": "Road Closures",
                    "value": f"{traffic_res.roads_summary['flooded_km']:.1f} km flooded",
                    "detail": f"{traffic_res.roads_summary['closed_km']:.1f} km closed (>0.5m) • {traffic_res.roads_summary['roads_flooded']} segments",
                    "severity": "critical" if traffic_res.roads_summary["closed_km"] >= 5 else ("warning" if traffic_res.roads_summary["flooded_km"] >= 3 else "normal"),
                },
                {
                    "id": "traffic",
                    "label": "Traffic Delay",
                    "value": f"+{traffic_res.travel_time_increase_pct:.0f}% travel time",
                    "detail": f"Avg corridor {traffic_res.avg_travel_time_min:.0f}m (dry baseline {traffic_res.baseline_avg_travel_time_min:.0f}m)",
                    "severity": "critical" if traffic_res.travel_time_increase_pct >= 80 else ("warning" if traffic_res.travel_time_increase_pct >= 30 else "normal"),
                },
                {
                    "id": "ambulance",
                    "label": "Ambulance & Hospitals",
                    "value": f"Mirpur→DMCH {traffic_res.mirpur_to_dmch_eta_min:.0f} min",
                    "detail": f"{traffic_res.unreachable_hospitals_count} hospital(s) unreachable (>{int(settings.ambulance_unreachable_eta_min)}m / cut off)",
                    "severity": "critical" if traffic_res.unreachable_hospitals_count >= 1 or traffic_res.mirpur_to_dmch_eta_min >= 60 else ("warning" if traffic_res.mirpur_to_dmch_eta_min >= 45 else "normal"),
                },
            ],
            "power_feedback_loop": [
                {
                    "id": "substation",
                    "label": "Substation Failure",
                    "value": f"{len(peak_power_res.substations_down)} down / {len(peak_power_res.substations_at_risk)} at-risk",
                    "detail": ", ".join(peak_power_res.substations_down) if peak_power_res.substations_down else "All substations energized",
                    "severity": "critical" if peak_power_res.substations_down else ("warning" if peak_power_res.substations_at_risk else "normal"),
                },
                {
                    "id": "power_loss",
                    "label": "Power Outage",
                    "value": f"{peak_power_res.people_without_power:,} residents",
                    "detail": f"{peak_power_res.unserved_load_mw:.1f} MW unserved • {len(peak_power_res.affected_hospitals)} hospital feeder(s)",
                    "severity": "critical" if peak_power_res.people_without_power >= 20000 else ("warning" if peak_power_res.people_without_power > 0 else "normal"),
                },
                {
                    "id": "pump_stop",
                    "label": "Pumps Stopped → More Flood",
                    "value": f"{len(peak_power_res.stopped_pumps)} pump(s) offline",
                    "detail": (
                        f"Feedback loop added +{max_feedback_cm:.1f} cm peak depth"
                        + (f" (triggered at +{feedback_triggered_step}m)" if feedback_triggered_step else "")
                    ),
                    "severity": "critical" if peak_power_res.stopped_pumps else "normal",
                },
            ],
            "feedback_loop_active": bool(peak_power_res.stopped_pumps),
            "feedback_extra_depth_cm": max_feedback_cm,
            "feedback_triggered_minute": feedback_triggered_step,
        }

        elapsed = round(time.perf_counter() - t0, 3)

        return {
            "scenario_id": scenario_id,
            "name": name or f"Rain {rain_mm:.0f}mm / {duration_hours:.0f}h (River {river_level_m:.1f}m)",
            "model_version": settings.model_version,
            "data_version": settings.data_version,
            "traffic_engine": traffic_res.traffic_engine,
            "power_ml_engine": peak_power_res.ml_model_name,
            "elapsed_s": elapsed,
            "contains_synthetic_data": True,
            "parameters": params,
            "summary": {
                "impact_index": impact_index,
                "roads_flooded": traffic_res.roads_summary["roads_flooded"],
                "roads_closed": traffic_res.roads_summary["roads_closed"],
                "flooded_road_km": traffic_res.roads_summary["flooded_km"],
                "closed_road_km": traffic_res.roads_summary["closed_km"],
                "travel_time_increase_pct": traffic_res.travel_time_increase_pct,
                "avg_travel_time_min": traffic_res.avg_travel_time_min,
                "mirpur_to_dmch_eta_min": traffic_res.mirpur_to_dmch_eta_min,
                "mirpur_to_dmch_distance_km": traffic_res.mirpur_to_dmch_distance_km,
                "mirpur_to_dmch_reachable": traffic_res.mirpur_to_dmch_reachable,
                "unreachable_hospitals": traffic_res.unreachable_hospitals_count,
                "unreachable_hospital_names": traffic_res.unreachable_hospital_names,
                "substations_down": len(peak_power_res.substations_down),
                "substations_at_risk": len(peak_power_res.substations_at_risk),
                "people_without_power": peak_power_res.people_without_power,
                "pumps_stopped": len(peak_power_res.stopped_pumps),
                "feedback_extra_depth_cm": max_feedback_cm,
                "peak_step_minute": (peak_step_idx + 1) * step_min,
                "hotspot_max_depths_m": hotspot_peaks,
                "dengue_hotspot_wards": dengue_res["hotspot_ward_count"],
                "dengue_projected_cases_day14": dengue_res["total_projected_cases_day14"],
            },
            "road_snapshots": road_snapshots,
            "cascade": cascade,
            "top_at_risk_wards": ward_risks[:5],
            "all_wards": ward_risks,
            "hospitals": traffic_res.hospitals,
            "substations": peak_power_res.substations,
            "pumps": pumps_state,
            "deployed_pumps": pumps_deployed,
            "ambulance_route": {
                "origin": "Mirpur-10 Circle",
                "destination": "Dhaka Medical College Hospital (DMCH)",
                "eta_min": traffic_res.mirpur_to_dmch_eta_min,
                "distance_km": traffic_res.mirpur_to_dmch_distance_km,
                "reachable": traffic_res.mirpur_to_dmch_reachable,
                "coords": traffic_res.ambulance_route_coords,
            },
            "corridor_etas": traffic_res.corridor_etas,
            "congestion_roads": traffic_res.congestion_roads,
            "dengue": dengue_res,
            "timeline": timeline_steps,
            "recommendations": [],  # Populated by counterfactual Recommendation Engine in scenario_service.py
        }


@lru_cache(maxsize=1)
def get_coupled_engine() -> CoupledTwinEngine:
    return CoupledTwinEngine()
