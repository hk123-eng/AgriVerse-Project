from datetime import date, timedelta

from app.models import StorageLot
from app.routers.marketplace import lot_payload
from app.services import plant_health
from conftest import API, add_land, register

CROP_INPUT = {"nitrogen": 90, "phosphorus": 42, "potassium": 43, "temperature": 21, "humidity": 82, "ph": 6.5, "rainfall": 203}


def test_crop_recommend_requires_all_inputs(client):
    r = client.post(f"{API}/crop/recommend", json={k: v for k, v in CROP_INPUT.items() if k != "nitrogen"})
    assert r.status_code == 422 and "nitrogen" in r.json()["detail"]


def test_crop_recommend_ranks_and_labels_method(client):
    body = client.post(f"{API}/crop/recommend", json=CROP_INPUT).json()
    recs = body["recommendations"]
    assert recs and all(0 <= r["suitability"] <= 100 for r in recs)
    assert body["method"]["type"] in ("trained model", "rule-based heuristic")
    if body["method"]["type"] == "trained model":
        assert recs[0]["crop"] == "rice"  # a row taken from the training data
        assert body["method"]["test_accuracy"] is not None and body["method"]["limitations"]


def test_crop_recommend_season_and_water_filters(client):
    body = client.post(f"{API}/crop/recommend", json={**CROP_INPUT, "season": "rabi", "water_availability": "rainfed"}).json()
    recs = body["recommendations"]
    if body["method"]["type"] == "trained model":
        # a near-zero crop that happens to fit must never outrank the model's real match: rice stays, flagged
        assert all(r["suitability"] >= 1.0 for r in recs)
        assert recs[0]["crop"] == "rice" and recs[0]["water_fit"] is False and recs[0]["notes"]
    # with enough water the same numbers give rice and no water warning
    body = client.post(f"{API}/crop/recommend", json={**CROP_INPUT, "water_availability": "assured"}).json()
    assert body["recommendations"][0]["water_fit"] is not False


def test_crop_recommend_flags_out_of_range(client):
    body = client.post(f"{API}/crop/recommend", json={**CROP_INPUT, "nitrogen": 400}).json()
    if body["method"]["type"] == "trained model":
        assert "N" in body["method"]["out_of_range_inputs"] and body["method"]["warning"]


def test_rotation(client):
    body = client.post(f"{API}/crop/rotation", json={"previous_crop": "rice"}).json()
    assert body["next_season"] == "rabi"
    rec = [o["crop"] for o in body["recommended"]]
    assert "chickpea" in rec and "rice" not in rec
    potato = client.post(f"{API}/crop/rotation", json={"previous_crop": "potato", "next_season": "rabi"}).json()
    tomato = next(o for o in potato["all_options"] if o["crop"] == "tomato")
    assert tomato["score"] < 0 and any("late blight" in r for r in tomato["reasons"])
    assert client.post(f"{API}/crop/rotation", json={"previous_crop": "unobtainium"}).status_code == 422


def test_season_plan(client):
    body = client.get(f"{API}/crop/season-plan", params={"season": "kharif", "water_availability": "rainfed", "soil_type": "sandy"}).json()
    crops = {c["crop"]: c for c in body["crops"]}
    assert "rice" in crops and crops["rice"]["water_fit"] is False and crops["bajra"]["water_fit"] is True
    assert body["sowing_window"] and len(body["tasks"]) >= 5


def test_yield_profit_ranges(client):
    r = client.post(f"{API}/expense/estimate", json={"crop": "wheat", "area_acres": 2.471, "seed_cost": 5000, "labor_cost": 10000})
    body = r.json()
    assert body["yield_kg"] == {"low": 3000, "high": 4500}
    assert body["revenue"] == {"low": 72750, "high": 109125}
    assert body["profit"] == {"low": 57750, "high": 94125}
    assert "MSP" in body["price_per_quintal"]["basis"] and "not a trained" in body["yield_basis"]
    assert client.post(f"{API}/expense/estimate", json={"crop": "wheat", "area_acres": 0}).status_code == 422


def test_market_static_fallback_is_labeled(client):
    body = client.get(f"{API}/market/prices", params={"commodity": "wheat"}).json()
    assert body["source"] == "static" and "NOT current mandi prices" in body["note"]
    assert body["reference"]["is_msp"] and body["records"] == []
    assert client.get(f"{API}/market/prices", params={"commodity": "gold"}).status_code == 422


def test_plant_health_formula():
    full = plant_health.combine(80, "flowering", 60, {"fungal_leaf": "high"}, "fungus")
    # 0.5*80 + 0.15*80 + 0.2*60 + 0.15*25 = 67.75
    assert full["score"] == 68
    only_image = plant_health.combine(80, None, None, None, None)
    assert only_image["score"] == 80
    assert {c["name"] for c in only_image["components"] if not c["used"]} == {"stage", "soil", "weather"}


def test_equipment_flow(client):
    owner, renter = register(client, district="Akola", verified=True), register(client, district="Akola", verified=True)
    eq = client.post(f"{API}/equipment", json={"name": "Tractor 45 HP", "category": "tractor", "rate_per_day": 1500}, headers=owner["headers"]).json()
    listing = client.get(f"{API}/equipment", headers=renter["headers"]).json()["equipment"]
    assert any(e["equipment_id"] == eq["equipment_id"] for e in listing)
    start = (date.today() + timedelta(days=2)).isoformat()
    end = (date.today() + timedelta(days=3)).isoformat()
    assert client.post(f"{API}/equipment/{eq['equipment_id']}/book", json={"start_date": start, "end_date": end}, headers=owner["headers"]).status_code == 400
    b = client.post(f"{API}/equipment/{eq['equipment_id']}/book", json={"start_date": start, "end_date": end}, headers=renter["headers"]).json()
    assert b["status"] == "requested"
    incoming = client.get(f"{API}/equipment/bookings", headers=owner["headers"]).json()["incoming"]
    assert incoming[0]["requester_phone"] is None
    assert client.put(f"{API}/equipment/bookings/{b['booking_id']}", json={"status": "accepted"}, headers=renter["headers"]).status_code == 404
    acc = client.put(f"{API}/equipment/bookings/{b['booking_id']}", json={"status": "accepted"}, headers=owner["headers"]).json()
    assert acc["status"] == "accepted" and acc["requester_phone"]
    clash = client.post(f"{API}/equipment/{eq['equipment_id']}/book", json={"start_date": end, "end_date": end}, headers=register(client, district="Akola", verified=True)["headers"])
    assert clash.status_code == 409


def test_input_orders(client):
    f = register(client, verified=True)
    cat = client.get(f"{API}/inputs/catalog", headers=f["headers"]).json()
    assert cat["sample_data"] is True
    pid = cat["products"][0]["product_id"]
    assert client.post(f"{API}/inputs/orders", json={"items": [{"product_id": "NOPE", "quantity": 1}]}, headers=f["headers"]).status_code == 422
    o = client.post(f"{API}/inputs/orders", json={"items": [{"product_id": pid, "quantity": 5}]}, headers=f["headers"]).json()
    assert o["status"] == "requested" and o["payment"].startswith("none")
    other = register(client, verified=True)
    assert client.post(f"{API}/inputs/orders/{o['order_id']}/cancel", headers=other["headers"]).status_code == 404
    assert client.post(f"{API}/inputs/orders/{o['order_id']}/cancel", headers=f["headers"]).json()["status"] == "cancelled"


def test_storage_alerts(client):
    today = date(2026, 6, 1)
    old = StorageLot(lot_id="L1", farmer_id="F", crop="tomato", quantity_kg=100, location="Shed", storage_type="ambient", stored_on="2026-05-20")
    soon = StorageLot(lot_id="L2", farmer_id="F", crop="potato", quantity_kg=100, location="Shed", storage_type="ambient", stored_on="2026-04-10")
    fine = StorageLot(lot_id="L3", farmer_id="F", crop="wheat", quantity_kg=100, location="Store", storage_type="warehouse", stored_on="2026-05-25")
    assert lot_payload(old, today)["alerts"][0]["level"] == "severe"
    assert lot_payload(soon, today)["alerts"][0]["level"] == "warning"
    assert all(a["level"] == "info" for a in lot_payload(fine, today)["alerts"]) or not lot_payload(fine, today)["alerts"]
    f = register(client, verified=True)
    r = client.post(f"{API}/storage/lots", json={"crop": "Onion", "quantity_kg": 500, "location": "Home store", "stored_on": date.today().isoformat()}, headers=f["headers"])
    assert r.status_code == 200 and r.json()["expected_shelf_life_days"] == 120
    future = (date.today() + timedelta(days=5)).isoformat()
    assert client.post(f"{API}/storage/lots", json={"crop": "onion", "quantity_kg": 1, "location": "x1", "stored_on": future}, headers=f["headers"]).status_code == 422
    other = register(client, verified=True)
    assert client.delete(f"{API}/storage/lots/{r.json()['lot_id']}", headers=other["headers"]).status_code == 404


def test_farm_context_owner_only_and_aggregates(client):
    f = register(client, verified=True)
    land = add_land(client, f)
    client.post(f"{API}/soil/reports", json={"land_id": land["land_id"], "values": {"ph": 6.9, "nitrogen": 250}}, headers=f["headers"])
    client.post(f"{API}/cropcycle/start", json={"land_id": land["land_id"], "crop": "wheat", "season": "rabi", "sowing_date": date.today().isoformat()}, headers=f["headers"])
    ctx = client.get(f"{API}/farm-context/{land['land_id']}", headers=f["headers"]).json()
    assert ctx["crop"]["selectedCrop"] == "wheat" and ctx["crop"]["growthStage"] == "seedling"
    assert ctx["soil"]["deficiencies"] == ["nitrogen"]
    assert client.get(f"{API}/farm-context/{land['land_id']}", headers=register(client)["headers"]).status_code == 404
    upd = client.put(f"{API}/farm-context/{land['land_id']}/selection", json={"selectedCrop": "Wheat", "growthStage": "flowering"}, headers=f["headers"]).json()
    assert upd["crop"]["growthStage"] == "flowering"
