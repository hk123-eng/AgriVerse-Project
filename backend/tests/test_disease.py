import json
from pathlib import Path

import pytest
from PIL import Image

import images
from app.data.treatments import TREATMENTS, treatment_for
from app.ml import disease_model as ml
from conftest import API, add_land, register

LABELS = json.loads((Path(__file__).resolve().parent.parent / "app" / "ml" / "model_labels.json").read_text())["labels"]


# ------------------------------------------------------------ treatment coverage

def test_treatment_table_covers_every_model_label():
    missing = [l for l in LABELS if l not in TREATMENTS]
    extra = [l for l in TREATMENTS if l not in LABELS]
    assert not missing, f"labels without treatment entry: {missing}"
    assert not extra, f"treatment entries for labels the model cannot output: {extra}"


def test_treatment_table_matches_live_model_config_when_available():
    try:
        from transformers import AutoConfig
        cfg = AutoConfig.from_pretrained(ml.MODEL_NAME)
    except Exception as e:  # offline and not cached
        pytest.skip(f"model config not available: {e}")
    live = [cfg.id2label[i] for i in range(len(cfg.id2label))]
    assert live == LABELS


@pytest.mark.parametrize("label", LABELS)
def test_treatment_entry_is_complete_and_safe(label):
    t = treatment_for(label)
    assert t["crop"] and t["condition"] and t["status"] in ("healthy", "diseased")
    assert "Krishi Vigyan Kendra" in t["confirm"]
    text = json.dumps(t).lower()
    assert "ml/" not in text and " ml " not in text and "g/l" not in text, "no exact doses"
    if t["status"] == "healthy":
        assert t["active_ingredient_classes"] == [] and t["safety"] == []
        assert "do not apply pesticide" in t["control_type"].lower()
    else:
        assert t["pathogen_type"] and t["pathogen"] and t["control_type"]
        assert t["cultural"] and t["prevention"]
        assert any("label" in s.lower() for s in t["safety"])
        assert any("pre-harvest" in s.lower() for s in t["safety"])
        assert any("protective" in s.lower() for s in t["safety"])


# ------------------------------------------------------------ quality gate

def test_quality_gate_accepts_leaf():
    q = ml.check_image_quality(images.leaf())
    assert q.ok, (q.reason, q.metrics)


@pytest.mark.parametrize("maker,code", [
    (images.noise, "noise"), (images.dark, "too_dark"), (images.blank, "low_contrast"),
    (images.blurry, "blurry"), (images.non_plant, "no_plant"),
])
def test_quality_gate_rejects_bad_images(maker, code):
    q = ml.check_image_quality(maker())
    assert not q.ok and q.code == code, (q.code, q.metrics)


def test_quality_gate_rejects_low_resolution():
    q = ml.check_image_quality(images.leaf(size=100))
    assert not q.ok and q.code == "low_resolution"


def test_affected_area_and_formulas():
    clean = ml.affected_area_percent(images.leaf(spots=False))
    spotted = ml.affected_area_percent(images.leaf(spots=True))
    assert clean is not None and spotted is not None and spotted > clean
    assert ml.severity_level(5, 0.9) == "Mild" and ml.severity_level(20, 0.9) == "Moderate" and ml.severity_level(60, 0.9) == "Severe"
    assert ml.health_score(10, 0.9, True) == 95 and ml.health_score(80, 0.9, True) == 70
    assert ml.health_score(20, 0.9, False) == 70 and ml.health_score(50, 0.9, False) == 47
    assert ml.uncertainty_tier(0.9)["level"] == "high" and ml.uncertainty_tier(0.7)["level"] == "medium" and ml.uncertainty_tier(0.4)["level"] == "low"


# ------------------------------------------------------------ detect endpoint (model stubbed)

def _detect(client, img, headers=None, **form):
    files = {"image": ("leaf.jpg", images.to_bytes(img), "image/jpeg")}
    return client.post(f"{API}/disease/detect", files=files, data=form, headers=headers or {})


def test_detect_rejects_noise_before_inference(client, stub_model):
    r = _detect(client, images.noise())
    assert r.status_code == 422
    assert r.json()["detail"]["code"] == "noise" and r.json()["detail"]["retake_guidance"]


def test_detect_rejects_wrong_file_type(client):
    r = client.post(f"{API}/disease/detect", files={"image": ("a.txt", b"hello", "text/plain")})
    assert r.status_code == 400


def test_detect_diseased_full_response(client, stub_model):
    farmer = register(client)
    land = add_land(client, farmer)
    r = _detect(client, images.leaf(), farmer["headers"], crop="tomato", farmId=land["land_id"], growthStage="flowering")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["status"] == "diseased" and body["is_healthy"] is False
    assert body["prediction"]["condition"] == "Early blight" and body["prediction"]["crop"] == "Tomato"
    assert body["severity"]["level"] in ("Mild", "Moderate", "Severe") and "formula" in body["severity"]
    assert 0 <= body["health"]["score"] <= 100
    assert body["treatment"]["active_ingredient_classes"] and body["treatment"]["safety"]
    ph = body["plant_health"]
    used = {c["name"] for c in ph["components"] if c["used"]}
    assert used == {"image", "stage"}  # no soil report, weather offline in tests
    assert body["saved"] is True and body["scan_id"]

    hist = client.get(f"{API}/disease/scans", headers=farmer["headers"], params={"farm_id": land["land_id"]})
    assert hist.status_code == 200 and hist.json()["total"] == 1
    sid = body["scan_id"]
    detail = client.get(f"{API}/disease/scans/{sid}", headers=farmer["headers"])
    assert detail.status_code == 200 and detail.json()["treatment"]["condition"] == "Early blight"
    thumb = client.get(f"{API}/disease/scans/{sid}/image", params={"kind": "thumb"}, headers=farmer["headers"])
    assert thumb.status_code == 200 and thumb.headers["content-type"] == "image/jpeg"

    other = register(client)
    assert client.get(f"{API}/disease/scans/{sid}", headers=other["headers"]).status_code == 404
    assert client.get(f"{API}/disease/scans/{sid}/image", headers=other["headers"]).status_code == 404
    assert client.get(f"{API}/disease/scans/{sid}/image").status_code == 401


def test_detect_uses_soil_component_when_report_exists(client, stub_model):
    farmer = register(client)
    land = add_land(client, farmer)
    r = client.post(f"{API}/soil/reports", json={"land_id": land["land_id"], "values": {"ph": 6.8, "nitrogen": 300, "phosphorus": 8, "potassium": 150, "organic_carbon": 0.6}}, headers=farmer["headers"])
    assert r.status_code == 200
    body = _detect(client, images.leaf(), farmer["headers"], crop="tomato", farmId=land["land_id"]).json()
    soil_comp = next(c for c in body["plant_health"]["components"] if c["name"] == "soil")
    assert soil_comp["used"] and soil_comp["value"] == 80


def test_healthy_result_has_no_pesticide(client, stub_model):
    stub_model["preds"] = [{"label": "Healthy Tomato Plant", "confidence": 0.97}]
    body = _detect(client, images.leaf(spots=False)).json()
    assert body["status"] == "healthy" and body["severity"]["level"] is None
    assert body["treatment"]["active_ingredient_classes"] == []
    assert body["saved"] is False  # anonymous scans are not stored


def test_low_confidence_is_inconclusive(client, stub_model):
    stub_model["preds"] = [{"label": "Tomato with Leaf Mold", "confidence": 0.41}, {"label": "Tomato with Target Spot", "confidence": 0.3}]
    body = _detect(client, images.leaf()).json()
    assert body["status"] == "inconclusive" and body["reason"] == "low_confidence"
    assert body["treatment"] is None and body["retake_guidance"]
    assert body["prediction"]["condition"] == "Inconclusive"


def test_unsupported_crop_is_inconclusive(client, stub_model):
    body = _detect(client, images.leaf(), crop="rice").json()
    assert body["status"] == "inconclusive" and body["reason"] == "unsupported_crop"


def test_crop_mismatch_is_inconclusive(client, stub_model):
    body = _detect(client, images.leaf(), crop="potato").json()
    assert body["status"] == "inconclusive" and body["reason"] == "crop_mismatch"


def test_inconclusive_scan_saved_for_logged_in_user(client, stub_model):
    stub_model["preds"] = [{"label": "Tomato with Leaf Mold", "confidence": 0.3}]
    farmer = register(client)
    body = _detect(client, images.leaf(), farmer["headers"]).json()
    assert body["saved"] is True
    scans = client.get(f"{API}/disease/scans", headers=farmer["headers"]).json()["scans"]
    assert scans[0]["status"] == "inconclusive" and scans[0]["condition"] == "Inconclusive"


def test_unfamiliar_image_is_inconclusive(client, stub_model):
    stub_model["ood"] = {"similarity": 0.5, "threshold": 0.713, "in_distribution": False}
    body = _detect(client, images.leaf()).json()
    assert body["status"] == "inconclusive" and body["reason"] == "unfamiliar_image" and body["treatment"] is None


def test_model_unavailable_returns_503(client, monkeypatch):
    def boom(image, top_k=3):
        raise ml.ModelUnavailableError("no model")
    monkeypatch.setattr(ml, "predict", boom)
    r = _detect(client, images.leaf())
    assert r.status_code == 503


def test_info_lists_supported_crops(client):
    body = client.get(f"{API}/disease/info").json()
    assert "Tomato" in body["supported_crops"] and body["model"]["limitations"]
