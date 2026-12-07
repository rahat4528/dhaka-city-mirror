"""Single source of truth for all configuration, pilot scope, physical thresholds,
and model parameters in Dhaka City Mirror.

No magic numbers should exist outside this module and config/calibration.json.
"""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    """Application, geospatial, and simulation settings loaded from environment."""

    model_config = SettingsConfigDict(
        env_file=PROJECT_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Identity & versioning
    app_name: str = "Dhaka City Mirror"
    model_version: str = "1.0.0"
    data_version: str = "2026.12.pilot1"
    random_seed: int = 42

    # Pilot Area Bounding Box: Mirpur -> Dhanmondi -> DMCH (+ Shantinagar)
    # Explicitly excludes Malibagh and Old Dhaka (documented as future validation points).
    bbox_south: float = 23.7200
    bbox_north: float = 23.8160
    bbox_west: float = 90.3480
    bbox_east: float = 90.4140

    # Database (PostgreSQL + PostGIS + TimescaleDB)
    postgres_db: str = "dhaka_mirror"
    postgres_user: str = "dhaka"
    postgres_password: str = "dhaka_mirror_secret"
    postgres_host: str = "db"
    postgres_port: int = 5432
    database_url: str = "postgresql://dhaka:dhaka_mirror_secret@db:5432/dhaka_mirror"

    # Redis
    redis_host: str = "redis"
    redis_port: int = 6379
    redis_url: str = "redis://redis:6379/0"
    redis_queue_name: str = "dcm:simulation:jobs"
    redis_live_state_key: str = "dcm:state:live"

    # Runtime modes & fallback ladder switches (Section 7)
    offline_mode: bool = True
    allow_local_fallback: bool = True
    traffic_engine: str = "auto"  # 'auto' | 'sumo' | 'surrogate'
    enable_sumo_live: bool = False
    ensemble_runs: int = 5
    feedback_damping_alpha: float = 0.75
    feedback_min_drain_ratio: float = 0.20

    # API & CORS
    backend_host: str = "0.0.0.0"
    backend_port: int = 8000
    cors_origins: str = (
        "http://localhost:3000,http://localhost:5173,"
        "http://127.0.0.1:3000,http://127.0.0.1:5173"
    )

    # Spatial & temporal simulation resolution
    simulation_grid_m: float = 50.0
    simulation_step_min: int = 10
    simulation_horizon_min: int = 360
    road_snapshot_minutes: tuple[int, int, int] = (30, 60, 120)

    # Flood & road status thresholds (metres)
    road_slow_depth_m: float = 0.05
    road_flooded_depth_m: float = 0.20
    road_closed_depth_m: float = 0.50
    road_flooded_speed_penalty: float = 0.70  # 70% speed reduction in 0.2m-0.5m water

    # River backwater thresholds (Buriganga / Turag, metres PWD)
    river_base_level_m: float = 4.2
    river_danger_level_m: float = 6.0
    river_critical_level_m: float = 7.2
    river_backwater_min_efficiency: float = 0.15

    # Power & substation thresholds (metres)
    substation_at_risk_depth_m: float = 0.30
    substation_down_depth_m: float = 0.50
    pump_unpowered_drain_factor: float = 0.15

    # Traffic & ambulance parameters
    ambulance_unreachable_eta_min: float = 60.0
    sumo_agent_count: int = 6000
    bpr_alpha: float = 0.15
    bpr_beta: float = 4.0
    min_speed_kmh: float = 3.0

    # Hospital stress index weights (sum = 1.0)
    hospital_stress_power_weight: float = 0.45
    hospital_stress_eta_weight: float = 0.35
    hospital_stress_flood_weight: float = 0.20

    # Combined Impact Index weights (sum = 1.0) & normalization references
    impact_weight_flooded_km: float = 0.30
    impact_weight_travel_increase: float = 0.25
    impact_weight_unreachable_hospitals: float = 0.25
    impact_weight_power_outage: float = 0.20
    impact_ref_flooded_km: float = 350.0
    impact_ref_travel_increase_pct: float = 250.0
    impact_ref_unreachable_hospitals: float = 5.0
    impact_ref_power_outage_people: float = 90000.0

    # Dengue SEIR-style breeding risk thresholds
    dengue_lag_days_min: int = 7
    dengue_lag_days_max: int = 14
    dengue_optimal_temp_c: float = 29.0
    dengue_temp_sigma_c: float = 4.5
    dengue_standing_water_ref_m: float = 0.15

    # Mobile pump deployment defaults
    mobile_pump_default_capacity_m3h: float = 2500.0
    mobile_pump_radius_m: float = 550.0

    # Performance targets (seconds / fps)
    target_map_load_s: float = 3.0
    target_scenario_update_s: float = 5.0
    target_timeline_fps: float = 30.0

    # Paths
    data_dir: Path = Field(default=PROJECT_ROOT / "data")
    osm_dir: Path = Field(default=PROJECT_ROOT / "data" / "osm")
    dem_dir: Path = Field(default=PROJECT_ROOT / "data" / "dem")
    weather_dir: Path = Field(default=PROJECT_ROOT / "data" / "weather")
    synthetic_dir: Path = Field(default=PROJECT_ROOT / "data" / "synthetic")
    seed_dir: Path = Field(default=PROJECT_ROOT / "data" / "seed")
    cache_dir: Path = Field(default=PROJECT_ROOT / "data" / "cache")
    calibration_path: Path = Field(default=PROJECT_ROOT / "config" / "calibration.json")

    @property
    def bbox_tuple(self) -> tuple[float, float, float, float]:
        """Return (west, south, east, north) tuple matching GIS conventions."""
        return (self.bbox_west, self.bbox_south, self.bbox_east, self.bbox_north)

    @property
    def bbox_nswe(self) -> tuple[float, float, float, float]:
        """Return (north, south, east, west) tuple for OSMnx queries."""
        return (self.bbox_north, self.bbox_south, self.bbox_east, self.bbox_west)

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def num_steps(self) -> int:
        return self.simulation_horizon_min // self.simulation_step_min


# Validation hotspots and pilot anchor coordinates (documented in Section 3)
VALIDATION_HOTSPOTS: dict[str, dict[str, Any]] = {
    "mirpur_10": {
        "name": "Mirpur-10 Circle",
        "tier": "primary",
        "lat": 23.8069,
        "lon": 90.3687,
        "radius_m": 450.0,
    },
    "dhanmondi_27": {
        "name": "Dhanmondi 27 (Satmasjid–Mirpur Rd)",
        "tier": "primary",
        "lat": 23.7565,
        "lon": 90.3750,
        "radius_m": 420.0,
    },
    "shantinagar": {
        "name": "Shantinagar Crossing",
        "tier": "secondary",
        "lat": 23.7382,
        "lon": 90.4115,
        "radius_m": 350.0,
    },
}

EXCLUDED_FUTURE_HOTSPOTS: list[dict[str, Any]] = [
    {
        "name": "Malibagh",
        "lat": 23.7495,
        "lon": 90.4158,
        "reason": "Outside pilot zone — future Phase 2 validation point",
    },
    {
        "name": "Old Dhaka (Chawkbazar / Sadarghat)",
        "lat": 23.7120,
        "lon": 90.4040,
        "reason": "South of pilot bounding box (23.720°N) — future Phase 2 validation point",
    },
]

# Key ambulance origin -> destination demo corridor
DEMO_AMBULANCE_ORIGIN = {
    "name": "Mirpur-10 Emergency Dispatch",
    "lat": 23.8069,
    "lon": 90.3687,
}
DEMO_AMBULANCE_DESTINATION = {
    "name": "Dhaka Medical College Hospital (DMCH)",
    "lat": 23.7258,
    "lon": 90.3976,
}

# Pilot wards (synthetic boundary approximations clipped to bbox with census-derived population)
PILOT_WARDS: list[dict[str, Any]] = [
    {
        "id": "W01",
        "name": "Mirpur-10 & Kazipara (DNCC W-03/14)",
        "zone": "Mirpur",
        "bbox": [90.3600, 23.7940, 90.3820, 23.8160],
        "population": 148000,
        "imperviousness": 0.89,
    },
    {
        "id": "W02",
        "name": "Mirpur-1 & Mirpur-2 (DNCC W-07/08)",
        "zone": "Mirpur",
        "bbox": [90.3480, 23.7940, 90.3600, 23.8160],
        "population": 124000,
        "imperviousness": 0.86,
    },
    {
        "id": "W03",
        "name": "Shewrapara & Agargaon (DNCC W-14/28)",
        "zone": "Corridor",
        "bbox": [90.3660, 23.7740, 90.3900, 23.7940],
        "population": 112000,
        "imperviousness": 0.82,
    },
    {
        "id": "W04",
        "name": "Shyamoli & Mohammadpur North (DNCC W-29/32)",
        "zone": "Corridor",
        "bbox": [90.3480, 23.7600, 90.3660, 23.7940],
        "population": 135000,
        "imperviousness": 0.85,
    },
    {
        "id": "W05",
        "name": "Sher-e-Bangla Nagar & Farmgate (DNCC W-27)",
        "zone": "Corridor",
        "bbox": [90.3660, 23.7560, 90.3950, 23.7740],
        "population": 98000,
        "imperviousness": 0.80,
    },
    {
        "id": "W06",
        "name": "Dhanmondi 27 & Sobhanbagh (DSCC W-15N)",
        "zone": "Dhanmondi",
        "bbox": [90.3620, 23.7480, 90.3840, 23.7600],
        "population": 92000,
        "imperviousness": 0.88,
    },
    {
        "id": "W07",
        "name": "Dhanmondi Lake & Jigatola (DSCC W-15S)",
        "zone": "Dhanmondi",
        "bbox": [90.3480, 23.7320, 90.3760, 23.7480],
        "population": 106000,
        "imperviousness": 0.81,
    },
    {
        "id": "W08",
        "name": "Kalabagan & Green Road (DSCC W-16/17)",
        "zone": "Dhanmondi",
        "bbox": [90.3760, 23.7380, 90.3950, 23.7560],
        "population": 118000,
        "imperviousness": 0.90,
    },
    {
        "id": "W09",
        "name": "New Market, Nilkhet & DMCH (DSCC W-18/21)",
        "zone": "DMCH",
        "bbox": [90.3760, 23.7200, 90.4020, 23.7380],
        "population": 129000,
        "imperviousness": 0.91,
    },
    {
        "id": "W10",
        "name": "Shahbagh, Kakrail & Shantinagar (DSCC W-13/20)",
        "zone": "DMCH",
        "bbox": [90.3950, 23.7280, 90.4140, 23.7500],
        "population": 94000,
        "imperviousness": 0.89,
    },
]

# Highway free-flow speeds (km/h) & lane capacities (veh/hr/lane) for Dhaka roads
ROAD_CLASS_DEFAULTS: dict[str, dict[str, float]] = {
    "trunk": {"speed_kmh": 42.0, "lanes": 4.0, "capacity_vph": 2600.0},
    "trunk_link": {"speed_kmh": 30.0, "lanes": 2.0, "capacity_vph": 1400.0},
    "primary": {"speed_kmh": 35.0, "lanes": 3.0, "capacity_vph": 2100.0},
    "primary_link": {"speed_kmh": 25.0, "lanes": 2.0, "capacity_vph": 1200.0},
    "secondary": {"speed_kmh": 28.0, "lanes": 2.0, "capacity_vph": 1500.0},
    "secondary_link": {"speed_kmh": 22.0, "lanes": 1.0, "capacity_vph": 900.0},
    "tertiary": {"speed_kmh": 22.0, "lanes": 2.0, "capacity_vph": 1100.0},
    "tertiary_link": {"speed_kmh": 18.0, "lanes": 1.0, "capacity_vph": 750.0},
    "residential": {"speed_kmh": 16.0, "lanes": 1.0, "capacity_vph": 650.0},
    "unclassified": {"speed_kmh": 16.0, "lanes": 1.0, "capacity_vph": 650.0},
}

# Precomputed demo scenario presets
DEMO_PRESETS: list[dict[str, Any]] = [
    {
        "key": "baseline",
        "label": "Baseline (6 PM Dry)",
        "rain_mm": 0.0,
        "duration_hours": 3.0,
        "river_level_m": 4.2,
        "start_time": "18:00",
        "closed_roads": [],
        "substation_down": [],
        "deployed_pumps": [],
    },
    {
        "key": "rain_50mm",
        "label": "Moderate Monsoon (50mm / 3h)",
        "rain_mm": 50.0,
        "duration_hours": 3.0,
        "river_level_m": 5.0,
        "start_time": "18:00",
        "closed_roads": [],
        "substation_down": [],
        "deployed_pumps": [],
    },
    {
        "key": "rain_100mm",
        "label": "Cloudburst 100mm / 3h (Demo)",
        "rain_mm": 100.0,
        "duration_hours": 3.0,
        "river_level_m": 5.8,
        "start_time": "18:00",
        "closed_roads": [],
        "substation_down": [],
        "deployed_pumps": [],
    },
    {
        "key": "rain_150mm",
        "label": "Extreme Deluge (150mm / 3h)",
        "rain_mm": 150.0,
        "duration_hours": 3.0,
        "river_level_m": 6.5,
        "start_time": "18:00",
        "closed_roads": [],
        "substation_down": [],
        "deployed_pumps": [],
    },
    {
        "key": "mitigated_100mm",
        "label": "Mitigated 100mm (Pre-deploy Pumps + Early Diversion)",
        "rain_mm": 100.0,
        "duration_hours": 3.0,
        "river_level_m": 5.8,
        "start_time": "18:00",
        "closed_roads": [],  # Populated dynamically with hotspot early-diversion road IDs
        "substation_down": [],
        "deployed_pumps": [
            {"lat": 23.8069, "lon": 90.3687, "capacity_m3h": 3600.0, "label": "Mirpur-10 Mobile Pump"},
            {"lat": 23.7565, "lon": 90.3750, "capacity_m3h": 3400.0, "label": "Dhanmondi 27 Mobile Pump"},
            {"lat": 23.7810, "lon": 90.3745, "capacity_m3h": 3000.0, "label": "Kazipara–Agargaon Substation Pump"},
        ],
    },
]


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached Settings instance."""
    return Settings()


def load_calibration(path: Path | None = None) -> dict[str, Any]:
    """Load documented calibration parameters from config/calibration.json."""
    target = path or get_settings().calibration_path
    with open(target, "r", encoding="utf-8") as fh:
        return json.load(fh)
