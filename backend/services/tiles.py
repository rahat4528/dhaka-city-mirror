"""Vector tile (MVT) server for Dhaka City Mirror — zero external tile CDN (Rule R7).

Primary path: PostGIS ST_AsMVT + ST_AsMVTGeom with zoom-aware geometry simplification.
Offline/local fallback: Identical MVT protobuf tiles encoded directly from /data/seed
GeoParquet layers via mapbox-vector-tile so the dark command-centre basemap renders
identically even without a local PostgreSQL daemon.
"""

from __future__ import annotations

import logging
import math
from functools import lru_cache
from typing import Any

import geopandas as gpd
import mapbox_vector_tile
from shapely import clip_by_rect
from shapely.geometry import box

from backend.db.connection import check_db_available, get_db_conn
from config.settings import get_settings

logger = logging.getLogger(__name__)

VALID_LAYERS = ("wards", "buildings", "roads", "hospitals", "schools", "substations", "pumps")
MAJOR_ROAD_CLASSES = {
    "trunk",
    "trunk_link",
    "primary",
    "primary_link",
    "secondary",
    "secondary_link",
    "tertiary",
    "tertiary_link",
}

# PostGIS ST_AsMVT SQL queries per layer (simplified geometries scaled by zoom)
MVT_SQL_TEMPLATES: dict[str, str] = {
    "wards": """
        WITH bounds AS (SELECT ST_TileEnvelope(%s, %s, %s) AS geom),
        mvtgeom AS (
            SELECT
                id, name, zone, population, imperviousness, is_synthetic,
                ST_AsMVTGeom(
                    ST_SimplifyPreserveTopology(ST_Transform(w.geom, 3857), %s),
                    bounds.geom, 4096, 64, true
                ) AS geom
            FROM wards w, bounds
            WHERE ST_Intersects(ST_Transform(w.geom, 3857), bounds.geom)
        )
        SELECT ST_AsMVT(mvtgeom.*, 'wards', 4096, 'geom') FROM mvtgeom;
    """,
    "buildings": """
        WITH bounds AS (SELECT ST_TileEnvelope(%s, %s, %s) AS geom),
        mvtgeom AS (
            SELECT
                id, ward, substation_id, area_m2,
                ST_AsMVTGeom(
                    ST_SimplifyPreserveTopology(ST_Transform(b.geom, 3857), %s),
                    bounds.geom, 4096, 32, true
                ) AS geom
            FROM buildings b, bounds
            WHERE ST_Intersects(ST_Transform(b.geom, 3857), bounds.geom)
        )
        SELECT ST_AsMVT(mvtgeom.*, 'buildings', 4096, 'geom') FROM mvtgeom;
    """,
    "roads": """
        WITH bounds AS (SELECT ST_TileEnvelope(%s, %s, %s) AS geom),
        mvtgeom AS (
            SELECT
                id, name, highway, lanes, speed_kmh, free_flow_speed_kmh,
                length_m, ward, flood_depth_m, status,
                ST_AsMVTGeom(
                    ST_SimplifyPreserveTopology(ST_Transform(r.geom, 3857), %s),
                    bounds.geom, 4096, 64, true
                ) AS geom
            FROM roads r, bounds
            WHERE ST_Intersects(ST_Transform(r.geom, 3857), bounds.geom)
              AND (%s >= 13 OR r.highway IN ('trunk','trunk_link','primary','primary_link','secondary','secondary_link','tertiary','tertiary_link'))
        )
        SELECT ST_AsMVT(mvtgeom.*, 'roads', 4096, 'geom') FROM mvtgeom;
    """,
    "hospitals": """
        WITH bounds AS (SELECT ST_TileEnvelope(%s, %s, %s) AS geom),
        mvtgeom AS (
            SELECT
                id, name, ward, type, beds_est, substation_id, reachable, stress_index,
                ST_AsMVTGeom(ST_Transform(h.geom, 3857), bounds.geom, 4096, 64, true) AS geom
            FROM hospitals h, bounds
            WHERE ST_Intersects(ST_Transform(h.geom, 3857), bounds.geom)
        )
        SELECT ST_AsMVT(mvtgeom.*, 'hospitals', 4096, 'geom') FROM mvtgeom;
    """,
    "schools": """
        WITH bounds AS (SELECT ST_TileEnvelope(%s, %s, %s) AS geom),
        mvtgeom AS (
            SELECT
                id, name, ward,
                ST_AsMVTGeom(ST_Transform(s.geom, 3857), bounds.geom, 4096, 64, true) AS geom
            FROM schools s, bounds
            WHERE ST_Intersects(ST_Transform(s.geom, 3857), bounds.geom)
        )
        SELECT ST_AsMVT(mvtgeom.*, 'schools', 4096, 'geom') FROM mvtgeom;
    """,
    "substations": """
        WITH bounds AS (SELECT ST_TileEnvelope(%s, %s, %s) AS geom),
        mvtgeom AS (
            SELECT
                id, name, operator, ward, elevation_m, capacity_mw, load_mw,
                flood_depth_m, status, is_synthetic,
                ST_AsMVTGeom(ST_Transform(s.geom, 3857), bounds.geom, 4096, 64, true) AS geom
            FROM substations s, bounds
            WHERE ST_Intersects(ST_Transform(s.geom, 3857), bounds.geom)
        )
        SELECT ST_AsMVT(mvtgeom.*, 'substations', 4096, 'geom') FROM mvtgeom;
    """,
    "pumps": """
        WITH bounds AS (SELECT ST_TileEnvelope(%s, %s, %s) AS geom),
        mvtgeom AS (
            SELECT
                id, name, ward, capacity_m3h, substation_id, powered, status, is_synthetic,
                ST_AsMVTGeom(ST_Transform(p.geom, 3857), bounds.geom, 4096, 64, true) AS geom
            FROM pumps p, bounds
            WHERE ST_Intersects(ST_Transform(p.geom, 3857), bounds.geom)
        )
        SELECT ST_AsMVT(mvtgeom.*, 'pumps', 4096, 'geom') FROM mvtgeom;
    """,
}


def tile_bounds_3857(z: int, x: int, y: int) -> tuple[float, float, float, float]:
    """Return Web Mercator (EPSG:3857) bounding box (minx, miny, maxx, maxy) of XYZ tile."""
    origin_shift = 20037508.342789244
    tile_size = (2.0 * origin_shift) / (2**z)
    minx = -origin_shift + x * tile_size
    maxx = -origin_shift + (x + 1) * tile_size
    maxy = origin_shift - y * tile_size
    miny = origin_shift - (y + 1) * tile_size
    return (minx, miny, maxx, maxy)


def _simplify_tolerance_m(z: int) -> float:
    """Zoom-dependent simplification tolerance in Web Mercator metres."""
    if z >= 15:
        return 1.5
    if z >= 13:
        return 4.0
    if z >= 11:
        return 12.0
    return 25.0


@lru_cache(maxsize=8)
def _load_seed_layer_3857(layer: str) -> gpd.GeoDataFrame:
    """Load and cache seed layer projected to EPSG:3857 for fast local MVT serving."""
    settings = get_settings()
    pq = settings.seed_dir / f"{layer}.parquet"
    gj = settings.seed_dir / f"{layer}.geojson"
    if pq.exists():
        gdf = gpd.read_parquet(pq)
    elif gj.exists():
        gdf = gpd.read_file(gj)
    else:
        return gpd.GeoDataFrame(geometry=[], crs="EPSG:3857")
    if gdf.empty:
        return gpd.GeoDataFrame(geometry=[], crs="EPSG:3857")
    return gdf.to_crs("EPSG:3857")


def clear_tile_cache() -> None:
    """Clear in-memory seed layer and rendered tile caches (useful after re-ingestion)."""
    _load_seed_layer_3857.cache_clear()
    _render_mvt_local.cache_clear()


def _render_mvt_postgis(layer: str, z: int, x: int, y: int) -> bytes:
    """Fetch binary Mapbox Vector Tile directly from PostGIS ST_AsMVT."""
    sql = MVT_SQL_TEMPLATES[layer]
    tol = _simplify_tolerance_m(z)
    if layer == "roads":
        params: tuple[Any, ...] = (z, x, y, tol, z)
    elif layer in ("wards", "buildings"):
        params = (z, x, y, tol)
    else:
        params = (z, x, y)
    with get_db_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(sql, params)
            row = cur.fetchone()
            if not row or not row[0]:
                return b""
            return bytes(row[0])


MAJOR_HIGHWAYS = {
    "trunk",
    "trunk_link",
    "primary",
    "primary_link",
    "secondary",
    "secondary_link",
    "tertiary",
    "tertiary_link",
}


@lru_cache(maxsize=256)
def _render_mvt_local(layer: str, z: int, x: int, y: int) -> bytes:
    """Encode an MVT tile from /data/seed in EPSG:3857 matching PostGIS ST_AsMVT output."""
    if layer == "buildings" and z < 13:
        return b""

    gdf = _load_seed_layer_3857(layer)
    if gdf.empty:
        return b""

    minx, miny, maxx, maxy = tile_bounds_3857(z, x, y)
    tile_w = maxx - minx
    buf = tile_w * 0.04
    clip_box = box(minx - buf, miny - buf, maxx + buf, maxy + buf)

    # Spatial index filter
    cand_idx = list(gdf.sindex.intersection(clip_box.bounds))
    if not cand_idx:
        return b""

    subset = gdf.iloc[cand_idx]
    if layer == "roads" and z < 13 and "highway" in subset.columns:
        subset = subset[subset["highway"].isin(MAJOR_HIGHWAYS)]
        if subset.empty:
            return b""
    tol = _simplify_tolerance_m(z)
    features: list[dict[str, Any]] = []
    prop_cols = [c for c in subset.columns if c != "geometry"]
    records = subset[prop_cols].to_dict(orient="records")
    geoms = subset.geometry.tolist()

    for geom, raw_props in zip(geoms, records):
        if geom is None or geom.is_empty or not geom.intersects(clip_box):
            continue
        clipped = geom.intersection(clip_box)
        if clipped.is_empty:
            continue
        if layer in ("wards", "buildings", "roads") and tol > 0:
            clipped = clipped.simplify(tol, preserve_topology=True)
            if clipped.is_empty:
                continue
        props = {
            k: (v if isinstance(v, (bool, int, float, str)) else str(v))
            for k, v in raw_props.items()
            if v is not None and not (isinstance(v, float) and math.isnan(v))
        }
        features.append({"geometry": clipped, "properties": props})

    if not features:
        return b""

    return mapbox_vector_tile.encode(
        [{"name": layer, "features": features}],
        default_options={
            "quantize_bounds": (minx, miny, maxx, maxy),
            "extents": 4096,
            "y_coord_down": False,
        },
    )


def get_vector_tile(layer: str, z: int, x: int, y: int) -> tuple[bytes, str]:
    """Return (mvt_bytes, source_backend) for the requested layer and XYZ tile."""
    if layer not in VALID_LAYERS:
        raise ValueError(f"Unknown tile layer '{layer}'. Valid layers: {VALID_LAYERS}")
    if check_db_available():
        return _render_mvt_postgis(layer, z, x, y), "postgis_st_asmvt"
    settings = get_settings()
    if settings.allow_local_fallback:
        return _render_mvt_local(layer, z, x, y), "local_seed_mvt"
    raise RuntimeError("PostGIS database is unavailable and ALLOW_LOCAL_FALLBACK is false.")
