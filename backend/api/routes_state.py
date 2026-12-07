"""Live twin state and seed GeoJSON inspection endpoints."""

from __future__ import annotations

import json
from functools import lru_cache
from typing import Any

import geopandas as gpd
from fastapi import APIRouter, HTTPException

from backend.db.connection import check_db_available, check_redis_available, get_live_state_redis
from backend.models.schemas import LiveStateResponse
from config.settings import (
    DEMO_PRESETS,
    EXCLUDED_FUTURE_HOTSPOTS,
    VALIDATION_HOTSPOTS,
    get_settings,
)

router = APIRouter(prefix="/api", tags=["state"])

GEO_LAYERS = ("wards", "roads", "hospitals", "schools", "substations", "pumps", "pilot_bbox")


@lru_cache(maxsize=8)
def _load_geojson_dict(layer: str) -> dict[str, Any]:
    settings = get_settings()
    gj = settings.seed_dir / f"{layer}.geojson"
    if gj.exists():
        return json.loads(gj.read_text(encoding="utf-8"))
    pq = settings.seed_dir / f"{layer}.parquet"
    if pq.exists():
        return json.loads(gpd.read_parquet(pq).to_json())
    return {"type": "FeatureCollection", "features": []}


@lru_cache(maxsize=1)
def _seed_counts() -> dict[str, int]:
    """Compute entity counts quickly via Parquet metadata instead of parsing multi-MB GeoJSON."""
    import pyarrow.parquet as pq

    settings = get_settings()
    counts: dict[str, int] = {}
    for layer in ("wards", "roads", "hospitals", "schools", "substations", "pumps", "buildings"):
        pq_path = settings.seed_dir / f"{layer}.parquet"
        if pq_path.exists():
            counts[layer] = int(pq.read_metadata(pq_path).num_rows)
        else:
            fc = _load_geojson_dict(layer)
            counts[layer] = len(fc.get("features", []))
    return counts


@router.get("/state/live", response_model=LiveStateResponse)
def get_live_state() -> LiveStateResponse:
    """Return current twin state, pilot bbox, entity counts, presets, and data credits."""
    settings = get_settings()
    cached_redis = get_live_state_redis()

    weather_path = settings.weather_dir / "open_meteo_baseline.json"
    weather_summary: dict[str, Any] = {"source": "Open-Meteo (cached)", "is_synthetic": False}
    if weather_path.exists():
        w_raw = json.loads(weather_path.read_text(encoding="utf-8"))
        hourly = w_raw.get("hourly", {})
        temps = hourly.get("temperature_2m", [30.0])
        rains = hourly.get("precipitation", [0.0])
        weather_summary = {
            "source": w_raw.get("source", "Open-Meteo"),
            "fetched_at_utc": w_raw.get("fetched_at_utc"),
            "current_temp_c": temps[0] if temps else 30.0,
            "next_6h_rain_mm": round(sum(rains[:6]), 2) if rains else 0.0,
            "is_synthetic": False,
        }

    river_path = settings.synthetic_dir / "river_levels.json"
    river_summary: dict[str, Any] = {
        "buriganga_m_pwd": settings.river_base_level_m,
        "turag_m_pwd": 4.05,
        "danger_level_m_pwd": settings.river_danger_level_m,
        "is_synthetic": True,
    }
    if river_path.exists():
        r_raw = json.loads(river_path.read_text(encoding="utf-8"))
        hr18 = next((h for h in r_raw.get("hourly_baseline", []) if h["hour"] == 18), None)
        if hr18:
            river_summary["buriganga_m_pwd"] = hr18["buriganga_m_pwd"]
            river_summary["turag_m_pwd"] = hr18["turag_m_pwd"]

    counts = (
        cached_redis.get("counts", _seed_counts())
        if isinstance(cached_redis, dict) and cached_redis.get("counts")
        else _seed_counts()
    )

    return LiveStateResponse(
        app_name=settings.app_name,
        model_version=settings.model_version,
        data_version=settings.data_version,
        offline_mode=settings.offline_mode,
        contains_synthetic_data=True,
        synthetic_notice="Simulated / Synthetic Data",
        bbox_wsen=list(settings.bbox_tuple),
        hotspots=VALIDATION_HOTSPOTS,
        excluded_future_hotspots=EXCLUDED_FUTURE_HOTSPOTS,
        counts=counts,
        attribution=[
            "© OpenStreetMap contributors (ODbL)",
            "Copernicus DEM GLO-30 / NASA SRTM 30m",
            "Weather data by Open-Meteo.com (CC BY 4.0)",
            "Synthetic layers: BWDB river, traffic GPS, power load, drains, feeders, dengue",
        ],
        baseline_scenario_id=cached_redis.get("baseline_scenario_id") if isinstance(cached_redis, dict) else None,
        presets=DEMO_PRESETS,
        weather_summary=weather_summary,
        river_summary=river_summary,
    )


@router.get("/geo/{layer}")
def get_seed_geojson(layer: str) -> dict[str, Any]:
    """Return GeoJSON FeatureCollection for interactive frontend map layers."""
    if layer not in GEO_LAYERS:
        raise HTTPException(
            status_code=404,
            detail=f"Unknown geo layer '{layer}'. Expected one of {list(GEO_LAYERS)}",
        )
    return _load_geojson_dict(layer)
