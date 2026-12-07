"""Dhaka City Mirror — FastAPI application entrypoint."""

from __future__ import annotations

import logging

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from backend.api.routes_flood import router as flood_router
from backend.api.routes_scenario import router as scenario_router
from backend.api.routes_state import router as state_router
from backend.api.routes_tiles import router as tiles_router
from backend.db.connection import check_db_available, check_redis_available
from backend.models.schemas import HealthResponse
from config.settings import get_settings

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

settings = get_settings()

app = FastAPI(
    title="Dhaka City Mirror API",
    description="Live urban digital twin of Mirpur–Dhanmondi–DMCH for cascading flood, traffic, power & hospital stress simulation.",
    version=settings.model_version,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(tiles_router)
app.include_router(state_router)
app.include_router(flood_router)
app.include_router(scenario_router)


@app.get("/health", response_model=HealthResponse, tags=["health"])
def health_check() -> HealthResponse:
    """Service readiness & database/redis backend indicator."""
    db_ok = check_db_available()
    redis_ok = check_redis_available()
    return HealthResponse(
        status="ok",
        app_name=settings.app_name,
        model_version=settings.model_version,
        data_version=settings.data_version,
        offline_mode=settings.offline_mode,
        postgis_connected=db_ok,
        redis_connected=redis_ok,
        tile_backend="postgis_st_asmvt" if db_ok else "local_seed_mvt",
    )
