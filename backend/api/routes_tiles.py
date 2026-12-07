"""Vector tile endpoints (PostGIS ST_AsMVT with offline local MVT fallback)."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Response

from backend.services.tiles import VALID_LAYERS, get_vector_tile

router = APIRouter(prefix="/api/tiles", tags=["tiles"])


@router.get("/{layer}/{z}/{x}/{y}.pbf")
def serve_vector_tile(layer: str, z: int, x: int, y: int) -> Response:
    """Serve Mapbox Vector Tile (.pbf) for a pilot layer with zero external tile CDN."""
    if layer not in VALID_LAYERS:
        raise HTTPException(
            status_code=404,
            detail=f"Unknown layer '{layer}'. Expected one of {list(VALID_LAYERS)}",
        )
    if z < 8 or z > 18:
        return Response(
            content=b"",
            status_code=204,
            headers={"X-Tile-Backend": "out_of_zoom"},
        )
    tile_bytes, backend = get_vector_tile(layer, z, x, y)
    if not tile_bytes:
        return Response(
            content=b"",
            status_code=204,
            headers={
                "Cache-Control": "public, max-age=3600",
                "X-Tile-Backend": backend,
            },
        )
    return Response(
        content=tile_bytes,
        media_type="application/vnd.mapbox-vector-tile",
        headers={
            "Cache-Control": "public, max-age=3600",
            "X-Tile-Backend": backend,
        },
    )
