import React, { useCallback, useEffect, useRef, useState } from "react";
import {
  compareScenariosApi,
  fetchHealth,
  fetchLiveState,
  runScenarioApi,
} from "./api/client";
import { CascadePanel } from "./components/CascadePanel";
import { ComparisonView } from "./components/ComparisonView";
import { ControlPanel } from "./components/ControlPanel";
import { FooterAttribution } from "./components/FooterAttribution";
import { ImpactDashboard } from "./components/ImpactDashboard";
import { MapCanvas } from "./components/MapCanvas";
import { TimelineScrubber } from "./components/TimelineScrubber";
import { TopBar } from "./components/TopBar";
import type {
  ComparisonResponse,
  DeployedPumpInput,
  HealthResponse,
  LayerVisibility,
  LiveStateResponse,
  MapToolMode,
  RecommendationItem,
  ScenarioRequest,
  ScenarioResult,
} from "./types/api";

const MITIGATED_PUMPS: DeployedPumpInput[] = [
  { lat: 23.8069, lon: 90.3687, capacity_m3h: 3800, label: "Mirpur-10 Circle Mobile Pump" },
  { lat: 23.7565, lon: 90.375, capacity_m3h: 3600, label: "Dhanmondi 27 Mobile Pump" },
  { lat: 23.7975, lon: 90.3728, capacity_m3h: 3800, label: "Kazipara Substation Dewatering Pump" },
];

export const App: React.FC = () => {
  const [liveState, setLiveState] = useState<LiveStateResponse | null>(null);
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [scenario, setScenario] = useState<ScenarioResult | null>(null);
  const [baselineId, setBaselineId] = useState<string | null>(null);
  const [storm100Id, setStorm100Id] = useState<string | null>(null);

  // Scenario controls
  const [rainMm, setRainMm] = useState<number>(0);
  const [durationHours, setDurationHours] = useState<number>(3);
  const [riverLevelM, setRiverLevelM] = useState<number>(4.2);
  const [earlyDiversion, setEarlyDiversion] = useState<boolean>(false);
  const [closedRoads, setClosedRoads] = useState<string[]>([]);
  const [substationDown, setSubstationDown] = useState<string[]>([]);
  const [deployedPumps, setDeployedPumps] = useState<DeployedPumpInput[]>([]);
  const [scenarioLabel, setScenarioLabel] = useState<string>("Baseline (6 PM Dry)");
  const [activePresetKey, setActivePresetKey] = useState<string | null>("baseline");

  // UI & map state
  const [activeStepIdx, setActiveStepIdx] = useState<number>(17); // +3h (180 min)
  const [toolMode, setToolMode] = useState<MapToolMode>("inspect");
  const [isLoading, setIsLoading] = useState<boolean>(false);
  const [lastRunMs, setLastRunMs] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [compareOpen, setCompareOpen] = useState<boolean>(false);
  const [compareRefMode, setCompareRefMode] = useState<"dry_baseline" | "storm_100mm">(
    "dry_baseline"
  );
  const [comparison, setComparison] = useState<ComparisonResponse | null>(null);
  const [showClosingBanner, setShowClosingBanner] = useState<boolean>(false);
  const [visibility, setVisibility] = useState<LayerVisibility>({
    flood: true,
    traffic: true,
    power: true,
    hospitals: true,
    schools: false,
    pumps: true,
    dengue: false,
  });

  const reqSeqRef = useRef<number>(0);

  // Bootstrap live state, health, dry baseline, and 100mm reference IDs
  useEffect(() => {
    Promise.all([fetchLiveState(), fetchHealth()])
      .then(([st, h]) => {
        setLiveState(st);
        setHealth(h);
      })
      .catch((err: Error) => setError(err.message));

    // Pre-fetch baseline ID & 100mm reference ID silently for instant comparisons
    runScenarioApi({
      name: "Baseline (6 PM Dry)",
      rain_mm: 0,
      duration_hours: 3,
      river_level_m: 4.2,
      closed_roads: [],
      substation_down: [],
      deployed_pumps: [],
      start_time: "18:00",
      early_diversion: false,
      include_recommendations: true,
    })
      .then((res) => setBaselineId(res.scenario_id))
      .catch(() => {});
  }, []);

  // Debounced scenario execution whenever inputs change (<5s target)
  useEffect(() => {
    const seq = ++reqSeqRef.current;
    const timer = window.setTimeout(async () => {
      setIsLoading(true);
      setError(null);
      const t0 = performance.now();
      const payload: ScenarioRequest = {
        name: scenarioLabel,
        rain_mm: rainMm,
        duration_hours: durationHours,
        river_level_m: riverLevelM,
        closed_roads: closedRoads,
        substation_down: substationDown,
        deployed_pumps: deployedPumps,
        start_time: "18:00",
        early_diversion: earlyDiversion,
        include_recommendations: true,
      };
      try {
        const res = await runScenarioApi(payload);
        if (seq !== reqSeqRef.current) return;
        setScenario(res);
        setLastRunMs(Math.round(performance.now() - t0));
        if (rainMm === 0 && closedRoads.length === 0 && substationDown.length === 0) {
          setBaselineId(res.scenario_id);
        }
        if (
          rainMm === 100 &&
          durationHours === 3 &&
          deployedPumps.length === 0 &&
          !earlyDiversion &&
          substationDown.length === 0
        ) {
          setStorm100Id(res.scenario_id);
        }
        // Jump timeline to peak step when storm runs
        if (rainMm > 0 && res.summary.peak_step_minute) {
          const peakIdx = Math.max(0, Math.min(35, Math.round(res.summary.peak_step_minute / 10) - 1));
          setActiveStepIdx(peakIdx);
        }
      } catch (err) {
        if (seq === reqSeqRef.current) {
          setError(err instanceof Error ? err.message : "Simulation failed");
        }
      } finally {
        if (seq === reqSeqRef.current) setIsLoading(false);
      }
    }, 220);

    return () => window.clearTimeout(timer);
  }, [
    rainMm,
    durationHours,
    riverLevelM,
    earlyDiversion,
    closedRoads,
    substationDown,
    deployedPumps,
    scenarioLabel,
  ]);

  // Update side-by-side comparison whenever open or scenario changes
  useEffect(() => {
    if (!compareOpen || !scenario) return;
    const refId = compareRefMode === "storm_100mm" && storm100Id ? storm100Id : baselineId;
    if (!refId) return;
    compareScenariosApi(refId, scenario.scenario_id)
      .then(setComparison)
      .catch(() => setComparison(null));
  }, [compareOpen, compareRefMode, scenario, baselineId, storm100Id]);

  const handleApplyPreset = useCallback((key: string) => {
    setActivePresetKey(key);
    setToolMode("inspect");
    if (key === "baseline") {
      setScenarioLabel("Baseline (6 PM Dry)");
      setRainMm(0);
      setDurationHours(3);
      setRiverLevelM(4.2);
      setClosedRoads([]);
      setSubstationDown([]);
      setDeployedPumps([]);
      setEarlyDiversion(false);
      setShowClosingBanner(false);
    } else if (key === "rain_50mm") {
      setScenarioLabel("Moderate Monsoon (50mm / 3h)");
      setRainMm(50);
      setDurationHours(3);
      setRiverLevelM(5.0);
      setClosedRoads([]);
      setSubstationDown([]);
      setDeployedPumps([]);
      setEarlyDiversion(false);
      setShowClosingBanner(false);
    } else if (key === "rain_100mm") {
      setScenarioLabel("Cloudburst 100mm / 3h (Demo)");
      setRainMm(100);
      setDurationHours(3);
      setRiverLevelM(5.8);
      setClosedRoads([]);
      setSubstationDown([]);
      setDeployedPumps([]);
      setEarlyDiversion(false);
      setShowClosingBanner(false);
    } else if (key === "rain_150mm") {
      setScenarioLabel("Extreme Deluge (150mm / 3h)");
      setRainMm(150);
      setDurationHours(3);
      setRiverLevelM(6.5);
      setClosedRoads([]);
      setSubstationDown([]);
      setDeployedPumps([]);
      setEarlyDiversion(false);
      setShowClosingBanner(false);
    } else if (key === "mitigated_100mm") {
      setScenarioLabel("Mitigated 100mm (6h Early Pumps + Diversion)");
      setRainMm(100);
      setDurationHours(3);
      setRiverLevelM(5.8);
      setClosedRoads([]);
      setSubstationDown([]);
      setDeployedPumps(MITIGATED_PUMPS);
      setEarlyDiversion(true);
      setCompareRefMode("storm_100mm");
      setShowClosingBanner(true);
    }
  }, []);

  const handleApplyRecommendation = useCallback((rec: RecommendationItem) => {
    if (!rec.action_patch) return;
    setActivePresetKey("mitigated_100mm");
    setScenarioLabel(`Mitigated: ${rec.title.slice(0, 42)}`);
    if (rec.action_patch.deployed_pumps) {
      setDeployedPumps(rec.action_patch.deployed_pumps);
    }
    if (typeof rec.action_patch.early_diversion === "boolean") {
      setEarlyDiversion(rec.action_patch.early_diversion);
    }
    setCompareRefMode("storm_100mm");
    setCompareOpen(true);
    setShowClosingBanner(true);
  }, []);

  const handleToggleRoadClosure = useCallback((roadId: string) => {
    setActivePresetKey(null);
    setScenarioLabel("Custom Road Closure What-If");
    setClosedRoads((prev) =>
      prev.includes(roadId) ? prev.filter((id) => id !== roadId) : [...prev, roadId]
    );
  }, []);

  const handleDeployPumpAt = useCallback((lat: number, lon: number) => {
    setActivePresetKey(null);
    setScenarioLabel("Custom Mobile Pump Deployment");
    setDeployedPumps((prev) => [
      ...prev,
      { lat, lon, capacity_m3h: 3600, label: `Mobile Pump #${prev.length + 1}` },
    ]);
  }, []);

  const handleToggleSubstationDown = useCallback((subId: string) => {
    setActivePresetKey(null);
    setScenarioLabel("Custom Substation Outage What-If");
    setSubstationDown((prev) =>
      prev.includes(subId) ? prev.filter((id) => id !== subId) : [...prev, subId]
    );
  }, []);

  const activeStep = scenario?.timeline[activeStepIdx] || scenario?.timeline[0];

  return (
    <div className="h-screen w-screen flex flex-col bg-[#060a12] text-slate-100 overflow-hidden">
      <TopBar
        currentSimTime={activeStep?.time_label || "18:00"}
        trafficEngine={scenario?.traffic_engine || "initializing"}
        powerEngine={scenario?.power_ml_engine || "LightGBM"}
        isLoading={isLoading}
        lastRunMs={lastRunMs}
        cacheHit={scenario?.cache_hit}
        compareOpen={compareOpen}
        onToggleCompare={() => setCompareOpen((o) => !o)}
        onApplyPreset={handleApplyPreset}
        activePresetKey={activePresetKey}
        showClosingBanner={showClosingBanner}
        onToggleClosingBanner={() => setShowClosingBanner((b) => !b)}
      />

      {/* Live Connected Cascade Strip */}
      <CascadePanel cascade={scenario?.cascade ?? null} />

      {/* Main 3-Column Command Workspace */}
      <div className="flex-1 flex min-h-0 relative overflow-hidden">
        <ControlPanel
          rainMm={rainMm}
          durationHours={durationHours}
          riverLevelM={riverLevelM}
          earlyDiversion={earlyDiversion}
          closedRoads={closedRoads}
          substationDown={substationDown}
          deployedPumps={deployedPumps}
          substations={scenario?.substations ?? []}
          visibility={visibility}
          toolMode={toolMode}
          activeStepIdx={activeStepIdx}
          onChangeRain={(v) => {
            setActivePresetKey(null);
            setScenarioLabel(`Custom ${v}mm / ${durationHours}h`);
            setRainMm(v);
          }}
          onChangeDuration={(v) => {
            setActivePresetKey(null);
            setScenarioLabel(`Custom ${rainMm}mm / ${v}h`);
            setDurationHours(v);
          }}
          onChangeRiver={(v) => {
            setActivePresetKey(null);
            setRiverLevelM(v);
          }}
          onToggleEarlyDiversion={() => {
            setActivePresetKey(null);
            setEarlyDiversion((d) => !d);
          }}
          onClearClosedRoads={() => setClosedRoads([])}
          onRemoveClosedRoad={(id) => setClosedRoads((p) => p.filter((x) => x !== id))}
          onToggleSubstationDown={handleToggleSubstationDown}
          onRemoveDeployedPump={(idx) =>
            setDeployedPumps((p) => p.filter((_, i) => i !== idx))
          }
          onClearDeployedPumps={() => setDeployedPumps([])}
          onToggleLayer={(key) => setVisibility((v) => ({ ...v, [key]: !v[key] }))}
          onChangeToolMode={setToolMode}
          onJumpToHorizonMinute={(min) =>
            setActiveStepIdx(Math.max(0, Math.min(35, Math.round(min / 10) - 1)))
          }
          onResetBaseline={() => handleApplyPreset("baseline")}
        />

        {/* Center Map + Comparison Overlay */}
        <main className="flex-1 relative min-w-0">
          {error && (
            <div className="absolute top-3 left-1/2 -translate-x-1/2 z-40 px-3 py-1.5 rounded bg-rose-950/95 border border-rose-500 text-rose-100 text-xs">
              {error}
            </div>
          )}

          <ComparisonView
            open={compareOpen}
            comparison={comparison}
            referenceMode={compareRefMode}
            onChangeReferenceMode={setCompareRefMode}
            onClose={() => setCompareOpen(false)}
          />

          {liveState && (
            <MapCanvas
              bbox={liveState.bbox_wsen}
              hotspots={liveState.hotspots}
              visibility={visibility}
              toolMode={toolMode}
              floodCells={activeStep?.flood_cells ?? []}
              congestionRoads={scenario?.congestion_roads ?? []}
              ambulanceRouteCoords={scenario?.ambulance_route.coords ?? []}
              ambulanceEtaMin={scenario?.ambulance_route.eta_min ?? 35}
              hospitals={scenario?.hospitals ?? []}
              substations={scenario?.substations ?? []}
              pumps={scenario?.pumps ?? []}
              deployedPumps={deployedPumps}
              dengueWards={scenario?.dengue.wards ?? []}
              showClosingBanner={showClosingBanner}
              onToggleRoadClosure={handleToggleRoadClosure}
              onDeployPumpAt={handleDeployPumpAt}
            />
          )}
        </main>

        <ImpactDashboard
          scenario={scenario}
          onApplyRecommendation={handleApplyRecommendation}
        />
      </div>

      {/* Bottom 30+ FPS Timeline Scrubber */}
      <TimelineScrubber
        steps={scenario?.timeline ?? []}
        activeStepIdx={activeStepIdx}
        onChangeStep={setActiveStepIdx}
      />

      <FooterAttribution
        tileBackend={health?.tile_backend || "local_seed_mvt"}
        offlineMode={liveState?.offline_mode ?? true}
      />
    </div>
  );
};

export default App;
