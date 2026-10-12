"""Access model: guest / registered (farmer or home grower) / verified farmer / officer."""
import os
from pathlib import Path

import pytest
from fastapi.routing import APIRoute

import images
from app import config
from app.database import SessionLocal
from app.main import app
from app.models import PlantScan, SoilReport
from app.security import guest_limiter
from conftest import API, add_land, make_admin, register
from images import SOIL_CARD_LINES as REPORT_LINES, make_pdf

# Every API endpoint and the ONE access level it must declare. A new endpoint without an
# explicit level (or with a different one) fails test_every_endpoint_declares_its_access_level.
EXPECTED = {
    ("POST", "/auth/register"): "guest", ("POST", "/auth/login"): "guest", ("GET", "/auth/me"): "registered",
    ("POST", "/farmer/land/register"): "registered", ("GET", "/farmer/land/mine"): "registered",
    ("GET", "/farmer/land/farmer/{farmer_id}"): "registered", ("PUT", "/farmer/land/{land_id}"): "registered",
    ("DELETE", "/farmer/land/{land_id}"): "registered", ("GET", "/farmer/all"): "officer",
    ("POST", "/crop/recommend"): "guest", ("POST", "/crop/rotation"): "guest", ("GET", "/crop/season-plan"): "guest",
    ("GET", "/crop/reference"): "guest",
    ("POST", "/cropcycle/start"): "verified", ("GET", "/cropcycle/mine"): "verified",
    ("POST", "/cropcycle/{cycle_id}/activity"): "verified", ("POST", "/cropcycle/{cycle_id}/complete"): "verified",
    ("GET", "/disease/info"): "guest", ("POST", "/disease/detect"): "guest", ("GET", "/disease/scans"): "registered",
    ("GET", "/disease/scans/{scan_id}"): "registered", ("GET", "/disease/scans/{scan_id}/image"): "registered",
    ("POST", "/soil/extract"): "guest", ("POST", "/soil/analyze"): "guest", ("POST", "/soil/reports"): "registered",
    ("GET", "/soil/reports"): "registered",
    ("GET", "/fertilizer/crops"): "guest", ("POST", "/fertilizer/plan"): "guest",
    ("GET", "/weather/report"): "guest",
    ("POST", "/expense/estimate"): "guest",
    ("GET", "/market/commodities"): "guest", ("GET", "/market/prices"): "guest",
    ("POST", "/complaints/"): "verified", ("GET", "/complaints/my"): "verified",
    ("GET", "/complaints/admin/stats/{district}"): "officer", ("GET", "/complaints/admin/district/{district}"): "officer",
    ("PUT", "/complaints/admin/{complaint_id}"): "officer",
    ("GET", "/farm-context/{farm_id}"): "registered", ("PUT", "/farm-context/{farm_id}/selection"): "registered",
    ("GET", "/verification/me"): "registered", ("POST", "/verification/submit"): "registered",
    ("GET", "/verification/admin/requests"): "officer", ("GET", "/verification/admin/{request_id}/file"): "officer",
    ("PUT", "/verification/admin/{request_id}"): "officer",
    ("GET", "/equipment"): "verified", ("POST", "/equipment"): "verified", ("POST", "/equipment/{equipment_id}/book"): "verified",
    ("GET", "/equipment/bookings"): "verified", ("PUT", "/equipment/bookings/{booking_id}"): "verified",
    ("GET", "/inputs/catalog"): "verified", ("POST", "/inputs/orders"): "verified", ("GET", "/inputs/orders"): "verified",
    ("POST", "/inputs/orders/{order_id}/cancel"): "verified",
    ("GET", "/storage/lots"): "verified", ("POST", "/storage/lots"): "verified", ("PUT", "/storage/lots/{lot_id}"): "verified",
    ("DELETE", "/storage/lots/{lot_id}"): "verified",
}

VERIFIED_ONLY_GETS = ["/cropcycle/mine", "/complaints/my", "/equipment", "/equipment/bookings", "/inputs/catalog",
                      "/inputs/orders", "/storage/lots"]


def _uploaded_files() -> list[Path]:
    return [p for p in config.UPLOAD_DIR.rglob("*") if p.is_file()]


def _count(model) -> int:
    db = SessionLocal()
    try:
        return db.query(model).count()
    finally:
        db.close()


def _submit_card(client, farmer, values=None):
    r = client.post(f"{API}/soil/extract", files={"file": ("card.pdf", make_pdf(REPORT_LINES), "application/pdf")}, headers=farmer["headers"])
    assert r.status_code == 200, r.text
    body = r.json()
    vals = values or {k: v["value"] for k, v in body["values"].items()}
    return client.post(f"{API}/verification/submit", json={"file_path": body["file_path"], "values": vals, "source": body["method"]},
                       headers=farmer["headers"])


# ------------------------------------------------------------------ declared levels

def test_every_endpoint_declares_its_access_level():
    found = {}
    for route in app.routes:
        if not isinstance(route, APIRoute) or not route.path.startswith(API):
            continue
        levels = {getattr(d.call, "access_level", None) for d in route.dependant.dependencies} - {None}
        assert len(levels) == 1, f"{route.methods} {route.path} declares {levels or 'no'} access level"
        level = next(iter(levels))
        for method in route.methods:
            found[(method, route.path[len(API):])] = level
    assert found == EXPECTED


# ------------------------------------------------------------------ guests

def test_guest_can_use_the_five_core_functions(client, stub_model):
    files = {"image": ("leaf.jpg", images.to_bytes(images.leaf()), "image/jpeg")}
    assert client.post(f"{API}/disease/detect", files=files, data={"crop": "tomato"}).status_code == 200
    assert client.post(f"{API}/soil/analyze", json={"values": {"ph": 6.5, "nitrogen": 200}}).status_code == 200
    r = client.post(f"{API}/soil/extract", files={"file": ("card.pdf", make_pdf(REPORT_LINES), "application/pdf")})
    assert r.status_code == 200 and r.json()["values"]["nitrogen"]["value"] == 212
    assert client.post(f"{API}/fertilizer/plan", json={"crop": "wheat", "values": {"nitrogen": 200}}).status_code == 200
    assert client.get(f"{API}/weather/report", params={"city": "Pune"}).status_code == 503  # offline in tests, but not 401
    assert client.get(f"{API}/crop/season-plan", params={"season": "rabi"}).status_code == 200
    assert client.post(f"{API}/crop/rotation", json={"previous_crop": "rice"}).status_code == 200
    assert client.get(f"{API}/market/prices", params={"commodity": "wheat"}).status_code == 200


def test_guest_uploads_are_not_stored(client, stub_model):
    files_before, scans_before, reports_before = _uploaded_files(), _count(PlantScan), _count(SoilReport)
    r = client.post(f"{API}/disease/detect", files={"image": ("leaf.jpg", images.to_bytes(images.leaf()), "image/jpeg")})
    assert r.status_code == 200 and r.json()["saved"] is False and r.json()["scan_id"] is None
    assert "nothing was stored" in r.json()["save_note"]
    r = client.post(f"{API}/soil/extract", files={"file": ("card.pdf", make_pdf(REPORT_LINES), "application/pdf")})
    assert r.status_code == 200 and r.json()["stored"] is False and r.json()["file_path"] is None
    assert _uploaded_files() == files_before
    assert _count(PlantScan) == scans_before and _count(SoilReport) == reports_before


def test_guest_blocked_from_account_features(client):
    for path in ["/auth/me", "/farmer/land/mine", "/disease/scans", "/soil/reports", "/verification/me", *VERIFIED_ONLY_GETS]:
        assert client.get(f"{API}{path}").status_code == 401, path
    assert client.post(f"{API}/soil/reports", json={"values": {"ph": 7}}).status_code == 401
    # a guest cannot attach a scan to a land or read a land's weather
    files = {"image": ("leaf.jpg", images.to_bytes(images.leaf()), "image/jpeg")}
    assert client.post(f"{API}/disease/detect", files=files, data={"farmId": "LXXXX"}).status_code == 401
    assert client.get(f"{API}/weather/report", params={"land_id": "LXXXX"}).status_code == 401


@pytest.fixture
def guest_limits(monkeypatch):
    def set_limits(per_minute, uploads_per_hour):
        monkeypatch.setattr(config, "GUEST_RATE_LIMIT_PER_MINUTE", per_minute)
        monkeypatch.setattr(config, "GUEST_UPLOAD_LIMIT_PER_HOUR", uploads_per_hour)
        guest_limiter.reset()
    yield set_limits
    guest_limiter.reset()


def test_guest_rate_limit_per_ip(client, guest_limits):
    user = register(client)  # registered before limits are switched on
    guest_limits(3, 0)
    for _ in range(3):
        assert client.get(f"{API}/crop/reference").status_code == 200
    r = client.get(f"{API}/market/prices", params={"commodity": "wheat"})
    assert r.status_code == 429 and int(r.headers["Retry-After"]) >= 1 and "log in" in r.json()["detail"]
    # logged-in requests are not counted against the guest limit
    assert client.get(f"{API}/crop/reference", headers=user["headers"]).status_code == 200
    # the same limit protects login from password guessing
    assert client.post(f"{API}/auth/login", json={"username": "x", "password": "y"}).status_code == 429


def test_guest_upload_limit(client, guest_limits):
    guest_limits(0, 1)
    pdf = make_pdf(REPORT_LINES)
    assert client.post(f"{API}/soil/extract", files={"file": ("a.pdf", pdf, "application/pdf")}).status_code == 200
    assert client.post(f"{API}/soil/extract", files={"file": ("a.pdf", pdf, "application/pdf")}).status_code == 429
    assert client.post(f"{API}/soil/analyze", json={"values": {"ph": 7}}).status_code == 200  # non-upload still fine


# ------------------------------------------------------------------ registered accounts

def test_register_account_types(client):
    hg = register(client, account_type="home_grower")
    assert hg["user"]["account_type"] == "home_grower" and hg["user"]["verification_status"] == "unverified"
    f = register(client)
    assert f["user"]["account_type"] == "farmer" and f["user"]["is_verified_farmer"] is False
    base = {"name": "A B", "username": "bad_type_user", "phone": "9876500099", "password": "abc12345"}
    assert client.post(f"{API}/auth/register", json={**base, "account_type": "officer"}).status_code == 422
    # verification can never be self-assigned
    r = client.post(f"{API}/auth/register", json={**base, "verification_status": "verified", "role": "admin"})
    assert r.status_code == 200 and r.json()["user"]["verification_status"] == "unverified" and r.json()["user"]["role"] == "farmer"


def test_home_grower_gets_history_but_not_farmer_features(client, stub_model):
    hg = register(client, account_type="home_grower")
    pot = add_land(client, hg, name="Balcony pots", plot_type="pot", area=0.01)
    assert pot["plot_type"] == "pot"
    assert client.post(f"{API}/farmer/land/register", json={"area": 1, "soil_type": "red", "irrigation_type": "drip", "plot_type": "lawn"},
                       headers=hg["headers"]).status_code == 422
    files = {"image": ("leaf.jpg", images.to_bytes(images.leaf()), "image/jpeg")}
    r = client.post(f"{API}/disease/detect", files=files, data={"farmId": pot["land_id"]}, headers=hg["headers"])
    assert r.status_code == 200 and r.json()["saved"] is True
    assert client.get(f"{API}/disease/scans", headers=hg["headers"]).json()["total"] == 1
    assert client.post(f"{API}/soil/reports", json={"land_id": pot["land_id"], "values": {"ph": 6.8}}, headers=hg["headers"]).status_code == 200
    for path in VERIFIED_ONLY_GETS:
        r = client.get(f"{API}{path}", headers=hg["headers"])
        assert r.status_code == 403 and "farmer" in r.json()["detail"], path
    assert _submit_card(client, hg).status_code == 403  # verification is for farmer accounts only
    status = client.get(f"{API}/verification/me", headers=hg["headers"]).json()
    assert status["can_submit"] is False and "not proof of land ownership" in status["meaning"]


def test_unverified_and_pending_farmers_are_blocked(client):
    f = register(client)
    land = add_land(client, f)
    for path in VERIFIED_ONLY_GETS:
        r = client.get(f"{API}{path}", headers=f["headers"])
        assert r.status_code == 403 and "soil health card" in r.json()["detail"], path
    cyc = {"land_id": land["land_id"], "crop": "wheat", "season": "rabi", "sowing_date": "2025-11-10"}
    assert client.post(f"{API}/cropcycle/start", json=cyc, headers=f["headers"]).status_code == 403
    assert client.post(f"{API}/complaints/", json={"category": "water", "subject": "Dry canal", "description": "No water for two weeks."},
                       headers=f["headers"]).status_code == 403
    assert _submit_card(client, f).status_code == 200
    assert client.get(f"{API}/auth/me", headers=f["headers"]).json()["verification_status"] == "pending"
    r = client.get(f"{API}/cropcycle/mine", headers=f["headers"])
    assert r.status_code == 403 and "waiting for review" in r.json()["detail"]
    assert _submit_card(client, f).status_code == 409  # already pending


# ------------------------------------------------------------------ officer review

def test_officer_approves_same_district_only(client):
    farmer = register(client, district="Latur")
    assert _submit_card(client, farmer).status_code == 200
    other_officer = make_admin(client, "Beed")
    officer = make_admin(client, "Latur")

    assert all(r["farmer"]["district"] != "Latur" for r in client.get(f"{API}/verification/admin/requests", headers=other_officer["headers"]).json()["requests"])
    reqs = client.get(f"{API}/verification/admin/requests", headers=officer["headers"]).json()["requests"]
    mine = [r for r in reqs if r["farmer"]["farmer_id"] == farmer["user"]["farmer_id"]]
    assert len(mine) == 1 and mine[0]["values"]["nitrogen"] == 212
    rid = mine[0]["request_id"]

    # cross-district officer cannot see the card or decide
    assert client.get(f"{API}/verification/admin/{rid}/file", headers=other_officer["headers"]).status_code == 403
    assert client.put(f"{API}/verification/admin/{rid}", json={"decision": "approve"}, headers=other_officer["headers"]).status_code == 403
    # farmers and guests cannot use the officer endpoints at all
    assert client.put(f"{API}/verification/admin/{rid}", json={"decision": "approve"}, headers=farmer["headers"]).status_code == 403
    assert client.put(f"{API}/verification/admin/{rid}", json={"decision": "approve"}).status_code == 401
    assert client.get(f"{API}/verification/admin/requests", headers=farmer["headers"]).status_code == 403

    f = client.get(f"{API}/verification/admin/{rid}/file", headers=officer["headers"])
    assert f.status_code == 200 and f.content.startswith(b"%PDF")
    ok = client.put(f"{API}/verification/admin/{rid}", json={"decision": "approve"}, headers=officer["headers"])
    assert ok.status_code == 200 and ok.json()["request"]["status"] == "verified"
    assert client.put(f"{API}/verification/admin/{rid}", json={"decision": "reject", "note": "x"}, headers=officer["headers"]).status_code == 409

    me = client.get(f"{API}/auth/me", headers=farmer["headers"]).json()
    assert me["verification_status"] == "verified" and me["is_verified_farmer"] is True
    for path in VERIFIED_ONLY_GETS:
        assert client.get(f"{API}{path}", headers=farmer["headers"]).status_code == 200, path
    assert _submit_card(client, farmer).status_code == 409  # already verified
    # officers are not farmers: verified-only farmer features stay closed to them
    assert client.get(f"{API}/cropcycle/mine", headers=officer["headers"]).status_code == 403


def test_officer_rejects_with_note_and_farmer_can_resubmit(client):
    farmer = register(client, district="Jalna")
    assert _submit_card(client, farmer).status_code == 200
    officer = make_admin(client, "Jalna")
    rid = next(r["request_id"] for r in client.get(f"{API}/verification/admin/requests", headers=officer["headers"]).json()["requests"]
               if r["farmer"]["farmer_id"] == farmer["user"]["farmer_id"])
    assert client.put(f"{API}/verification/admin/{rid}", json={"decision": "reject"}, headers=officer["headers"]).status_code == 422
    r = client.put(f"{API}/verification/admin/{rid}", json={"decision": "reject", "note": "Card is not readable"}, headers=officer["headers"])
    assert r.status_code == 200 and r.json()["request"]["status"] == "rejected"

    status = client.get(f"{API}/verification/me", headers=farmer["headers"]).json()
    assert status["verification_status"] == "rejected" and status["can_submit"] is True
    assert status["latest_request"]["officer_note"] == "Card is not readable"
    blocked = client.get(f"{API}/storage/lots", headers=farmer["headers"])
    assert blocked.status_code == 403 and "not approved" in blocked.json()["detail"]
    assert _submit_card(client, farmer).status_code == 200
    assert client.get(f"{API}/auth/me", headers=farmer["headers"]).json()["verification_status"] == "pending"


def test_verification_file_must_belong_to_the_user(client):
    a, b = register(client, district="Pune"), register(client, district="Pune")
    up = client.post(f"{API}/soil/extract", files={"file": ("card.pdf", make_pdf(REPORT_LINES), "application/pdf")}, headers=a["headers"]).json()
    r = client.post(f"{API}/verification/submit", json={"file_path": up["file_path"], "values": {"ph": 7.9}}, headers=b["headers"])
    assert r.status_code == 400
    # '..' cannot be used to escape the user's own folder into someone else's
    a_file = up["file_path"].split("/")[-1]
    sneaky = f"soil/{b['user']['farmer_id']}/../{a['user']['farmer_id']}/{a_file}"
    assert client.post(f"{API}/verification/submit", json={"file_path": sneaky, "values": {"ph": 7.9}}, headers=b["headers"]).status_code == 400
    assert client.post(f"{API}/soil/reports", json={"file_path": sneaky, "values": {"ph": 7.9}}, headers=b["headers"]).status_code == 400
    assert client.get(f"{API}/auth/me", headers=b["headers"]).json()["verification_status"] == "unverified"
    # a farmer cannot attach another farmer's land, only their own
    b_land, a_land = add_land(client, b), add_land(client, a)
    r = client.post(f"{API}/verification/submit", json={"file_path": up["file_path"], "values": {"ph": 7.9}, "land_id": b_land["land_id"]},
                    headers=a["headers"])
    assert r.status_code == 404
    r = client.post(f"{API}/verification/submit", json={"file_path": up["file_path"], "values": {"ph": 7.9}, "land_id": a_land["land_id"]},
                    headers=a["headers"])
    assert r.status_code == 200
