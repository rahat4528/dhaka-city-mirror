import React from "react";
import {
  Ban,
  CloudRain,
  Compass,
  Droplets,
  Eye,
  Layers,
  PowerOff,
  RotateCcw,
  Trash2,
  Waves,
  Wrench,
} from "lucide-react";
import type {
  DeployedPumpInput,
  LayerVisibility,
  MapToolMode,
  SubstationStatusItem,
} from "../types/api";

interface ControlPanelProps {
  rainMm: number;
  durationHours: number;
  riverLevelM: number;
  earlyDiversion: boolean;
  closedRoads: string[];
  substationDown: string[];
  deployedPumps: DeployedPumpInput[];
  substations: SubstationStatusItem[];
  visibility: LayerVisibility;
  toolMode: MapToolMode;
  activeStepIdx: number;
  onChangeRain: (v: number) => void;
  onChangeDuration: (v: number) => void;
  onChangeRiver: (v: number) => void;
  onToggleEarlyDiversion: () => void;
  onClearClosedRoads: () => void;
  onRemoveClosedRoad: (id: string) => void;
  onToggleSubstationDown: (id: string) => void;
  onRemoveDeployedPump: (idx: number) => void;
  onClearDeployedPumps: () => void;
  onToggleLayer: (key: keyof LayerVisibility) => void;
  onChangeToolMode: (mode: MapToolMode) => void;
  onJumpToHorizonMinute: (minute: number) => void;
  onResetBaseline: () => void;
}

const HORIZON_BUTTONS = [
  { label: "Now", minute: 10 },
  { label: "+1h", minute: 60 },
  { label: "+3h", minute: 180 },
  { label: "+6h", minute: 360 },
];

export const ControlPanel: React.FC<ControlPanelProps> = ({
  rainMm,
  durationHours,
  riverLevelM,
  earlyDiversion,
  closedRoads,
  substationDown,
  deployedPumps,
  substations,
  visibility,
  toolMode,
  activeStepIdx,
  onChangeRain,
  onChangeDuration,
  onChangeRiver,
  onToggleEarlyDiversion,
  onClearClosedRoads,
  onRemoveClosedRoad,
  onToggleSubstationDown,
  onRemoveDeployedPump,
  onClearDeployedPumps,
  onToggleLayer,
  onChangeToolMode,
  onJumpToHorizonMinute,
  onResetBaseline,
}) => {
  const activeMinute = (activeStepIdx + 1) * 10;
  const backwaterPct = Math.round(
    Math.max(0.15, Math.min(1.0, 1.0 - ((riverLevelM - 4.2) / 3.0) * 0.85)) * 100
  );

  return (
    <aside className="w-72 shrink-0 border-r border-slate-800/90 bg-[#090f1d] flex flex-col overflow-hidden select-none">
      <div className="px-3 py-2 border-b border-slate-800/90 flex items-center justify-between">
        <span className="text-[11px] font-bold uppercase tracking-wider text-sky-400">
          What-If Scenario Controls
        </span>
        <button
          onClick={onResetBaseline}
          className="flex items-center gap-1 text-[10px] text-slate-400 hover:text-sky-300 px-1.5 py-0.5 rounded border border-slate-800 hover:border-sky-700"
          title="Reset to 6 PM Dry Baseline"
        >
          <RotateCcw className="w-3 h-3" />
          Reset
        </button>
      </div>

      <div className="flex-1 overflow-y-auto p-3 space-y-3.5">
        {/* Rainfall & Storm Controls */}
        <section className="p-2.5 rounded-md bg-[#0f1829] border border-slate-800/90 space-y-2.5">
          <div className="flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-wide text-slate-300">
            <CloudRain className="w-3.5 h-3.5 text-sky-400" />
            <span>Storm &amp; River Forcing</span>
            <span className="ml-auto text-[9px] text-amber-300/90 font-mono">SYNTHETIC</span>
          </div>

          {/* Rainfall Slider 0-200mm */}
          <div className="space-y-1">
            <div className="flex justify-between text-xs">
              <span className="text-slate-300">Rainfall Volume</span>
              <span className="font-mono font-bold text-sky-300">{rainMm} mm</span>
            </div>
            <input
              type="range"
              min={0}
              max={200}
              step={5}
              value={rainMm}
              onChange={(e) => onChangeRain(Number(e.target.value))}
              className="w-full accent-sky-400 h-1.5 cursor-pointer"
            />
            <div className="flex justify-between text-[10px] font-mono text-slate-500">
              <span>0mm</span>
              <span>50mm</span>
              <span className="text-sky-400">100mm</span>
              <span>150mm</span>
              <span>200mm</span>
            </div>
          </div>

          {/* Duration Slider 1-6 hours */}
          <div className="space-y-1 pt-1 border-t border-slate-800/70">
            <div className="flex justify-between text-xs">
              <span className="text-slate-300">Storm Duration</span>
              <span className="font-mono font-bold text-sky-300">{durationHours} h</span>
            </div>
            <input
              type="range"
              min={1}
              max={6}
              step={1}
              value={durationHours}
              onChange={(e) => onChangeDuration(Number(e.target.value))}
              className="w-full accent-sky-400 h-1.5 cursor-pointer"
            />
          </div>

          {/* River Level (Buriganga / Turag) */}
          <div className="space-y-1 pt-1 border-t border-slate-800/70">
            <div className="flex justify-between text-xs">
              <span className="text-slate-300 flex items-center gap-1">
                <Waves className="w-3 h-3 text-cyan-400" />
                Buriganga / Turag
              </span>
              <span
                className={`font-mono font-bold ${
                  riverLevelM >= 6.0 ? "text-rose-400" : "text-cyan-300"
                }`}
              >
                {riverLevelM.toFixed(1)}m PWD
              </span>
            </div>
            <input
              type="range"
              min={3.5}
              max={7.5}
              step={0.1}
              value={riverLevelM}
              onChange={(e) => onChangeRiver(Number(e.target.value))}
              className="w-full accent-cyan-400 h-1.5 cursor-pointer"
            />
            <div className="flex justify-between text-[10px] font-mono text-slate-400">
              <span>Danger: 6.0m</span>
              <span>Outfall eff: {backwaterPct}%</span>
            </div>
          </div>

          {/* Time Selector (Now, +1h, +3h, +6h) */}
          <div className="pt-1 border-t border-slate-800/70">
            <div className="text-[10px] uppercase tracking-wide text-slate-400 mb-1.5">
              Time Horizon Jump
            </div>
            <div className="grid grid-cols-4 gap-1">
              {HORIZON_BUTTONS.map((btn) => {
                const isActive = Math.abs(activeMinute - btn.minute) <= 10;
                return (
                  <button
                    key={btn.label}
                    onClick={() => onJumpToHorizonMinute(btn.minute)}
                    className={`py-1 rounded text-[11px] font-mono border transition-colors ${
                      isActive
                        ? "bg-sky-500/25 border-sky-400 text-sky-200 font-bold"
                        : "bg-slate-900 border-slate-800 text-slate-400 hover:text-slate-100"
                    }`}
                  >
                    {btn.label}
                  </button>
                );
              })}
            </div>
          </div>
        </section>

        {/* Interactive Map Intervention Tools */}
        <section className="p-2.5 rounded-md bg-[#0f1829] border border-slate-800/90 space-y-2">
          <div className="flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-wide text-slate-300">
            <Wrench className="w-3.5 h-3.5 text-emerald-400" />
            <span>Map Intervention Tools</span>
          </div>

          <div className="grid grid-cols-3 gap-1">
            <button
              onClick={() => onChangeToolMode("inspect")}
              className={`flex flex-col items-center py-1.5 rounded border text-[10px] gap-0.5 transition-colors ${
                toolMode === "inspect"
                  ? "bg-sky-500/20 border-sky-400 text-sky-200"
                  : "bg-slate-900 border-slate-800 text-slate-400 hover:text-slate-200"
              }`}
            >
              <Compass className="w-3.5 h-3.5" />
              <span>Inspect</span>
            </button>
            <button
              onClick={() => onChangeToolMode("close_road")}
              className={`flex flex-col items-center py-1.5 rounded border text-[10px] gap-0.5 transition-colors ${
                toolMode === "close_road"
                  ? "bg-rose-500/25 border-rose-400 text-rose-200"
                  : "bg-slate-900 border-slate-800 text-slate-400 hover:text-slate-200"
              }`}
            >
              <Ban className="w-3.5 h-3.5" />
              <span>Close Road</span>
            </button>
            <button
              onClick={() => onChangeToolMode("deploy_pump")}
              className={`flex flex-col items-center py-1.5 rounded border text-[10px] gap-0.5 transition-colors ${
                toolMode === "deploy_pump"
                  ? "bg-cyan-500/25 border-cyan-400 text-cyan-200"
                  : "bg-slate-900 border-slate-800 text-slate-400 hover:text-slate-200"
              }`}
            >
              <Droplets className="w-3.5 h-3.5" />
              <span>Add Pump</span>
            </button>
          </div>

          {toolMode === "close_road" && (
            <div className="text-[10px] text-rose-300 bg-rose-950/40 border border-rose-800/60 rounded px-2 py-1">
              Click any road segment on the map to toggle closure.
            </div>
          )}
          {toolMode === "deploy_pump" && (
            <div className="text-[10px] text-cyan-300 bg-cyan-950/40 border border-cyan-800/60 rounded px-2 py-1">
              Click anywhere on the map to deploy a 3,600 m³/h mobile WASA pump.
            </div>
          )}

          {/* Early Traffic Diversion Toggle */}
          <label className="flex items-center justify-between text-xs px-2 py-1.5 rounded bg-slate-900/90 border border-slate-800 cursor-pointer hover:border-emerald-700">
            <div>
              <div className="text-slate-200 font-medium text-[11px]">Early Traffic Diversion</div>
              <div className="text-[10px] text-slate-400">Pre-close choke roads + emergency lane</div>
            </div>
            <input
              type="checkbox"
              checked={earlyDiversion}
              onChange={onToggleEarlyDiversion}
              className="accent-emerald-400 w-3.5 h-3.5"
            />
          </label>

          {/* Closed Roads List */}
          {closedRoads.length > 0 && (
            <div className="pt-1 border-t border-slate-800/70 space-y-1">
              <div className="flex items-center justify-between text-[10px]">
                <span className="text-rose-300 font-semibold">
                  Closed Roads ({closedRoads.length})
                </span>
                <button
                  onClick={onClearClosedRoads}
                  className="text-slate-400 hover:text-rose-300"
                >
                  Clear all
                </button>
              </div>
              <div className="flex flex-wrap gap-1">
                {closedRoads.map((rid) => (
                  <button
                    key={rid}
                    onClick={() => onRemoveClosedRoad(rid)}
                    className="px-1.5 py-0.5 rounded bg-rose-950/70 border border-rose-700/70 text-[10px] font-mono text-rose-200 hover:bg-rose-900"
                  >
                    {rid} ×
                  </button>
                ))}
              </div>
            </div>
          )}

          {/* Deployed Mobile Pumps List */}
          {deployedPumps.length > 0 && (
            <div className="pt-1 border-t border-slate-800/70 space-y-1">
              <div className="flex items-center justify-between text-[10px]">
                <span className="text-cyan-300 font-semibold">
                  Deployed Pumps ({deployedPumps.length})
                </span>
                <button
                  onClick={onClearDeployedPumps}
                  className="text-slate-400 hover:text-cyan-300"
                >
                  Clear all
                </button>
              </div>
              <div className="space-y-1">
                {deployedPumps.map((p, idx) => (
                  <div
                    key={`${p.lat}-${p.lon}-${idx}`}
                    className="flex items-center justify-between text-[10px] bg-cyan-950/40 border border-cyan-800/60 rounded px-2 py-1"
                  >
                    <span className="truncate text-cyan-200">
                      {p.label || `Pump #${idx + 1}`} ({Math.round(p.capacity_m3h)} m³/h)
                    </span>
                    <button
                      onClick={() => onRemoveDeployedPump(idx)}
                      className="text-slate-400 hover:text-rose-300 ml-1"
                    >
                      <Trash2 className="w-3 h-3" />
                    </button>
                  </div>
                ))}
              </div>
            </div>
          )}
        </section>

        {/* Substation Failure Toggles */}
        <section className="p-2.5 rounded-md bg-[#0f1829] border border-slate-800/90 space-y-1.5">
          <div className="flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-wide text-slate-300">
            <PowerOff className="w-3.5 h-3.5 text-amber-400" />
            <span>Substation Fault Toggles</span>
          </div>
          <div className="space-y-1 max-h-44 overflow-y-auto pr-0.5">
            {substations.slice(0, 7).map((sub) => {
              const forcedOff = substationDown.includes(sub.id);
              const isDown = sub.status === "down" || forcedOff;
              const isRisk = sub.status === "at-risk";
              return (
                <button
                  key={sub.id}
                  onClick={() => onToggleSubstationDown(sub.id)}
                  className={`w-full text-left px-2 py-1.5 rounded border text-[11px] transition-colors flex items-center justify-between gap-1 ${
                    isDown
                      ? "bg-rose-950/60 border-rose-600/80 text-rose-100"
                      : isRisk
                        ? "bg-amber-950/40 border-amber-600/70 text-amber-100"
                        : "bg-slate-900/80 border-slate-800 text-slate-300 hover:border-slate-600"
                  }`}
                >
                  <div className="min-w-0">
                    <div className="truncate font-medium text-[11px]">{sub.name}</div>
                    <div className="text-[10px] font-mono opacity-75">
                      {sub.load_mw.toFixed(1)}MW · {sub.flood_depth_m.toFixed(2)}m ·{" "}
                      {(sub.population_served / 1000).toFixed(0)}k ppl
                    </div>
                  </div>
                  <span
                    className={`px-1.5 py-0.5 rounded text-[9px] font-mono uppercase shrink-0 ${
                      isDown
                        ? "bg-rose-600 text-white"
                        : isRisk
                          ? "bg-amber-500 text-slate-950"
                          : "bg-emerald-900/80 text-emerald-300"
                    }`}
                  >
                    {forcedOff ? "FORCED" : sub.status}
                  </span>
                </button>
              );
            })}
          </div>
        </section>

        {/* Map Layer Toggles */}
        <section className="p-2.5 rounded-md bg-[#0f1829] border border-slate-800/90 space-y-1.5">
          <div className="flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-wide text-slate-300">
            <Layers className="w-3.5 h-3.5 text-indigo-400" />
            <span>Map Layers</span>
          </div>
          <div className="grid grid-cols-2 gap-1.5">
            {(
              [
                ["flood", "Flood Grid", "text-sky-300"],
                ["traffic", "Traffic / Amb.", "text-orange-300"],
                ["power", "Substations", "text-amber-300"],
                ["hospitals", "Hospitals", "text-emerald-300"],
                ["dengue", "Dengue 7-14d", "text-fuchsia-300"],
                ["pumps", "WASA Pumps", "text-cyan-300"],
              ] as const
            ).map(([key, label, colorCls]) => (
              <button
                key={key}
                onClick={() => onToggleLayer(key)}
                className={`flex items-center justify-between px-2 py-1.5 rounded border text-[11px] transition-colors ${
                  visibility[key]
                    ? "bg-slate-800/90 border-slate-600 text-white"
                    : "bg-slate-950/60 border-slate-800/80 text-slate-500"
                }`}
              >
                <span className={visibility[key] ? colorCls : ""}>{label}</span>
                <Eye className={`w-3 h-3 ${visibility[key] ? "opacity-90" : "opacity-25"}`} />
              </button>
            ))}
          </div>
        </section>
      </div>
    </aside>
  );
};
