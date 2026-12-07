import React, { useEffect, useRef } from "react";
import { MapboxOverlay } from "@deck.gl/mapbox";
import { ScatterplotLayer } from "@deck.gl/layers";
import maplibregl from "maplibre-gl";
import "maplibre-gl/dist/maplibre-gl.css";
import { tileUrlTemplate } from "../api/client";
import type { FloodCellPoint, HotspotMeta, LayerVisibility } from "../types/api";

interface MapCanvasProps {
  bbox: [number, number, number, number];
  hotspots: Record<string, HotspotMeta>;
  visibility: LayerVisibility;
  floodCells?: FloodCellPoint[];
  onMapReady?: (loadMs: number) => void;
}

export const MapCanvas: React.FC<MapCanvasProps> = ({
  bbox,
  hotspots,
  visibility,
  floodCells = [],
  onMapReady,
}) => {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const mapRef = useRef<maplibregl.Map | null>(null);
  const deckOverlayRef = useRef<MapboxOverlay | null>(null);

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
        hospitals: { type: "vector", tiles: [tileUrlTemplate("hospitals")], minzoom: 10, maxzoom: 16 },
        schools: { type: "vector", tiles: [tileUrlTemplate("schools")], minzoom: 11, maxzoom: 16 },
        substations: { type: "vector", tiles: [tileUrlTemplate("substations")], minzoom: 10, maxzoom: 16 },
        pumps: { type: "vector", tiles: [tileUrlTemplate("pumps")], minzoom: 10, maxzoom: 16 },
      },
      layers: [
        {
          id: "bg",
          type: "background",
          paint: { "background-color": "#060a12" },
        },
        {
          id: "wards-fill",
          type: "fill",
          source: "wards",
          "source-layer": "wards",
          paint: {
            "fill-color": "#0d1729",
            "fill-opacity": 0.72,
          },
        },
        {
          id: "wards-outline",
          type: "line",
          source: "wards",
          "source-layer": "wards",
          paint: {
            "line-color": "#1e3a5f",
            "line-width": 1.2,
            "line-dasharray": [3, 2],
          },
        },
        {
          id: "buildings-fill",
          type: "fill",
          source: "buildings",
          "source-layer": "buildings",
          minzoom: 13,
          paint: {
            "fill-color": "#162238",
            "fill-opacity": 0.65,
            "fill-outline-color": "#1f3252",
          },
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
              "#2a3f5c",
              "#1c2c42",
            ],
            "line-width": [
              "interpolate",
              ["linear"],
              ["zoom"],
              11,
              ["match", ["get", "highway"], "trunk", 2.4, "primary", 2.0, "secondary", 1.3, 0.6],
              15,
              ["match", ["get", "highway"], "trunk", 5.5, "primary", 4.5, "secondary", 3.0, 1.4],
            ],
          },
        },
        {
          id: "schools-pts",
          type: "circle",
          source: "schools",
          "source-layer": "schools",
          paint: {
            "circle-radius": 3.2,
            "circle-color": "#64748b",
            "circle-stroke-width": 1,
            "circle-stroke-color": "#060a12",
          },
        },
        {
          id: "pumps-pts",
          type: "circle",
          source: "pumps",
          "source-layer": "pumps",
          paint: {
            "circle-radius": 6,
            "circle-color": "#06b6d4",
            "circle-stroke-width": 2,
            "circle-stroke-color": "#ecfeff",
          },
        },
        {
          id: "substations-pts",
          type: "circle",
          source: "substations",
          "source-layer": "substations",
          paint: {
            "circle-radius": 7,
            "circle-color": "#f59e0b",
            "circle-stroke-width": 2,
            "circle-stroke-color": "#fef3c7",
          },
        },
        {
          id: "hospitals-pts",
          type: "circle",
          source: "hospitals",
          "source-layer": "hospitals",
          paint: {
            "circle-radius": ["case", ["==", ["get", "type"], "tertiary"], 7.5, 5],
            "circle-color": "#10b981",
            "circle-stroke-width": 2,
            "circle-stroke-color": "#ecfdf5",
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
      const elapsed = Math.round(performance.now() - t0);
      onMapReady?.(elapsed);

      // Add hotspot rings (Mirpur-10, Dhanmondi 27, Shantinagar)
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
          "circle-radius": 18,
          "circle-color": "rgba(56,189,248,0.10)",
          "circle-stroke-width": 1.6,
          "circle-stroke-color": "#38bdf8",
        },
      });
    });

    // Click popup inspection for hospitals, substations, pumps, roads
    const popup = new maplibregl.Popup({ closeButton: true, closeOnClick: true });
    for (const lid of ["hospitals-pts", "substations-pts", "pumps-pts", "roads-base"]) {
      map.on("click", lid, (e) => {
        const f = e.features?.[0];
        if (!f) return;
        const p = f.properties || {};
        const title = p.name || p.id || lid;
        const meta = Object.entries(p)
          .filter(([k]) => !["u", "v", "key", "osmid"].includes(k))
          .slice(0, 6)
          .map(([k, v]) => `<div><span class="text-slate-400">${k}:</span> <b>${v}</b></div>`)
          .join("");
        popup
          .setLngLat(e.lngLat)
          .setHTML(`<div class="font-semibold text-sky-300 mb-1">${title}</div>${meta}`)
          .addTo(map);
      });
      map.on("mouseenter", lid, () => {
        map.getCanvas().style.cursor = "pointer";
      });
      map.on("mouseleave", lid, () => {
        map.getCanvas().style.cursor = "";
      });
    }

    mapRef.current = map;
    return () => {
      deckOverlayRef.current = null;
      map.remove();
      mapRef.current = null;
    };
  }, []);

  useEffect(() => {
    const overlay = deckOverlayRef.current;
    if (!overlay) return;
    const layers = [];
    if (visibility.flood && floodCells.length > 0) {
      layers.push(
        new ScatterplotLayer<FloodCellPoint>({
          id: "flood-depth-gpu",
          data: floodCells,
          pickable: true,
          radiusUnits: "meters",
          getPosition: (d) => [d.lon, d.lat],
          getRadius: (d) => Math.min(48, 28 + d.depth_m * 16),
          getFillColor: (d) => {
            if (d.depth_m > 0.5) return [239, 68, 68, 175]; // >0.5m critical road closure red
            if (d.depth_m >= 0.2) return [14, 165, 233, 155]; // 0.2-0.5m flooded cyan-blue
            return [56, 189, 248, 95]; // shallow surface ponding
          },
          updateTriggers: { getFillColor: [floodCells.length] },
        })
      );
    }
    overlay.setProps({ layers });
  }, [floodCells, visibility.flood]);

  useEffect(() => {
    const map = mapRef.current;
    if (!map || !map.isStyleLoaded()) return;
    const toggle = (id: string, on: boolean) => {
      if (map.getLayer(id)) map.setLayoutProperty(id, "visibility", on ? "visible" : "none");
    };
    toggle("hospitals-pts", visibility.hospitals);
    toggle("substations-pts", visibility.power);
    toggle("pumps-pts", visibility.pumps);
    toggle("schools-pts", visibility.schools);
  }, [visibility]);

  return <div ref={containerRef} className="w-full h-full" />;
};
