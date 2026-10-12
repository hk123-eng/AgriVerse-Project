from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, field_validator
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Complaint, Farmer
from app.security import require_admin_district, require_officer, require_verified_farmer

router = APIRouter(prefix="/complaints", tags=["complaints"])

CATEGORIES = {"water", "seeds", "fertilizer", "pests", "market", "subsidy", "land", "equipment", "other"}
URGENCIES = {"low", "medium", "high"}
STATUSES = {"pending", "in-progress", "resolved"}


class ComplaintCreate(BaseModel):
    category: str
    subject: str
    description: str
    urgency: str = "low"

    @field_validator("category")
    @classmethod
    def _cat(cls, v: str) -> str:
        if v not in CATEGORIES:
            raise ValueError(f"category must be one of {sorted(CATEGORIES)}")
        return v

    @field_validator("urgency")
    @classmethod
    def _urg(cls, v: str) -> str:
        if v not in URGENCIES:
            raise ValueError("urgency must be low, medium or high")
        return v

    @field_validator("subject")
    @classmethod
    def _subj(cls, v: str) -> str:
        v = v.strip()
        if not 3 <= len(v) <= 150:
            raise ValueError("Subject must be 3-150 characters")
        return v

    @field_validator("description")
    @classmethod
    def _desc(cls, v: str) -> str:
        v = v.strip()
        if not 10 <= len(v) <= 3000:
            raise ValueError("Description must be 10-3000 characters")
        return v


class ComplaintStatusUpdate(BaseModel):
    status: str
    admin_response: str | None = None

    @field_validator("status")
    @classmethod
    def _status(cls, v: str) -> str:
        if v not in STATUSES:
            raise ValueError("status must be pending, in-progress or resolved")
        return v


def _payload(c: Complaint, include_contact: bool = False) -> dict:
    data = {
        "id": c.id,
        "category": c.category,
        "subject": c.subject,
        "description": c.description,
        "urgency": c.urgency,
        "status": c.status,
        "adminResponse": c.admin_response,
        "resolvedBy": c.resolved_by,
        "createdAt": c.created_at.isoformat(),
    }
    if include_contact:  # only for the district admin handling the complaint
        data.update({
            "farmerName": c.farmer.name if c.farmer else "Unknown",
            "farmerPhone": c.farmer.phone if c.farmer else "",
            "farmerDistrict": c.farmer.district if c.farmer else "",
        })
    return data


@router.post("/")
def create_complaint(data: ComplaintCreate, farmer: Farmer = Depends(require_verified_farmer), db: Session = Depends(get_db)):
    complaint = Complaint(
        farmer_id=farmer.farmer_id,
        category=data.category,
        subject=data.subject,
        description=data.description,
        urgency=data.urgency,
    )
    db.add(complaint)
    db.commit()
    db.refresh(complaint)
    return {"complaint": _payload(complaint)}


@router.get("/my")
def my_complaints(farmer: Farmer = Depends(require_verified_farmer), db: Session = Depends(get_db)):
    complaints = (
        db.query(Complaint).filter(Complaint.farmer_id == farmer.farmer_id).order_by(Complaint.created_at.desc()).all()
    )
    return [_payload(c) for c in complaints]


@router.get("/admin/stats/{district}")
def district_stats(district: str, admin: Farmer = Depends(require_officer), db: Session = Depends(get_db)):
    require_admin_district(admin, district)
    complaints = db.query(Complaint).join(Farmer).filter(Farmer.district == admin.district).all()
    farmers = db.query(Farmer).filter(Farmer.district == admin.district, Farmer.role == "farmer").all()
    return {
        "totalFarmers": len(farmers),
        "totalArea": round(sum(l.area for f in farmers for l in f.lands), 1),
        "pending": sum(1 for c in complaints if c.status == "pending"),
        "inProgress": sum(1 for c in complaints if c.status == "in-progress"),
        "resolved": sum(1 for c in complaints if c.status == "resolved"),
        "total": len(complaints),
    }


@router.get("/admin/district/{district}")
def district_complaints(
    district: str,
    status: str | None = Query(default=None),
    admin: Farmer = Depends(require_officer),
    db: Session = Depends(get_db),
):
    require_admin_district(admin, district)
    q = db.query(Complaint).join(Farmer).filter(Farmer.district == admin.district)
    if status and status != "all":
        q = q.filter(Complaint.status == status)
    return [_payload(c, include_contact=True) for c in q.order_by(Complaint.created_at.desc()).all()]


@router.put("/admin/{complaint_id}")
def update_complaint(
    complaint_id: str,
    data: ComplaintStatusUpdate,
    admin: Farmer = Depends(require_officer),
    db: Session = Depends(get_db),
):
    complaint = db.query(Complaint).filter(Complaint.id == complaint_id).first()
    if not complaint:
        raise HTTPException(status_code=404, detail="Complaint not found")
    require_admin_district(admin, complaint.farmer.district or "")

    if data.status == "resolved" and not (data.admin_response or "").strip():
        raise HTTPException(status_code=422, detail="A response is required to resolve a complaint")

    complaint.status = data.status
    if data.admin_response is not None:
        complaint.admin_response = data.admin_response.strip()[:3000]
    if data.status == "resolved":
        complaint.resolved_by = admin.name  # from the server-side account, not the client

    db.commit()
    db.refresh(complaint)
    return {"complaint": _payload(complaint, include_contact=True)}
