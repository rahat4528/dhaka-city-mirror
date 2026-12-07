"""Layer 4 What-If Scenario API endpoints.

Endpoints:
- POST /api/scenario/run
- GET  /api/impact?scenario_id=...
- GET  /api/compare?baseline_id=...&scenario_id=...
- GET  /api/timeline?scenario_id=...
- GET  /api/scenarios
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Query

from backend.models.schemas import ScenarioRunRequest
from backend.services.scenario_service import (
    compare_two_scenarios,
    list_cached_scenarios,
    load_cached_scenario,
    run_or_get_scenario,
)

router = APIRouter(prefix="/api", tags=["scenarios"])


@router.post("/scenario/run")
def run_scenario(req: ScenarioRunRequest) -> dict[str, Any]:
    """Execute or retrieve a versioned, immutable coupled disaster scenario."""
    return run_or_get_scenario(req)


@router.get("/impact")
def get_impact(scenario_id: str = Query(..., description="Immutable scenario_id")) -> dict[str, Any]:
    """Return impact summary, cascade chain, ward risks, hospitals, substations, and recommendations."""
    data = load_cached_scenario(scenario_id)
    if data is None:
        raise HTTPException(status_code=404, detail=f"Scenario '{scenario_id}' not found.")
    # Exclude heavy per-step timeline cells for compact dashboard fetches
    return {k: v for k, v in data.items() if k != "timeline"}


@router.get("/compare")
def compare_scenarios(
    baseline_id: str = Query(..., description="Baseline scenario_id"),
    scenario_id: str = Query(..., description="Comparison scenario_id"),
) -> dict[str, Any]:
    """Compare two scenarios side by side with exact deltas and % change."""
    try:
        return compare_two_scenarios(baseline_id, scenario_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/timeline")
def get_timeline(scenario_id: str = Query(..., description="Immutable scenario_id")) -> dict[str, Any]:
    """Return all 36 ten-minute steps (flood cells, road counts, substation/pump states) for timeline scrubbing."""
    data = load_cached_scenario(scenario_id)
    if data is None:
        raise HTTPException(status_code=404, detail=f"Scenario '{scenario_id}' not found.")
    return {
        "scenario_id": data["scenario_id"],
        "name": data.get("name"),
        "traffic_engine": data.get("traffic_engine"),
        "step_count": len(data.get("timeline", [])),
        "steps": data.get("timeline", []),
    }


@router.get("/scenarios")
def get_scenarios() -> dict[str, Any]:
    """Return list of cached offline scenarios."""
    return {"scenarios": list_cached_scenarios()}
