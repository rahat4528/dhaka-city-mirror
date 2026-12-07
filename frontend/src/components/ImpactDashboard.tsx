import React from "react";
import {
  AlertTriangle,
  Ambulance,
  Bug,
  CheckCircle2,
  Droplets,
  Hospital,
  Play,
  Route,
  ZapOff,
} from "lucide-react";
import type { RecommendationItem, ScenarioResult } from "../types/api";

interface ImpactDashboardProps {
  scenario: ScenarioResult | null;
  onApplyRecommendation: (rec: RecommendationItem) => void;
}

function impactTone(index: number): { bar: string; text: string; badge: string } {
  if (index >= 60)
    return { bar: "bg-rose-500", text: "text-rose-400", badge: "CRITICAL EMERGENCY" };
  if (index >= 30)
    return { bar: "bg-amber-400", text: "text-amber-300", badge: "ELEVATED ALERT" };
  if (index > 2)
    return { bar: "bg-sky-400", text: "text-sky-300", badge: "MODERATE WATCH" };
  return { bar: "bg-emerald-400", text: "text-emerald-300", badge: "NOMINAL BASELINE" };
}

export const ImpactDashboard: React.FC<ImpactDashboardProps> = ({
  scenario,
  onApplyRecommendation,
}) => {
  if (!scenario) {
    return (
      <aside className="w-[340px] shrink-0 border-l border-slate-800/90 bg-[#090f1d] p-4 text-xs text-slate-400">
        Loading Dhaka City Mirror telemetry...
      </aside>
    );
  }

  const s = scenario.summary;
  const tone = impactTone(s.impact_index);

  return (
    <aside className="w-[340px] shrink-0 border-l border-slate-800/90 bg-[#090f1d] flex flex-col overflow-hidden">
      {/* Header + Combined Impact Index */}
      <div className="px-3 py-2.5 border-b border-slate-800/90 bg-[#0b1325]">
        <div className="flex items-center justify-between">
          <span className="text-[11px] font-bold uppercase tracking-wider text-sky-400">
            Live Impact Telemetry
          </span>
          <span className="text-[10px] font-mono text-amber-300/90">
            Simulated / Synthetic Data
          </span>
        </div>

        <div className="mt-2 p-2.5 rounded bg-[#0f1a30] border border-slate-700/80">
          <div className="flex items-baseline justify-between">
            <div>
              <div className="text-[10px] uppercase tracking-wider text-slate-400">
                Combined Impact Index
              </div>
              <div className={`text-[10px] font-mono font-bold mt-0.5 ${tone.text}`}>
                {tone.badge}
              </div>
            </div>
            <div className={`text-2xl font-mono font-bold ${tone.text}`}>
              {s.impact_index.toFixed(1)}
              <span className="text-xs text-slate-500 font-normal"> /100</span>
            </div>
          </div>
          <div className="mt-2 h-1.5 w-full bg-slate-900 rounded-full overflow-hidden">
            <div
              className={`h-full transition-all duration-300 ${tone.bar}`}
              style={{ width: `${Math.min(100, Math.max(2, s.impact_index))}%` }}
            />
          </div>
        </div>
      </div>

      {/* Scrollable KPIs, Top 5 Wards, Dengue & Counterfactual Recommendations */}
      <div className="flex-1 overflow-y-auto p-3 space-y-3">
        {/* 6 Primary KPI Cards */}
        <div className="grid grid-cols-2 gap-2">
          <div className="p-2 rounded bg-[#0f1829] border border-slate-800">
            <div className="flex items-center justify-between text-[10px] text-slate-400">
              <span>Roads Flooded</span>
              <Route className="w-3.5 h-3.5 text-sky-400" />
            </div>
            <div className="text-base font-mono font-bold text-slate-100 mt-0.5">
              {s.flooded_road_km.toFixed(1)} <span className="text-[11px] text-slate-400">km</span>
            </div>
            <div className="text-[10px] font-mono text-rose-300">
              {s.closed_road_km.toFixed(1)} km closed ({s.roads_flooded} segs)
            </div>
          </div>

          <div className="p-2 rounded bg-[#0f1829] border border-slate-800">
            <div className="flex items-center justify-between text-[10px] text-slate-400">
              <span>Avg Travel Time</span>
              <AlertTriangle className="w-3.5 h-3.5 text-orange-400" />
            </div>
            <div className="text-base font-mono font-bold text-orange-300 mt-0.5">
              +{s.travel_time_increase_pct.toFixed(0)}%
            </div>
            <div className="text-[10px] font-mono text-slate-400">
              Avg corridor: {s.avg_travel_time_min.toFixed(0)} min
            </div>
          </div>

          <div className="p-2 rounded bg-[#0f1829] border border-slate-800">
            <div className="flex items-center justify-between text-[10px] text-slate-400">
              <span>Mirpur → DMCH</span>
              <Ambulance className="w-3.5 h-3.5 text-rose-400" />
            </div>
            <div
              className={`text-base font-mono font-bold mt-0.5 ${
                s.mirpur_to_dmch_eta_min >= 60 ? "text-rose-400" : "text-emerald-300"
              }`}
            >
              {s.mirpur_to_dmch_eta_min.toFixed(0)}{" "}
              <span className="text-[11px] font-normal">min</span>
            </div>
            <div className="text-[10px] font-mono text-slate-400">
              {s.mirpur_to_dmch_distance_km.toFixed(1)} km emergency path
            </div>
          </div>

          <div className="p-2 rounded bg-[#0f1829] border border-slate-800">
            <div className="flex items-center justify-between text-[10px] text-slate-400">
              <span>Unreachable Hosp.</span>
              <Hospital className="w-3.5 h-3.5 text-emerald-400" />
            </div>
            <div
              className={`text-base font-mono font-bold mt-0.5 ${
                s.unreachable_hospitals > 0 ? "text-rose-400" : "text-emerald-300"
              }`}
            >
              {s.unreachable_hospitals}{" "}
              <span className="text-[11px] text-slate-400 font-normal">
                / {scenario.hospitals.length}
              </span>
            </div>
            <div className="text-[10px] text-slate-400 truncate">
              {s.unreachable_hospital_names[0] || "All hospitals reachable"}
            </div>
          </div>

          <div className="p-2 rounded bg-[#0f1829] border border-slate-800">
            <div className="flex items-center justify-between text-[10px] text-slate-400">
              <span>People No Power</span>
              <ZapOff className="w-3.5 h-3.5 text-amber-400" />
            </div>
            <div
              className={`text-base font-mono font-bold mt-0.5 ${
                s.people_without_power > 0 ? "text-amber-300" : "text-emerald-300"
              }`}
            >
              {s.people_without_power.toLocaleString()}
            </div>
            <div className="text-[10px] font-mono text-slate-400">
              {s.substations_down} sub down · {s.substations_at_risk} at-risk
            </div>
          </div>

          <div className="p-2 rounded bg-[#0f1829] border border-slate-800">
            <div className="flex items-center justify-between text-[10px] text-slate-400">
              <span>WASA Pumps Off</span>
              <Droplets className="w-3.5 h-3.5 text-cyan-400" />
            </div>
            <div
              className={`text-base font-mono font-bold mt-0.5 ${
                s.pumps_stopped > 0 ? "text-rose-400" : "text-cyan-300"
              }`}
            >
              {s.pumps_stopped}{" "}
              <span className="text-[11px] text-slate-400 font-normal">
                / {scenario.pumps.length}
              </span>
            </div>
            <div className="text-[10px] font-mono text-slate-400">
              Feedback: +{s.feedback_extra_depth_cm.toFixed(1)} cm
            </div>
          </div>
        </div>

        {/* Road Depth Snapshots (+30m, +60m, +120m) */}
        <section className="p-2.5 rounded bg-[#0f1829] border border-slate-800">
          <div className="text-[10px] font-bold uppercase tracking-wider text-slate-400 mb-1.5">
            Road Flooding Progression (+30 / +60 / +120 min)
          </div>
          <div className="grid grid-cols-3 gap-1.5 text-center font-mono">
            {(["+30m", "+60m", "+120m"] as const).map((snapKey) => {
              const snap = scenario.road_snapshots[snapKey];
              return (
                <div key={snapKey} className="p-1.5 rounded bg-slate-900/90 border border-slate-800">
                  <div className="text-[10px] text-sky-400">{snapKey}</div>
                  <div className="text-xs font-bold text-slate-100">
                    {snap ? `${snap.flooded_km.toFixed(1)}km` : "0.0km"}
                  </div>
                  <div className="text-[9px] text-slate-400">
                    {snap ? `${snap.roads_closed} closed` : "0 closed"}
                  </div>
                </div>
              );
            })}
          </div>
        </section>

        {/* Top 5 At-Risk Wards */}
        <section className="p-2.5 rounded bg-[#0f1829] border border-slate-800 space-y-1.5">
          <div className="flex items-center justify-between">
            <span className="text-[10px] font-bold uppercase tracking-wider text-slate-400">
              Top 5 At-Risk Pilot Wards
            </span>
            <span className="text-[9px] font-mono text-fuchsia-300 flex items-center gap-1">
              <Bug className="w-3 h-3" />
              Dengue 14d: {s.dengue_projected_cases_day14}
            </span>
          </div>
          <div className="space-y-1.5">
            {scenario.top_at_risk_wards.map((w, idx) => (
              <div key={w.ward_id} className="space-y-0.5">
                <div className="flex items-center justify-between text-[11px]">
                  <span className="text-slate-200 truncate pr-2">
                    <span className="font-mono text-slate-500 mr-1">#{idx + 1}</span>
                    {w.ward_name}
                  </span>
                  <span className="font-mono text-xs font-bold text-sky-300 shrink-0">
                    {w.risk_score.toFixed(0)}
                  </span>
                </div>
                <div className="h-1 w-full bg-slate-900 rounded-full overflow-hidden">
                  <div
                    className={`h-full ${
                      w.risk_score >= 65
                        ? "bg-rose-500"
                        : w.risk_score >= 35
                          ? "bg-amber-400"
                          : "bg-sky-400"
                    }`}
                    style={{ width: `${Math.min(100, Math.max(3, w.risk_score))}%` }}
                  />
                </div>
                <div className="flex justify-between text-[9px] font-mono text-slate-400">
                  <span>Depth {w.max_flood_depth_m.toFixed(2)}m</span>
                  <span>{w.flooded_road_km.toFixed(1)}km roads</span>
                  <span>
                    {w.people_without_power > 0
                      ? `${(w.people_without_power / 1000).toFixed(1)}k no power`
                      : "Power OK"}
                  </span>
                </div>
              </div>
            ))}
          </div>
        </section>

        {/* Ranked Recommended Actions (Counterfactual-Backed) */}
        <section className="space-y-2">
          <div className="flex items-center justify-between">
            <span className="text-[11px] font-bold uppercase tracking-wider text-emerald-400">
              Recommended Actions (6h Early)
            </span>
            <span className="text-[9px] font-mono text-slate-400">COUNTERFACTUAL-VERIFIED</span>
          </div>

          {scenario.recommendations.map((rec) => (
            <div
              key={rec.id}
              className="p-2.5 rounded-md bg-[#0d192c] border border-emerald-800/60 space-y-1.5"
            >
              <div className="flex items-start justify-between gap-2">
                <div className="text-xs font-semibold text-emerald-200 leading-snug">
                  <span className="font-mono text-[10px] px-1 py-0.5 rounded bg-emerald-950 border border-emerald-700 text-emerald-300 mr-1.5">
                    #{rec.rank}
                  </span>
                  {rec.title}
                </div>
              </div>
              <div className="text-[10px] text-sky-300 font-medium">
                {rec.agency} · {rec.location}
              </div>
              <div className="text-[10px] text-slate-400 leading-relaxed">
                <b className="text-slate-300">Trigger:</b> {rec.trigger}
              </div>
              <div className="text-[10px] text-emerald-300/95 leading-relaxed bg-emerald-950/35 border border-emerald-900/60 rounded px-2 py-1">
                <CheckCircle2 className="w-3 h-3 inline mr-1 -mt-0.5 text-emerald-400" />
                {rec.expected_benefit}
              </div>

              {rec.action_patch && (
                <button
                  onClick={() => onApplyRecommendation(rec)}
                  className="w-full mt-1 py-1.5 rounded bg-emerald-600/25 hover:bg-emerald-500/35 border border-emerald-500/80 text-emerald-200 text-[11px] font-semibold flex items-center justify-center gap-1.5 transition-colors"
                >
                  <Play className="w-3 h-3 fill-current" />
                  <span>Simulate This Action Now</span>
                </button>
              )}
            </div>
          ))}
        </section>
      </div>
    </aside>
  );
};
