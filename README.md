# Dhaka City Mirror (Dhaka Digital Twin)

> **"We didn't just predict the flood. We showed the city what to do 6 hours early."**

**Dhaka City Mirror** is a live, offline-ready urban disaster digital twin for the **Mirpur – Dhanmondi – Dhaka Medical College Hospital (DMCH)** pilot corridor in Dhaka, Bangladesh. Built for city agencies (**DNCC/DSCC, Dhaka WASA, BWDB, DMP Traffic Police, Hospitals/DGHS, Fire Service, and Disaster Management**), it answers operational *"what-if"* questions — such as *"What if it rains 100mm in 3 hours tonight?"* — as **one connected cascading system**, ending every prediction in counterfactual-verified recommended actions.

---

## 1. What the System Does (One Connected Cascade)

Instead of disconnected dashboards, Dhaka City Mirror couples hydrology, road traffic, power distribution, stormwater pumping, hospital reachability, and post-storm dengue risk inside a unified **10-minute feedback loop** over a 6-hour horizon (36 steps):

- **Primary Cascade:** `Rain & River Backwater` → `50m Urban Flood` → `Road Closures (>0.5m) & 70% Speed Penalty (0.2–0.5m)` → `Traffic Delay` → `Ambulance ETA (Mirpur → DMCH)` → `Hospital Unreachability & Stress`
- **Power–Pump Feedback Loop:** `Flood at Substations (>0.3m at-risk, >0.5m down)` → `Power Loss (Feeders & Hospitals)` → `WASA Pumps Stop` → `Drainage Capacity Drops` → **More Flooding on the Next 10-Minute Step**
- **6-Hour Early Action:** Every high-risk scenario produces ranked municipal actions (deploy mobile pumps, protect substations, enact early traffic diversion, alert hospitals) backed by **live counterfactual simulations** quantifying exact Impact Index reduction, flooded road km saved, ambulance minutes saved, and residents kept powered.

### Pilot Scope & Validation Hotspots
- **Canonical Bounding Box (`config/settings.py`):** `23.7200°N – 23.8160°N`, `90.3480°E – 90.4140°E` (Mirpur, Agargaon/Shyamoli corridor, Dhanmondi, New Market/Shahbagh/DMCH, and Shantinagar).
- **Primary Validation Hotspots:** **Mirpur-10 Circle** (`23.8069, 90.3687`) and **Dhanmondi 27** (`23.7565, 90.3750`) — both flood under the 100mm/3h cloudburst (verified by automated Gate 2 test).
- **Secondary Hotspot (inside buffered bbox):** **Shantinagar Crossing** (`23.7382, 90.4115`).
- **Excluded Future Validation Points (Phase 2 — NOT modeled in this pilot):** **Malibagh** (`23.7495, 90.4158`) and **Old Dhaka / Chawkbazar–Sadarghat** (`23.7120, 90.4040`, south of `23.7200°N`).

---

## 2. System Architecture (5 Layers)

```mermaid
flowchart TB
    subgraph L1["Layer 1: Data Ingestion (/data, /backend/services/ingest)"]
        OSM["Real OSM (OSMnx)<br/>28,296 roads, 28 hospitals, 80 schools,<br/>10 substations, 646 drains, 4,500 buildings"]
        DEM["Real 30m Copernicus DEM GLO-30<br/>Resampled via Rasterio to 50m (214×134)"]
        WX["Real Open-Meteo Forecast<br/>Cached Dhaka hourly rain & temp"]
        SYN["Seeded Synthetic Generators (seed=42)<br/>River, Traffic GPS, Power Loads, Drains,<br/>WASA Pumps, Feeders, Wards, Dengue"]
    end

    subgraph L2["Layer 2: Twin State Store"]
        PG["PostgreSQL + PostGIS + TimescaleDB<br/>roads, wards, hospitals, substations,<br/>pumps, feeders, flood_cells, scenarios"]
        RD["Redis<br/>Live Twin State + Simulation Job Queue"]
        MVT["Self-Hosted Vector Tile Server<br/>PostGIS ST_AsMVT (Offline Local MVT Fallback)"]
    end

    subgraph L3["Layer 3: Coupled 10-Min Simulation Engines (/simulation)"]
        FL["3a. Flood Engine (NumPy 50m D8)<br/>Hyetograph + Backwater + Pumps"]
        PW["3c. Power Engine (LightGBM / HGB)<br/>Load Forecast + Substation Risk + Feeders"]
        TR["3b. Traffic Engine<br/>Eclipse SUMO TraCI (6,000 agents, cached)<br/>+ Calibrated NetworkX BPR Surrogate"]
        DG["3d. Dengue SEIR Model<br/>7–14d Standing Water Risk"]
        CP["3e. Coupling Loop (coupling.py)<br/>10-Min Feedback + Cascade Telemetry"]
        FL --> PW
        PW -->|"Pump Power State (Feedback!)"| FL
        FL --> TR
        PW --> TR
        FL --> DG
        FL & PW & TR & DG --> CP
    end

    subgraph L4["Layer 4: What-If API & Worker (/backend)"]
        API["FastAPI<br/>/api/scenario/run · /api/state/live<br/>/api/impact · /api/compare · /api/timeline<br/>/api/tiles/{layer}/{z}/{x}/{y}.pbf"]
        REC["Counterfactual Recommendation Engine<br/>Runs live counterfactuals per action"]
        WK["Simulation Worker Container<br/>Consumes Redis Queue + SUMO Refinement"]
    end

    subgraph L5["Layer 5: Command-Centre UI (/frontend)"]
        UI["React + TypeScript + MapLibre GL + deck.gl + Tailwind<br/>Offline Dark Basemap · Cascade Panel · Impact Dashboard<br/>Baseline vs Scenario Compare · 30+ FPS Timeline Scrubber"]
    end

    L1 --> L2
    L2 --> L3
    L3 --> L4
    MVT --> UI
    API --> UI
    RD <--> WK
```

---

## 3. Data Honesty: Real vs. Synthetic Table

Every synthetic input is generated deterministically by `data/synthetic/generate_synthetic.py` (using `RANDOM_SEED=42`), stored under `/data/synthetic`, and permanently flagged in the UI via the **"Simulated / Synthetic Data"** top-bar badge and per-panel tags.

| Data Layer | Classification | Source / Generator | License / Notes |
|---|---|---|---|
| Drivable Road Network (`28,296` segments, `2,089.2 km`) | **REAL** | OpenStreetMap via OSMnx (`fetch_osm.py`) | © OpenStreetMap contributors (ODbL) |
| Hospitals (`28`), Schools (`80`), Buildings (`4,500`), OSM Drains (`646`) | **REAL** | OpenStreetMap via OSMnx (`fetch_osm.py`) | © OpenStreetMap contributors (ODbL) |
| Digital Elevation Model (30m → 50m, `214×134` grid) | **REAL** (with calibrated hotspot offsets) | Copernicus DEM GLO-30 via AWS Open Data (`fetch_dem.py`) | Copernicus WorldDEM-30 Open License |
| Baseline Rainfall & Temperature Forecast (48h) | **REAL** (cached offline) | Open-Meteo Forecast API (`fetch_weather.py`) | CC BY 4.0 (Open-Meteo.com) |
| Substations (`11` total: OSM + documented DESCO/DPDC anchors) | **HYBRID** (Real OSM + Synthetic anchors) | `fetch_osm.py` + `generate_synthetic.py` | Real OSM tags preserved; synthetic anchors labelled `is_synthetic=True` |
| Pilot Ward Polygons & Populations (`10` wards, `1,156,000` residents) | **SYNTHETIC / ESTIMATED** | `generate_synthetic.py` (BBS 2022 Dhaka density estimates) | Clipped pilot ward approximations |
| River Levels (Buriganga / Turag, m PWD) | **SYNTHETIC** | `generate_synthetic.py` (tidal + monsoon danger 6.0m PWD) | Synthetic BWDB-style hydrograph |
| Traffic Speed & Hourly Volume Profiles + 6,000-Agent O-D Demand | **SYNTHETIC** | `generate_synthetic.py` + `traffic_sumo.py` | Dhaka morning/evening peak profiles |
| 30-Day Hourly Substation Power Load (`7,920` rows) | **SYNTHETIC** | `generate_synthetic.py` (diurnal + temp + Bangladesh Fri/Sat weekend) | Trains GBDT load forecaster |
| Per-Cell 50m Drain Capacity & `6` WASA Pump Stations | **SYNTHETIC** | `generate_synthetic.py` | Linked to powering substations for feedback loop |
| Feeder-to-Building & Ward Population Topology | **SYNTHETIC** | `generate_synthetic.py` (`feeders.json`) | Exact ward population conservation (unit tested) |
| 12-Week Ward Dengue History | **SYNTHETIC** | `generate_synthetic.py` (`ward_dengue_history.json`) | Seeds 7–14 day SEIR-style breeding risk |

---

## 4. Combined Impact Index & Calibration Report

### Combined Impact Index Formula (`config/settings.py`, `simulation/coupling.py`)
The Combined Impact Index ($0\text{–}100$ scale) is a weighted, normalized sum of the four operational disaster dimensions:

$$\text{ImpactIndex} = 100 \times \left( 0.30 \cdot \min\left(1.5, \frac{\text{FloodedRoadKm}}{350}\right) + 0.25 \cdot \min\left(1.5, \frac{\Delta\text{TravelTime}\%}{250}\right) + 0.25 \cdot \min\left(1.5, \frac{\text{UnreachableHospitals}}{5}\right) + 0.20 \cdot \min\left(1.5, \frac{\text{PeopleWithoutPower}}{90{,}000}\right) \right)$$

### Documented Calibration Parameters (`config/calibration.json`)

| Parameter | Plausible Range | Calibrated Value | Physical Meaning |
|---|---:|---:|---|
| `runoff_coefficient_urban` | `[0.70, 0.92]` | `0.86` | Dense Dhaka impervious asphalt/roof runoff ratio |
| `base_drain_capacity_mm_hr` | `[8.0, 24.0]` | `15.0` | Dhaka WASA legacy stormwater drainage rate (mm/hr) |
| `d8_flow_fraction_per_step` | `[0.15, 0.55]` | `0.46` | Kinematic sheet-flow fraction routed per 10-min step |
| `elevation_corrections_m` (4 hotspots) | `[-3.0, 0.0]` m | `-1.9` to `-2.95` m | Corrects 30m satellite DEM rooftop bias over basins |
| `pump_drainage_boost_mm_hr` | `[20.0, 60.0]` | `32.0` | Peak dewatering boost near active WASA pump stations |
| `feeder_primary_substation_pop_share` | `[0.15, 0.40]` | `0.18` | Share of W01 served by Kazipara 33/11kV substation |
| `traffic_urban_friction_factor` | `[0.25, 0.45]` | `0.33` | 6 PM Dhaka mixed-mode/signal effective speed ratio |
| `traffic_congestion_spillover_factor` | `[1.10, 2.20]` | `1.35` | BPR displaced-traffic spillover onto open arterials |
| `traffic_early_diversion_benefit_factor` | `[0.45, 0.85]` | `0.56` | Gridlock avoidance from proactive road diversion |

### Section 11 Demo Targets vs. Actual Model Output (Zero Hard-Coding — Rule R4)

All values below are real outputs computed by `simulation/calibrate_demo.py` and committed to `data/cache/calibration_report.json`:

| Metric | Section 11 Target | Achieved Model Output | Notes |
|---|---:|---:|---|
| Baseline 6 PM Ambulance ETA (Mirpur → DMCH) | ~35 min | **36.7 min** | Real OSM shortest path (`9.9 km`), 6 PM rush hour |
| 100mm / 3h Ambulance ETA (Mirpur → DMCH) | ~95 min | **90.0 min** | `+145%` delay over dry baseline (`sumo_traci_cached + networkx_bpr`) |
| 100mm / 3h Mirpur-10 & Dhanmondi 27 Peak Flood | Both flood (`≥0.20m`) | **0.738 m** & **0.493 m** | Both primary hotspots visibly flood on timeline |
| 100mm / 3h Substations Down | 1 | **1** (`SUB_KZP_01`) | Kazipara 33/11kV substation crosses `>0.50m` |
| 100mm / 3h People Without Power | ~48,000 | **47,285** | Exact ward-conserving feeder calculation |
| 100mm / 3h WASA Pumps Stopped (Feedback Loop) | ≥ 1 | **2** (`PMP_MIRPUR10`, `PMP_AGARGAON`) | Adds **`+20.6 cm`** extra peak flood depth via feedback |
| 100mm / 3h Unreachable Hospitals (out of 28 OSM) | ~2 | **6** (honest output) | Drops to **3** under mitigation; DMCH restored (`90.0 → 57.0 min`) |
| Mitigated 100mm Combined Impact Index Drop | ~40% | **-42.6%** (`91.64 → 52.59`) | 3 pre-deployed pumps + early diversion; `0` substations down, `0` power outage |

### Eclipse SUMO TraCI Pre-Runs (6,000 Multi-Modal Agents)
Pre-executed on the real Dhaka OSM arterial network (`data/cache/sumo_runs/*.json`):
- **Baseline (0mm):** `5,944` departed, `4,413` arrived, mean speed **`19.66 km/h`**, ambulance **`22.80 km/h`**
- **50mm / 3h:** `98` flooded + `3` closed edges, mean speed **`19.01 km/h`**
- **100mm / 3h:** `646` flooded + `522` closed edges, arrivals drop to `2,572`, mean speed **`10.81 km/h`** (`-45%`)
- **150mm / 3h:** `520` flooded + `1,133` closed edges, arrivals drop to `1,747`, mean speed **`8.48 km/h`** (`-57%`)

---

## 5. Setup & Run

### Option A: One-Command Docker Compose (All 5 Services)
Starts `db` (PostgreSQL 16 + PostGIS + TimescaleDB), `redis`, `backend` (auto-loads `/data/seed` into PostGIS on boot), `simulation-worker` (with Eclipse SUMO installed), and `frontend` (Nginx serving built React bundle):

```bash
cp .env.example .env
docker compose up --build
```
- **Command-Centre UI:** `http://localhost:3000`
- **FastAPI Docs:** `http://localhost:8000/docs`
- **Health Check:** `http://localhost:8000/health`

For low-RAM demo laptops without Postgres/Redis/SUMO containers:
```bash
docker compose -f docker-compose.lite.yml up --build
```

### Option B: Local Offline Development (No Docker Daemon Required)
Because the backend automatically falls back to local GeoParquet MVT tile encoding and precomputed `/data/cache` when PostGIS/Redis are unavailable locally, you can run the full stack offline in two terminals:

```bash
# Terminal 1 — Backend API (FastAPI + MVT Vector Tiles + Simulation Engines)
python -m venv .venv
# Windows: .\.venv\Scripts\activate  |  Linux/macOS: source .venv/bin/activate
pip install -r requirements.txt
uvicorn backend.main:app --host 127.0.0.1 --port 8000

# Terminal 2 — Frontend Command-Centre UI
cd frontend
npm install
npm run dev
# Open http://localhost:5173
```

---

## 6. Regenerating Data, Caches & Running Verification Tests

```bash
# 1. Re-fetch real OSM, Copernicus 30m DEM, Open-Meteo & regenerate seeded synthetic layers
python -m backend.services.ingest.run_all --force

# 2. Load seed layers into PostgreSQL + PostGIS + TimescaleDB (when db container is running)
python -m backend.db.load_seed

# 3. Re-run calibration & precompute all 5 offline demo scenario caches
python -m simulation.calibrate_demo

# 4. Run full automated unit, integration, and Gate 1–5 test suite (25 tests)
pytest

# 5. Run Section 5 performance benchmark (<3s map load, <5s scenario update, 30+ fps timeline)
python -m scripts.benchmark

# 6. Verify 100% offline zero-network execution & zero external tile CDN audit
python -m scripts.verify_offline
```

---

## 7. Step-by-Step 3-Minute Judge Demo Guide

1. **0:00–0:30 | Baseline (6 PM Dry):** Open `http://localhost:3000` (or `:5173`) with Wi-Fi **turned OFF** to prove 100% offline operation. Point out the self-hosted dark vector-tile map of **Mirpur, Dhanmondi, and DMCH**, the permanent **"Simulated / Synthetic Data"** honesty badge, and the dry baseline Mirpur→DMCH ambulance route (**36.7 min** green corridor, 0 substations down, Impact Index **0.0**).
2. **0:30–1:15 | Trigger 100mm / 3h Cloudburst:** Click **`100mm Demo`** (or drag the Rainfall slider to `100 mm`, river `5.8 m PWD`). Hit **Play** on the bottom Timeline Scrubber to replay flood spreading across **Mirpur-10 (0.74m)** and **Dhanmondi 27 (0.49m)**.
3. **1:15–1:55 | Show the Connected Cascade & Feedback Loop:** Point to the **Cascade Panel** at the top:
   - Row 1: `100mm/3h` → `377.4 km roads flooded` → `Travel time +170%+` → `Mirpur → DMCH ambulance jumps 36.7m → 90.0m` (red corridor, 6 hospitals unreachable).
   - Row 2 (Power–Pump Feedback): `DESCO Kazipara Substation` floods (`>0.5m`) → **`47,285 residents lose power`** → **`2 WASA pumps stop`** → **Feedback loop adds `+20.6 cm` extra flood depth**.
4. **1:55–2:40 | 6-Hour Early Action & Side-by-Side Comparison:** In the right **Recommended Actions** panel, click **`Simulate This Action Now`** on Recommendation #1 (or click **`6h Early Action`** in the top bar) to pre-deploy mobile pumps at Mirpur-10, Dhanmondi 27, and Kazipara Substation + enable early traffic diversion.
   - Open **Compare (`vs. Unmitigated 100mm`)**: show bright green delta badges — **Combined Impact Index drops `-42.6%` (`91.6 → 52.6`)**, Kazipara substation stays energized (**`47,285 → 0` people without power**, feedback loop eliminated), and Mirpur→DMCH ambulance ETA drops **`90.0 → 57.0 min`** (DMCH restored!).
5. **2:40–3:00 | Closing Statement:** Display the closing banner on screen:
   > **"We didn't just predict the flood. We showed the city what to do 6 hours early."**

---

## 8. 90-Second Demo Video Script (With Timestamps)

- **`0:00 – 0:12` [Hook & Problem]:** *(Screen: Dark vector-tile map of Dhaka pilot corridor at 6 PM Baseline, green Mirpur→DMCH route)*
  > "Every monsoon, one heavy storm paralyzes Dhaka — not as isolated problems, but as one chain reaction. Meet **Dhaka City Mirror**: a live, offline-ready digital twin of Mirpur, Dhanmondi, and Dhaka Medical College Hospital built for city agencies to rehearse disasters 6 hours early."
- **`0:12 – 0:28` [Real Data + Transparency + Trigger 100mm]:** *(Action: Point to OSM/DEM footer & Synthetic badge; click `100mm Demo` and press Play on Timeline Scrubber)*
  > "We fused real OpenStreetMap roads and hospitals with real 30-metre Copernicus satellite terrain and Open-Meteo weather — transparently flagging every synthetic input. Watch what happens when 100 millimetres hits in 3 hours: our 50-metre NumPy flood engine simulates 6 hours in 130 milliseconds, flooding Mirpur-10 to 0.74 metres and Dhanmondi 27 to 0.49 metres."
- **`0:28 – 0:52` [Connected Cascade + Feedback Loop]:** *(Action: Highlight Cascade Panel top strip & red ambulance route + Kazipara substation tooltip)*
  > "This isn't a standalone flood map. Flooded roads choke our SUMO-calibrated traffic network, pushing the Mirpur-to-DMCH ambulance from **37 minutes to 90 minutes** and cutting off emergency access. Worse, look at the **Power Feedback Loop**: the Kazipara substation floods past half a metre, cutting power to **47,285 residents** and stopping **two WASA stormwater pumps** — adding another **20.6 centimetres** of flooding on the very next time step."
- **`0:52 – 1:18` [Counterfactual 6-Hour Early Action + Comparison]:** *(Action: Click "Simulate This Action Now" on #1 recommendation; open Compare modal vs. Unmitigated 100mm)*
  > "Every prediction ends in an action backed by a real counterfactual run. When officials pre-deploy mobile pumps at Mirpur-10, Dhanmondi 27, and Kazipara Substation and enact early traffic diversion 6 hours ahead, look at the side-by-side comparison: Kazipara stays online, **47,000 residents keep power**, the pump feedback loop disappears, ambulance ETA drops back to **57 minutes**, and Dhaka's Combined Impact Index falls by **42.6%**."
- **`1:18 – 1:30` [Offline Proof & Closing]:** *(Action: Click Dengue 7–14d toggle briefly, then display closing banner)*
  > "It even flags 7-to-14-day post-flood dengue hotspots — and runs 100% offline with zero external tile CDNs. **We didn't just predict the flood. We showed the city what to do 6 hours early.**"

---

## 9. Known Limitations

1. **30m Satellite DEM Urban Vertical Error:** Global 30m DEMs (Copernicus GLO-30 / SRTM) measure rooftop/canopy elevations with 1–3 m vertical error in dense Dhaka; the flood model applies documented, bounded Gaussian elevation corrections (`[-3.0, 0.0] m` in `config/calibration.json`) at known waterlogging basins until municipal LiDAR/UAV-DEM becomes available.
2. **Simplified 2D Hydrology:** The 50m kinematic D8 surface-routing model conserves mass and captures backwater and pump outages in `<0.2s`, but does not model full 1D pressurized pipe hydraulics (SWMM/HEC-RAS).
3. **Synthetic Non-Public Inputs:** Real-time BWDB river telemetry, live traffic GPS probes, DESCO/DPDC feeder SCADA loads, and WASA pump telemetry are not publicly open and are therefore modeled with seeded synthetic generators (`data/synthetic/generate_synthetic.py`).
4. **Interactive Traffic Surrogate:** Live slider interactions use a fast NetworkX BPR graph surrogate calibrated against our pre-run 6,000-agent Eclipse SUMO TraCI runs (`data/cache/sumo_runs/`), trading microscopic lane-change fidelity for sub-second interactive response.
5. **Pilot Geography:** Restricted intentionally to Mirpur – Dhanmondi – DMCH (+ Shantinagar); Malibagh and Old Dhaka are deferred to Phase 2.

---

## 10. Data Licences & Attribution

- **Map & Infrastructure Data:** **© OpenStreetMap contributors** — licensed under the Open Database License (ODbL).
- **Digital Elevation Model:** **Copernicus DEM GLO-30 (30m)** via AWS Open Data (ESA / Airbus WorldDEM-30 Open License), with NASA SRTM 1-arcsecond Terrarium fallback.
- **Weather Baseline:** **Weather data by Open-Meteo.com** — licensed under CC BY 4.0.
- **Traffic Microsimulation:** **Eclipse SUMO** (EPL-2.0).
