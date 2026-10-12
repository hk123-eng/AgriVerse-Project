import os
import sys
import tempfile
from pathlib import Path

import pytest

# Configure an isolated environment BEFORE the app is imported.
_TMP = Path(tempfile.mkdtemp(prefix="agriverse-test-"))
os.environ["APP_ENV"] = "test"
os.environ["DATABASE_URL"] = f"sqlite:///{(_TMP / 'test.db').as_posix()}"
os.environ["UPLOAD_DIR"] = str(_TMP / "uploads")
os.environ["OFFLINE_MODE"] = "1"
# Guest rate limits are off for the suite (all requests come from one test client IP);
# tests/test_access_levels.py switches them on explicitly.
os.environ["GUEST_RATE_LIMIT_PER_MINUTE"] = "0"
os.environ["GUEST_UPLOAD_LIMIT_PER_HOUR"] = "0"
os.environ.pop("DATA_GOV_API_KEY", None)
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402
from app.cli import create_admin  # noqa: E402
from app.ml import disease_model as ml  # noqa: E402

API = "/api/v1"
_counter = {"n": 0}


@pytest.fixture(scope="session")
def client():
    return TestClient(app)


def _unique_phone():
    _counter["n"] += 1
    return f"9{_counter['n']:09d}"


def register(client, username=None, district="Pune", password="secret123", account_type="farmer", verified=False):
    _counter["n"] += 1
    username = username or f"farmer_{_counter['n']}"
    r = client.post(f"{API}/auth/register", json={
        "name": "Test Farmer", "username": username, "password": password, "phone": _unique_phone(),
        "state": "Maharashtra", "district": district, "language": "en", "account_type": account_type,
    })
    assert r.status_code == 200, r.text
    body = r.json()
    if verified:
        mark_verified(body["user"]["farmer_id"])
    return {"token": body["access_token"], "user": body["user"], "headers": {"Authorization": f"Bearer {body['access_token']}"}}


def mark_verified(farmer_id):
    """Test shortcut for tests ABOUT verified-only features. The real flow (card upload ->
    officer approval) is exercised in tests/test_access_levels.py."""
    from app.database import SessionLocal
    from app.models import Farmer
    db = SessionLocal()
    try:
        db.query(Farmer).filter(Farmer.farmer_id == farmer_id).update({"verification_status": "verified"})
        db.commit()
    finally:
        db.close()


def make_admin(client, district="Pune"):
    _counter["n"] += 1
    username = f"admin_{_counter['n']}"
    create_admin(username, f"{district} Officer", _unique_phone(), district, "Maharashtra", "adminpass123")
    r = client.post(f"{API}/auth/login", json={"username": username, "password": "adminpass123"})
    assert r.status_code == 200, r.text
    return {"headers": {"Authorization": f"Bearer {r.json()['access_token']}"}, "user": r.json()["user"]}


def add_land(client, farmer, **overrides):
    body = {"name": "North field", "area": 2.5, "soil_type": "black", "irrigation_type": "borewell", "location": "Pune"}
    body.update(overrides)
    r = client.post(f"{API}/farmer/land/register", json=body, headers=farmer["headers"])
    assert r.status_code == 200, r.text
    return r.json()


@pytest.fixture
def stub_model(monkeypatch):
    state = {"preds": [{"label": "Tomato with Early Blight", "confidence": 0.93},
                       {"label": "Tomato with Target Spot", "confidence": 0.04},
                       {"label": "Healthy Tomato Plant", "confidence": 0.01}]}
    monkeypatch.setattr(ml, "predict", lambda image, top_k=3: state["preds"])
    monkeypatch.setattr(ml, "gradcam_overlay_base64", lambda image, idx=None: None)
    monkeypatch.setattr(ml, "label_index", lambda label: 0)
    monkeypatch.setattr(ml, "ood_similarity", lambda image: state["ood"])
    state["ood"] = {"similarity": 0.9, "threshold": 0.713, "in_distribution": True}
    return state
