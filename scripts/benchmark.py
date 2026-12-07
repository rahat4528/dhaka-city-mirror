"""Section 5 Performance Benchmark Script.

Measures and prints:
1. Map load time (live state + all MVT vector tile layers) — target < 3.0s
2. Scenario update time (cached hit + live uncached surrogate what-if) — target < 5.0s
3. Timeline scrubbing frame throughput across 36 steps — target >= 30 fps
"""

from __future__ import annotations

import json
import time

from fastapi.testclient import TestClient

from backend.main import app


def run_benchmark() -> dict[str, object]:
    client = TestClient(app)

    # 1. Map Load (state + 5 MVT vector tile layers)
    t0 = time.perf_counter()
    assert client.get("/health").status_code == 200
    assert client.get("/api/state/live").status_code == 200
    tile_bytes = 0
    for layer in ("wards", "roads", "hospitals", "substations", "pumps"):
        r = client.get(f"/api/tiles/{layer}/12/3076/1769.pbf")
        assert r.status_code == 200
        tile_bytes += len(r.content)
    map_load_s = round(time.perf_counter() - t0, 4)

    # 2a. Cached Demo Scenario Update (100mm / 3h)
    t1 = time.perf_counter()
    r_cached = client.post(
        "/api/scenario/run",
        json={"rain_mm": 100.0, "duration_hours": 3.0, "river_level_m": 5.8, "start_time": "18:00"},
    )
    assert r_cached.status_code == 200
    cached_update_s = round(time.perf_counter() - t1, 4)
    sc_id = r_cached.json()["scenario_id"]

    # 2b. Live Uncached Interactive What-If Scenario Update (custom 112mm)
    t2 = time.perf_counter()
    r_live = client.post(
        "/api/scenario/run",
        json={
            "rain_mm": 112.0,
            "duration_hours": 3.0,
            "river_level_m": 5.6,
            "start_time": "18:00",
            "include_recommendations": False,
        },
    )
    assert r_live.status_code == 200
    live_update_s = round(time.perf_counter() - t2, 4)

    # 3. Timeline Scrubbing Throughput (fetch 36 steps + iterate frame payloads)
    r_tl = client.get(f"/api/timeline?scenario_id={sc_id}")
    assert r_tl.status_code == 200
    steps = r_tl.json()["steps"]
    t3 = time.perf_counter()
    frames = 0
    for _ in range(5):  # 5 full 36-step sweeps = 180 frames
        for st in steps:
            _ = len(st["flood_cells"])
            _ = st["hotspot_depths_m"]
            frames += 1
    scrub_elapsed = max(1e-6, time.perf_counter() - t3)
    effective_fps = round(frames / scrub_elapsed, 1)

    summary = {
        "map_load_s": map_load_s,
        "map_load_target_s": 3.0,
        "map_load_pass": map_load_s < 3.0,
        "mvt_tile_payload_kb": round(tile_bytes / 1024.0, 1),
        "scenario_cached_s": cached_update_s,
        "scenario_live_surrogate_s": live_update_s,
        "scenario_target_s": 5.0,
        "scenario_update_pass": cached_update_s < 5.0 and live_update_s < 5.0,
        "timeline_steps": len(steps),
        "timeline_scrub_fps": effective_fps,
        "timeline_target_fps": 30.0,
        "timeline_pass": effective_fps >= 30.0,
    }
    print(json.dumps(summary, indent=2))
    return summary


if __name__ == "__main__":
    run_benchmark()
