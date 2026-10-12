from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Farmer, SoilReport
from app.security import allow_guest, allow_guest_upload, get_owned_land, require_registered
from app.services import soil, soil_extract, uploads

router = APIRouter(prefix="/soil", tags=["soil"])

REPORT_TYPES = {"application/pdf", "image/jpeg", "image/jpg", "image/png", "image/webp"}


class SoilValues(BaseModel):
    values: dict


class SoilReportCreate(BaseModel):
    land_id: str | None = None
    source: str = "manual"  # manual | pdf-text | image-ocr
    file_path: str | None = None  # token returned by /soil/extract
    values: dict


def report_payload(r: SoilReport) -> dict:
    return {
        "report_id": r.report_id, "land_id": r.land_id, "source": r.source, "values": r.values or {},
        "created_at": r.created_at.isoformat(), "has_file": bool(r.file_path),
    }


@router.post("/extract")
async def extract_report(file: UploadFile = File(...), farmer: Farmer | None = Depends(allow_guest_upload)):
    """Guests: the file is read in memory only and never written to disk (one-time use).
    Logged-in users: the file is kept so it can be attached to a saved report or a verification request."""
    data = await uploads.read_upload(file, REPORT_TYPES)
    try:
        result = soil_extract.extract(data, file.content_type, file.filename or "")
    except soil_extract.ExtractionError as e:
        raise HTTPException(status_code=422, detail=str(e))
    if farmer is None:
        result["file_path"] = None
        result["stored"] = False
        result["storage_note"] = "Guest mode: the report was read once and discarded. Nothing was stored on the server."
    else:
        result["file_path"] = uploads.save_bytes(data, file.content_type, f"soil/{farmer.farmer_id}")
        result["stored"] = True
    return result


@router.post("/analyze", dependencies=[Depends(allow_guest)])
def analyze(data: SoilValues):
    return soil.analyze(data.values)


@router.post("/reports")
def save_report(data: SoilReportCreate, farmer: Farmer = Depends(require_registered), db: Session = Depends(get_db)):
    if data.land_id:
        get_owned_land(db, data.land_id, farmer)
    if data.file_path and not uploads.is_owned(data.file_path, f"soil/{farmer.farmer_id}"):
        raise HTTPException(status_code=400, detail="Invalid file reference")
    values, problems = soil.validate_values(data.values)
    if problems:
        raise HTTPException(status_code=422, detail="; ".join(problems))
    if not values:
        raise HTTPException(status_code=422, detail="Enter at least one soil test value")
    source = data.source if data.source in ("manual", "pdf-text", "image-ocr") else "manual"
    report = SoilReport(farmer_id=farmer.farmer_id, land_id=data.land_id, source=source, file_path=data.file_path, values=values)
    db.add(report)
    db.commit()
    db.refresh(report)
    return {"report": report_payload(report), "analysis": soil.analyze(values)}


@router.get("/reports")
def list_reports(land_id: str | None = None, farmer: Farmer = Depends(require_registered), db: Session = Depends(get_db)):
    q = db.query(SoilReport).filter(SoilReport.farmer_id == farmer.farmer_id)
    if land_id:
        q = q.filter(SoilReport.land_id == land_id)
    return {"reports": [report_payload(r) for r in q.order_by(SoilReport.created_at.desc()).all()]}


def latest_values(db: Session, farmer_id: str, land_id: str | None) -> dict | None:
    q = db.query(SoilReport).filter(SoilReport.farmer_id == farmer_id)
    if land_id:
        q = q.filter(SoilReport.land_id == land_id)
    r = q.order_by(SoilReport.created_at.desc()).first()
    return r.values if r else None
