import React from "react";
import { Activity, Clock, Cpu, GitCompare, ShieldAlert, Sparkles } from "lucide-react";

interface TopBarProps {
  currentSimTime: string;
  trafficEngine: string;
  powerEngine: string;
  isLoading: boolean;
  lastRunMs: number | null;
  cacheHit?: boolean;
  compareOpen: boolean;
  onToggleCompare: () => void;
  onApplyPreset: (presetKey: string) => void;
  activePresetKey: string | null;
  showClosingBanner: boolean;
  onToggleClosingBanner: () => void;
}

const QUICK_PRESETS = [
  { key: "baseline", label: "Baseline 6PM" },
  { key: "rain_50mm", label: "50mm / 3h" },
  { key: "rain_100mm", label: "100mm Demo" },
  { key: "rain_150mm", label: "150mm Deluge" },
  { key: "mitigated_100mm", label: "6h Early Action" },
];

export const TopBar: React.FC<TopBarProps> = ({
  currentSimTime,
  trafficEngine,
  powerEngine,
  isLoading,
  lastRunMs,
  cacheHit,
  compareOpen,
  onToggleCompare,
  onApplyPreset,
  activePresetKey,
  showClosingBanner,
  onToggleClosingBanner,
}) => {
  return (
    <header className="h-12 shrink-0 border-b border-slate-800/90 bg-[#070d18] px-3 flex items-center justify-between gap-2 select-none">
      {/* Left: Brand & Pilot Scope */}
      <div className="flex items-center gap-2.5 min-w-0">
        <div className="relative flex h-3 w-3 shrink-0">
          <span className="animate-ping absolute inline-flex h-full w-full rounded-full bg-sky-400 opacity-60" />
          <span className="relative inline-flex rounded-full h-3 w-3 bg-sky-500 shadow-[0_0_10px_#38bdf8]" />
        </div>
        <div className="flex flex-col leading-tight truncate">
          <span className="font-bold tracking-wider text-xs sm:text-sm uppercase text-slate-100">
            Dhaka City Mirror
          </span>
          <span className="text-[10px] text-slate-400 tracking-wide truncate hidden xl:block">
            MIRPUR · DHANMONDI · DMCH DIGITAL TWIN
          </span>
        </div>

        {/* Quick Demo Presets */}
        <div className="hidden lg:flex items-center gap-1 ml-3 pl-3 border-l border-slate-800">
          {QUICK_PRESETS.map((p) => {
            const active = activePresetKey === p.key;
            const isMit = p.key === "mitigated_100mm";
            return (
              <button
                key={p.key}
                onClick={() => onApplyPreset(p.key)}
                className={`px-2 py-1 rounded text-[11px] font-medium transition-colors border ${
                  active
                    ? isMit
                      ? "bg-emerald-500/20 border-emerald-500 text-emerald-200"
                      : "bg-sky-500/20 border-sky-400 text-sky-200"
                    : "bg-slate-900/70 border-slate-800 text-slate-300 hover:border-slate-600 hover:text-white"
                }`}
              >
                {p.label}
              </button>
            );
          })}
        </div>
      </div>

      {/* Right: Sim Clock, Engine Indicator, Compare Toggle & Permanent Synthetic Badge */}
      <div className="flex items-center gap-2 shrink-0 font-mono text-[11px]">
        <div
          className="hidden md:flex items-center gap-1.5 px-2 py-1 rounded bg-slate-900/90 border border-slate-700/80 text-sky-300"
          title="Simulated Dhaka local time (Asia/Dhaka)"
        >
          <Clock className="w-3.5 h-3.5 text-sky-400" />
          <span>{currentSimTime} BST</span>
        </div>

        <div
          className="hidden xl:flex items-center gap-1.5 px-2 py-1 rounded bg-slate-900/90 border border-slate-700/80 text-slate-300"
          title={`Traffic: ${trafficEngine} | Power ML: ${powerEngine}`}
        >
          <Cpu className="w-3.5 h-3.5 text-indigo-400" />
          <span className="max-w-[200px] truncate">{trafficEngine}</span>
          {lastRunMs !== null && (
            <span className="text-emerald-400">
              {cacheHit ? "CACHED" : `${lastRunMs}ms`}
            </span>
          )}
        </div>

        {isLoading && (
          <div className="flex items-center gap-1 px-2 py-1 rounded bg-sky-950 border border-sky-600/70 text-sky-200">
            <Activity className="w-3.5 h-3.5 animate-spin" />
            <span>SIMULATING</span>
          </div>
        )}

        <button
          onClick={onToggleCompare}
          className={`flex items-center gap-1.5 px-2.5 py-1 rounded border text-[11px] font-sans font-semibold transition-colors ${
            compareOpen
              ? "bg-indigo-500/25 border-indigo-400 text-indigo-100"
              : "bg-slate-900 border-slate-700 text-slate-200 hover:border-indigo-500"
          }`}
        >
          <GitCompare className="w-3.5 h-3.5" />
          <span>Compare</span>
        </button>

        <button
          onClick={onToggleClosingBanner}
          title="Toggle Judge Demo Closing Statement"
          className={`p-1.5 rounded border transition-colors ${
            showClosingBanner
              ? "bg-emerald-500/20 border-emerald-400 text-emerald-200"
              : "bg-slate-900 border-slate-700 text-slate-400 hover:text-emerald-300"
          }`}
        >
          <Sparkles className="w-3.5 h-3.5" />
        </button>

        {/* Permanent Non-Negotiable Rule R2 Badge */}
        <div
          className="flex items-center gap-1 px-2 py-1 rounded bg-amber-950/90 border border-amber-500/70 text-amber-200 font-sans font-semibold text-[11px]"
          title="Real OSM, Copernicus 30m DEM, and Open-Meteo combined with seeded synthetic river, traffic, power, drain, feeder, and dengue models"
        >
          <ShieldAlert className="w-3.5 h-3.5 text-amber-400 shrink-0" />
          <span className="whitespace-nowrap">Simulated / Synthetic Data</span>
        </div>
      </div>
    </header>
  );
};
