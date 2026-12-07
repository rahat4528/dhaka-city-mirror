"""Layer 1 Ingestion: Fetch real 30m DEM for Dhaka pilot bbox and resample to 50m grid.

Primary source: Copernicus DEM GLO-30 Cloud-Optimized GeoTIFF on AWS Open Data (free, no key).
Fallback source: AWS Mapzen Terrarium 1-arcsecond SRTM elevation PNG tiles (free, no key).
Both produce real satellite-derived 30m terrain elevation resampled with Rasterio to 50m.

Known limitation (documented in README): 30m satellite DEMs carry 1–3m vertical error in dense
urban Dhaka due to building rooftops and canopy; calibrated hotspot elevation offsets are
applied transparently in simulation/flood_model.py from config/calibration.json.
"""

from __future__ import annotations

import io
import json
import logging
import math
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx
import numpy as np
import rasterio
from PIL import Image
from rasterio.transform import from_bounds
from rasterio.warp import Resampling, reproject
from rasterio.windows import from_bounds as window_from_bounds

from config.settings import get_settings

logger = logging.getLogger(__name__)

COPERNICUS_GLO30_URL = (
    "https://copernicus-dem-30m.s3.amazonaws.com/"
    "Copernicus_DSM_COG_10_N23_00_E090_00_DEM/"
    "Copernicus_DSM_COG_10_N23_00_E090_00_DEM.tif"
)
TERRARIUM_TILE_URL = "https://s3.amazonaws.com/elevation-tiles-prod/terrarium/{z}/{x}/{y}.png"


def _deg2num(lat_deg: float, lon_deg: float, zoom: int) -> tuple[int, int]:
    lat_rad = math.radians(lat_deg)
    n = 2.0**zoom
    xtile = int((lon_deg + 180.0) / 360.0 * n)
    ytile = int((1.0 - math.asinh(math.tan(lat_rad)) / math.pi) / 2.0 * n)
    return xtile, ytile


def _num2deg(xtile: int, ytile: int, zoom: int) -> tuple[float, float]:
    n = 2.0**zoom
    lon_deg = xtile / n * 360.0 - 180.0
    lat_rad = math.atan(math.sinh(math.pi * (1 - 2 * ytile / n)))
    lat_deg = math.degrees(lat_rad)
    return lat_deg, lon_deg


def _fetch_copernicus_cog(
    west: float, south: float, east: float, north: float, out_30m: Path
) -> dict[str, Any]:
    """Read exact pilot bbox window from real Copernicus GLO-30 30m COG."""
    with rasterio.Env(AWS_NO_SIGN_REQUEST="YES", GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR"):
        with rasterio.open(COPERNICUS_GLO30_URL) as src:
            win = window_from_bounds(west, south, east, north, transform=src.transform)
            win = win.round_offsets().round_lengths()
            data = src.read(1, window=win).astype(np.float32)
            win_transform = src.window_transform(win)
            profile = src.profile.copy()
            profile.update(
                driver="GTiff",
                height=data.shape[0],
                width=data.shape[1],
                transform=win_transform,
                dtype="float32",
                compress="deflate",
                tiled=False,
            )
            with rasterio.open(out_30m, "w", **profile) as dst:
                dst.write(data, 1)
    return {
        "source": "Copernicus DEM GLO-30 (30m) via AWS Open Data",
        "license": "Copernicus WorldDEM-30 Open License (ESA / Airbus)",
        "is_synthetic": False,
        "native_shape": [int(data.shape[0]), int(data.shape[1])],
    }


def _fetch_terrarium_srtm(
    west: float, south: float, east: float, north: float, out_30m: Path, zoom: int = 12
) -> dict[str, Any]:
    """Fallback real SRTM 30m terrain fetch from AWS Mapzen Terrarium PNG tiles."""
    x_min, y_min = _deg2num(north, west, zoom)
    x_max, y_max = _deg2num(south, east, zoom)
    tile_px = 256
    mosaic_w = (x_max - x_min + 1) * tile_px
    mosaic_h = (y_max - y_min + 1) * tile_px
    mosaic = np.zeros((mosaic_h, mosaic_w), dtype=np.float32)

    with httpx.Client(timeout=30.0) as client:
        for ty in range(y_min, y_max + 1):
            for tx in range(x_min, x_max + 1):
                url = TERRARIUM_TILE_URL.format(z=zoom, x=tx, y=ty)
                resp = client.get(url)
                resp.raise_for_status()
                img = np.asarray(Image.open(io.BytesIO(resp.content)).convert("RGB"), dtype=np.float32)
                elev = (img[:, :, 0] * 256.0 + img[:, :, 1] + img[:, :, 2] / 256.0) - 32768.0
                r0 = (ty - y_min) * tile_px
                c0 = (tx - x_min) * tile_px
                mosaic[r0 : r0 + tile_px, c0 : c0 + tile_px] = elev

    north_m, west_m = _num2deg(x_min, y_min, zoom)
    south_m, east_m = _num2deg(x_max + 1, y_max + 1, zoom)
    full_transform = from_bounds(west_m, south_m, east_m, north_m, mosaic_w, mosaic_h)

    # Crop to exact bbox
    r_top = max(0, int((north_m - north) / (north_m - south_m) * mosaic_h))
    r_bot = min(mosaic_h, int(math.ceil((north_m - south) / (north_m - south_m) * mosaic_h)))
    c_left = max(0, int((west - west_m) / (east_m - west_m) * mosaic_w))
    c_right = min(mosaic_w, int(math.ceil((east - west_m) / (east_m - west_m) * mosaic_w)))
    cropped = mosaic[r_top:r_bot, c_left:c_right]
    crop_transform = from_bounds(west, south, east, north, cropped.shape[1], cropped.shape[0])

    with rasterio.open(
        out_30m,
        "w",
        driver="GTiff",
        height=cropped.shape[0],
        width=cropped.shape[1],
        count=1,
        dtype="float32",
        crs="EPSG:4326",
        transform=crop_transform,
        compress="deflate",
    ) as dst:
        dst.write(cropped, 1)

    return {
        "source": "AWS Open Elevation Terrarium (SRTM 1-arcsec / 30m)",
        "license": "Public Domain (NASA SRTM / Mapzen Terrarium)",
        "is_synthetic": False,
        "native_shape": [int(cropped.shape[0]), int(cropped.shape[1])],
    }


def _resample_to_50m(src_30m: Path, dst_50m: Path, grid_m: float) -> dict[str, Any]:
    """Resample 30m DEM to the exact 50m simulation grid in EPSG:4326 with Rasterio."""
    settings = get_settings()
    west, south, east, north = settings.bbox_tuple
    mid_lat_rad = math.radians((south + north) / 2.0)

    # Exact 50m grid dimensions over the pilot bbox
    height_m = (north - south) * 111_320.0
    width_m = (east - west) * 111_320.0 * math.cos(mid_lat_rad)
    rows = max(10, int(round(height_m / grid_m)))
    cols = max(10, int(round(width_m / grid_m)))

    dst_transform = from_bounds(west, south, east, north, cols, rows)
    dst_arr = np.zeros((rows, cols), dtype=np.float32)

    with rasterio.open(src_30m) as src:
        reproject(
            source=rasterio.band(src, 1),
            destination=dst_arr,
            src_transform=src.transform,
            src_crs=src.crs,
            dst_transform=dst_transform,
            dst_crs="EPSG:4326",
            resampling=Resampling.bilinear,
        )

    # Replace any non-finite outliers with median valid elevation
    finite = np.isfinite(dst_arr) & (dst_arr > -10.0) & (dst_arr < 100.0)
    median_elev = float(np.median(dst_arr[finite])) if np.any(finite) else 10.0
    dst_arr = np.where(finite, dst_arr, median_elev).astype(np.float32)

    with rasterio.open(
        dst_50m,
        "w",
        driver="GTiff",
        height=rows,
        width=cols,
        count=1,
        dtype="float32",
        crs="EPSG:4326",
        transform=dst_transform,
        nodata=-9999.0,
        compress="deflate",
    ) as dst:
        dst.write(dst_arr, 1)

    return {
        "grid_m": grid_m,
        "rows": rows,
        "cols": cols,
        "cell_count": rows * cols,
        "min_elevation_m": round(float(np.min(dst_arr)), 2),
        "max_elevation_m": round(float(np.max(dst_arr)), 2),
        "mean_elevation_m": round(float(np.mean(dst_arr)), 2),
        "p10_elevation_m": round(float(np.percentile(dst_arr, 10)), 2),
        "p90_elevation_m": round(float(np.percentile(dst_arr, 90)), 2),
    }


def fetch_dem_data(force: bool = False) -> dict[str, Any]:
    """Download real 30m DEM, clip to pilot bbox, and resample to 50m GeoTIFF."""
    settings = get_settings()
    out_dir: Path = settings.dem_dir
    out_dir.mkdir(parents=True, exist_ok=True)
    dem_30m = out_dir / "dhaka_dem_30m.tif"
    dem_50m = out_dir / "dhaka_dem_50m.tif"
    meta_path = out_dir / "dem_metadata.json"

    if meta_path.exists() and dem_50m.exists() and not force:
        logger.info("Using cached DEM at %s", dem_50m)
        return json.loads(meta_path.read_text(encoding="utf-8"))

    west, south, east, north = settings.bbox_tuple
    try:
        logger.info("Fetching real Copernicus GLO-30 30m DEM for bbox %s...", settings.bbox_tuple)
        src_info = _fetch_copernicus_cog(west, south, east, north, dem_30m)
    except Exception as exc:
        logger.warning("Copernicus COG fetch failed (%s); falling back to AWS SRTM Terrarium...", exc)
        src_info = _fetch_terrarium_srtm(west, south, east, north, dem_30m)

    grid_info = _resample_to_50m(dem_30m, dem_50m, settings.simulation_grid_m)
    metadata = {
        "fetched_at_utc": datetime.now(timezone.utc).isoformat(),
        "bbox_wsen": list(settings.bbox_tuple),
        **src_info,
        **grid_info,
        "known_limitation": (
            "30m satellite DEM exhibits 1-3m vertical error in dense urban Dhaka; "
            "documented per-hotspot elevation corrections are applied during calibration."
        ),
    }
    meta_path.write_text(json.dumps(metadata, indent=2), encoding="utf-8")
    logger.info("DEM ingestion complete: %s", metadata)
    return metadata


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    print(json.dumps(fetch_dem_data(force=True), indent=2))
