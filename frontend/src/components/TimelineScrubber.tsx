import React, { useEffect, useRef, useState } from "react";
import { Pause, Play, RotateCcw } from "lucide-react";
import type { TimelineStepItem } from "../types/api";

interface TimelineScrubberProps {
  steps: TimelineStepItem[];
  activeStepIdx: number;
  onChangeStep: (idx: number) => void;
}

export const TimelineScrubber: React.FC<TimelineScrubberProps> = ({
  steps,
  activeStepIdx,
  onChangeStep,
}) => {
  const [playing, setPlaying] = useState(false);
  const [speed, setSpeed] = useState<number>(2);
  const rafRef = useRef<number | null>(null);
  const lastTickRef = useRef<number>(0);
  const idxRef = useRef<number>(activeStepIdx);
  idxRef.current = activeStepIdx;

  useEffect(() => {
    if (!playing || steps.length === 0) {
      if (rafRef.current !== null) cancelAnimationFrame(rafRef.current);
      return;
    }
    // High-FPS animation loop (30-60 fps capable; step interval controlled cleanly by speed)
    const stepMs = 420 / speed;
    const loop = (ts: number) => {
      if (lastTickRef.current === 0) lastTickRef.current = ts;
      if (ts - lastTickRef.current >= stepMs) {
        lastTickRef.current = ts;
        const next = (idxRef.current + 1) % steps.length;
        onChangeStep(next);
      }
      rafRef.current = requestAnimationFrame(loop);
    };
    rafRef.current = requestAnimationFrame(loop);
    return () => {
      if (rafRef.current !== null) cancelAnimationFrame(rafRef.current);
      lastTickRef.current = 0;
    };
  }, [playing, speed, steps.length, onChangeStep]);

  const current = steps[activeStepIdx] || steps[0];
  const maxRain = Math.max(1, ...steps.map((s) => s.rain_step_mm));
  const maxDepth = Math.max(0.25, ...steps.map((s) => s.max_depth_m));

  return (
    <div className="h-[74px] shrink-0 border-t border-slate-800/90 bg-[#070d19] px-3 py-1.5 flex items-center gap-3 select-none">
      {/* Play / Pause / Reset Controls */}
      <div className="flex items-center gap-1.5 shrink-0">
        <button
          onClick={() => setPlaying((p) => !p)}
          className="w-8 h-8 rounded-md bg-sky-500/20 hover:bg-sky-500/30 border border-sky-400/80 text-sky-200 flex items-center justify-center transition-colors"
          title={playing ? "Pause Flood Replay" : "Play 6-Hour Flood Spread"}
        >
          {playing ? <Pause className="w-4 h-4" /> : <Play className="w-4 h-4 ml-0.5" />}
        </button>
        <button
          onClick={() => {
            setPlaying(false);
            onChangeStep(0);
          }}
          className="w-7 h-8 rounded-md bg-slate-900 hover:bg-slate-800 border border-slate-700 text-slate-300 flex items-center justify-center"
          title="Reset to +10m"
        >
          <RotateCcw className="w-3.5 h-3.5" />
        </button>
        <button
          onClick={() => setSpeed((s) => (s === 1 ? 2 : s === 2 ? 4 : 1))}
          className="px-1.5 h-8 rounded-md bg-slate-900 border border-slate-700 text-[11px] font-mono text-sky-300 hover:border-sky-500"
          title="Playback Speed"
        >
          {speed}x
        </button>
      </div>

      {/* Interactive Sparkline + Range Scrubber */}
      <div className="flex-1 flex flex-col gap-1 min-w-0">
        <div className="flex items-end gap-[2px] h-6 px-0.5">
          {steps.map((st, idx) => {
            const rainH = Math.max(8, Math.round((st.rain_step_mm / maxRain) * 100));
            const depthH = Math.max(8, Math.round((st.max_depth_m / maxDepth) * 100));
            const isCur = idx === activeStepIdx;
            return (
              <button
                key={st.step}
                onClick={() => onChangeStep(idx)}
                title={`${st.time_label} (+${st.minute}m): Rain ${st.rain_step_mm}mm, Peak ${st.max_depth_m}m, ${st.flooded_km}km roads`}
                className={`flex-1 h-full flex items-end rounded-t-sm transition-colors ${
                  isCur ? "bg-sky-400/25 ring-1 ring-sky-400" : "hover:bg-slate-800/70"
                }`}
              >
                <div
                  className={`w-full rounded-t-sm ${
                    st.substations_down > 0
                      ? "bg-rose-500/80"
                      : st.max_depth_m >= 0.4
                        ? "bg-sky-400/80"
                        : "bg-sky-600/50"
                  }`}
                  style={{ height: `${Math.max(rainH * 0.4, depthH)}%` }}
                />
              </button>
            );
          })}
        </div>

        <input
          type="range"
          min={0}
          max={Math.max(0, steps.length - 1)}
          value={activeStepIdx}
          onChange={(e) => onChangeStep(Number(e.target.value))}
          className="w-full accent-sky-400 h-1 cursor-pointer"
        />
      </div>

      {/* Live Step Readout */}
      {current && (
        <div className="shrink-0 grid grid-cols-3 gap-2 font-mono text-[10px] pl-2 border-l border-slate-800">
          <div>
            <div className="text-slate-500 uppercase">Step Time</div>
            <div className="text-xs font-bold text-sky-300">
              {current.time_label} <span className="text-slate-400">(+{current.minute}m)</span>
            </div>
          </div>
          <div>
            <div className="text-slate-500 uppercase">Mirpur-10 / D27</div>
            <div className="text-xs font-bold text-cyan-300">
              {(current.hotspot_depths_m.mirpur_10 ?? 0).toFixed(2)}m /{" "}
              {(current.hotspot_depths_m.dhanmondi_27 ?? 0).toFixed(2)}m
            </div>
          </div>
          <div>
            <div className="text-slate-500 uppercase">Roads / Power</div>
            <div className="text-xs font-bold text-amber-300">
              {current.flooded_km.toFixed(1)}km ·{" "}
              <span className={current.substations_down > 0 ? "text-rose-400" : "text-emerald-300"}>
                {current.substations_down} sub↓
              </span>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
