import React from "react";
import { ArrowDownRight, ArrowUpRight, GitCompare, Minus, X } from "lucide-react";
import type { ComparisonResponse } from "../types/api";

interface ComparisonViewProps {
  open: boolean;
  comparison: ComparisonResponse | null;
  referenceMode: "dry_baseline" | "storm_100mm";
  onChangeReferenceMode: (mode: "dry_baseline" | "storm_100mm") => void;
  onClose: () => void;
}

function fmtVal(val: number, unit: string): string {
  if (unit === "residents") return Math.round(val).toLocaleString();
  if (unit === "roads" || unit === "hospitals" || unit === "substations" || unit === "pumps")
    return Math.round(val).toString();
  return val.toFixed(1);
}

export const ComparisonView: React.FC<ComparisonViewProps> = ({
  open,
  comparison,
  referenceMode,
  onChangeReferenceMode,
  onClose,
}) => {
  if (!open) return null;

  return (
    <div className="absolute inset-x-4 top-4 z-30 max-w-3xl mx-auto rounded-lg bg-[#080f1e]/98 border border-indigo-500/60 shadow-[0_20px_60px_rgba(0,0,0,0.85)] backdrop-blur-md overflow-hidden">
      <div className="px-4 py-2.5 border-b border-slate-800 bg-[#0d172c] flex items-center justify-between gap-3">
        <div className="flex items-center gap-2">
          <GitCompare className="w-4 h-4 text-indigo-400" />
          <span className="text-xs font-bold uppercase tracking-wider text-indigo-200">
            Baseline vs Scenario Comparison
          </span>
        </div>

        <div className="flex items-center gap-1.5">
          <button
            onClick={() => onChangeReferenceMode("dry_baseline")}
            className={`px-2 py-1 rounded text-[11px] border ${
              referenceMode === "dry_baseline"
                ? "bg-indigo-500/30 border-indigo-400 text-indigo-100 font-semibold"
                : "bg-slate-900 border-slate-700 text-slate-400 hover:text-white"
            }`}
          >
            vs. Dry Baseline (6PM)
          </button>
          <button
            onClick={() => onChangeReferenceMode("storm_100mm")}
            className={`px-2 py-1 rounded text-[11px] border ${
              referenceMode === "storm_100mm"
                ? "bg-emerald-500/25 border-emerald-400 text-emerald-100 font-semibold"
                : "bg-slate-900 border-slate-700 text-slate-400 hover:text-white"
            }`}
          >
            vs. Unmitigated 100mm
          </button>
          <button
            onClick={onClose}
            className="p-1 rounded text-slate-400 hover:text-white hover:bg-slate-800 ml-1"
          >
            <X className="w-4 h-4" />
          </button>
        </div>
      </div>

      {!comparison ? (
        <div className="p-6 text-center text-xs text-slate-400">
          Computing side-by-side comparison metrics...
        </div>
      ) : (
        <div className="p-4 space-y-3">
          <div className="grid grid-cols-3 gap-2 text-xs bg-[#0c1526] border border-slate-800 rounded p-2.5">
            <div>
              <div className="text-[10px] uppercase text-slate-400">Reference Baseline</div>
              <div className="font-semibold text-slate-200 truncate">
                {comparison.baseline_name}
              </div>
              <div className="text-[10px] font-mono text-slate-500">{comparison.baseline_id}</div>
            </div>
            <div>
              <div className="text-[10px] uppercase text-slate-400">Active Scenario</div>
              <div className="font-semibold text-sky-200 truncate">{comparison.scenario_name}</div>
              <div className="text-[10px] font-mono text-slate-500">{comparison.scenario_id}</div>
            </div>
            <div className="text-right">
              <div className="text-[10px] uppercase text-slate-400">Combined Impact Delta</div>
              <div
                className={`text-lg font-mono font-bold ${
                  comparison.impact_index_change_pct < 0
                    ? "text-emerald-400"
                    : comparison.impact_index_change_pct > 0
                      ? "text-rose-400"
                      : "text-slate-300"
                }`}
              >
                {comparison.impact_index_change_pct > 0 ? "+" : ""}
                {comparison.impact_index_change_pct.toFixed(1)}%
              </div>
            </div>
          </div>

          <div className="overflow-x-auto max-h-[340px] overflow-y-auto">
            <table className="w-full text-xs border-collapse">
              <thead>
                <tr className="border-b border-slate-800 text-[10px] uppercase tracking-wider text-slate-400">
                  <th className="text-left py-1.5 px-2">Metric</th>
                  <th className="text-right py-1.5 px-2">Reference</th>
                  <th className="text-right py-1.5 px-2">Active</th>
                  <th className="text-right py-1.5 px-2">Delta</th>
                  <th className="text-right py-1.5 px-2">% Change</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/60 font-mono">
                {comparison.metrics.map((m) => {
                  const improved = m.direction === "improved";
                  const worse = m.direction === "deteriorated";
                  return (
                    <tr key={m.metric} className="hover:bg-slate-900/50">
                      <td className="py-1.5 px-2 font-sans text-slate-200">{m.label}</td>
                      <td className="py-1.5 px-2 text-right text-slate-400">
                        {fmtVal(m.baseline_value, m.unit)}{" "}
                        <span className="text-[10px] opacity-60">{m.unit}</span>
                      </td>
                      <td className="py-1.5 px-2 text-right text-slate-100 font-semibold">
                        {fmtVal(m.scenario_value, m.unit)}{" "}
                        <span className="text-[10px] opacity-60">{m.unit}</span>
                      </td>
                      <td
                        className={`py-1.5 px-2 text-right ${
                          improved
                            ? "text-emerald-400"
                            : worse
                              ? "text-rose-400"
                              : "text-slate-500"
                        }`}
                      >
                        {m.delta > 0 ? "+" : ""}
                        {fmtVal(m.delta, m.unit)}
                      </td>
                      <td className="py-1.5 px-2 text-right">
                        <span
                          className={`inline-flex items-center gap-0.5 px-1.5 py-0.5 rounded text-[10px] font-bold ${
                            improved
                              ? "bg-emerald-950/90 border border-emerald-600/70 text-emerald-300"
                              : worse
                                ? "bg-rose-950/90 border border-rose-600/70 text-rose-300"
                                : "bg-slate-900 border border-slate-700 text-slate-400"
                          }`}
                        >
                          {improved ? (
                            <ArrowDownRight className="w-3 h-3" />
                          ) : worse ? (
                            <ArrowUpRight className="w-3 h-3" />
                          ) : (
                            <Minus className="w-3 h-3" />
                          )}
                          {m.pct_change > 0 ? "+" : ""}
                          {m.pct_change.toFixed(1)}%
                        </span>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  );
};
