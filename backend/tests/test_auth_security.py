import os
import subprocess
import sys
from pathlib import Path

from conftest import API, add_land, make_admin, register

BACKEND = Path(__file__).resolve().parent.parent


def test_register_validates_server_side(client):
    base = {"name": "A B", "username": "valid_user", "phone": "9876500001", "password": "abc12345"}
    assert client.post(f"{API}/auth/register", json={**base, "password": "short1"}).status_code == 422
    assert client.post(f"{API}/auth/register", json={**base, "password": "lettersonly"}).status_code == 422
    assert client.post(f"{API}/auth/register", json={**base, "phone": "12345"}).status_code == 422
    r = client.post(f"{API}/auth/register", json={**base, "username": "Bad Name!"})
    assert r.status_code == 422 and "username" in r.json()["detail"].lower()


def test_register_cannot_self_assign_admin(client):
    r = client.post(f"{API}/auth/register", json={"name": "Sneaky", "username": "sneaky_admin", "password": "abc12345",
                                                   "phone": "9876500002", "role": "admin", "district": "Pune"})
    assert r.status_code == 200
    assert r.json()["user"]["role"] == "farmer"


def test_login_and_me(client):
    f = register(client, username="login_user")
    assert client.post(f"{API}/auth/login", json={"username": "login_user", "password": "wrongpass1"}).status_code == 401
    r = client.post(f"{API}/auth/login", json={"username": "login_user", "password": "secret123"})
    assert r.status_code == 200
    me = client.get(f"{API}/auth/me", headers={"Authorization": f"Bearer {r.json()['access_token']}"})
    assert me.status_code == 200 and me.json()["username"] == "login_user"
    assert client.get(f"{API}/auth/me").status_code == 401
    assert client.get(f"{API}/auth/me", headers={"Authorization": "Bearer not-a-token"}).status_code == 401
    assert f["user"]["role"] == "farmer"


def test_farmer_list_requires_admin_and_is_district_scoped(client):
    f_pune = register(client, district="Pune")
    register(client, district="Nashik")
    assert client.get(f"{API}/farmer/all").status_code == 401
    assert client.get(f"{API}/farmer/all", headers=f_pune["headers"]).status_code == 403
    admin = make_admin(client, "Pune")
    r = client.get(f"{API}/farmer/all", headers=admin["headers"])
    assert r.status_code == 200
    assert r.json() and all(f["district"] == "Pune" for f in r.json())


def test_land_and_cropcycle_ownership(client):
    a, b = register(client, verified=True), register(client, verified=True)
    land = add_land(client, a)
    assert client.post(f"{API}/farmer/land/register", json={"area": 1, "soil_type": "red", "irrigation_type": "drip"}).status_code == 401
    # B cannot see, edit, delete or plant on A's land
    assert client.get(f"{API}/farmer/land/farmer/{a['user']['farmer_id']}", headers=b["headers"]).status_code == 403
    assert client.put(f"{API}/farmer/land/{land['land_id']}", json={"area": 9, "soil_type": "red", "irrigation_type": "drip"}, headers=b["headers"]).status_code == 404
    assert client.delete(f"{API}/farmer/land/{land['land_id']}", headers=b["headers"]).status_code == 404
    cyc = {"land_id": land["land_id"], "crop": "wheat", "season": "rabi", "sowing_date": "2025-11-10"}
    assert client.post(f"{API}/cropcycle/start", json=cyc).status_code == 401
    assert client.post(f"{API}/cropcycle/start", json=cyc, headers=b["headers"]).status_code == 404
    r = client.post(f"{API}/cropcycle/start", json=cyc, headers=a["headers"])
    assert r.status_code == 200 and r.json()["growth_stage"]
    assert client.post(f"{API}/cropcycle/{r.json()['cycle_id']}/activity", json={"activity_type": "irrigation"}, headers=b["headers"]).status_code == 404
    assert client.post(f"{API}/cropcycle/{r.json()['cycle_id']}/activity", json={"activity_type": "irrigation", "description": "2 hours"}, headers=a["headers"]).status_code == 200
    assert len(client.get(f"{API}/cropcycle/mine", headers=a["headers"]).json()["cycles"]) == 1
    assert client.get(f"{API}/cropcycle/mine", headers=b["headers"]).json()["cycles"] == []


def test_complaint_admin_endpoints_protected(client):
    farmer = register(client, district="Satara", verified=True)
    r = client.post(f"{API}/complaints/", json={"category": "water", "subject": "Canal dry", "description": "No canal water for two weeks.", "urgency": "high"}, headers=farmer["headers"])
    assert r.status_code == 200
    cid = r.json()["complaint"]["id"]
    assert "farmerPhone" not in r.json()["complaint"]

    assert client.get(f"{API}/complaints/admin/district/Satara").status_code == 401
    assert client.get(f"{API}/complaints/admin/district/Satara", headers=farmer["headers"]).status_code == 403
    assert client.put(f"{API}/complaints/admin/{cid}", json={"status": "resolved", "admin_response": "x"}).status_code == 401

    other_admin = make_admin(client, "Pune")
    assert client.get(f"{API}/complaints/admin/district/Satara", headers=other_admin["headers"]).status_code == 403
    assert client.put(f"{API}/complaints/admin/{cid}", json={"status": "in-progress"}, headers=other_admin["headers"]).status_code == 403

    admin = make_admin(client, "Satara")
    lst = client.get(f"{API}/complaints/admin/district/Satara", headers=admin["headers"])
    assert lst.status_code == 200 and lst.json()[0]["farmerPhone"]
    assert client.put(f"{API}/complaints/admin/{cid}", json={"status": "resolved"}, headers=admin["headers"]).status_code == 422
    done = client.put(f"{API}/complaints/admin/{cid}", json={"status": "resolved", "admin_response": "Canal opened."}, headers=admin["headers"])
    assert done.status_code == 200 and done.json()["complaint"]["resolvedBy"] == "Satara Officer"
    stats = client.get(f"{API}/complaints/admin/stats/Satara", headers=admin["headers"]).json()
    assert stats["resolved"] == 1 and stats["totalFarmers"] >= 1


def test_complaint_validation(client):
    f = register(client, verified=True)
    assert client.post(f"{API}/complaints/", json={"category": "nonsense", "subject": "abc", "description": "long enough text"}, headers=f["headers"]).status_code == 422
    assert client.post(f"{API}/complaints/", json={"category": "water", "subject": "ab", "description": "long enough text"}, headers=f["headers"]).status_code == 422


def test_jwt_secret_required_outside_dev():
    env = {**os.environ, "APP_ENV": "prod", "JWT_SECRET": ""}
    p = subprocess.run([sys.executable, "-c", "import app.config"], cwd=BACKEND, env=env, capture_output=True, text=True)
    assert p.returncode != 0 and "JWT_SECRET" in p.stderr
    env["JWT_SECRET"] = "x" * 40
    p = subprocess.run([sys.executable, "-c", "import app.config"], cwd=BACKEND, env=env, capture_output=True, text=True)
    assert p.returncode == 0, p.stderr


def test_cors_is_not_wildcard(client):
    r = client.options(f"{API}/auth/me", headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "GET"})
    assert r.headers.get("access-control-allow-origin") != "*"
    r = client.options(f"{API}/auth/me", headers={"Origin": "http://127.0.0.1:8000", "Access-Control-Request-Method": "GET"})
    assert r.headers.get("access-control-allow-origin") == "http://127.0.0.1:8000"
