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
  early_diversion?: boolean;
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

export interface CascadeNode {
  id: string;
  label: string;
  value: string;
  detail: string;
  severity: "normal" | "warning" | "critical";
}

export interface CascadePayload {
  primary_chain: CascadeNode[];
  power_feedback_loop: CascadeNode[];
  feedback_loop_active: boolean;
  feedback_extra_depth_cm: number;
  feedback_triggered_minute: number | null;
}

export interface WardRiskItem {
  ward_id: string;
  ward_name: string;
  zone: string;
  population: number;
  max_flood_depth_m: number;
  flooded_road_km: number;
  people_without_power: number;
  risk_score: number;
}

export interface HospitalStatusItem {
  id: string;
  name: string;
  ward: string;
  type: string;
  lat: number;
  lon: number;
  substation_id: string;
  ambulance_eta_min: number;
  reachable: boolean;
  power_loss: boolean;
  local_flood_m: number;
  stress_index: number;
}

export interface SubstationStatusItem {
  id: string;
  name: string;
  operator: string;
  ward: string;
  lat: number;
  lon: number;
  elevation_m: number;
  flood_depth_m: number;
  effective_flood_depth_m: number;
  load_mw: number;
  capacity_mw: number;
  status: "normal" | "at-risk" | "down";
  population_served: number;
  pumps_powered: string[];
  hospitals_powered: string[];
  is_synthetic: boolean;
}

export interface PumpStatusItem {
  id: string;
  name: string;
  ward: string;
  lat: number;
  lon: number;
  capacity_m3h: number;
  substation_id: string;
  powered: boolean;
  status: "active" | "stopped_no_power";
}

export interface CongestionRoadItem {
  id: string;
  name: string;
  ward: string;
  highway: string;
  status: "open" | "slow" | "flooded" | "closed";
  flood_depth_m: number;
  speed_kmh: number;
  congestion_ratio: number;
  coords: [number, number][];
}

export interface DengueWardItem {
  ward_id: string;
  ward_name: string;
  zone: string;
  lat: number;
  lon: number;
  standing_water_m: number;
  r_effective: number;
  risk_score: number;
  risk_tier: "low" | "moderate" | "high" | "critical";
  baseline_weekly_cases: number;
  projected_cases_day7: number;
  projected_cases_day14: number;
}

export interface RecommendationItem {
  id: string;
  rank: number;
  agency: string;
  category: string;
  location: string;
  title: string;
  trigger: string;
  expected_benefit: string;
  counterfactual_metrics: {
    impact_index_reduction_pct: number;
    flooded_km_reduction_pct: number;
    eta_saved_min: number;
    people_power_saved: number;
  };
  action_patch: {
    deployed_pumps?: DeployedPumpInput[];
    early_diversion?: boolean;
    closed_roads?: string[];
  } | null;
}

export interface TimelineStepItem {
  step: number;
  minute: number;
  time_label: string;
  rain_step_mm: number;
  cumulative_rain_mm: number;
  max_depth_m: number;
  hotspot_depths_m: Record<string, number>;
  roads_flooded: number;
  roads_closed: number;
  flooded_km: number;
  closed_km: number;
  substations_down: number;
  people_without_power: number;
  pumps_stopped: number;
  feedback_extra_depth_cm: number;
  flood_cells: FloodCellPoint[];
}

export interface ScenarioResult {
  scenario_id: string;
  name: string;
  model_version: string;
  data_version: string;
  traffic_engine: string;
  power_ml_engine: string;
  elapsed_s: number;
  cache_hit?: boolean;
  contains_synthetic_data: boolean;
  parameters: ScenarioRequest;
  summary: {
    impact_index: number;
    roads_flooded: number;
    roads_closed: number;
    flooded_road_km: number;
    closed_road_km: number;
    travel_time_increase_pct: number;
    avg_travel_time_min: number;
    mirpur_to_dmch_eta_min: number;
    mirpur_to_dmch_distance_km: number;
    mirpur_to_dmch_reachable: boolean;
    unreachable_hospitals: number;
    unreachable_hospital_names: string[];
    substations_down: number;
    substations_at_risk: number;
    people_without_power: number;
    pumps_stopped: number;
    feedback_extra_depth_cm: number;
    peak_step_minute: number;
    hotspot_max_depths_m: Record<string, number>;
    dengue_hotspot_wards: number;
    dengue_projected_cases_day14: number;
  };
  road_snapshots: Record<
    string,
    {
      roads_flooded: number;
      roads_closed: number;
      flooded_km: number;
      closed_km: number;
      max_road_depth_m: number;
    }
  >;
  cascade: CascadePayload;
  top_at_risk_wards: WardRiskItem[];
  all_wards: WardRiskItem[];
  hospitals: HospitalStatusItem[];
  substations: SubstationStatusItem[];
  pumps: PumpStatusItem[];
  deployed_pumps: DeployedPumpInput[];
  ambulance_route: {
    origin: string;
    destination: string;
    eta_min: number;
    distance_km: number;
    reachable: boolean;
    coords: [number, number][];
  };
  corridor_etas: Array<{ corridor: string; eta_min: number; reachable: boolean }>;
  congestion_roads: CongestionRoadItem[];
  dengue: {
    lag_window_days: [number, number];
    temperature_c: number;
    hotspot_ward_count: number;
    hotspot_ward_ids: string[];
    total_projected_cases_day14: number;
    wards: DengueWardItem[];
    is_synthetic: boolean;
  };
  timeline: TimelineStepItem[];
  recommendations: RecommendationItem[];
}

export interface ComparisonMetric {
  metric: string;
  label: string;
  unit: string;
  baseline_value: number;
  scenario_value: number;
  delta: number;
  pct_change: number;
  direction: "improved" | "deteriorated" | "unchanged";
}

export interface ComparisonResponse {
  baseline_id: string;
  baseline_name: string;
  scenario_id: string;
  scenario_name: string;
  impact_index_change_pct: number;
  metrics: ComparisonMetric[];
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

export type MapToolMode = "inspect" | "close_road" | "deploy_pump";
