-- Dhaka City Mirror — Layer 2 Twin State Store
-- PostgreSQL + PostGIS + TimescaleDB schema
-- Defines required spatial tables, time-series hypertables, and MVT spatial indexes.

CREATE EXTENSION IF NOT EXISTS postgis;
DO $$
BEGIN
    CREATE EXTENSION IF NOT EXISTS timescaledb;
EXCEPTION WHEN OTHERS THEN
    RAISE NOTICE 'TimescaleDB extension unavailable — falling back to plain PostgreSQL time-indexed tables.';
END $$;

-- 1. Pilot Wards
CREATE TABLE IF NOT EXISTS wards (
    id              TEXT PRIMARY KEY,
    name            TEXT NOT NULL,
    zone            TEXT NOT NULL,
    geom            geometry(Polygon, 4326) NOT NULL,
    population      INTEGER NOT NULL,
    imperviousness  DOUBLE PRECISION NOT NULL DEFAULT 0.85,
    source          TEXT NOT NULL DEFAULT 'synthetic_bbs_estimate',
    is_synthetic    BOOLEAN NOT NULL DEFAULT TRUE
);
CREATE INDEX IF NOT EXISTS idx_wards_geom ON wards USING GIST (geom);

-- 2. Road Segments (real OSM network)
CREATE TABLE IF NOT EXISTS roads (
    id                  TEXT PRIMARY KEY,
    u                   BIGINT NOT NULL,
    v                   BIGINT NOT NULL,
    edge_key            INTEGER NOT NULL DEFAULT 0,
    osmid               TEXT,
    geom                geometry(LineString, 4326) NOT NULL,
    name                TEXT NOT NULL,
    highway             TEXT NOT NULL DEFAULT 'residential',
    lanes               INTEGER NOT NULL DEFAULT 2,
    free_flow_speed_kmh DOUBLE PRECISION NOT NULL DEFAULT 25.0,
    speed_kmh           DOUBLE PRECISION NOT NULL DEFAULT 25.0,
    capacity_vph        DOUBLE PRECISION NOT NULL DEFAULT 1200.0,
    length_m            DOUBLE PRECISION NOT NULL DEFAULT 50.0,
    ward                TEXT REFERENCES wards(id),
    flood_depth_m       DOUBLE PRECISION NOT NULL DEFAULT 0.0,
    status              TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'slow', 'flooded', 'closed')),
    source              TEXT NOT NULL DEFAULT 'osm_real',
    is_synthetic        BOOLEAN NOT NULL DEFAULT FALSE
);
CREATE INDEX IF NOT EXISTS idx_roads_geom ON roads USING GIST (geom);
CREATE INDEX IF NOT EXISTS idx_roads_ward ON roads (ward);
CREATE INDEX IF NOT EXISTS idx_roads_status ON roads (status);

-- 3. Power Substations (OSM + documented DESCO/DPDC anchors)
CREATE TABLE IF NOT EXISTS substations (
    id              TEXT PRIMARY KEY,
    name            TEXT NOT NULL,
    operator        TEXT NOT NULL DEFAULT 'DESCO/DPDC',
    ward            TEXT REFERENCES wards(id),
    geom            geometry(Point, 4326) NOT NULL,
    elevation_m     DOUBLE PRECISION NOT NULL,
    plinth_bonus_m  DOUBLE PRECISION NOT NULL DEFAULT 0.0,
    capacity_mw     DOUBLE PRECISION NOT NULL DEFAULT 45.0,
    load_mw         DOUBLE PRECISION NOT NULL DEFAULT 30.0,
    flood_depth_m   DOUBLE PRECISION NOT NULL DEFAULT 0.0,
    status          TEXT NOT NULL DEFAULT 'normal' CHECK (status IN ('normal', 'at-risk', 'down')),
    source          TEXT NOT NULL DEFAULT 'synthetic_documented',
    is_synthetic    BOOLEAN NOT NULL DEFAULT TRUE
);
CREATE INDEX IF NOT EXISTS idx_substations_geom ON substations USING GIST (geom);

-- 4. Hospitals (real OSM)
CREATE TABLE IF NOT EXISTS hospitals (
    id              TEXT PRIMARY KEY,
    name            TEXT NOT NULL,
    ward            TEXT REFERENCES wards(id),
    geom            geometry(Point, 4326) NOT NULL,
    type            TEXT NOT NULL DEFAULT 'general',
    beds_est        INTEGER NOT NULL DEFAULT 250,
    substation_id   TEXT REFERENCES substations(id),
    reachable       BOOLEAN NOT NULL DEFAULT TRUE,
    stress_index    DOUBLE PRECISION NOT NULL DEFAULT 0.15,
    source          TEXT NOT NULL DEFAULT 'osm_real',
    is_synthetic    BOOLEAN NOT NULL DEFAULT FALSE
);
CREATE INDEX IF NOT EXISTS idx_hospitals_geom ON hospitals USING GIST (geom);

-- 5. Schools (real OSM)
CREATE TABLE IF NOT EXISTS schools (
    id              TEXT PRIMARY KEY,
    name            TEXT NOT NULL,
    ward            TEXT REFERENCES wards(id),
    geom            geometry(Point, 4326) NOT NULL,
    source          TEXT NOT NULL DEFAULT 'osm_real',
    is_synthetic    BOOLEAN NOT NULL DEFAULT FALSE
);
CREATE INDEX IF NOT EXISTS idx_schools_geom ON schools USING GIST (geom);

-- 6. WASA Stormwater Pump Stations (linked to substations)
CREATE TABLE IF NOT EXISTS pumps (
    id              TEXT PRIMARY KEY,
    name            TEXT NOT NULL,
    ward            TEXT REFERENCES wards(id),
    geom            geometry(Point, 4326) NOT NULL,
    capacity_m3h    DOUBLE PRECISION NOT NULL DEFAULT 4000.0,
    substation_id   TEXT REFERENCES substations(id),
    powered         BOOLEAN NOT NULL DEFAULT TRUE,
    status          TEXT NOT NULL DEFAULT 'active',
    source          TEXT NOT NULL DEFAULT 'synthetic_documented',
    is_synthetic    BOOLEAN NOT NULL DEFAULT TRUE
);
CREATE INDEX IF NOT EXISTS idx_pumps_geom ON pumps USING GIST (geom);

-- 7. Sampled OSM Buildings (for basemap and feeder topology)
CREATE TABLE IF NOT EXISTS buildings (
    id              TEXT PRIMARY KEY,
    ward            TEXT REFERENCES wards(id),
    substation_id   TEXT REFERENCES substations(id),
    area_m2         DOUBLE PRECISION NOT NULL DEFAULT 120.0,
    geom            geometry(Geometry, 4326) NOT NULL,
    source          TEXT NOT NULL DEFAULT 'osm_real',
    is_synthetic    BOOLEAN NOT NULL DEFAULT FALSE
);
CREATE INDEX IF NOT EXISTS idx_buildings_geom ON buildings USING GIST (geom);

-- 8. Feeder Topology (population & facility assignment per substation/ward)
CREATE TABLE IF NOT EXISTS feeders (
    id              SERIAL PRIMARY KEY,
    substation_id   TEXT NOT NULL REFERENCES substations(id),
    ward_id         TEXT NOT NULL REFERENCES wards(id),
    population      INTEGER NOT NULL,
    building_count  INTEGER NOT NULL DEFAULT 0,
    is_synthetic    BOOLEAN NOT NULL DEFAULT TRUE,
    UNIQUE (substation_id, ward_id)
);

-- 9. Scenarios (versioned & immutable results)
CREATE TABLE IF NOT EXISTS scenarios (
    id              TEXT PRIMARY KEY,
    name            TEXT NOT NULL,
    rain_mm         DOUBLE PRECISION NOT NULL,
    duration_hours  DOUBLE PRECISION NOT NULL DEFAULT 3.0,
    river_level_m   DOUBLE PRECISION NOT NULL DEFAULT 4.2,
    parameters_json JSONB NOT NULL,
    impact_json     JSONB NOT NULL,
    model_version   TEXT NOT NULL,
    data_version    TEXT NOT NULL,
    traffic_engine  TEXT NOT NULL DEFAULT 'networkx_bpr_surrogate',
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 10. Flood Grid Cells (TimescaleDB hypertable for time-stepped flood depth)
CREATE TABLE IF NOT EXISTS flood_cells (
    grid_id         TEXT NOT NULL,
    scenario_id     TEXT NOT NULL,
    geom            geometry(Polygon, 4326) NOT NULL,
    depth_m         DOUBLE PRECISION NOT NULL,
    timestamp       TIMESTAMPTZ NOT NULL,
    PRIMARY KEY (scenario_id, grid_id, timestamp)
);
DO $$
BEGIN
    PERFORM create_hypertable('flood_cells', 'timestamp', if_not_exists => TRUE);
EXCEPTION WHEN OTHERS THEN
    RAISE NOTICE 'Using plain PostgreSQL table for flood_cells (TimescaleDB fallback).';
END $$;
CREATE INDEX IF NOT EXISTS idx_flood_cells_geom ON flood_cells USING GIST (geom);
CREATE INDEX IF NOT EXISTS idx_flood_cells_scenario ON flood_cells (scenario_id, timestamp);
CREATE INDEX IF NOT EXISTS idx_flood_cells_ts ON flood_cells (timestamp);

-- 11. Environmental & Infrastructure Time Series (TimescaleDB hypertable or time-indexed table)
CREATE TABLE IF NOT EXISTS telemetry_series (
    timestamp       TIMESTAMPTZ NOT NULL,
    metric_type     TEXT NOT NULL, -- 'rain', 'river', 'traffic_speed', 'power_load'
    entity_id       TEXT NOT NULL,
    value           DOUBLE PRECISION NOT NULL,
    unit            TEXT NOT NULL,
    is_synthetic    BOOLEAN NOT NULL DEFAULT TRUE,
    PRIMARY KEY (timestamp, metric_type, entity_id)
);
DO $$
BEGIN
    PERFORM create_hypertable('telemetry_series', 'timestamp', if_not_exists => TRUE);
EXCEPTION WHEN OTHERS THEN
    RAISE NOTICE 'Using plain PostgreSQL table for telemetry_series (TimescaleDB fallback).';
END $$;
CREATE INDEX IF NOT EXISTS idx_telemetry_ts ON telemetry_series (timestamp, metric_type);
