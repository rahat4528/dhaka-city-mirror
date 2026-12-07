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

export interface LayerVisibility {
  flood: boolean;
  traffic: boolean;
  power: boolean;
  hospitals: boolean;
  schools: boolean;
  pumps: boolean;
  dengue: boolean;
}
