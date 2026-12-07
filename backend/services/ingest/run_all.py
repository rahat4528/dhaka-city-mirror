"""One-command Layer 1 ingestion runner: OSM + DEM + Open-Meteo + Seeded Synthetic."""

from __future__ import annotations

import argparse
import json
import logging

from backend.services.ingest.fetch_dem import fetch_dem_data
from backend.services.ingest.fetch_osm import fetch_osm_data
from backend.services.ingest.fetch_weather import fetch_weather_data
from data.synthetic.generate_synthetic import generate_all_synthetic

logger = logging.getLogger(__name__)


def run_all_ingestion(force: bool = False) -> dict:
    """Execute complete Layer 1 ingestion pipeline and produce /data/seed."""
    osm_meta = fetch_osm_data(force=force)
    dem_meta = fetch_dem_data(force=force)
    weather_meta = fetch_weather_data(force=force)
    syn_meta = generate_all_synthetic(force=True)
    return {
        "osm": osm_meta["counts"],
        "dem": {
            "source": dem_meta["source"],
            "rows": dem_meta["rows"],
            "cols": dem_meta["cols"],
            "min_m": dem_meta["min_elevation_m"],
            "max_m": dem_meta["max_elevation_m"],
        },
        "weather": {
            "source": weather_meta["source"],
            "hours": len(weather_meta.get("hourly", {}).get("time", [])),
        },
        "synthetic": syn_meta,
    }


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    parser = argparse.ArgumentParser(description="Run Dhaka City Mirror Layer 1 ingestion.")
    parser.add_argument("--force", action="store_true", help="Re-download cached OSM/DEM/weather.")
    args = parser.parse_args()
    print(json.dumps(run_all_ingestion(force=args.force), indent=2))
