from pathlib import Path

import pytest
from PIL import Image, ImageDraw, ImageFont

import images
from app.services import soil, soil_extract
from conftest import API, add_land, register

REPORT_LINES = images.SOIL_CARD_LINES
make_pdf = images.make_pdf


def make_report_image(lines) -> bytes:
    font_path = Path("C:/Windows/Fonts/arial.ttf")
    if not font_path.exists():
        for p in ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "/Library/Fonts/Arial.ttf"):
            if Path(p).exists():
                font_path = Path(p)
                break
    if not font_path.exists():
        pytest.skip("no TrueType font available to render a test report")
    font = ImageFont.truetype(str(font_path), 26)
    img = Image.new("RGB", (1300, 60 + 46 * len(lines)), "white")
    d = ImageDraw.Draw(img)
    for i, line in enumerate(lines):
        d.text((30, 30 + 46 * i), line, fill="black", font=font)
    return images.to_bytes(img, "PNG")


def test_parse_pdf_text_and_units():
    found = soil_extract.parse_values("\n".join(REPORT_LINES), "pdf-text")
    assert found["ph"]["value"] == 7.9 and found["ph"]["confidence"] == "high"
    assert found["ec"]["value"] == 0.42
    assert found["organic_carbon"]["value"] == 0.38
    assert found["nitrogen"]["value"] == 212
    assert found["phosphorus"]["value"] == pytest.approx(41 * 0.4364, rel=1e-3) and found["phosphorus"]["confidence"] == "low"
    assert found["potassium"]["value"] == 295
    assert found["sulphur"]["value"] == 8.5 and found["zinc"]["value"] == 0.45
    assert found["iron"]["value"] == 6.2 and found["boron"]["value"] == 0.62


def test_extract_endpoint_pdf(client):
    farmer = register(client)
    r = client.post(f"{API}/soil/extract", files={"file": ("report.pdf", make_pdf(REPORT_LINES), "application/pdf")}, headers=farmer["headers"])
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["method"] == "pdf-text"
    assert body["values"]["nitrogen"]["value"] == 212 and body["file_path"].startswith(f"soil/{farmer['user']['farmer_id']}/")
    assert body["stored"] is True
    # guests may read a report once; nothing is kept (covered in detail in test_access_levels.py)
    guest = client.post(f"{API}/soil/extract", files={"file": ("report.pdf", make_pdf(REPORT_LINES), "application/pdf")})
    assert guest.status_code == 200 and guest.json()["file_path"] is None and guest.json()["stored"] is False


def test_extract_endpoint_image_ocr(client):
    try:
        import rapidocr_onnxruntime  # noqa: F401
    except ImportError:
        pytest.skip("rapidocr not installed")
    farmer = register(client)
    lines = ["Soil Test Report", "pH 6.4", "Organic Carbon 0.52 %", "Available Nitrogen 260 kg/ha",
             "Available Phosphorus 18 kg/ha", "Available Potassium 140 kg/ha"]
    r = client.post(f"{API}/soil/extract", files={"file": ("report.png", make_report_image(lines), "image/png")}, headers=farmer["headers"])
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["method"] == "image-ocr" and body["uncertain"] is True
    vals = {k: v["value"] for k, v in body["values"].items()}
    assert vals.get("ph") == 6.4 and vals.get("nitrogen") == 260 and vals.get("potassium") == 140, (vals, body["raw_text_preview"])


def test_save_report_validates_and_owns_land(client):
    a, b = register(client), register(client)
    land = add_land(client, a)
    assert client.post(f"{API}/soil/reports", json={"values": {"ph": 25}}, headers=a["headers"]).status_code == 422
    assert client.post(f"{API}/soil/reports", json={"values": {}}, headers=a["headers"]).status_code == 422
    assert client.post(f"{API}/soil/reports", json={"land_id": land["land_id"], "values": {"ph": 7}}, headers=b["headers"]).status_code == 404
    assert client.post(f"{API}/soil/reports", json={"values": {"ph": 7}, "file_path": "soil/OTHER/x.pdf"}, headers=a["headers"]).status_code == 400
    r = client.post(f"{API}/soil/reports", json={"land_id": land["land_id"], "source": "pdf-text", "values": {"ph": "7.1", "nitrogen": 200}}, headers=a["headers"])
    assert r.status_code == 200 and r.json()["analysis"]["deficiencies"] == ["nitrogen"]
    assert len(client.get(f"{API}/soil/reports", headers=a["headers"]).json()["reports"]) == 1
    assert client.get(f"{API}/soil/reports", headers=b["headers"]).json()["reports"] == []


def test_analysis_ratings():
    a = soil.analyze({"ph": 5.0, "ec": 2.5, "nitrogen": 600, "phosphorus": 30, "potassium": 100, "zinc": 0.4, "boron": 1.0})
    by = {f["parameter"]: f for f in a["findings"]}
    assert by["ph"]["rating"] == "strongly acidic" and by["ec"]["rating"] == "moderately saline"
    assert by["nitrogen"]["rating"] == "high" and by["phosphorus"]["rating"] == "high" and by["potassium"]["rating"] == "low"
    assert set(a["deficiencies"]) == {"potassium", "zinc"}
    assert "organic_carbon" in a["missing"]


def test_fertilizer_plan_crop_and_stage(client):
    r = client.post(f"{API}/fertilizer/plan", json={"crop": "rice", "growth_stage": "flowering",
                                                    "values": {"ph": 7.0, "nitrogen": 200, "phosphorus": 30, "potassium": 150, "zinc": 0.3}})
    assert r.status_code == 200, r.text
    body = r.json()
    needs = {n["nutrient"]: n for n in body["nutrient_needs"]}
    assert needs["N"]["range_kg_per_ha"] == [125, 150]       # low N -> +25% of 100-120
    assert needs["P2O5"]["range_kg_per_ha"] == [38, 45]      # high P -> -25% of 50-60
    assert needs["K2O"]["range_kg_per_ha"] == [40, 60]       # medium K
    assert any(s["current"] for s in body["schedule"]) and "flowering" in body["stage_note"]
    assert body["micronutrients"] and "Zinc" in body["micronutrients"][0]["nutrient"]
    assert "Krishi Vigyan Kendra" in body["safety"]
    text = str(body).lower()
    assert "urea or ammonium sulphate class" in text and "brand" not in text


def test_fertilizer_plan_legume_and_unknown_crop(client):
    body = client.post(f"{API}/fertilizer/plan", json={"crop": "chickpea", "values": {}}).json()
    assert body["schedule"][0]["apply"].startswith("100% of N") and any("Rhizobium" in a for a in body["amendments"])
    assert body["nutrient_needs"][0]["soil_rating"] == "not tested"
    assert client.post(f"{API}/fertilizer/plan", json={"crop": "dragonfruit"}).status_code == 422
    assert client.post(f"{API}/fertilizer/plan", json={"crop": "rice", "growth_stage": "teenage"}).status_code == 422


def test_fertilizer_plan_uses_saved_report(client):
    farmer = register(client)
    land = add_land(client, farmer)
    client.post(f"{API}/soil/reports", json={"land_id": land["land_id"], "values": {"nitrogen": 700}}, headers=farmer["headers"])
    body = client.post(f"{API}/fertilizer/plan", json={"crop": "wheat", "land_id": land["land_id"]}, headers=farmer["headers"]).json()
    assert body["values_source"] == "latest saved soil report"
    assert body["nutrient_needs"][0]["soil_rating"] == "high"
