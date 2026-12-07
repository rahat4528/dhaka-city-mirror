import type { HealthResponse, LiveStateResponse } from "../types/api";

const RAW_BASE = (import.meta.env.VITE_API_BASE_URL as string | undefined) || "";
export const API_BASE = RAW_BASE.replace(/\/$/, "");

export function tileUrlTemplate(layer: string): string {
  const origin = API_BASE || window.location.origin;
  return `${origin}/api/tiles/${layer}/{z}/{x}/{y}.pbf`;
}

export async function fetchHealth(): Promise<HealthResponse> {
  const res = await fetch(`${API_BASE}/health`);
  if (!res.ok) throw new Error(`Health check failed: ${res.status}`);
  return (await res.json()) as HealthResponse;
}

export async function fetchLiveState(): Promise<LiveStateResponse> {
  const res = await fetch(`${API_BASE}/api/state/live`);
  if (!res.ok) throw new Error(`Failed loading live state: ${res.status}`);
  return (await res.json()) as LiveStateResponse;
}

export interface GeoFeatureCollection {
  type: "FeatureCollection";
  features: Array<{
    type: "Feature";
    properties: Record<string, unknown>;
    geometry: {
      type: string;
      coordinates: unknown;
    };
  }>;
}

export async function fetchGeoLayer(layer: string): Promise<GeoFeatureCollection> {
  const res = await fetch(`${API_BASE}/api/geo/${layer}`);
  if (!res.ok) throw new Error(`Failed loading geo layer ${layer}: ${res.status}`);
  return (await res.json()) as GeoFeatureCollection;
}
