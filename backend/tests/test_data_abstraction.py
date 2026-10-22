"""
Data abstraction: public responses carry results and what to do next, never HOW they were computed -
no model names or versions, training data, accuracy figures, formulas, thresholds, coefficients,
outside service names, internal file paths or config names.

Every public endpoint a guest can call is swept here; a new leak fails this test.
"""
import re

import images
from app.services import weather
from conftest import API, add_land, register
from test_weather import raw_forecast

FORBIDDEN_KEYS = {
    "basis", "formula", "modelInfo", "model_version", "modelVersion", "trainedOn", "limitations", "metrics_file",
    "modelCard", "rules", "kc", "et0_3day_mm", "crop_water_use_3day_mm", "effective_rain_3day_mm", "source_name",
    "yield_basis", "soil_score_basis", "similarity", "threshold", "ood_check", "metrics", "weight", "effective_weight",
    "confidence_tiers", "test_accuracy", "dataset", "env", "disease_model_loaded",
}
FORBIDDEN_TEXT = [
    "mobilenet", "linkanjarad", "hugging face", "plantvillage", "plantdoc", "random forest", "randomforest",
    "kaggle", "open-meteo", "rapidocr", "pypdf", "fao-56", "imd", "agmarknet", "data.gov", "grad-cam",
    "threshold", "formula", "trained on", "offline_mode", "data_gov_api_key", ".joblib", ".json", "et0",
]


def leaks(obj, path="$"):
    """(path, problem) for every forbidden key or text anywhere in a JSON body."""
    out = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k in FORBIDDEN_KEYS:
                out.append((f"{path}.{k}", "internal field"))
            if k != "visualization":  # base64 image data
                out += leaks(v, f"{path}.{k}")
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            out += leaks(v, f"{path}[{i}]")
    elif isinstance(obj, str):
        low = obj.lower()
        out += [(path, f"mentions '{w}'") for w in FORBIDDEN_TEXT if w in low]
        if re.match(r"R[1-7]: ", obj):
            out.append((path, "internal rule code"))
    return out


def check(r):
    assert r.status_code < 500 or r.status_code == 503, r.text
    found = leaks(r.json())
    assert not found, f"{r.request.method} {r.request.url.path} exposes internals: {found}"


def test_public_endpoints_do_not_expose_internals(client, stub_model, monkeypatch):
    monkeypatch.setattr(weather, "fetch_forecast", lambda lat, lon: raw_forecast(rain=(80, 0, 0, 0, 0, 0, 0), tmax=(41,) * 7))
    files = lambda img: {"image": ("leaf.jpg", images.to_bytes(img), "image/jpeg")}  # noqa: E731
    farmer = register(client)
    land = add_land(client, farmer, latitude=18.52, longitude=73.86, soil_type="sandy")
    soil = {"ph": 8.9, "nitrogen": 150, "phosphorus": 8, "potassium": 300, "zinc": 0.3, "organic_carbon": 0.3}

    calls = [
        client.get("/health"),
        client.get(f"{API}/disease/info"),
        client.post(f"{API}/disease/detect", files=files(images.leaf()), data={"crop": "tomato"}),
        client.post(f"{API}/disease/detect", files=files(images.leaf()), data={"crop": "tomato", "farmId": land["land_id"],
                                                                                "growthStage": "flowering"}, headers=farmer["headers"]),
        client.post(f"{API}/disease/detect", files=files(images.noise())),
        client.get(f"{API}/crop/reference"),
        client.post(f"{API}/crop/recommend", json={"nitrogen": 400, "phosphorus": 42, "potassium": 43, "temperature": 21,
                                                   "humidity": 82, "ph": 6.5, "rainfall": 203, "water_availability": "rainfed"}),
        client.post(f"{API}/crop/rotation", json={"previous_crop": "rice"}),
        client.get(f"{API}/crop/season-plan"),
        client.post(f"{API}/soil/analyze", json={"values": soil}),
        client.post(f"{API}/fertilizer/plan", json={"crop": "wheat", "values": soil}),
        client.post(f"{API}/expense/estimate", json={"crop": "wheat", "area_acres": 2, "seed_cost": 5000}),
        client.get(f"{API}/market/prices", params={"commodity": "wheat"}),
        client.get(f"{API}/weather/report", params={"land_id": land["land_id"], "crop": "wheat", "stage": "vegetative"},
                   headers=farmer["headers"]),
    ]
    scans = client.get(f"{API}/disease/scans", headers=farmer["headers"]).json()
    calls.append(client.get(f"{API}/disease/scans/{scans['scans'][0]['scan_id']}", headers=farmer["headers"]))
    for r in calls:
        check(r)


def test_errors_do_not_expose_internals(client, monkeypatch):
    from app.ml import disease_model as ml

    def broken(*a, **k):
        raise ml.ModelUnavailableError("Could not load model 'linkanjarad/...' from Hugging Face")
    monkeypatch.setattr(ml, "predict", broken)
    monkeypatch.setattr(ml, "ood_similarity", lambda image: None)
    r = client.post(f"{API}/disease/detect", files={"image": ("leaf.jpg", images.to_bytes(images.leaf()), "image/jpeg")})
    assert r.status_code == 503
    check(r)
    check(client.get(f"{API}/weather/report", params={"city": "Pune"}))  # offline in tests -> 503
