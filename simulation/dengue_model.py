"""Layer 3d: Ward-Level SEIR-Style Dengue Breeding Risk Model (7–14 Day Lag).

Uses rainfall, post-storm standing water depth (+6h residual flood depth), ambient Dhaka
temperature, and 12-week seeded synthetic ward dengue history to project Aedes aegypti
breeding amplification and hotspot wards 7–14 days post-storm.

All outputs are explicitly marked as synthetic/simulated (Rule R2).
"""

from __future__ import annotations

import json
import math
from functools import lru_cache
from typing import Any

import numpy as np

from config.settings import PILOT_WARDS, get_settings


class DengueModel:
    """Ward-level SEIR-inspired mosquito breeding & outbreak risk projector."""

    def __init__(self) -> None:
        self.settings = get_settings()
        hist_path = self.settings.synthetic_dir / "ward_dengue_history.json"
        raw = json.loads(hist_path.read_text(encoding="utf-8"))
        self.ward_history: dict[str, dict[str, Any]] = {
            w["ward_id"]: w for w in raw.get("wards", [])
        }

    def predict_ward_risk(
        self,
        rain_mm: float,
        ward_standing_water_m: dict[str, float],
        temperature_c: float = 29.5,
    ) -> dict[str, Any]:
        """Compute 7-day and 14-day SEIR-style dengue risk scores & projected cases per ward."""
        opt_t = self.settings.dengue_optimal_temp_c
        sig_t = self.settings.dengue_temp_sigma_c
        temp_suitability = math.exp(-0.5 * ((temperature_c - opt_t) / sig_t) ** 2)

        # Rain creates stagnant micro-habitats; extreme deluges initially flush larvae slightly
        rain_breeding = min(1.35, (rain_mm / 85.0) ** 0.75) if rain_mm > 0 else 0.08
        ref_depth = self.settings.dengue_standing_water_ref_m

        ward_outputs: list[dict[str, Any]] = []
        for w in PILOT_WARDS:
            wid = str(w["id"])
            hist = self.ward_history.get(wid, {})
            pop = int(w["population"])
            base_cases = int(hist.get("baseline_weekly_cases", 25))
            standing_m = float(ward_standing_water_m.get(wid, 0.0))

            # SEIR effective reproduction multiplier driven by standing water + temp + rain
            water_factor = min(2.2, standing_m / max(0.05, ref_depth))
            r_eff = 0.92 + temp_suitability * (0.45 * rain_breeding + 0.65 * water_factor)

            # Simple discrete SEIR step for +7d (1 generation) and +14d (2 generations)
            s_frac = max(0.65, 1.0 - (base_cases * 12.0) / max(1, pop))
            cases_7d = int(round(base_cases * (1.0 + 0.35 * (r_eff * s_frac - 0.85))))
            cases_14d = int(round(cases_7d * (1.0 + 0.55 * (r_eff * s_frac - 0.80))))
            cases_7d = max(base_cases, cases_7d)
            cases_14d = max(cases_7d, cases_14d)

            risk_score = float(
                np.clip(
                    20.0 + 38.0 * temp_suitability * rain_breeding + 35.0 * min(1.2, water_factor),
                    5.0,
                    99.0,
                )
            )
            if risk_score >= 75.0:
                tier = "critical"
            elif risk_score >= 55.0:
                tier = "high"
            elif risk_score >= 35.0:
                tier = "moderate"
            else:
                tier = "low"

            ww, ws, we, wn = w["bbox"]
            ward_outputs.append(
                {
                    "ward_id": wid,
                    "ward_name": w["name"],
                    "zone": w["zone"],
                    "lat": round((ws + wn) / 2.0, 5),
                    "lon": round((ww + we) / 2.0, 5),
                    "standing_water_m": round(standing_m, 3),
                    "r_effective": round(r_eff, 2),
                    "risk_score": round(risk_score, 1),
                    "risk_tier": tier,
                    "baseline_weekly_cases": base_cases,
                    "projected_cases_day7": cases_7d,
                    "projected_cases_day14": cases_14d,
                    "is_synthetic": True,
                }
            )

        ward_outputs.sort(key=lambda x: x["risk_score"], reverse=True)
        hotspot_wards = [w["ward_id"] for w in ward_outputs if w["risk_tier"] in ("high", "critical")]

        return {
            "lag_window_days": [self.settings.dengue_lag_days_min, self.settings.dengue_lag_days_max],
            "temperature_c": round(temperature_c, 1),
            "hotspot_ward_count": len(hotspot_wards),
            "hotspot_ward_ids": hotspot_wards,
            "total_projected_cases_day14": int(sum(w["projected_cases_day14"] for w in ward_outputs)),
            "wards": ward_outputs,
            "is_synthetic": True,
        }


@lru_cache(maxsize=1)
def get_dengue_model() -> DengueModel:
    return DengueModel()
