export interface DeployedPumpInput {
  lat: number;
  lon: number;
  capacity_m3h: number;
  label?: string;
}

export interface ScenarioRequest {
  name?: string;
  rain_mm: number;
  duration_hours: number;
  river_level_m: number;
  closed_roads: string[];
  substation_down: string[];
  deployed_pumps: DeployedPumpInput[];
  start_time: string;
  early_diversion?: boolean;
  include_recommendations?: boolean;
}

export interface HotspotMeta {
  name: string;
  tier: string;
  lat: number;
  lon: number;
  radius_m: number;
}

export interface DemoPreset {
  key: string;
  label: string;
  rain_mm: number;
  duration_hours: number;
  river_level_m: number;
  start_time: string;
  closed_roads: string[];
  substation_down: string[];
  deployed_pumps: DeployedPumpInput[];
}

export interface LiveStateResponse {
  app_name: string;
  model_version: string;
  data_version: string;
  offline_mode: boolean;
  contains_synthetic_data: boolean;
  synthetic_notice: string;
  bbox_wsen: [number, number, number, number];
  hotspots: Record<string, HotspotMeta>;
  excluded_future_hotspots: Array<{ name: string; lat: number; lon: number; reason: string }>;
  counts: Record<string, number>;
  attribution: string[];
  baseline_scenario_id?: string | null;
  presets: DemoPreset[];
  weather_summary: Record<string, unknown>;
  river_summary: Record<string, unknown>;
}

export interface HealthResponse {
  status: string;
  app_name: string;
  model_version: string;
  data_version: string;
  offline_mode: boolean;
  postgis_connected: boolean;
  redis_connected: boolean;
  tile_backend: string;
}

export interface FloodCellPoint {
  lon: number;
  lat: number;
  depth_m: number;
}

export interface FloodPreviewResponse {
  rain_mm: number;
  duration_hours: number;
  river_level_m: number;
  elapsed_s: number;
  mass_balance_error_m3: number;
  backwater_efficiency: number;
  hotspot_max_depths_m: Record<string, number>;
  road_snapshots_summary: Record<
    string,
    {
      roads_flooded: number;
      roads_closed: number;
      flooded_km: number;
      closed_km: number;
      max_road_depth_m: number;
    }
  >;
  peak_flood_cells: FloodCellPoint[];
  peak_flood_cell_count: number;
}

export interface LayerVisibility {
  flood: boolean;
  traffic: boolean;
  power: boolean;
  hospitals: boolean;
  schools: boolean;
  pumps: boolean;
  dengue: boolean;
}
