"""Layer 3a: Vectorised 50m Urban Pluvial Flood Engine for Dhaka City Mirror.

Physics & Design:
- 50m grid derived from real Copernicus GLO-30 / SRTM 30m DEM (214 x 134 = 28,676 cells).
- Documented per-hotspot elevation corrections from config/calibration.json compensate for
  30m satellite DEM rooftop bias in dense Dhaka (Mirpur-10, Dhanmondi 27, Shantinagar, Kazipara).
- 10-minute time step over a 6-hour horizon (36 steps), 100% vectorised NumPy (<0.2s per 6h run).
- Each step:
    1. Rainfall input via normalized monsoon design hyetograph * runoff_coefficient
    2. Drainage removal = (base_drain + active_wasa_pumps + deployed_mobile_pumps) * backwater_factor
       (unpowered pumps drop to residual gravity drainage via pump_unpowered_drain_factor)
    3. Mass-conserving water-surface D8 steepest-descent surface routing
- Extracts max flood depth per OSM road segment at +30, +60, +120 minutes and across all steps.
"""

from __future__ import annotations

import logging
import math
import time
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Any

import geopandas as gpd
import numpy as np
import rasterio

from config.settings import (
    PILOT_WARDS,
    VALIDATION_HOTSPOTS,
    get_settings,
    load_calibration,
)

logger = logging.getLogger(__name__)

# 8 D8 neighbour offsets: (dr, dc, distance_factor)
_D8_OFFSETS: tuple[tuple[int, int, float], ...] = (
    (-1, 0, 1.0),
    (1, 0, 1.0),
    (0, -1, 1.0),
    (0, 1, 1.0),
    (-1, -1, math.sqrt(2.0)),
    (-1, 1, math.sqrt(2.0)),
    (1, -1, math.sqrt(2.0)),
    (1, 1, math.sqrt(2.0)),
)


def classify_road_status(depth_m: float, manually_closed: bool = False) -> str:
    """Classify a road segment's live status using config thresholds (0.05m, 0.20m, 0.50m)."""
    settings = get_settings()
    if manually_closed or depth_m > settings.road_closed_depth_m:
        return "closed"
    if depth_m >= settings.road_flooded_depth_m:
        return "flooded"
    if depth_m >= settings.road_slow_depth_m:
        return "slow"
    return "open"


def compute_backwater_efficiency(river_level_m: float) -> float:
    """Compute stormwater outfall efficiency (0.15 to 1.0) as a function of Buriganga/Turag level."""
    settings = get_settings()
    if river_level_m <= settings.river_base_level_m:
        return 1.0
    if river_level_m >= settings.river_critical_level_m:
        return settings.river_backwater_min_efficiency
    frac = (river_level_m - settings.river_base_level_m) / (
        settings.river_critical_level_m - settings.river_base_level_m
    )
    return float(1.0 - frac * (1.0 - settings.river_backwater_min_efficiency))


def build_design_hyetograph(
    rain_mm: float,
    duration_hours: float,
    num_steps: int,
    step_min: int,
    peak_position: float = 0.45,
    peak_sharpness: float = 2.2,
) -> np.ndarray:
    """Generate a normalized monsoon storm hyetograph (mm per step) summing exactly to rain_mm."""
    rain_steps = np.zeros(num_steps, dtype=np.float32)
    if rain_mm <= 0.0 or duration_hours <= 0.0:
        return rain_steps
    storm_steps = max(1, min(num_steps, int(round((duration_hours * 60.0) / step_min))))
    if storm_steps == 1:
        rain_steps[0] = float(rain_mm)
        return rain_steps
    u = np.linspace(0.05, 0.95, storm_steps, dtype=np.float64)
    # Asymmetric Chicago-style monsoon burst peaking near peak_position
    weights = np.exp(-0.5 * ((u - peak_position) / (0.28 / max(0.5, peak_sharpness / 2.0))) ** 2)
    weights = weights + 0.12  # continuous monsoon background intensity
    weights = weights / np.sum(weights)
    rain_steps[:storm_steps] = (weights * rain_mm).astype(np.float32)
    return rain_steps


def d8_route_mass_conserving(
    depth: np.ndarray,
    elevation: np.ndarray,
    flow_fraction: float,
) -> np.ndarray:
    """One vectorised, strictly mass-conserving water-surface D8 steepest-descent step.

    Boundary cells keep reflective (closed) boundaries so total water volume is preserved
    to floating-point precision: sum(new_depth) == sum(depth).
    """
    rows, cols = depth.shape
    surface = elevation + depth

    best_slope = np.zeros((rows, cols), dtype=np.float32)
    best_drop = np.zeros((rows, cols), dtype=np.float32)
    best_dir = np.full((rows, cols), -1, dtype=np.int8)

    for k, (dr, dc, dist_f) in enumerate(_D8_OFFSETS):
        r_src_start = max(0, -dr)
        r_src_end = rows - max(0, dr)
        c_src_start = max(0, -dc)
        c_src_end = cols - max(0, dc)

        r_dst_start = max(0, dr)
        r_dst_end = rows - max(0, -dr)
        c_dst_start = max(0, dc)
        c_dst_end = cols - max(0, -dc)

        drop = surface[r_src_start:r_src_end, c_src_start:c_src_end] - surface[
            r_dst_start:r_dst_end, c_dst_start:c_dst_end
        ]
        slope = drop / np.float32(dist_f)

        view_best = best_slope[r_src_start:r_src_end, c_src_start:c_src_end]
        better = slope > view_best
        view_best[better] = slope[better]
        best_drop[r_src_start:r_src_end, c_src_start:c_src_end][better] = drop[better]
        best_dir[r_src_start:r_src_end, c_src_start:c_src_end][better] = np.int8(k)

    # Cap outflow at half the head difference and available depth for stability & positivity
    outflow = np.where(
        best_dir >= 0,
        np.minimum(depth, np.maximum(np.float32(0.0), best_drop * np.float32(0.5)))
        * np.float32(flow_fraction),
        np.float32(0.0),
    ).astype(np.float32)

    new_depth = depth - outflow

    for k, (dr, dc, _) in enumerate(_D8_OFFSETS):
        r_src_start = max(0, -dr)
        r_src_end = rows - max(0, dr)
        c_src_start = max(0, -dc)
        c_src_end = cols - max(0, dc)

        r_dst_start = max(0, dr)
        r_dst_end = rows - max(0, -dr)
        c_dst_start = max(0, dc)
        c_dst_end = cols - max(0, -dc)

        dir_slice = best_dir[r_src_start:r_src_end, c_src_start:c_src_end]
        flow_slice = np.where(dir_slice == k, outflow[r_src_start:r_src_end, c_src_start:c_src_end], 0.0)
        new_depth[r_dst_start:r_dst_end, c_dst_start:c_dst_end] += flow_slice

    return new_depth


@dataclass
class FloodSimulationOutput:
    """Structured output of a 6-hour flood simulation run."""

    depth_timeline: np.ndarray  # shape (num_steps, rows, cols), float32 metres
    max_depth_grid: np.ndarray  # shape (rows, cols), float32 metres
    road_depths_snapshots: dict[int, np.ndarray]  # {30: arr, 60: arr, 120: arr}
    road_max_depths: np.ndarray  # shape (num_roads,)
    road_ids: list[str]
    road_lengths_m: np.ndarray
    hotspot_max_depths: dict[str, float]
    elapsed_s: float
    mass_balance_error_m3: float
    hyetograph_mm: list[float]
    backwater_efficiency: float
    extra: dict[str, Any] = field(default_factory=dict)


class FloodModel:
    """50m Dhaka Pilot Urban Flood Model with real DEM, pumps, backwater, and road mapping."""

    def __init__(self, calibration_override: dict[str, Any] | None = None) -> None:
        self.settings = get_settings()
        self.calibration = calibration_override or load_calibration()
        self._load_grid_and_assets()

    def _load_grid_and_assets(self) -> None:
        dem_path = self.settings.dem_dir / "dhaka_dem_50m.tif"
        with rasterio.open(dem_path) as src:
            self.raw_dem = src.read(1).astype(np.float32)
            self.rows, self.cols = self.raw_dem.shape
            self.transform = src.transform
            self.bounds = src.bounds

        # Cell centre coordinates
        self.cell_lats = np.array(
            [self.transform[5] + (r + 0.5) * self.transform[4] for r in range(self.rows)],
            dtype=np.float32,
        )
        self.cell_lons = np.array(
            [self.transform[2] + (c + 0.5) * self.transform[0] for c in range(self.cols)],
            dtype=np.float32,
        )
        self.lon_grid, self.lat_grid = np.meshgrid(self.cell_lons, self.cell_lats)

        # Apply documented hotspot DEM elevation corrections (Section 3 & calibration.json)
        self.elevation = self.raw_dem.copy()
        mid_lat_cos = math.cos(math.radians(float(np.mean(self.cell_lats))))
        for _, corr in self.calibration.get("elevation_corrections_m", {}).items():
            dx_m = (self.lon_grid - float(corr["lon"])) * 111_320.0 * mid_lat_cos
            dy_m = (self.lat_grid - float(corr["lat"])) * 111_320.0
            dist2 = dx_m * dx_m + dy_m * dy_m
            rad = float(corr["radius_m"])
            gaussian = np.exp(-0.5 * dist2 / (rad * rad)).astype(np.float32)
            self.elevation += np.float32(corr["delta_m"]) * gaussian

        # Runoff coefficient raster from ward imperviousness * calibrated urban runoff coeff
        base_runoff = float(self.calibration.get("runoff_coefficient_urban", 0.86))
        self.runoff_grid = np.full((self.rows, self.cols), base_runoff, dtype=np.float32)
        for w in PILOT_WARDS:
            ww, ws, we, wn = w["bbox"]
            mask = (
                (self.lon_grid >= ww)
                & (self.lon_grid <= we)
                & (self.lat_grid >= ws)
                & (self.lat_grid <= wn)
            )
            # Blend ward imperviousness with calibrated urban runoff coefficient
            ward_rc = np.clip(base_runoff * (0.55 + 0.52 * float(w["imperviousness"])), 0.55, 0.95)
            self.runoff_grid[mask] = np.float32(ward_rc)

        # Baseline per-cell drainage raster (mm/hr) scaled to current calibrated base capacity
        drain_path = self.settings.synthetic_dir / "drain_capacity_50m.npy"
        cal_base_drain = float(self.calibration.get("base_drain_capacity_mm_hr", 14.0))
        if drain_path.exists():
            raw_drain = np.load(drain_path).astype(np.float32)
            mean_raw = float(np.mean(raw_drain)) or 14.0
            self.base_drain_mm_hr = (raw_drain * (cal_base_drain / mean_raw)).astype(np.float32)
        else:
            self.base_drain_mm_hr = np.full((self.rows, self.cols), cal_base_drain, dtype=np.float32)

        # Precompute pump influence kernels on 50m grid for fixed WASA pump stations
        pumps_gdf = gpd.read_parquet(self.settings.seed_dir / "pumps.parquet")
        self.pumps = pumps_gdf.to_dict(orient="records")
        self.pump_kernels: dict[str, np.ndarray] = {}
        pump_rad = float(self.calibration.get("pump_service_radius_m", 650.0))
        pump_boost = float(self.calibration.get("pump_drainage_boost_mm_hr", 38.0))
        for p in self.pumps:
            dx_m = (self.lon_grid - float(p["lon"])) * 111_320.0 * mid_lat_cos
            dy_m = (self.lat_grid - float(p["lat"])) * 111_320.0
            dist2 = dx_m * dx_m + dy_m * dy_m
            cap_scale = float(p["capacity_m3h"]) / 4200.0
            kernel = (pump_boost * cap_scale * np.exp(-0.5 * dist2 / (pump_rad * pump_rad))).astype(
                np.float32
            )
            self.pump_kernels[str(p["id"])] = kernel

        # Precompute fast road -> grid cell indices mapping (start, mid, end points)
        roads_gdf = gpd.read_parquet(self.settings.seed_dir / "roads.parquet")
        self.road_ids: list[str] = roads_gdf["id"].astype(str).tolist()
        self.road_names: list[str] = roads_gdf["name"].astype(str).tolist()
        self.road_wards: list[str] = roads_gdf["ward"].astype(str).tolist()
        self.road_highways: list[str] = roads_gdf["highway"].astype(str).tolist()
        self.road_lengths_m: np.ndarray = roads_gdf["length_m"].to_numpy(dtype=np.float32)
        self.road_free_flow_kmh: np.ndarray = roads_gdf["free_flow_speed_kmh"].to_numpy(dtype=np.float32)

        # Extract 3 sample points along each road geometry (start, middle, end) for O(1) vectorised lookup
        n_roads = len(roads_gdf)
        self.road_cell_idx = np.zeros((n_roads, 3), dtype=np.int32)
        a, b, c, d, e, f = (
            self.transform.a,
            self.transform.b,
            self.transform.c,
            self.transform.d,
            self.transform.e,
            self.transform.f,
        )
        for i, geom in enumerate(roads_gdf.geometry):
            coords = list(geom.coords)
            pts = (coords[0], coords[len(coords) // 2], coords[-1])
            for j, (lon, lat) in enumerate(pts):
                col = int(np.clip((lon - c) / a, 0, self.cols - 1))
                row = int(np.clip((lat - f) / e, 0, self.rows - 1))
                self.road_cell_idx[i, j] = row * self.cols + col

        # Precompute hotspot cell masks for rapid validation & reporting
        self.hotspot_masks: dict[str, np.ndarray] = {}
        for h_key, h_meta in VALIDATION_HOTSPOTS.items():
            dx_m = (self.lon_grid - float(h_meta["lon"])) * 111_320.0 * mid_lat_cos
            dy_m = (self.lat_grid - float(h_meta["lat"])) * 111_320.0
            rad = float(h_meta["radius_m"])
            self.hotspot_masks[h_key] = (dx_m * dx_m + dy_m * dy_m) <= (rad * rad)

    def latlon_to_rowcol(self, lat: float, lon: float) -> tuple[int, int]:
        """Convert WGS84 (lat, lon) to clamped 50m grid (row, col)."""
        col = int(np.clip((lon - self.transform.c) / self.transform.a, 0, self.cols - 1))
        row = int(np.clip((lat - self.transform.f) / self.transform.e, 0, self.rows - 1))
        return row, col

    def sample_depth_at_point(self, depth_grid: np.ndarray, lat: float, lon: float, radius_cells: int = 1) -> float:
        """Return max flood depth (m) within a local cell window around (lat, lon)."""
        r, c = self.latlon_to_rowcol(lat, lon)
        r0, r1 = max(0, r - radius_cells), min(self.rows, r + radius_cells + 1)
        c0, c1 = max(0, c - radius_cells), min(self.cols, c + radius_cells + 1)
        return float(np.max(depth_grid[r0:r1, c0:c1]))

    def build_mobile_pump_boost(self, deployed_pumps: list[dict[str, Any]] | None) -> np.ndarray:
        """Rasterize user-deployed mobile dewatering pumps onto the 50m drainage grid (mm/hr)."""
        boost = np.zeros((self.rows, self.cols), dtype=np.float32)
        if not deployed_pumps:
            return boost
        mid_lat_cos = math.cos(math.radians(float(np.mean(self.cell_lats))))
        rad = float(self.settings.mobile_pump_radius_m)
        boost_per_1k = float(self.calibration.get("mobile_pump_boost_per_1000m3h_mm_hr", 22.0))
        for dp in deployed_pumps:
            lat = float(dp["lat"])
            lon = float(dp["lon"])
            cap = float(dp.get("capacity_m3h", self.settings.mobile_pump_default_capacity_m3h))
            dx_m = (self.lon_grid - lon) * 111_320.0 * mid_lat_cos
            dy_m = (self.lat_grid - lat) * 111_320.0
            dist2 = dx_m * dx_m + dy_m * dy_m
            peak_mm_hr = (cap / 1000.0) * boost_per_1k
            boost += (peak_mm_hr * np.exp(-0.5 * dist2 / (rad * rad))).astype(np.float32)
        return boost

    def compute_drain_grid(
        self,
        powered_pump_ids: set[str],
        river_level_m: float,
        mobile_pump_boost: np.ndarray | None = None,
    ) -> np.ndarray:
        """Compute active per-cell drainage capacity (mm/hr) accounting for pump power & river backwater."""
        drain = self.base_drain_mm_hr.copy()
        unpowered_factor = float(self.settings.pump_unpowered_drain_factor)
        for pid, kernel in self.pump_kernels.items():
            if pid in powered_pump_ids:
                drain += kernel
            else:
                drain += kernel * np.float32(unpowered_factor)
        if mobile_pump_boost is not None:
            drain += mobile_pump_boost
        backwater = compute_backwater_efficiency(river_level_m)
        return (drain * np.float32(backwater)).astype(np.float32)

    def step(
        self,
        depth: np.ndarray,
        rain_step_mm: float,
        drain_mm_hr: np.ndarray,
    ) -> np.ndarray:
        """Advance flood depth raster by one 10-minute step: rain -> drain -> D8 flow."""
        step_hr = self.settings.simulation_step_min / 60.0
        # 1. Add runoff (mm -> metres)
        added_m = (np.float32(rain_step_mm / 1000.0) * self.runoff_grid).astype(np.float32)
        updated = depth + added_m
        # 2. Subtract drainage (mm/hr -> metres per step)
        drained_m = (drain_mm_hr * np.float32(step_hr / 1000.0)).astype(np.float32)
        updated = np.maximum(np.float32(0.0), updated - drained_m)
        # 3. Mass-conserving water-surface D8 routing
        flow_frac = float(self.calibration.get("d8_flow_fraction_per_step", 0.42))
        return d8_route_mass_conserving(updated, self.elevation, flow_frac)

    def extract_road_depths(self, depth_grid: np.ndarray) -> np.ndarray:
        """Return max flood depth (m) per OSM road segment using precomputed cell lookup."""
        flat = depth_grid.ravel()
        return np.max(flat[self.road_cell_idx], axis=1)

    def run(
        self,
        rain_mm: float,
        duration_hours: float = 3.0,
        river_level_m: float = 4.2,
        powered_pump_ids: set[str] | None = None,
        deployed_pumps: list[dict[str, Any]] | None = None,
    ) -> FloodSimulationOutput:
        """Execute a full standalone 6-hour (36-step) flood simulation (<2s target)."""
        t0 = time.perf_counter()
        num_steps = self.settings.num_steps
        step_min = self.settings.simulation_step_min

        hyetograph = build_design_hyetograph(
            rain_mm=rain_mm,
            duration_hours=duration_hours,
            num_steps=num_steps,
            step_min=step_min,
            peak_position=float(self.calibration.get("hyetograph_peak_position", 0.45)),
            peak_sharpness=float(self.calibration.get("hyetograph_peak_sharpness", 2.2)),
        )
        all_pumps = {str(p["id"]) for p in self.pumps}
        active_pumps = all_pumps if powered_pump_ids is None else powered_pump_ids
        mobile_boost = self.build_mobile_pump_boost(deployed_pumps)
        drain_mm_hr = self.compute_drain_grid(active_pumps, river_level_m, mobile_boost)

        depth = np.zeros((self.rows, self.cols), dtype=np.float32)
        timeline = np.zeros((num_steps, self.rows, self.cols), dtype=np.float32)

        # Track D8 routing mass balance error across all steps
        total_d8_error_m3 = 0.0
        cell_area_m2 = self.settings.simulation_grid_m**2

        for s in range(num_steps):
            step_hr = step_min / 60.0
            pre_route = np.maximum(
                np.float32(0.0),
                depth
                + (np.float32(hyetograph[s] / 1000.0) * self.runoff_grid)
                - (drain_mm_hr * np.float32(step_hr / 1000.0)),
            )
            pre_vol = float(np.sum(pre_route, dtype=np.float64)) * cell_area_m2
            depth = d8_route_mass_conserving(
                pre_route,
                self.elevation,
                float(self.calibration.get("d8_flow_fraction_per_step", 0.42)),
            )
            post_vol = float(np.sum(depth, dtype=np.float64)) * cell_area_m2
            total_d8_error_m3 += abs(post_vol - pre_vol)
            timeline[s] = depth

        max_grid = np.max(timeline, axis=0)
        road_snapshots: dict[int, np.ndarray] = {}
        for minute in self.settings.road_snapshot_minutes:
            idx = max(0, min(num_steps - 1, (minute // step_min) - 1))
            road_snapshots[minute] = self.extract_road_depths(timeline[idx])

        road_max = self.extract_road_depths(max_grid)
        hotspot_max = {
            h_key: round(float(np.max(max_grid[mask])), 3)
            for h_key, mask in self.hotspot_masks.items()
        }

        elapsed = time.perf_counter() - t0
        return FloodSimulationOutput(
            depth_timeline=timeline,
            max_depth_grid=max_grid,
            road_depths_snapshots=road_snapshots,
            road_max_depths=road_max,
            road_ids=self.road_ids,
            road_lengths_m=self.road_lengths_m,
            hotspot_max_depths=hotspot_max,
            elapsed_s=round(elapsed, 4),
            mass_balance_error_m3=round(total_d8_error_m3, 6),
            hyetograph_mm=[round(float(x), 3) for x in hyetograph],
            backwater_efficiency=round(compute_backwater_efficiency(river_level_m), 3),
        )

    def flood_cells_for_step(
        self,
        depth_grid: np.ndarray,
        min_depth_m: float = 0.08,
    ) -> list[dict[str, float]]:
        """Serialize flooded cells (> min_depth_m) as compact [lon, lat, depth_m] dicts for deck.gl."""
        rows, cols = np.where(depth_grid >= min_depth_m)
        depths = depth_grid[rows, cols]
        lons = self.cell_lons[cols]
        lats = self.cell_lats[rows]
        return [
            {
                "lon": round(float(lo), 5),
                "lat": round(float(la), 5),
                "depth_m": round(float(dp), 3),
            }
            for lo, la, dp in zip(lons, lats, depths)
        ]


@lru_cache(maxsize=1)
def get_flood_model() -> FloodModel:
    """Return singleton FloodModel loaded from cached DEM & seed roads."""
    return FloodModel()
