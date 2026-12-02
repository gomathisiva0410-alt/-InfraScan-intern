import io
import os
import sys
import pathlib

ROOT = pathlib.Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))

# Use isolated test SQLite database
os.environ["DATABASE_URL"] = f"sqlite:///{(ROOT / 'storage' / 'test_infrascan.db').as_posix()}"

import cv2
import numpy as np
import pytest
from fastapi.testclient import TestClient

from app.main import app


def _make_crack_png_bytes() -> bytes:
    rng = np.random.default_rng(42)
    img = rng.normal(155, 10, (480, 640, 3)).clip(0, 255).astype(np.uint8)
    img = cv2.GaussianBlur(img, (0, 0), 1.0)
    pts = np.array([[60, 90], [200, 180], [340, 260], [520, 390]], np.int32)
    cv2.polylines(img, [pts], False, (35, 35, 35), 5)
    ok, buf = cv2.imencode(".png", img)
    assert ok
    return buf.tobytes()


@pytest.fixture(scope="module")
def client():
    from app.database import engine
    db_file = ROOT / "storage" / "test_infrascan.db"
    if db_file.exists():
        db_file.unlink()
    with TestClient(app) as c:
        yield c
    engine.dispose()
    if db_file.exists():
        try:
            db_file.unlink()
        except PermissionError:
            pass


def _login(client: TestClient, email: str = "admin@infrascan.test", password: str = "demo123") -> dict:
    r = client.post("/api/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    token = r.json()["token"]
    return {"Authorization": f"Bearer {token}"}


def test_health_and_seeded_login(client: TestClient):
    h = client.get("/health")
    assert h.status_code == 200
    assert h.json()["status"] == "ok"

    bad = client.post("/api/auth/login", json={"email": "demo@infrascan.test", "password": "wrongpassword"})
    assert bad.status_code == 401

    headers = _login(client, "demo@infrascan.test")
    me = client.get("/api/auth/me", headers=headers)
    assert me.status_code == 200
    assert me.json()["email"] == "demo@infrascan.test"


def test_rbac_enforcement(client: TestClient):
    insp_headers = _login(client, "kumar@infrascan.test")
    # Inspector cannot access admin audit logs
    r = client.get("/api/admin/audit-logs", headers=insp_headers)
    assert r.status_code == 403
    # Inspector cannot create assets (assets:write)
    r2 = client.post(
        "/api/assets",
        headers=insp_headers,
        json={
            "name": "Unauthorized Bridge",
            "type": "Bridges",
            "location": "Test",
            "year": 2020,
            "material": "Concrete",
            "department": "Test",
        },
    )
    assert r2.status_code == 403


def test_end_to_end_workflow(client: TestClient):
    headers = _login(client, "admin@infrascan.test")

    # 1. Dashboard summary
    dash = client.get("/api/dashboard/summary", headers=headers)
    assert dash.status_code == 200
    assert dash.json()["totalAssets"] >= 6

    # 2. Add Asset with coordinate validation
    bad_coord = client.post(
        "/api/assets",
        headers=headers,
        json={"name": "Bad Lat", "type": "Bridges", "location": "X", "lat": 95.0, "lng": 80.0, "year": 2020, "material": "Concrete", "department": "PWD"},
    )
    assert bad_coord.status_code == 422

    a_res = client.post(
        "/api/assets",
        headers=headers,
        json={"name": "Kathipara Grade Separator", "type": "Bridges", "location": "Guindy, Chennai", "lat": 13.007, "lng": 80.205, "year": 2008, "material": "Prestressed concrete", "department": "Highways"},
    )
    assert a_res.status_code == 201, a_res.text
    asset_id = a_res.json()["id"]

    # 3. Create Inspection
    i_res = client.post(
        "/api/inspections",
        headers=headers,
        json={"assetId": asset_id, "date": "2026-11-15", "inspector": "R. Kumar", "status": "Assigned"},
    )
    assert i_res.status_code == 201, i_res.text
    insp_id = i_res.json()["id"]

    # 4. Upload Image -> Quality -> Preprocessing -> Crack Analysis -> Measurements -> Severity
    png = _make_crack_png_bytes()
    u_res = client.post(
        "/api/images/upload",
        headers=headers,
        data={"assetId": asset_id, "date": "2026-11-15", "inspector": "R. Kumar", "inspectionId": insp_id, "shadow_reduction": "true"},
        files={"images": ("pier_crack.png", io.BytesIO(png), "image/png")},
    )
    assert u_res.status_code == 200, u_res.text
    u_json = u_res.json()
    assert u_json["ok"] is True
    assert u_json["analysis"]["cracks"], "Expected crack detection on synthetic crack PNG"
    assert u_json["analysis"]["cracks"][0]["confidence"] is None
    assert u_json["analysis"]["images"]["overlayUrl"].startswith("/api/images/file/")

    # Fetch stored overlay image
    img_get = client.get(u_json["analysis"]["images"]["overlayUrl"])
    assert img_get.status_code == 200
    assert img_get.headers["content-type"].startswith("image/")

    # 5. Engineer Review
    rev = client.post(
        f"/api/inspections/{insp_id}/review",
        headers=headers,
        json={"review_status": "Confirmed by engineer", "notes": "Verified pier hairline-to-moderate crack"},
    )
    assert rev.status_code == 200
    assert rev.json()["status"] == "Completed"

    # 6. Geospatial Map GeoJSON & Routes
    geo = client.get("/api/map/geojson", headers=headers)
    assert geo.status_code == 200
    assert any(f["properties"]["assetId"] == asset_id for f in geo.json()["features"])

    # 7. Historical comparison (INF-001 has multiple completed inspections)
    cmp_res = client.post("/api/history/compare", headers=headers, json={"assetId": "INF-001"})
    assert cmp_res.status_code == 200, cmp_res.text
    assert "alignment_method" in cmp_res.json()
    assert cmp_res.json()["diffOverlayUrl"].startswith("/api/images/file/comparisons/")

    # 8. Maintenance Task & Work Order
    mt = client.post(
        "/api/maintenance/tasks",
        headers=headers,
        json={"assetId": asset_id, "inspectionId": insp_id, "title": "Seal pier crack", "priority": "Medium Priority", "due": "2026-12-20"},
    )
    assert mt.status_code == 201
    wo = client.post(
        "/api/maintenance/work-orders",
        headers=headers,
        json={"task_id": mt.json()["id"], "scope_of_work": "Apply epoxy resin", "assigned_team": "Crew B"},
    )
    assert wo.status_code == 201

    # 9. Report exports (PDF, CSV, Excel, JSON)
    for fmt, ctype in [
        ("pdf", "application/pdf"),
        ("csv", "text/csv"),
        ("excel", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"),
        ("json", "application/json"),
    ]:
        exp = client.get(f"/api/reports/{insp_id}/export?format={fmt}", headers=headers)
        assert exp.status_code == 200, f"Export failed for {fmt}: {exp.text}"
        assert ctype in exp.headers["content-type"]
        assert len(exp.content) > 50

    # 10. Models, Audit logs, Health
    mods = client.get("/api/models", headers=headers)
    assert mods.status_code == 200
    assert len(mods.json()["models"]) >= 5

    aud = client.get("/api/admin/audit-logs", headers=headers)
    assert aud.status_code == 200
    assert len(aud.json()) >= 1

    hlth = client.get("/api/admin/health", headers=headers)
    assert hlth.status_code == 200
    assert hlth.json()["databaseConnected"] is True
