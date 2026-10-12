"""
Farmer verification: a farmer submits a soil health card (read with the existing /soil/extract),
and an officer of the SAME district approves or rejects it.

What "verified" means: a soil health card was submitted and reviewed by a district officer.
It is NOT proof of land ownership or identity.
"""
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Farmer, SoilReport, VerificationRequest
from app.security import get_owned_land, require_admin_district, require_officer, require_registered
from app.services import soil, uploads

router = APIRouter(prefix="/verification", tags=["verification"])

MEANING = ("Verified means a soil health card was submitted and reviewed by your district agriculture officer. "
           "It is not proof of land ownership.")


class SubmitRequest(BaseModel):
    file_path: str  # token returned by /soil/extract for a logged-in user
    values: dict  # values the farmer checked/corrected after extraction
    source: str = "pdf-text"  # pdf-text | image-ocr | manual
    land_id: str | None = None


class Decision(BaseModel):
    decision: str = Field(pattern="^(approve|reject)$")
    note: str | None = Field(default=None, max_length=1000)


def request_payload(r: VerificationRequest, db: Session, include_farmer: bool = False) -> dict:
    report = db.query(SoilReport).filter(SoilReport.report_id == r.soil_report_id).first() if r.soil_report_id else None
    data = {
        "request_id": r.request_id, "status": r.status, "officer_note": r.officer_note,
        "submitted_at": r.created_at.isoformat(), "reviewed_at": r.reviewed_at.isoformat() if r.reviewed_at else None,
        "values": (report.values if report else {}) or {}, "source": report.source if report else None,
    }
    if include_farmer:  # officer view only
        f = db.query(Farmer).filter(Farmer.farmer_id == r.farmer_id).first()
        data["farmer"] = {"farmer_id": f.farmer_id, "name": f.name, "phone": f.phone, "district": f.district,
                          "state": f.state} if f else None
    return data


@router.get("/me")
def my_status(farmer: Farmer = Depends(require_registered), db: Session = Depends(get_db)):
    latest = (db.query(VerificationRequest).filter(VerificationRequest.farmer_id == farmer.farmer_id)
              .order_by(VerificationRequest.created_at.desc()).first())
    return {
        "account_type": farmer.account_type,
        "verification_status": farmer.verification_status,
        "can_submit": farmer.role == "farmer" and farmer.account_type == "farmer"
                      and farmer.verification_status in ("unverified", "rejected"),
        "latest_request": request_payload(latest, db) if latest else None,
        "meaning": MEANING,
    }


@router.post("/submit")
def submit(data: SubmitRequest, farmer: Farmer = Depends(require_registered), db: Session = Depends(get_db)):
    if farmer.role != "farmer" or farmer.account_type != "farmer":
        raise HTTPException(status_code=403, detail="Verification is only for farmer accounts.")
    if farmer.verification_status == "pending":
        raise HTTPException(status_code=409, detail="Your soil health card is already waiting for review.")
    if farmer.verification_status == "verified":
        raise HTTPException(status_code=409, detail="Your account is already verified.")
    if not farmer.district:
        raise HTTPException(status_code=422, detail="Add your district to your account first: an officer of your district reviews the card.")
    # The file must be one this user uploaded through /soil/extract.
    if not uploads.is_owned(data.file_path, f"soil/{farmer.farmer_id}"):
        raise HTTPException(status_code=400, detail="Invalid file reference")
    uploads.resolve(data.file_path)  # 404 if missing
    if data.land_id:
        get_owned_land(db, data.land_id, farmer)
    values, problems = soil.validate_values(data.values)
    if problems:
        raise HTTPException(status_code=422, detail="; ".join(problems))
    if not values:
        raise HTTPException(status_code=422, detail="Enter at least one value from your soil health card")

    source = data.source if data.source in ("manual", "pdf-text", "image-ocr") else "manual"
    report = SoilReport(farmer_id=farmer.farmer_id, land_id=data.land_id, source=source, file_path=data.file_path, values=values)
    db.add(report)
    db.flush()
    req = VerificationRequest(farmer_id=farmer.farmer_id, soil_report_id=report.report_id, file_path=data.file_path,
                              district=farmer.district, status="pending")
    db.add(req)
    farmer.verification_status = "pending"
    db.commit()
    db.refresh(req)
    return {"verification_status": "pending", "request": request_payload(req, db), "meaning": MEANING}


# ---------------------------------------------------------------- officer review (own district only)

def _district_request(db: Session, request_id: str, officer: Farmer) -> VerificationRequest:
    r = db.query(VerificationRequest).filter(VerificationRequest.request_id == request_id).first()
    if r is None:
        raise HTTPException(status_code=404, detail="Verification request not found")
    f = db.query(Farmer).filter(Farmer.farmer_id == r.farmer_id).first()
    require_admin_district(officer, (f.district if f else "") or "")
    return r


@router.get("/admin/requests")
def district_requests(status: str = Query(default="pending", pattern="^(pending|verified|rejected|all)$"),
                      officer: Farmer = Depends(require_officer), db: Session = Depends(get_db)):
    q = (db.query(VerificationRequest).join(Farmer, Farmer.farmer_id == VerificationRequest.farmer_id)
         .filter(func.lower(Farmer.district) == (officer.district or "").strip().lower()))
    if status != "all":
        q = q.filter(VerificationRequest.status == status)
    return {"requests": [request_payload(r, db, include_farmer=True) for r in q.order_by(VerificationRequest.created_at).all()],
            "meaning": MEANING}


@router.get("/admin/{request_id}/file")
def request_file(request_id: str, officer: Farmer = Depends(require_officer), db: Session = Depends(get_db)):
    r = _district_request(db, request_id, officer)
    return FileResponse(uploads.resolve(r.file_path), headers={"Cache-Control": "private, no-store"})


@router.put("/admin/{request_id}")
def decide(request_id: str, data: Decision, officer: Farmer = Depends(require_officer), db: Session = Depends(get_db)):
    r = _district_request(db, request_id, officer)
    if r.status != "pending":
        raise HTTPException(status_code=409, detail=f"This request was already {r.status}.")
    note = (data.note or "").strip() or None
    if data.decision == "reject" and not note:
        raise HTTPException(status_code=422, detail="Write a note telling the farmer why the card was not accepted")
    farmer = db.query(Farmer).filter(Farmer.farmer_id == r.farmer_id).first()
    r.status = "verified" if data.decision == "approve" else "rejected"
    r.officer_note = note
    r.reviewed_by = officer.farmer_id  # from the server-side account, not the client
    r.reviewed_at = datetime.utcnow()
    if farmer is not None:
        farmer.verification_status = r.status
    db.commit()
    db.refresh(r)
    return {"request": request_payload(r, db, include_farmer=True)}
