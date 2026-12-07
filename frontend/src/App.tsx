import React, { useEffect, useState } from "react";
import { fetchHealth, fetchLiveState, runFloodPreview } from "./api/client";
import { FooterAttribution } from "./components/FooterAttribution";
import { MapCanvas } from "./components/MapCanvas";
import type {
  FloodPreviewResponse,
  HealthResponse,
  LayerVisibility,
  LiveStateResponse,
} from "./types/api";

export const App: React.FC = () => {
  const [liveState, setLiveState] = useState<LiveStateResponse | null>(null);
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [floodPreview, setFloodPreview] = useState<FloodPreviewResponse | null>(null);
  const [rainMm, setRainMm] = useState<number>(100);
  const [mapLoadMs, setMapLoadMs] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [visibility, setVisibility] = useState<LayerVisibility>({
    flood: true,
    traffic: true,
    power: true,
    hospitals: true,
    schools: true,
    pumps: true,
    dengue: false,
  });

  useEffect(() => {
    Promise.all([fetchLiveState(), fetchHealth()])
      .then(([state, h]) => {
        setLiveState(state);
        setHealth(h);
      })
      .catch((err: Error) => setError(err.message));
  }, []);

  useEffect(() => {
    const timer = window.setTimeout(() => {
      runFloodPreview(rainMm, 3.0, rainMm >= 100 ? 5.8 : 4.2)
        .then(setFloodPreview)
        .catch(() => {});
    }, 180);
    return () => window.clearTimeout(timer);
  }, [rainMm]);

  const toggleLayer = (key: keyof LayerVisibility) =>
    setVisibility((prev) => ({ ...prev, [key]: !prev[key] }));

  return (
    <div className="h-screen w-screen flex flex-col bg-[#060a12] text-slate-100 overflow-hidden">
      <header className="h-12 shrink-0 border-b border-slate-800 bg-[#080e1a] px-4 flex items-center justify-between">
        <div className="flex items-center gap-3">
          <div className="w-2.5 h-2.5 rounded-full bg-sky-400 shadow-[0_0_10px_#38bdf8]" />
          <span className="font-bold tracking-wide text-sm uppercase text-slate-100">
            Dhaka City Mirror
          </span>
          <span className="text-xs text-slate-400 hidden sm:inline">
            Mirpur – Dhanmondi – DMCH Digital Twin
          </span>
        </div>
        <div className="flex items-center gap-2 text-xs font-mono">
          {mapLoadMs !== null && (
            <span className="px-2 py-0.5 rounded bg-slate-900 border border-slate-700 text-emerald-300">
              MAP LOAD: {mapLoadMs}ms
            </span>
          )}
          <span className="px-2 py-0.5 rounded bg-amber-950/90 border border-amber-600/70 text-amber-200 font-semibold">
            Simulated / Synthetic Data
          </span>
        </div>
      </header>

      <div className="flex-1 flex relative overflow-hidden">
        <aside className="w-64 shrink-0 border-r border-slate-800 bg-[#0b1220] p-3 flex flex-col gap-3 overflow-y-auto">
          <div className="text-xs font-semibold uppercase tracking-wider text-sky-400">
            Flood Preview &amp; Layers (Stage 2)
          </div>
          <div className="p-2.5 rounded bg-[#111b2e] border border-slate-800 space-y-1.5">
            <div className="flex justify-between text-xs">
              <span className="text-slate-300">Rainfall (3h)</span>
              <span className="font-mono text-sky-300">{rainMm} mm</span>
            </div>
            <input
              type="range"
              min={0}
              max={200}
              step={10}
              value={rainMm}
              onChange={(e) => setRainMm(Number(e.target.value))}
              className="w-full accent-sky-400"
            />
            {floodPreview && (
              <div className="pt-1 border-t border-slate-800 space-y-0.5 text-[11px] font-mono">
                <div className="flex justify-between">
                  <span className="text-slate-400">Mirpur-10 max</span>
                  <span className="text-sky-300">
                    {floodPreview.hotspot_max_depths_m.mirpur_10?.toFixed(2)}m
                  </span>
                </div>
                <div className="flex justify-between">
                  <span className="text-slate-400">Dhanmondi 27 max</span>
                  <span className="text-sky-300">
                    {floodPreview.hotspot_max_depths_m.dhanmondi_27?.toFixed(2)}m
                  </span>
                </div>
                <div className="flex justify-between">
                  <span className="text-slate-400">Flood runtime</span>
                  <span className="text-emerald-300">
                    {(floodPreview.elapsed_s * 1000).toFixed(0)}ms
                  </span>
                </div>
              </div>
            )}
          </div>
          {(["flood", "hospitals", "power", "pumps", "schools"] as const).map((layer) => (
            <label
              key={layer}
              className="flex items-center justify-between text-xs px-2.5 py-2 rounded bg-[#111b2e] border border-slate-800 cursor-pointer hover:border-sky-700"
            >
              <span className="capitalize text-slate-200">{layer}</span>
              <input
                type="checkbox"
                checked={visibility[layer]}
                onChange={() => toggleLayer(layer)}
                className="accent-sky-400"
              />
            </label>
          ))}
          {liveState && (
            <div className="mt-2 p-2.5 rounded bg-[#0f172a] border border-slate-800 text-xs space-y-1">
              <div className="text-slate-400 uppercase text-[10px] font-semibold">
                Loaded Pilot Entities
              </div>
              {Object.entries(liveState.counts).map(([k, v]) => (
                <div key={k} className="flex justify-between font-mono text-[11px]">
                  <span className="text-slate-400 capitalize">{k}</span>
                  <span className="text-sky-300">{v.toLocaleString()}</span>
                </div>
              ))}
            </div>
          )}
        </aside>

        <main className="flex-1 relative">
          {error && (
            <div className="absolute inset-0 z-20 flex items-center justify-center bg-slate-950/90 text-rose-300 text-sm p-6">
              API Error: {error}
            </div>
          )}
          {liveState && (
            <MapCanvas
              bbox={liveState.bbox_wsen}
              hotspots={liveState.hotspots}
              visibility={visibility}
              floodCells={floodPreview?.peak_flood_cells ?? []}
              onMapReady={setMapLoadMs}
            />
          )}
        </main>
      </div>

      <FooterAttribution
        tileBackend={health?.tile_backend || "local_seed_mvt"}
        offlineMode={liveState?.offline_mode ?? true}
      />
    </div>
  );
};

export default App;
