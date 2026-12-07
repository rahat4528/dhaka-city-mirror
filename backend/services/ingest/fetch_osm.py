"""Layer 1 Ingestion: Fetch and cache real OpenStreetMap features for the Dhaka pilot bbox.

Extracts:
- Drivable road network (with names, highway class, lanes, free-flow speed, ward assignment)
- Hospitals (amenity=hospital, healthcare=hospital)
- Schools (amenity=school)
- Substations (power=substation)
- Drainage/pumping features (waterway=drain|canal, man_made=pumping_station)
- Building footprints (sampled/simplified for feeder assignment and urban basemap)

Attribution: © OpenStreetMap contributors (ODbL).
"""

from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import geopandas as gpd
import networkx as nx
import osmnx as ox
import pandas as pd
from shapely.geometry import Point, box

from config.settings import (
    PILOT_WARDS,
    ROAD_CLASS_DEFAULTS,
    get_settings,
)

logger = logging.getLogger(__name__)


def _first_str(val: Any, default: str = "") -> str:
    """Safely normalize OSM tag values (which may be list, float NaN, or str)."""
    if val is None:
        return default
    if isinstance(val, list):
        val = val[0] if val else default
    if isinstance(val, float) and pd.isna(val):
        return default
    text = str(val).strip()
    return text if text else default


def _parse_numeric(val: Any, default: float) -> float:
    """Extract leading numeric value from an OSM tag like '40 km/h' or ['2', '3']."""
    raw = _first_str(val, "")
    if not raw:
        return default
    token = raw.split()[0].split(";")[0].replace(",", ".")
    try:
        parsed = float(token)
        return parsed if parsed > 0 else default
    except ValueError:
        return default


def _assign_ward(lon: float, lat: float) -> str:
    """Assign a coordinate to the nearest pilot ward."""
    for ward in PILOT_WARDS:
        w, s, e, n = ward["bbox"]
        if w <= lon <= e and s <= lat <= n:
            return str(ward["id"])
    # Fallback to nearest ward centroid inside pilot bbox
    best_id = PILOT_WARDS[0]["id"]
    best_dist = float("inf")
    for ward in PILOT_WARDS:
        w, s, e, n = ward["bbox"]
        cx, cy = (w + e) / 2.0, (s + n) / 2.0
        dist = (lon - cx) ** 2 + (lat - cy) ** 2
        if dist < best_dist:
            best_dist = dist
            best_id = str(ward["id"])
    return best_id


def _features_from_bbox_safe(
    bbox_wsen: tuple[float, float, float, float],
    tags: dict[str, Any],
) -> gpd.GeoDataFrame:
    """Fetch OSM features using OSMnx v2 bbox=(west, south, east, north) with empty-result handling."""
    try:
        gdf = ox.features_from_bbox(bbox=bbox_wsen, tags=tags)
        if gdf.empty:
            return gpd.GeoDataFrame(geometry=[], crs="EPSG:4326")
        return gdf.to_crs("EPSG:4326")
    except Exception as exc:
        logger.warning("OSMnx feature fetch for %s returned empty or failed: %s", tags, exc)
        return gpd.GeoDataFrame(geometry=[], crs="EPSG:4326")


def _to_point_gdf(
    raw_gdf: gpd.GeoDataFrame,
    prefix: str,
    default_name: str,
    extra_cols: dict[str, Any] | None = None,
    min_name_preferred: bool = False,
) -> gpd.GeoDataFrame:
    """Normalize OSM polygon/point features into clean point GeoDataFrame."""
    records: list[dict[str, Any]] = []
    if raw_gdf.empty:
        return gpd.GeoDataFrame(
            columns=["id", "name", "ward", "source", "is_synthetic", "geometry"],
            geometry="geometry",
            crs="EPSG:4326",
        )

    # Project briefly for accurate centroid computation
    proj = raw_gdf.to_crs("EPSG:32646")
    centroids = proj.geometry.centroid.to_crs("EPSG:4326")

    seen_coords: set[tuple[int, int]] = set()
    idx_counter = 1
    for (_, row), pt in zip(raw_gdf.iterrows(), centroids):
        if pt is None or pt.is_empty:
            continue
        # Deduplicate points within ~35m
        key = (round(pt.x * 3000), round(pt.y * 3000))
        if key in seen_coords:
            continue
        name = _first_str(row.get("name") or row.get("name:en"), "")
        if min_name_preferred and not name:
            continue
        seen_coords.add(key)
        item: dict[str, Any] = {
            "id": f"{prefix}_{idx_counter:04d}",
            "name": name or f"{default_name} #{idx_counter}",
            "ward": _assign_ward(pt.x, pt.y),
            "lon": round(float(pt.x), 6),
            "lat": round(float(pt.y), 6),
            "source": "osm_real",
            "is_synthetic": False,
            "geometry": Point(pt.x, pt.y),
        }
        if extra_cols:
            for col, fn in extra_cols.items():
                item[col] = fn(row)
        records.append(item)
        idx_counter += 1

    if not records:
        return gpd.GeoDataFrame(
            columns=["id", "name", "ward", "lon", "lat", "source", "is_synthetic", "geometry"],
            geometry="geometry",
            crs="EPSG:4326",
        )
    return gpd.GeoDataFrame(records, geometry="geometry", crs="EPSG:4326")


def fetch_osm_data(force: bool = False) -> dict[str, Any]:
    """Download real OSM data for the Dhaka pilot bbox and cache to /data/osm."""
    settings = get_settings()
    out_dir: Path = settings.osm_dir
    out_dir.mkdir(parents=True, exist_ok=True)
    meta_path = out_dir / "osm_metadata.json"

    if meta_path.exists() and not force:
        logger.info("Using cached OSM data at %s", out_dir)
        return json.loads(meta_path.read_text(encoding="utf-8"))

    ox.settings.use_cache = True
    ox.settings.cache_folder = str(out_dir / "_osmnx_http_cache")
    ox.settings.requests_timeout = 180

    bbox_wsen = settings.bbox_tuple  # (west, south, east, north)
    logger.info("Fetching OSM drive road network for bbox %s ...", bbox_wsen)

    G = ox.graph_from_bbox(
        bbox=bbox_wsen,
        network_type="drive",
        simplify=True,
        retain_all=False,
    )
    # Keep largest strongly connected component so bidirectional ambulance routing never hits dead-end islands
    largest_cc = max(nx.strongly_connected_components(G), key=len)
    G = G.subgraph(largest_cc).copy()

    graphml_path = out_dir / "road_network.graphml"
    ox.save_graphml(G, filepath=graphml_path)

    nodes_gdf, edges_gdf = ox.graph_to_gdfs(G, nodes=True, edges=True)
    edges_gdf = edges_gdf.reset_index().to_crs("EPSG:4326")

    # Normalize road attributes
    road_records: list[dict[str, Any]] = []
    for idx, row in edges_gdf.iterrows():
        hwy = _first_str(row.get("highway"), "residential")
        defaults = ROAD_CLASS_DEFAULTS.get(hwy, ROAD_CLASS_DEFAULTS["residential"])
        name = _first_str(row.get("name"), "")
        if not name:
            name = f"{hwy.replace('_', ' ').title()} Road ({int(row['u']) % 10000})"
        lanes = int(round(_parse_numeric(row.get("lanes"), defaults["lanes"])))
        lanes = max(1, min(lanes, 8))
        speed_kmh = _parse_numeric(row.get("maxspeed"), defaults["speed_kmh"])
        speed_kmh = max(settings.min_speed_kmh, min(speed_kmh, 60.0))
        length_m = float(row.get("length") or 50.0)
        geom = row.geometry
        mid = geom.interpolate(0.5, normalized=True)
        ward_id = _assign_ward(mid.x, mid.y)
        road_records.append(
            {
                "id": f"R_{idx + 1:05d}",
                "u": int(row["u"]),
                "v": int(row["v"]),
                "key": int(row["key"]),
                "osmid": _first_str(row.get("osmid"), str(idx)),
                "name": name,
                "highway": hwy,
                "lanes": lanes,
                "free_flow_speed_kmh": round(speed_kmh, 1),
                "speed_kmh": round(speed_kmh, 1),
                "capacity_vph": round(defaults["capacity_vph"] * (lanes / defaults["lanes"]), 1),
                "length_m": round(length_m, 2),
                "ward": ward_id,
                "flood_depth_m": 0.0,
                "status": "open",
                "source": "osm_real",
                "is_synthetic": False,
                "geometry": geom,
            }
        )

    roads_gdf = gpd.GeoDataFrame(road_records, geometry="geometry", crs="EPSG:4326")
    roads_gdf.to_file(out_dir / "roads.geojson", driver="GeoJSON")
    roads_gdf.to_parquet(out_dir / "roads.parquet", index=False)

    # Hospitals
    logger.info("Fetching OSM hospitals...")
    raw_hospitals = _features_from_bbox_safe(
        bbox_wsen, {"amenity": "hospital"}
    )
    hospitals_gdf = _to_point_gdf(
        raw_hospitals,
        prefix="HOSP",
        default_name="Dhaka Hospital",
        extra_cols={
            "type": lambda r: (
                "tertiary"
                if any(
                    kw in _first_str(r.get("name"), "").lower()
                    for kw in ["medical college", "bsmmu", "suhrawardy", "heart foundation", "square", "birdem", "nicvd", "dmch"]
                )
                else "general"
            ),
            "beds_est": lambda r: (
                600
                if "medical college" in _first_str(r.get("name"), "").lower()
                else 250
            ),
            "reachable": lambda _r: True,
            "stress_index": lambda _r: 0.15,
        },
        min_name_preferred=True,
    )
    # Keep focused pilot hospitals (limit to top 28 named real hospitals including DMCH & Mirpur/Dhanmondi anchors)
    if len(hospitals_gdf) > 28:
        priority_mask = hospitals_gdf["type"] == "tertiary"
        priority_df = hospitals_gdf[priority_mask]
        others_df = hospitals_gdf[~priority_mask].head(max(0, 28 - len(priority_df)))
        hospitals_gdf = gpd.GeoDataFrame(
            pd.concat([priority_df, others_df], ignore_index=True),
            geometry="geometry",
            crs="EPSG:4326",
        )
    hospitals_gdf.to_file(out_dir / "hospitals.geojson", driver="GeoJSON")
    hospitals_gdf.to_parquet(out_dir / "hospitals.parquet", index=False)

    # Schools
    logger.info("Fetching OSM schools...")
    raw_schools = _features_from_bbox_safe(bbox_wsen, {"amenity": "school"})
    schools_gdf = _to_point_gdf(
        raw_schools,
        prefix="SCH",
        default_name="School",
        min_name_preferred=True,
    )
    if len(schools_gdf) > 80:
        schools_gdf = schools_gdf.head(80).copy()
    schools_gdf.to_file(out_dir / "schools.geojson", driver="GeoJSON")
    schools_gdf.to_parquet(out_dir / "schools.parquet", index=False)

    # Substations (real OSM power=substation)
    logger.info("Fetching OSM substations...")
    raw_subs = _features_from_bbox_safe(bbox_wsen, {"power": "substation"})
    subs_gdf = _to_point_gdf(
        raw_subs,
        prefix="SUB_OSM",
        default_name="DESCO/DPDC Substation",
        extra_cols={
            "operator": lambda r: _first_str(r.get("operator"), "DPDC/DESCO"),
            "voltage": lambda r: _first_str(r.get("voltage"), "33000;11000"),
        },
        min_name_preferred=False,
    )
    subs_gdf.to_file(out_dir / "substations.geojson", driver="GeoJSON")
    subs_gdf.to_parquet(out_dir / "substations.parquet", index=False)

    # Drainage & pumping stations tagged in OSM
    logger.info("Fetching OSM drainage waterways & pumping stations...")
    raw_drains = _features_from_bbox_safe(
        bbox_wsen,
        {"waterway": ["drain", "canal", "ditch"], "man_made": "pumping_station"},
    )
    if not raw_drains.empty:
        drain_clean = raw_drains[["geometry"]].copy()
        drain_clean["name"] = [
            _first_str(raw_drains.iloc[i].get("name"), f"OSM Drain {i + 1}")
            for i in range(len(raw_drains))
        ]
        drain_clean["feature_type"] = [
            _first_str(
                raw_drains.iloc[i].get("man_made") or raw_drains.iloc[i].get("waterway"),
                "drain",
            )
            for i in range(len(raw_drains))
        ]
        drain_clean["source"] = "osm_real"
        drain_clean = drain_clean.reset_index(drop=True)
    else:
        drain_clean = gpd.GeoDataFrame(
            columns=["name", "feature_type", "source", "geometry"],
            geometry="geometry",
            crs="EPSG:4326",
        )
    drain_clean.to_file(out_dir / "drainage_osm.geojson", driver="GeoJSON")

    # Buildings (real OSM footprints — query civic/commercial/institutional building classes for fast Overpass & lean MVT)
    logger.info("Fetching OSM buildings (civic/commercial/institutional classes)...")
    raw_buildings = _features_from_bbox_safe(
        bbox_wsen,
        {
            "building": [
                "commercial",
                "office",
                "public",
                "hospital",
                "school",
                "university",
                "government",
                "civic",
            ]
        },
    )
    if not raw_buildings.empty:
        poly_only = raw_buildings[raw_buildings.geometry.type.isin(["Polygon", "MultiPolygon"])].copy()
        # Deterministic subsample if huge so GeoJSON/MVT stays fast on a slow laptop
        if len(poly_only) > 4500:
            poly_only = poly_only.sample(n=4500, random_state=settings.random_seed)
        proj_b = poly_only.to_crs("EPSG:32646")
        areas = proj_b.geometry.area.round(1)
        cent = proj_b.geometry.centroid.to_crs("EPSG:4326")
        simp_geom = poly_only.geometry.simplify(0.00003, preserve_topology=True)
        b_records: list[dict[str, Any]] = []
        for idx_b, (geom, area_m2, c_pt) in enumerate(zip(simp_geom, areas, cent), start=1):
            if geom is None or geom.is_empty:
                continue
            b_records.append(
                {
                    "id": f"BLD_{idx_b:05d}",
                    "ward": _assign_ward(c_pt.x, c_pt.y),
                    "area_m2": float(area_m2),
                    "lon": round(float(c_pt.x), 6),
                    "lat": round(float(c_pt.y), 6),
                    "source": "osm_real",
                    "is_synthetic": False,
                    "geometry": geom,
                }
            )
        buildings_gdf = gpd.GeoDataFrame(b_records, geometry="geometry", crs="EPSG:4326")
    else:
        buildings_gdf = gpd.GeoDataFrame(
            columns=["id", "ward", "area_m2", "lon", "lat", "source", "is_synthetic", "geometry"],
            geometry="geometry",
            crs="EPSG:4326",
        )
    buildings_gdf.to_file(out_dir / "buildings.geojson", driver="GeoJSON")
    buildings_gdf.to_parquet(out_dir / "buildings.parquet", index=False)

    # Also save pilot bbox GeoJSON for UI outline
    bbox_gdf = gpd.GeoDataFrame(
        [{"name": "Dhaka City Mirror Pilot Zone", "geometry": box(*bbox_wsen)}],
        crs="EPSG:4326",
    )
    bbox_gdf.to_file(out_dir / "pilot_bbox.geojson", driver="GeoJSON")

    metadata = {
        "fetched_at_utc": datetime.now(timezone.utc).isoformat(),
        "bbox_wsen": list(bbox_wsen),
        "attribution": "© OpenStreetMap contributors (ODbL)",
        "counts": {
            "road_nodes": int(len(nodes_gdf)),
            "road_segments": int(len(roads_gdf)),
            "total_road_km": round(float(roads_gdf["length_m"].sum() / 1000.0), 2),
            "hospitals": int(len(hospitals_gdf)),
            "schools": int(len(schools_gdf)),
            "substations_osm": int(len(subs_gdf)),
            "drainage_osm": int(len(drain_clean)),
            "buildings_sampled": int(len(buildings_gdf)),
        },
    }
    meta_path.write_text(json.dumps(metadata, indent=2), encoding="utf-8")
    logger.info("OSM ingestion complete: %s", metadata["counts"])
    return metadata


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    print(json.dumps(fetch_osm_data(force=True), indent=2))
