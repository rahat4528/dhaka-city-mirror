import React, { useEffect, useRef } from "react";
import type { Layer } from "@deck.gl/core";
import { MapboxOverlay } from "@deck.gl/mapbox";
import { PathLayer, ScatterplotLayer } from "@deck.gl/layers";
import maplibregl from "maplibre-gl";
import "maplibre-gl/dist/maplibre-gl.css";
import { tileUrlTemplate } from "../api/client";
import type {
  CongestionRoadItem,
  DengueWardItem,
  DeployedPumpInput,
  FloodCellPoint,
  HospitalStatusItem,
  HotspotMeta,
  LayerVisibility,
  MapToolMode,
  PumpStatusItem,
  SubstationStatusItem,
} from "../types/api";

interface MapCanvasProps {
  bbox: [number, number, number, number];
  hotspots: Record<string, HotspotMeta>;
  visibility: LayerVisibility;
  toolMode: MapToolMode;
  floodCells: FloodCellPoint[];
  congestionRoads: CongestionRoadItem[];
  ambulanceRouteCoords: [number, number][];
  ambulanceEtaMin: number;
  hospitals: HospitalStatusItem[];
  substations: SubstationStatusItem[];
  pumps: PumpStatusItem[];
  deployedPumps: DeployedPumpInput[];
  dengueWards: DengueWardItem[];
  showClosingBanner: boolean;
  onToggleRoadClosure: (roadId: string) => void;
  onDeployPumpAt: (lat: number, lon: number) => void;
  onMapReady?: (loadMs: number) => void;
}

export const MapCanvas: React.FC<MapCanvasProps> = ({
  bbox,
  hotspots,
  visibility,
  toolMode,
  floodCells,
  congestionRoads,
  ambulanceRouteCoords,
  ambulanceEtaMin,
  hospitals,
  substations,
  pumps,
  deployedPumps,
  dengueWards,
  showClosingBanner,
  onToggleRoadClosure,
  onDeployPumpAt,
  onMapReady,
}) => {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const mapRef = useRef<maplibregl.Map | null>(null);
  const deckOverlayRef = useRef<MapboxOverlay | null>(null);
  const toolModeRef = useRef<MapToolMode>(toolMode);
  const roadCallbackRef = useRef(onToggleRoadClosure);
  const pumpCallbackRef = useRef(onDeployPumpAt);

  toolModeRef.current = toolMode;
  roadCallbackRef.current = onToggleRoadClosure;
  pumpCallbackRef.current = onDeployPumpAt;

  useEffect(() => {
    if (!containerRef.current || mapRef.current) return;
    const t0 = performance.now();

    const style: maplibregl.StyleSpecification = {
      version: 8,
      name: "Dhaka City Mirror Offline Dark",
      sources: {
        wards: { type: "vector", tiles: [tileUrlTemplate("wards")], minzoom: 10, maxzoom: 16 },
        buildings: { type: "vector", tiles: [tileUrlTemplate("buildings")], minzoom: 13, maxzoom: 16 },
        roads: { type: "vector", tiles: [tileUrlTemplate("roads")], minzoom: 10, maxzoom: 16 },
        schools: { type: "vector", tiles: [tileUrlTemplate("schools")], minzoom: 11, maxzoom: 16 },
      },
      layers: [
        { id: "bg", type: "background", paint: { "background-color": "#060a12" } },
        {
          id: "wards-fill",
          type: "fill",
          source: "wards",
          "source-layer": "wards",
          paint: { "fill-color": "#0b1424", "fill-opacity": 0.78 },
        },
        {
          id: "wards-outline",
          type: "line",
          source: "wards",
          "source-layer": "wards",
          paint: { "line-color": "#1d3557", "line-width": 1.1, "line-dasharray": [3, 2] },
        },
        {
          id: "buildings-fill",
          type: "fill",
          source: "buildings",
          "source-layer": "buildings",
          minzoom: 13,
          paint: { "fill-color": "#142034", "fill-opacity": 0.65, "fill-outline-color": "#1e3250" },
        },
        {
          id: "roads-base",
          type: "line",
          source: "roads",
          "source-layer": "roads",
          layout: { "line-cap": "round", "line-join": "round" },
          paint: {
            "line-color": [
              "match",
              ["get", "highway"],
              "trunk",
              "#475569",
              "primary",
              "#3b5170",
              "secondary",
              "#293d5a",
              "#18263b",
            ],
            "line-width": [
              "interpolate",
              ["linear"],
              ["zoom"],
              11,
              ["match", ["get", "highway"], "trunk", 2.4, "primary", 1.9, "secondary", 1.2, 0.5],
              15,
              ["match", ["get", "highway"], "trunk", 5.5, "primary", 4.5, "secondary", 3.0, 1.3],
            ],
          },
        },
        {
          id: "schools-pts",
          type: "circle",
          source: "schools",
          "source-layer": "schools",
          paint: {
            "circle-radius": 2.6,
            "circle-color": "#64748b",
            "circle-stroke-width": 0.8,
            "circle-stroke-color": "#060a12",
          },
        },
      ],
    };

    const map = new maplibregl.Map({
      container: containerRef.current,
      style,
      center: [(bbox[0] + bbox[2]) / 2, (bbox[1] + bbox[3]) / 2],
      zoom: 12.6,
      minZoom: 10.5,
      maxZoom: 16.5,
      attributionControl: false,
    });

    map.addControl(new maplibregl.NavigationControl({ showCompass: true }), "top-right");

    const overlay = new MapboxOverlay({ interleaved: false, layers: [] });
    map.addControl(overlay as unknown as maplibregl.IControl);
    deckOverlayRef.current = overlay;

    map.on("load", () => {
      onMapReady?.(Math.round(performance.now() - t0));

      const hotspotFeatures = Object.entries(hotspots).map(([key, h]) => ({
        type: "Feature" as const,
        properties: { key, name: h.name, tier: h.tier },
        geometry: { type: "Point" as const, coordinates: [h.lon, h.lat] },
      }));
      map.addSource("hotspots", {
        type: "geojson",
        data: { type: "FeatureCollection", features: hotspotFeatures },
      });
      map.addLayer({
        id: "hotspots-ring",
        type: "circle",
        source: "hotspots",
        paint: {
          "circle-radius": 20,
          "circle-color": "rgba(56,189,248,0.06)",
          "circle-stroke-width": 1.6,
          "circle-stroke-color": "#38bdf8",
        },
      });
    });

    const popup = new maplibregl.Popup({ closeButton: true, closeOnClick: true });

    map.on("click", (e) => {
      const mode = toolModeRef.current;
      if (mode === "deploy_pump") {
        pumpCallbackRef.current(
          Number(e.lngLat.lat.toFixed(5)),
          Number(e.lngLat.lng.toFixed(5))
        );
        return;
      }

      const roadFeatures = map.queryRenderedFeatures(e.point, { layers: ["roads-base"] });
      if (mode === "close_road") {
        const hit = roadFeatures[0];
        if (hit && hit.properties?.id) {
          roadCallbackRef.current(String(hit.properties.id));
        }
        return;
      }

      // Inspect mode popup on road click
      if (roadFeatures.length > 0) {
        const p = roadFeatures[0].properties || {};
        popup
          .setLngLat(e.lngLat)
          .setHTML(
            `<div class="font-semibold text-sky-300 mb-1">${p.name || p.id}</div>
             <div class="text-[11px] font-mono space-y-0.5">
               <div>ID: <b>${p.id}</b> · Class: <b>${p.highway}</b></div>
               <div>Ward: <b>${p.ward}</b> · Lanes: <b>${p.lanes}</b></div>
               <div class="text-slate-400">Source: Real OSM Network</div>
             </div>`
          )
          .addTo(map);
      }
    });

    mapRef.current = map;
    return () => {
      deckOverlayRef.current = null;
      map.remove();
      mapRef.current = null;
    };
  }, []);

  // Cursor hint per tool mode
  useEffect(() => {
    const map = mapRef.current;
    if (!map) return;
    map.getCanvas().style.cursor = toolMode === "inspect" ? "" : "crosshair";
  }, [toolMode]);

  // Schools visibility on MapLibre layer
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !map.isStyleLoaded()) return;
    if (map.getLayer("schools-pts")) {
      map.setLayoutProperty("schools-pts", "visibility", visibility.schools ? "visible" : "none");
    }
  }, [visibility.schools]);

  // GPU deck.gl layers updated at 30-60 fps
  useEffect(() => {
    const overlay = deckOverlayRef.current;
    if (!overlay) return;

    const layers: Layer[] = [];

    // 1. Dengue 7-14d Risk Layer (optional ward SEIR hotspots)
    if (visibility.dengue && dengueWards.length > 0) {
      layers.push(
        new ScatterplotLayer<DengueWardItem>({
          id: "dengue-seir-layer",
          data: dengueWards,
          pickable: true,
          radiusUnits: "meters",
          getPosition: (d) => [d.lon, d.lat],
          getRadius: (d) => 380 + d.risk_score * 5.5,
          getFillColor: (d) => {
            if (d.risk_tier === "critical") return [217, 70, 239, 115];
            if (d.risk_tier === "high") return [192, 38, 211, 85];
            if (d.risk_tier === "moderate") return [168, 85, 247, 55];
            return [147, 51, 234, 30];
          },
          stroked: true,
          getLineColor: [232, 121, 249, 180],
          lineWidthMinPixels: 1.5,
        })
      );
    }

    // 2. 50m Flood Depth Grid (active timeline step)
    if (visibility.flood && floodCells.length > 0) {
      layers.push(
        new ScatterplotLayer<FloodCellPoint>({
          id: "flood-depth-gpu",
          data: floodCells,
          pickable: false,
          radiusUnits: "meters",
          getPosition: (d) => [d.lon, d.lat],
          getRadius: (d) => Math.min(46, 26 + d.depth_m * 16),
          getFillColor: (d) => {
            if (d.depth_m > 0.5) return [239, 68, 68, 175]; // >0.5m closed red
            if (d.depth_m >= 0.2) return [14, 165, 233, 150]; // 0.2-0.5m flooded cyan
            return [56, 189, 248, 80]; // shallow ponding
          },
        })
      );
    }

    // 3. Traffic Congestion & Flooded Arterial Roads + Mirpur->DMCH Ambulance Corridor
    if (visibility.traffic && congestionRoads.length > 0) {
      layers.push(
        new PathLayer<CongestionRoadItem>({
          id: "traffic-congestion-paths",
          data: congestionRoads,
          pickable: true,
          widthUnits: "pixels",
          getPath: (d) => d.coords,
          getWidth: (d) => (d.status === "closed" ? 4.5 : d.status === "flooded" ? 3.5 : 2.2),
          getColor: (d) => {
            if (d.status === "closed") return [244, 63, 94, 235];
            if (d.status === "flooded") return [245, 158, 11, 225];
            if (d.congestion_ratio > 0.72) return [251, 146, 60, 185];
            return [56, 189, 248, 110];
          },
          onClick: (info) => {
            if (toolModeRef.current === "close_road" && info.object?.id) {
              roadCallbackRef.current(info.object.id);
              return true;
            }
            return false;
          },
        })
      );
    }

    if (visibility.traffic && ambulanceRouteCoords.length >= 2) {
      layers.push(
        new PathLayer({
          id: "ambulance-route-halo",
          data: [{ path: ambulanceRouteCoords }],
          widthUnits: "pixels",
          getPath: (d: { path: [number, number][] }) => d.path,
          getWidth: 8,
          getColor: ambulanceEtaMin >= 60 ? [244, 63, 94, 95] : [16, 185, 129, 95],
        }),
        new PathLayer({
          id: "ambulance-route-core",
          data: [{ path: ambulanceRouteCoords }],
          widthUnits: "pixels",
          getPath: (d: { path: [number, number][] }) => d.path,
          getWidth: 3.5,
          getColor: ambulanceEtaMin >= 60 ? [251, 113, 133, 255] : [52, 211, 153, 255],
        })
      );
    }

    // 4. Power Substations (normal / at-risk / down)
    if (visibility.power && substations.length > 0) {
      layers.push(
        new ScatterplotLayer<SubstationStatusItem>({
          id: "substations-live",
          data: substations,
          pickable: true,
          radiusUnits: "pixels",
          getPosition: (d) => [d.lon, d.lat],
          getRadius: (d) => (d.status === "down" ? 11 : d.status === "at-risk" ? 9 : 7),
          getFillColor: (d) => {
            if (d.status === "down") return [239, 68, 68, 240];
            if (d.status === "at-risk") return [249, 115, 22, 230];
            return [245, 158, 11, 210];
          },
          stroked: true,
          getLineColor: [255, 255, 255, 230],
          lineWidthMinPixels: 2,
        })
      );
    }

    // 5. WASA Fixed Pumps + User-Deployed Mobile Pumps
    if (visibility.pumps && pumps.length > 0) {
      layers.push(
        new ScatterplotLayer<PumpStatusItem>({
          id: "wasa-pumps-live",
          data: pumps,
          pickable: true,
          radiusUnits: "pixels",
          getPosition: (d) => [d.lon, d.lat],
          getRadius: (d) => (d.powered ? 6.5 : 8.5),
          getFillColor: (d) => (d.powered ? [6, 182, 212, 220] : [225, 29, 72, 235]),
          stroked: true,
          getLineColor: [236, 254, 255, 230],
          lineWidthMinPixels: 1.8,
        })
      );
    }

    if (deployedPumps.length > 0) {
      layers.push(
        new ScatterplotLayer<DeployedPumpInput>({
          id: "mobile-pumps-deployed",
          data: deployedPumps,
          pickable: true,
          radiusUnits: "pixels",
          getPosition: (d) => [d.lon, d.lat],
          getRadius: 10,
          getFillColor: [34, 211, 238, 240],
          stroked: true,
          getLineColor: [255, 255, 255, 255],
          lineWidthMinPixels: 2.5,
        })
      );
    }

    // 6. Hospitals (reachable vs unreachable)
    if (visibility.hospitals && hospitals.length > 0) {
      layers.push(
        new ScatterplotLayer<HospitalStatusItem>({
          id: "hospitals-live",
          data: hospitals,
          pickable: true,
          radiusUnits: "pixels",
          getPosition: (d) => [d.lon, d.lat],
          getRadius: (d) => (!d.reachable ? 9.5 : d.type === "tertiary" ? 7.5 : 5.5),
          getFillColor: (d) => {
            if (!d.reachable) return [239, 68, 68, 240];
            if (d.power_loss) return [245, 158, 11, 230];
            return [16, 185, 129, 230];
          },
          stroked: true,
          getLineColor: [236, 253, 245, 240],
          lineWidthMinPixels: 1.8,
        })
      );
    }

    overlay.setProps({
      layers,
      getTooltip: ({ object }: { object?: Record<string, unknown> }) => {
        if (!object) return null;
        if ("ambulance_eta_min" in object) {
          return {
            html: `<div class="font-semibold text-emerald-300">${object.name}</div>
                   <div>Status: <b>${object.reachable ? "REACHABLE" : "UNREACHABLE"}</b> · ETA: <b>${object.ambulance_eta_min} min</b></div>
                   <div>Stress: <b>${Math.round(Number(object.stress_index) * 100)}%</b> · Grid Power: <b>${object.power_loss ? "LOST" : "OK"}</b></div>`,
            style: { backgroundColor: "#0c1322", color: "#e2e8f0", border: "1px solid #1e3a5f", fontSize: "11px" },
          };
        }
        if ("population_served" in object) {
          return {
            html: `<div class="font-semibold text-amber-300">${object.name}</div>
                   <div>Status: <b>${String(object.status).toUpperCase()}</b> · Flood: <b>${object.flood_depth_m}m</b></div>
                   <div>Load: <b>${object.load_mw} MW</b> · Feeders: <b>${Number(object.population_served).toLocaleString()} people</b></div>`,
            style: { backgroundColor: "#0c1322", color: "#e2e8f0", border: "1px solid #78350f", fontSize: "11px" },
          };
        }
        if ("powered" in object) {
          return {
            html: `<div class="font-semibold text-cyan-300">${object.name}</div>
                   <div>State: <b>${object.powered ? "ACTIVE" : "STOPPED (NO POWER)"}</b> · ${object.capacity_m3h} m³/h</div>
                   <div>Powered by: <b>${object.substation_id}</b></div>`,
            style: { backgroundColor: "#0c1322", color: "#e2e8f0", border: "1px solid #164e63", fontSize: "11px" },
          };
        }
        if ("projected_cases_day14" in object) {
          return {
            html: `<div class="font-semibold text-fuchsia-300">${object.ward_name} (Dengue 7-14d)</div>
                   <div>Tier: <b>${String(object.risk_tier).toUpperCase()}</b> · Score: <b>${object.risk_score}</b></div>
                   <div>Projected Day-14 Weekly Cases: <b>${object.projected_cases_day14}</b> (Synthetic)</div>`,
            style: { backgroundColor: "#0c1322", color: "#e2e8f0", border: "1px solid #701a75", fontSize: "11px" },
          };
        }
        if ("congestion_ratio" in object) {
          return {
            html: `<div class="font-semibold text-sky-300">${object.name}</div>
                   <div>Status: <b>${String(object.status).toUpperCase()}</b> · Flood: <b>${object.flood_depth_m}m</b></div>
                   <div>Live Speed: <b>${object.speed_kmh} km/h</b></div>`,
            style: { backgroundColor: "#0c1322", color: "#e2e8f0", border: "1px solid #1e3a5f", fontSize: "11px" },
          };
        }
        return null;
      },
    });
  }, [
    visibility,
    floodCells,
    congestionRoads,
    ambulanceRouteCoords,
    ambulanceEtaMin,
    hospitals,
    substations,
    pumps,
    deployedPumps,
    dengueWards,
  ]);

  return (
    <div className="relative w-full h-full">
      <div ref={containerRef} className="w-full h-full" />

      {/* Compact Tactical Legend (Bottom-Left) */}
      <div className="absolute left-3 bottom-3 z-10 rounded-md bg-[#070d19]/92 border border-slate-800 px-2.5 py-2 text-[10px] text-slate-300 backdrop-blur-sm space-y-1 pointer-events-none">
        <div className="font-mono uppercase text-[9px] text-slate-400 tracking-wider">
          Tactical Legend
        </div>
        <div className="grid grid-cols-2 gap-x-3 gap-y-1">
          <span className="flex items-center gap-1.5">
            <span className="w-2.5 h-2.5 rounded-full bg-sky-400/80" /> Flood 0.2–0.5m
          </span>
          <span className="flex items-center gap-1.5">
            <span className="w-2.5 h-2.5 rounded-full bg-rose-500" /> Closed &gt;0.5m / Down
          </span>
          <span className="flex items-center gap-1.5">
            <span className="w-3 h-1 rounded bg-emerald-400" /> Ambulance Route
          </span>
          <span className="flex items-center gap-1.5">
            <span className="w-2.5 h-2.5 rounded-full bg-amber-400 border border-white" /> Substation
          </span>
          <span className="flex items-center gap-1.5">
            <span className="w-2.5 h-2.5 rounded-full bg-emerald-500 border border-white" /> Hospital
          </span>
          <span className="flex items-center gap-1.5">
            <span className="w-2.5 h-2.5 rounded-full bg-cyan-400 border border-white" /> WASA / Mobile Pump
          </span>
        </div>
      </div>

      {/* Section 11 Closing Statement Banner */}
      {showClosingBanner && (
        <div className="absolute inset-x-6 bottom-5 z-20 max-w-2xl mx-auto rounded-lg bg-gradient-to-r from-[#071526]/95 via-[#0a2335]/95 to-[#06241f]/95 border border-emerald-400/70 px-5 py-3 shadow-[0_12px_40px_rgba(0,0,0,0.85)] text-center backdrop-blur-md">
          <div className="text-[10px] font-mono uppercase tracking-[0.2em] text-emerald-300 mb-0.5">
            DHAKA CITY MIRROR · 6-HOUR EARLY ACTION DIGITAL TWIN
          </div>
          <div className="text-sm sm:text-base font-bold text-white tracking-wide">
            &ldquo;We didn&apos;t just predict the flood. We showed the city what to do 6 hours early.&rdquo;
          </div>
        </div>
      )}
    </div>
  );
};
