# Dhaka City Mirror (Dhaka Digital Twin)

**Dhaka City Mirror** is a live, offline-ready urban disaster digital twin for the **Mirpur – Dhanmondi – Dhaka Medical College Hospital (DMCH)** pilot corridor in Dhaka, Bangladesh.

It enables city officials (DNCC/DSCC, Dhaka WASA, BWDB, Traffic Police, Hospitals, Fire Service, Disaster Management) to test cascading *"what-if"* disaster scenarios (e.g., *"What if it rains 100mm in 3 hours tonight?"*) 6 hours before impact.

## Current Build Progress

- [x] **Stage 1**: Pilot bounding box config, real OSM / 30m DEM / Open-Meteo ingestion, seeded synthetic generators, PostGIS + TimescaleDB schema & seed loader, self-hosted MVT vector tiles, and dark MapLibre basemap.
- [x] **Stage 2**: 50m vectorised NumPy flood model, flood API, and live flood map layer.
- [x] **Stage 3**: SUMO TraCI + NetworkX BPR traffic engine, LightGBM + rule-based power model, dengue SEIR model, 10-min feedback coupling engine, and counterfactual recommendations.
- [ ] **Stage 4**: Command-centre React + MapLibre + deck.gl UI with cascade panel, comparison mode, and 30+ fps timeline scrubber.
- [ ] **Stage 5**: Calibration (`calibrate_demo.py`), offline cache precomputation, performance benchmark, and full demo documentation.

## Attribution & Data Credits

- **© OpenStreetMap contributors** (ODbL) — road network, hospitals, schools, buildings, substations, drainage features.
- **Copernicus DEM GLO-30 / NASA SRTM 30m** — satellite digital elevation model resampled to 50m.
- **Open-Meteo.com (CC BY 4.0)** — cached baseline rainfall & temperature forecast.
- **Simulated / Synthetic Data** — river levels, hourly traffic GPS profiles, power load history, drain capacities, pump stations, feeder topology, ward dengue history (all seeded in `data/synthetic/generate_synthetic.py`).
