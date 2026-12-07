"""Stage 2 Flood Simulation API endpoints (depth per cell + road depths at +30/+60/+120 min)."""

from __future__ import annotations

from typing import Any

import numpy as np
from fastapi import APIRouter
from pydantic import BaseModel, Field

from config.settings import get_settings
from simulation.flood_model import classify_road_status, get_flood_model

router = APIRouter(prefix="/api/flood", tags=["flood"])


class FloodPreviewRequest(BaseModel):
    rain_mm: float = Field(default=100.0, ge=0.0, le=200.0)
    duration_hours: float = Field(default=3.0, ge=1.0, le=6.0)
    river_level_m: float = Field(default=5.8, ge=3.0, le=8.0)
    unpowered_pumps: list[str] = Field(default_factory=list)
    deployed_pumps: list[dict[str, Any]] = Field(default_factory=list)


@router.post("/simulate")
def simulate_flood(req: FloodPreviewRequest) -> dict[str, Any]:
    """Run the 50m vectorised flood model and return hotspot depths, flood cells, and road snapshots at +30/+60/+120 min."""
    settings = get_settings()
    model = get_flood_model()
    all_pumps = {str(p["id"]) for p in model.pumps}
    powered = all_pumps - set(req.unpowered_pumps)

    out = model.run(
        rain_mm=req.rain_mm,
        duration_hours=req.duration_hours,
        river_level_m=req.river_level_m,
        powered_pump_ids=powered,
        deployed_pumps=req.deployed_pumps,
    )

    # Summarize road depths at +30, +60, +120 minutes
    road_snapshots_summary: dict[str, dict[str, Any]] = {}
    road_depths_by_minute: dict[str, list[dict[str, Any]]] = {}
    for minute, depths in out.road_depths_snapshots.items():
        flooded_mask = depths >= settings.road_flooded_depth_m
        closed_mask = depths > settings.road_closed_depth_m
        road_snapshots_summary[f"+{minute}m"] = {
            "roads_flooded": int(np.sum(flooded_mask)),
            "roads_closed": int(np.sum(closed_mask)),
            "flooded_km": round(float(np.sum(out.road_lengths_m[flooded_mask]) / 1000.0), 2),
            "closed_km": round(float(np.sum(out.road_lengths_m[closed_mask]) / 1000.0), 2),
            "max_road_depth_m": round(float(np.max(depths)), 3),
        }
        # Include affected roads (depth >= 0.05m) with id, depth, status
        idx_affected = np.where(depths >= settings.road_slow_depth_m)[0]
        road_depths_by_minute[f"+{minute}m"] = [
            {
                "road_id": out.road_ids[i],
                "name": model.road_names[i],
                "ward": model.road_wards[i],
                "depth_m": round(float(depths[i]), 3),
                "status": classify_road_status(float(depths[i])),
            }
            for i in idx_affected[:600]
        ]

    # Sample peak flood cells for GPU deck.gl rendering
    cells_peak = model.flood_cells_for_step(out.max_depth_grid, min_depth_m=0.08)

    return {
        "rain_mm": req.rain_mm,
        "duration_hours": req.duration_hours,
        "river_level_m": req.river_level_m,
        "elapsed_s": out.elapsed_s,
        "mass_balance_error_m3": out.mass_balance_error_m3,
        "backwater_efficiency": out.backwater_efficiency,
        "hotspot_max_depths_m": out.hotspot_max_depths,
        "road_snapshots_summary": road_snapshots_summary,
        "road_depths_by_minute": road_depths_by_minute,
        "peak_flood_cells": cells_peak,
        "peak_flood_cell_count": len(cells_peak),
        "hyetograph_mm": out.hyetograph_mm,
        "is_synthetic_rain_input": True,
    }
