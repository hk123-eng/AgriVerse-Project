import base64
import io

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse, Response
from PIL import Image, UnidentifiedImageError
from sqlalchemy.orm import Session

from app.config import OFFLINE_MODE
from app.data.crop_calendar import UI_GROWTH_STAGES
from app.data.treatments import CROP_ALIASES, CROPS_WITH_DISEASES, SUPPORTED_CROPS, treatment_for
from app.database import get_db
from app.ml import disease_model as ml
from app.models import Farmer, PlantScan
from app.routers.soil import latest_values
from app.security import allow_guest, allow_guest_upload, get_owned_land, require_registered
from app.services import plant_health, soil, uploads, weather

router = APIRouter(prefix="/disease", tags=["disease"])

IMAGE_TYPES = {"image/jpeg", "image/jpg", "image/png", "image/webp"}

# Data abstraction: responses carry results and what to do next, never how they are computed (model name,
# training data, thresholds, formulas, internal scores). Those stay in the code and in docs/MODEL_CARD.md.
UNAVAILABLE = "The plant check is not available right now. Please try again later."


@router.get("/info", dependencies=[Depends(allow_guest)])
def info():
    return {"supported_crops": SUPPORTED_CROPS, "crops_with_disease_classes": CROPS_WITH_DISEASES,
            "growth_stages": UI_GROWTH_STAGES, "available": ml.is_loaded(), "retake_guidance": ml.RETAKE_GUIDANCE}


def _top(predictions):
    out = []
    for p in predictions:
        t = treatment_for(p["label"])
        out.append({"label": p["label"], "crop": t["crop"], "condition": t["condition"], "confidence": p["confidence"]})
    return out


def _weather_risk_for_land(land) -> dict | None:
    if land is None or OFFLINE_MODE:
        return None
    try:
        if land.latitude is not None and land.longitude is not None:
            lat, lon, label = land.latitude, land.longitude, land.location or land.name
        elif land.location:
            place = weather.geocode(land.location)
            lat, lon, label = place["latitude"], place["longitude"], place["label"]
        else:
            return None
        report = weather.build_report(weather.fetch_forecast(lat, lon), label)
        return {r["group"]: r["risk"] for r in report["disease_risk"]}
    except Exception:
        return None  # weather is optional for the score; the component is reported as unavailable


@router.post("/detect")
async def detect_disease(
    image: UploadFile = File(...),
    crop: str | None = Form(default=None),
    farmId: str | None = Form(default=None),
    growthStage: str | None = Form(default=None),
    farmer: Farmer | None = Depends(allow_guest_upload),
    db: Session = Depends(get_db),
):
    raw_bytes = await uploads.read_upload(image, IMAGE_TYPES)
    crop = (crop or "").strip().lower() or None
    growth_stage = growthStage if growthStage in UI_GROWTH_STAGES else None
    if growthStage and growth_stage is None:
        raise HTTPException(status_code=422, detail=f"growthStage must be one of {UI_GROWTH_STAGES}")

    land = None
    if farmId:
        if farmer is None:
            raise HTTPException(status_code=401, detail="Log in to attach a scan to a land")
        land = get_owned_land(db, farmId, farmer)

    try:
        pil = Image.open(io.BytesIO(raw_bytes))
        pil.load()
        pil = ml.prepare(pil)
    except (UnidentifiedImageError, OSError):
        raise HTTPException(status_code=400, detail="The uploaded file could not be read as an image.")

    quality = ml.check_image_quality(pil)
    if not quality.ok:
        raise HTTPException(status_code=422, detail={
            "message": f"The photo could not be analyzed. {quality.reason}", "code": quality.code,
            "retake_guidance": ml.RETAKE_GUIDANCE,
        })

    expected_crop = CROP_ALIASES.get(crop) if crop else None
    base = {
        "supported_crops": SUPPORTED_CROPS,
        "crop": crop, "growth_stage": growth_stage, "farm_id": farmId,
    }

    def inconclusive(reason_code: str, message: str, predictions=None):
        return {
            **base, "status": "inconclusive", "is_healthy": None, "reason": reason_code,
            "prediction": {"condition": "Inconclusive", "confidence": predictions[0]["confidence"] if predictions else None},
            "top_predictions": _top(predictions) if predictions else [],
            "uncertainty": {"level": "low", "message": message},
            "retake_guidance": ml.RETAKE_GUIDANCE,
            "severity": None, "health": None, "plant_health": None, "treatment": None,
            "explainability": {"visualization": None},
        }

    if crop and expected_crop is None:
        result = inconclusive("unsupported_crop", f"'{crop}' is not covered by the plant check yet, so no diagnosis is given. "
                              f"Supported crops: {', '.join(SUPPORTED_CROPS)}. Please consult your local KVK.")
        return _save(db, farmer, land, raw_bytes, image.content_type, result, None)

    try:
        predictions = ml.predict(pil, top_k=3)
    except ml.ModelUnavailableError:
        raise HTTPException(status_code=503, detail=UNAVAILABLE)

    ood = ml.ood_similarity(pil)
    if ood and not ood["in_distribution"]:
        result = inconclusive("unfamiliar_image", "This photo does not look like a close-up of a single leaf. It may not be a leaf, "
                              "may show several plants, or may be a whole-field scene. No diagnosis is given.", predictions)
        return _save(db, farmer, land, raw_bytes, image.content_type, result, None)

    top = predictions[0]
    label, confidence = top["label"], top["confidence"]
    treatment = treatment_for(label)
    uncertainty = ml.uncertainty_tier(confidence)

    if expected_crop and treatment["crop"] != expected_crop:
        result = inconclusive("crop_mismatch", f"You selected {expected_crop}, but the photo looks more like {treatment['crop']}. "
                              "The photo may be unclear, or the problem may be one the check does not know. No diagnosis is given.", predictions)
        return _save(db, farmer, land, raw_bytes, image.content_type, result, None)

    if uncertainty["level"] == "low":
        result = inconclusive("low_confidence", "The check is not sure enough about this photo, so no diagnosis is given.", predictions)
        return _save(db, farmer, land, raw_bytes, image.content_type, result, None)

    is_healthy = treatment["status"] == "healthy"
    affected = ml.affected_area_percent(pil)
    affected = affected if affected is not None else 0.0
    severity = None if is_healthy else ml.severity_level(affected, confidence)
    image_score = ml.health_score(affected, confidence, is_healthy)
    gradcam = ml.gradcam_overlay_base64(pil, ml.label_index(label))

    soil_score = None
    if farmer and land:
        values = latest_values(db, farmer.farmer_id, land.land_id)
        if values:
            soil_score = soil.analyze(values)["soil_score"]
    combined = plant_health.combine(image_score, growth_stage, soil_score, _weather_risk_for_land(land), treatment["pathogen_type"])

    result = {
        **base,
        "status": "healthy" if is_healthy else "diseased",
        "is_healthy": is_healthy,
        "plant_type": treatment["crop"],
        "prediction": {"label": label, "crop": treatment["crop"], "condition": treatment["condition"], "confidence": confidence},
        "top_predictions": _top(predictions),
        "uncertainty": uncertainty,
        "severity": {"level": severity, "affectedAreaPercent": affected},
        "health": {"score": image_score},
        "plant_health": plant_health.public_view(combined),
        "explainability": {"visualization": gradcam},
        "treatment": treatment,
    }
    return _save(db, farmer, land, raw_bytes, image.content_type, result, gradcam)


def _save(db: Session, farmer: Farmer | None, land, raw_bytes: bytes, content_type: str, result: dict, gradcam_b64: str | None) -> dict:
    if farmer is None:
        # Guest mode: the photo was only held in memory for this request. No file and no scan record is written.
        result["saved"] = False
        result["scan_id"] = None
        result["save_note"] = "Guest mode: the photo was analyzed and discarded - nothing was stored on the server. Log in to keep a scan history."
        return result
    image_path = uploads.save_bytes(raw_bytes, content_type, f"scans/{farmer.farmer_id}")
    gradcam_path = uploads.save_bytes(base64.b64decode(gradcam_b64), "image/png", f"scans/{farmer.farmer_id}") if gradcam_b64 else None
    pred = result["prediction"]
    scan = PlantScan(
        farmer_id=farmer.farmer_id,
        farm_id=land.land_id if land else None,
        crop=result.get("crop") or (pred.get("crop") or "").lower() or None,
        growth_stage=result.get("growth_stage"),
        image_path=image_path,
        status=result["status"],
        prediction_condition=pred.get("label") or "Inconclusive",
        prediction_confidence=pred.get("confidence"),
        uncertainty_level=result["uncertainty"]["level"],
        severity_level=(result.get("severity") or {}).get("level"),
        affected_area_percent=(result.get("severity") or {}).get("affectedAreaPercent"),
        health_score=(result.get("health") or {}).get("score"),
        combined_health=result.get("plant_health"),
        model_version=ml.MODEL_VERSION,
        recommendations={
            "treatment": result.get("treatment"), "gradcam_path": gradcam_path, "reason": result.get("reason"),
            "uncertainty_message": result["uncertainty"]["message"], "top_predictions": result.get("top_predictions"),
        },
    )
    db.add(scan)
    db.commit()
    db.refresh(scan)
    result["saved"] = True
    result["scan_id"] = scan.scan_id
    return result


def scan_summary(s: PlantScan) -> dict:
    treatment = (s.recommendations or {}).get("treatment") or {}
    return {
        "scan_id": s.scan_id, "timestamp": s.timestamp.isoformat() + "Z", "farm_id": s.farm_id, "crop": s.crop,
        "growth_stage": s.growth_stage, "status": s.status, "label": s.prediction_condition,
        "condition": treatment.get("condition") or ("Inconclusive" if s.status == "inconclusive" else s.prediction_condition),
        "confidence": s.prediction_confidence, "uncertainty_level": s.uncertainty_level,
        "severity": s.severity_level, "affected_area_percent": s.affected_area_percent,
        "health_score": s.health_score, "plant_health_score": (s.combined_health or {}).get("score"),
        "has_image": bool(s.image_path),
    }


def _owned_scan(db: Session, scan_id: str, farmer: Farmer) -> PlantScan:
    s = db.query(PlantScan).filter(PlantScan.scan_id == scan_id).first()
    if s is None or s.farmer_id != farmer.farmer_id:
        raise HTTPException(status_code=404, detail="Scan not found")
    return s


@router.get("/scans")
def list_scans(farm_id: str | None = None, limit: int = Query(default=20, ge=1, le=100), offset: int = Query(default=0, ge=0),
               farmer: Farmer = Depends(require_registered), db: Session = Depends(get_db)):
    q = db.query(PlantScan).filter(PlantScan.farmer_id == farmer.farmer_id)
    if farm_id:
        get_owned_land(db, farm_id, farmer)
        q = q.filter(PlantScan.farm_id == farm_id)
    total = q.count()
    scans = q.order_by(PlantScan.timestamp.desc()).offset(offset).limit(limit).all()
    return {"total": total, "scans": [scan_summary(s) for s in scans]}


@router.get("/scans/{scan_id}")
def scan_detail(scan_id: str, farmer: Farmer = Depends(require_registered), db: Session = Depends(get_db)):
    s = _owned_scan(db, scan_id, farmer)
    rec = s.recommendations or {}
    return {**scan_summary(s), "treatment": rec.get("treatment"), "plant_health": plant_health.public_view(s.combined_health),
            "uncertainty_message": rec.get("uncertainty_message"), "reason": rec.get("reason"),
            "top_predictions": rec.get("top_predictions") or [], "has_gradcam": bool(rec.get("gradcam_path"))}


@router.get("/scans/{scan_id}/image")
def scan_image(scan_id: str, kind: str = Query(default="photo", pattern="^(photo|thumb|gradcam)$"),
               farmer: Farmer = Depends(require_registered), db: Session = Depends(get_db)):
    s = _owned_scan(db, scan_id, farmer)
    rel = (s.recommendations or {}).get("gradcam_path") if kind == "gradcam" else s.image_path
    if not rel:
        raise HTTPException(status_code=404, detail="Image not available")
    path = uploads.resolve(rel)
    if kind == "thumb":
        img = ml.prepare(Image.open(path))
        img.thumbnail((240, 240))
        buf = io.BytesIO()
        img.save(buf, format="JPEG", quality=80)
        return Response(content=buf.getvalue(), media_type="image/jpeg", headers={"Cache-Control": "private, max-age=3600"})
    return FileResponse(path, headers={"Cache-Control": "private, max-age=3600"})
