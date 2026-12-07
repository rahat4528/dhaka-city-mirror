import type {
  ComparisonResponse,
  HealthResponse,
  LiveStateResponse,
  ScenarioRequest,
  ScenarioResult,
} from "../types/api";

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

export async function runScenarioApi(req: ScenarioRequest): Promise<ScenarioResult> {
  const res = await fetch(`${API_BASE}/api/scenario/run`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(req),
  });
  if (!res.ok) {
    const text = await res.text();
    throw new Error(`Scenario run failed (${res.status}): ${text}`);
  }
  return (await res.json()) as ScenarioResult;
}

export async function compareScenariosApi(
  baselineId: string,
  scenarioId: string
): Promise<ComparisonResponse> {
  const params = new URLSearchParams({
    baseline_id: baselineId,
    scenario_id: scenarioId,
  });
  const res = await fetch(`${API_BASE}/api/compare?${params.toString()}`);
  if (!res.ok) throw new Error(`Comparison failed: ${res.status}`);
  return (await res.json()) as ComparisonResponse;
}
