"""Gate 5 Offline Verification Script (Rule R7).

Monkey-patches outbound network sockets so ANY non-loopback connection immediately raises
RuntimeError, then verifies that every core API endpoint, vector tile layer, and precomputed
demo scenario runs cleanly with zero internet access, and audits the frontend for external CDNs.
"""

from __future__ import annotations

import json
import socket
from pathlib import Path

from fastapi.testclient import TestClient

from backend.main import app
from config.settings import get_settings

FORBIDDEN_EXTERNAL_DOMAINS = (
    "tile.openstreetmap.org",
    "cartocdn.com",
    "mapbox.com",
    "maptiler.com",
    "stamen.com",
    "fonts.googleapis.com",
    "unpkg.com",
    "jsdelivr.net",
)


def audit_frontend_no_external_cdn() -> list[str]:
    """Scan frontend/src and frontend/index.html for forbidden external tile/CDN URLs."""
    violations: list[str] = []
    root = Path("frontend")
    targets = list((root / "src").rglob("*.ts")) + list((root / "src").rglob("*.tsx")) + [root / "index.html"]
    for fp in targets:
        if not fp.exists():
            continue
        text = fp.read_text(encoding="utf-8")
        for dom in FORBIDDEN_EXTERNAL_DOMAINS:
            if dom in text:
                violations.append(f"{fp}: references forbidden external domain '{dom}'")
    return violations


def run_offline_verification() -> dict[str, object]:
    """Block all external sockets and verify full demo workflow offline."""
    orig_connect = socket.socket.connect

    def _blocked_connect(self: socket.socket, address: object) -> None:
        host = address[0] if isinstance(address, tuple) and address else ""
        if str(host) not in ("127.0.0.1", "localhost", "::1"):
            raise RuntimeError(f"Offline violation: attempted outbound connection to {address}")
        return orig_connect(self, address)  # type: ignore[arg-type]

    violations = audit_frontend_no_external_cdn()
    assert not violations, f"External CDN references found: {violations}"

    socket.socket.connect = _blocked_connect  # type: ignore[method-assign]
    try:
        client = TestClient(app)
        assert client.get("/health").status_code == 200
        state = client.get("/api/state/live").json()
        assert state["offline_mode"] is True

        for layer in ("wards", "roads", "hospitals", "substations", "pumps"):
            r = client.get(f"/api/tiles/{layer}/12/3076/1769.pbf")
            assert r.status_code == 200 and len(r.content) > 20

        report_path = get_settings().cache_dir / "calibration_report.json"
        assert report_path.exists(), "Run simulation/calibrate_demo.py first!"
        report = json.loads(report_path.read_text(encoding="utf-8"))

        ids: dict[str, str] = {}
        for item in report["precomputed_offline_scenarios"]:
            sid = item["scenario_id"]
            r_imp = client.get(f"/api/impact?scenario_id={sid}")
            assert r_imp.status_code == 200
            r_tl = client.get(f"/api/timeline?scenario_id={sid}")
            assert r_tl.status_code == 200 and r_tl.json()["step_count"] == 36
            ids[item["key"]] = sid

        # Verify comparison between unmitigated 100mm and mitigated 100mm works offline
        r_cmp = client.get(
            f"/api/compare?baseline_id={ids['rain_100mm']}&scenario_id={ids['mitigated_100mm']}"
        )
        assert r_cmp.status_code == 200
        cmp_data = r_cmp.json()
        assert cmp_data["impact_index_change_pct"] < -15.0
    finally:
        socket.socket.connect = orig_connect  # type: ignore[method-assign]

    result = {
        "offline_network_blocked": True,
        "external_cdn_violations": len(violations),
        "precomputed_scenarios_verified": len(ids),
        "mitigated_vs_100mm_impact_change_pct": cmp_data["impact_index_change_pct"],
        "status": "PASS",
    }
    print(json.dumps(result, indent=2))
    return result


if __name__ == "__main__":
    run_offline_verification()
