"""Layer 1 Ingestion: Fetch and cache real Open-Meteo rainfall & temperature baseline for Dhaka.

Attribution: Weather data by Open-Meteo.com (CC BY 4.0).
"""

from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx

from config.settings import get_settings

logger = logging.getLogger(__name__)

OPEN_METEO_URL = "https://api.open-meteo.com/v1/forecast"


def fetch_weather_data(force: bool = False) -> dict[str, Any]:
    """Fetch hourly rainfall and 2m temperature from Open-Meteo and cache to /data/weather."""
    settings = get_settings()
    out_dir: Path = settings.weather_dir
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / "open_meteo_baseline.json"

    if out_path.exists() and not force:
        logger.info("Using cached Open-Meteo baseline at %s", out_path)
        return json.loads(out_path.read_text(encoding="utf-8"))

    center_lat = round((settings.bbox_south + settings.bbox_north) / 2.0, 4)
    center_lon = round((settings.bbox_west + settings.bbox_east) / 2.0, 4)
    params = {
        "latitude": center_lat,
        "longitude": center_lon,
        "hourly": "precipitation,rain,temperature_2m,relative_humidity_2m",
        "timezone": "Asia/Dhaka",
        "forecast_days": 2,
    }

    with httpx.Client(timeout=20.0) as client:
        resp = client.get(OPEN_METEO_URL, params=params)
        resp.raise_for_status()
        payload = resp.json()

    result = {
        "fetched_at_utc": datetime.now(timezone.utc).isoformat(),
        "source": "Open-Meteo Weather Forecast API",
        "license": "CC BY 4.0 (https://open-meteo.com/)",
        "is_synthetic": False,
        "latitude": payload.get("latitude", center_lat),
        "longitude": payload.get("longitude", center_lon),
        "timezone": payload.get("timezone", "Asia/Dhaka"),
        "hourly": payload.get("hourly", {}),
    }
    out_path.write_text(json.dumps(result, indent=2), encoding="utf-8")
    logger.info("Cached Open-Meteo baseline to %s", out_path)
    return result


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    print(json.dumps(fetch_weather_data(force=True)["source"], indent=2))
