"""Layer 3c: Power Grid Load Forecast (LightGBM) + Flood-Risk & Feeder Outage Model.

Combines:
1. LightGBM regression trained on 30-day synthetic hourly substation load history
   (features: substation_idx, hour, temperature_c, day_type).
2. Deterministic rule-based flood risk per substation (from config/settings.py):
   - effective flood depth > 0.30m -> 'at-risk'
   - effective flood depth > 0.50m (or manually toggled down) -> 'down'
3. Cascading outage propagation:
   - People without power (exact ward-conserving feeder allocation from feeders.json)
   - Critical hospitals losing grid power
   - WASA stormwater pump stations stopping -> feeds back to FloodModel on next step!
"""

from __future__ import annotations

import json
import logging
import sys
from dataclasses import dataclass
from functools import lru_cache
from typing import Any

import geopandas as gpd
import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor

from config.settings import get_settings, load_calibration

logger = logging.getLogger(__name__)


def classify_substation_status(
    flood_depth_m: float,
    plinth_bonus_m: float = 0.0,
    manually_down: bool = False,
) -> str:
    """Classify substation operational status using config thresholds (0.30m and 0.50m)."""
    settings = get_settings()
    if manually_down:
        return "down"
    effective_depth = max(0.0, flood_depth_m - plinth_bonus_m)
    if effective_depth > settings.substation_down_depth_m:
        return "down"
    if effective_depth > settings.substation_at_risk_depth_m:
        return "at-risk"
    return "normal"


@dataclass
class PowerStepResult:
    """Output of power evaluation at one simulation step."""

    substations: list[dict[str, Any]]
    substations_down: list[str]
    substations_at_risk: list[str]
    people_without_power: int
    affected_hospitals: list[str]
    stopped_pumps: list[str]
    powered_pump_ids: set[str]
    total_load_mw: float
    unserved_load_mw: float
    ml_model_name: str = "LightGBM"


class PowerModel:
    """LightGBM load forecaster + rule-based substation flood risk & feeder cascade."""

    def __init__(self, calibration_override: dict[str, Any] | None = None) -> None:
        self.settings = get_settings()
        self.calibration = calibration_override or load_calibration()
        self._load_assets_and_train()

    def _load_assets_and_train(self) -> None:
        subs_gdf = gpd.read_parquet(self.settings.seed_dir / "substations.parquet")
        self.substations: list[dict[str, Any]] = subs_gdf.drop(columns=["geometry"]).to_dict(orient="records")
        self.sub_id_to_idx = {str(s["id"]): i for i, s in enumerate(self.substations)}

        pumps_gdf = gpd.read_parquet(self.settings.seed_dir / "pumps.parquet")
        self.pumps: list[dict[str, Any]] = pumps_gdf.drop(columns=["geometry"]).to_dict(orient="records")
        self.all_pump_ids = {str(p["id"]) for p in self.pumps}

        feeders_path = self.settings.synthetic_dir / "feeders.json"
        self.feeders: dict[str, Any] = json.loads(feeders_path.read_text(encoding="utf-8"))
        self.substation_population: dict[str, int] = {
            k: int(v) for k, v in self.feeders.get("substation_population", {}).items()
        }
        self.substation_hospitals: dict[str, list[str]] = self.feeders.get("substation_hospitals", {})
        self.substation_pumps: dict[str, list[str]] = self.feeders.get("substation_pumps", {})

        # Train GBDT load model on seeded synthetic 30-day hourly substation loads
        loads_path = self.settings.synthetic_dir / "substation_loads.parquet"
        df = pd.read_parquet(loads_path)
        df["sub_idx"] = df["substation_id"].map(self.sub_id_to_idx).fillna(0).astype(int)
        X = df[["sub_idx", "hour", "day_type", "temperature_c"]].to_numpy(dtype=np.float32)
        y = df["load_mw"].to_numpy(dtype=np.float32)

        self.ml_model_name = "HistGradientBoosting (LightGBM-algo)"
        # Use native LightGBM where supported (Linux/Docker Python 3.11); on Win32 Py3.13+
        # lightgbm 4.7.x DLL has a ctypes ABI bug with NumPy 2.5, so use sklearn's LightGBM-style HGB.
        use_native_lgb = not (sys.platform == "win32" and sys.version_info >= (3, 13))
        if use_native_lgb:
            try:
                import lightgbm as lgb

                model = lgb.LGBMRegressor(
                    n_estimators=45,
                    max_depth=5,
                    learning_rate=0.10,
                    random_state=self.settings.random_seed,
                    verbose=-1,
                    n_jobs=1,
                )
                model.fit(X, y)
                self.load_model: Any = model
                self.ml_model_name = "LightGBM"
                return
            except Exception as exc:
                logger.warning("LightGBM unavailable (%s); falling back to HistGradientBoostingRegressor", exc)

        hgb = HistGradientBoostingRegressor(
            max_iter=60,
            max_depth=6,
            learning_rate=0.10,
            random_state=self.settings.random_seed,
        )
        hgb.fit(X, y)
        self.load_model = hgb

    def predict_hourly_loads(self, hour: int, temperature_c: float = 30.0, day_type: int = 0) -> dict[str, float]:
        """Predict MW load for every substation using trained GBDT load model."""
        features = np.array(
            [[self.sub_id_to_idx[str(s["id"])], hour % 24, day_type, temperature_c] for s in self.substations],
            dtype=np.float32,
        )
        preds = self.load_model.predict(features)
        result: dict[str, float] = {}
        for sub, pred in zip(self.substations, preds):
            cap = float(sub.get("capacity_mw", 45.0))
            result[str(sub["id"])] = round(float(np.clip(pred, 4.0, cap * 0.98)), 2)
        return result

    def evaluate_step(
        self,
        substation_flood_depths: dict[str, float],
        hour: int,
        temperature_c: float = 30.0,
        day_type: int = 0,
        forced_down_ids: set[str] | None = None,
        precomputed_loads: dict[str, float] | None = None,
    ) -> PowerStepResult:
        """Evaluate substation risk, people without power, affected hospitals, and stopped pumps."""
        forced = forced_down_ids or set()
        loads = precomputed_loads or self.predict_hourly_loads(hour, temperature_c, day_type)
        plinth_offset = float(self.calibration.get("substation_plinth_offset_m", 0.08))

        sub_states: list[dict[str, Any]] = []
        down_ids: list[str] = []
        at_risk_ids: list[str] = []
        people_out = 0
        affected_hospitals: list[str] = []
        stopped_pumps: list[str] = []
        total_load = 0.0
        unserved_load = 0.0

        for sub in self.substations:
            sid = str(sub["id"])
            raw_depth = float(substation_flood_depths.get(sid, 0.0))
            plinth = float(sub.get("plinth_bonus_m", 0.0)) + plinth_offset
            status = classify_substation_status(
                flood_depth_m=raw_depth,
                plinth_bonus_m=plinth,
                manually_down=(sid in forced),
            )
            load_mw = float(loads.get(sid, sub.get("load_mw", 28.0)))
            total_load += load_mw
            pop_served = int(self.substation_population.get(sid, 0))

            if status == "down":
                down_ids.append(sid)
                people_out += pop_served
                unserved_load += load_mw
                affected_hospitals.extend(self.substation_hospitals.get(sid, []))
                stopped_pumps.extend(self.substation_pumps.get(sid, []))
            elif status == "at-risk":
                at_risk_ids.append(sid)

            sub_states.append(
                {
                    "id": sid,
                    "name": str(sub["name"]),
                    "operator": str(sub.get("operator", "DESCO/DPDC")),
                    "ward": str(sub["ward"]),
                    "lat": float(sub["lat"]),
                    "lon": float(sub["lon"]),
                    "elevation_m": float(sub["elevation_m"]),
                    "flood_depth_m": round(raw_depth, 3),
                    "effective_flood_depth_m": round(max(0.0, raw_depth - plinth), 3),
                    "load_mw": round(load_mw, 2),
                    "capacity_mw": float(sub.get("capacity_mw", 45.0)),
                    "status": status,
                    "population_served": pop_served,
                    "pumps_powered": self.substation_pumps.get(sid, []),
                    "hospitals_powered": self.substation_hospitals.get(sid, []),
                    "is_synthetic": bool(sub.get("is_synthetic", True)),
                }
            )

        powered_pumps = self.all_pump_ids - set(stopped_pumps)
        return PowerStepResult(
            substations=sub_states,
            substations_down=down_ids,
            substations_at_risk=at_risk_ids,
            people_without_power=int(people_out),
            affected_hospitals=sorted(set(affected_hospitals)),
            stopped_pumps=sorted(set(stopped_pumps)),
            powered_pump_ids=powered_pumps,
            total_load_mw=round(total_load, 2),
            unserved_load_mw=round(unserved_load, 2),
            ml_model_name=self.ml_model_name,
        )


@lru_cache(maxsize=1)
def get_power_model() -> PowerModel:
    """Return singleton trained PowerModel."""
    return PowerModel()
