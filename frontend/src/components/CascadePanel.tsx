import React from "react";
import { ArrowRight, RefreshCcw, Zap } from "lucide-react";
import type { CascadeNode, CascadePayload } from "../types/api";

interface CascadePanelProps {
  cascade: CascadePayload | null;
}

function severityClasses(sev: CascadeNode["severity"]): string {
  if (sev === "critical") return "border-rose-500/80 bg-rose-950/45 text-rose-100";
  if (sev === "warning") return "border-amber-500/70 bg-amber-950/35 text-amber-100";
  return "border-slate-700/80 bg-[#0d1626] text-slate-200";
}

function dotClasses(sev: CascadeNode["severity"]): string {
  if (sev === "critical") return "bg-rose-500 shadow-[0_0_8px_#f43f5e]";
  if (sev === "warning") return "bg-amber-400 shadow-[0_0_6px_#f59e0b]";
  return "bg-emerald-400";
}

export const CascadePanel: React.FC<CascadePanelProps> = ({ cascade }) => {
  if (!cascade) return null;

  return (
    <div className="border-b border-slate-800/90 bg-[#070d19]/95 px-3 py-2 flex flex-col gap-1.5 select-none">
      {/* Row 1: Rain -> Flood -> Roads -> Traffic -> Ambulance */}
      <div className="flex items-center gap-1.5 overflow-x-auto pb-0.5">
        <span className="text-[10px] font-mono uppercase tracking-wider text-sky-400 shrink-0 mr-1">
          CASCADE
        </span>
        {cascade.primary_chain.map((node, idx) => (
          <React.Fragment key={node.id}>
            <div
              className={`px-2 py-1 rounded border min-w-[142px] shrink-0 ${severityClasses(node.severity)}`}
            >
              <div className="flex items-center gap-1.5 text-[10px] uppercase tracking-wider opacity-80">
                <span className={`w-1.5 h-1.5 rounded-full shrink-0 ${dotClasses(node.severity)}`} />
                <span className="truncate">{node.label}</span>
              </div>
              <div className="text-xs font-mono font-bold leading-tight mt-0.5 truncate">
                {node.value}
              </div>
              <div className="text-[10px] opacity-75 truncate">{node.detail}</div>
            </div>
            {idx < cascade.primary_chain.length - 1 && (
              <ArrowRight className="w-3.5 h-3.5 text-slate-500 shrink-0" />
            )}
          </React.Fragment>
        ))}
      </div>

      {/* Row 2: Power -> Hospitals/Pumps -> Feedback Loop Back to Flood */}
      <div className="flex items-center gap-1.5 overflow-x-auto">
        <span className="flex items-center gap-1 text-[10px] font-mono uppercase tracking-wider text-amber-400 shrink-0 mr-1">
          <Zap className="w-3 h-3" />
          POWER LOOP
        </span>
        {cascade.power_feedback_loop.map((node, idx) => (
          <React.Fragment key={node.id}>
            <div
              className={`px-2 py-1 rounded border min-w-[178px] shrink-0 ${severityClasses(node.severity)}`}
            >
              <div className="flex items-center gap-1.5 text-[10px] uppercase tracking-wider opacity-80">
                <span className={`w-1.5 h-1.5 rounded-full shrink-0 ${dotClasses(node.severity)}`} />
                <span className="truncate">{node.label}</span>
              </div>
              <div className="text-xs font-mono font-bold leading-tight mt-0.5 truncate">
                {node.value}
              </div>
              <div className="text-[10px] opacity-75 truncate">{node.detail}</div>
            </div>
            {idx < cascade.power_feedback_loop.length - 1 && (
              <ArrowRight className="w-3.5 h-3.5 text-amber-500/80 shrink-0" />
            )}
          </React.Fragment>
        ))}

        {/* Closed Feedback Badge back into Flood */}
        <div
          className={`ml-1 px-2.5 py-1 rounded border text-[10px] font-mono flex items-center gap-1.5 shrink-0 ${
            cascade.feedback_loop_active
              ? "border-rose-500/90 bg-rose-950/60 text-rose-200 animate-pulse"
              : "border-emerald-700/60 bg-emerald-950/40 text-emerald-300"
          }`}
        >
          <RefreshCcw className="w-3.5 h-3.5 shrink-0" />
          {cascade.feedback_loop_active ? (
            <span>
              FEEDBACK ACTIVE: +{cascade.feedback_extra_depth_cm.toFixed(1)}cm EXTRA FLOOD
            </span>
          ) : (
            <span>FEEDBACK CONTAINED: ALL WASA PUMPS ENERGIZED</span>
          )}
        </div>
      </div>
    </div>
  );
};
