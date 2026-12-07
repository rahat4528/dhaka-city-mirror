"""Typed Pydantic v2 schemas for Dhaka City Mirror API."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field


class DeployedPumpInput(BaseModel):
    """User-deployed mobile stormwater pump intervention."""

    lat: float = Field(..., ge=23.70, le=23.85)
    lon: float = Field(..., ge=90.33, le=90.43)
    capacity_m3h: float = Field(default=3200.0, ge=500.0, le=10000.0)
    label: str = Field(default="Mobile WASA Pump")


class ScenarioRunRequest(BaseModel):
    """Input payload for POST /api/scenario/run."""

    name: str | None = Field(default=None, description="Optional scenario label.")
    rain_mm: float = Field(..., ge=0.0, le=200.0, description="Total rainfall in mm.")
    duration_hours: float = Field(default=3.0, ge=1.0, le=6.0, description="Storm duration in hours.")
    river_level_m: float = Field(default=4.2, ge=3.0, le=8.0, description="Buriganga/Turag river level (m PWD).")
    closed_roads: list[str] = Field(default_factory=list, description="Pre-closed road IDs (manual or early diversion).")
    substation_down: list[str] = Field(default_factory=list, description="Manually toggled offline substation IDs.")
    deployed_pumps: list[DeployedPumpInput] = Field(
        default_factory=list, description="Pre-deployed mobile dewatering pumps."
    )
    start_time: str = Field(default="18:00", description="Local start time HH:MM (Asia/Dhaka).")
    early_diversion: bool = Field(
        default=False,
        description="Whether closed_roads represent proactive traffic diversion before flood peak.",
    )
    include_recommendations: bool = Field(
        default=True,
        description="Compute counterfactual-backed ranked recommendations.",
    )


class HealthResponse(BaseModel):
    status: Literal["ok"]
    app_name: str
    model_version: str
    data_version: str
    offline_mode: bool
    postgis_connected: bool
    redis_connected: bool
    tile_backend: str


class LiveStateResponse(BaseModel):
    app_name: str
    model_version: str
    data_version: str
    offline_mode: bool
    contains_synthetic_data: bool = True
    synthetic_notice: str = "Simulated / Synthetic Data"
    bbox_wsen: list[float]
    hotspots: dict[str, Any]
    excluded_future_hotspots: list[dict[str, Any]]
    counts: dict[str, int]
    attribution: list[str]
    baseline_scenario_id: str | None = None
    presets: list[dict[str, Any]]
    weather_summary: dict[str, Any]
    river_summary: dict[str, Any]
