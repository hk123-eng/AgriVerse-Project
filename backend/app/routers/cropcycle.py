from datetime import date, datetime

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, field_validator
from sqlalchemy.orm import Session

from app.data.crop_calendar import CROP_DURATION_DAYS, growth_stage_for
from app.database import get_db
from app.models import CropCycle, Farmer, Land
from app.security import get_owned_land, require_verified_farmer

router = APIRouter(prefix="/cropcycle", tags=["cropcycle"])

SEASONS = {"kharif", "rabi", "zaid"}
ACTIVITY_TYPES = {"irrigation", "fertilizer", "pesticide", "weeding", "harvest", "other"}


class CropCycleRequest(BaseModel):
    land_id: str
    crop: str
    season: str
    sowing_date: str

    @field_validator("season")
    @classmethod
    def _season(cls, v: str) -> str:
        v = v.lower()
        if v not in SEASONS:
            raise ValueError("season must be kharif, rabi or zaid")
        return v

    @field_validator("sowing_date")
    @classmethod
    def _date(cls, v: str) -> str:
        d = date.fromisoformat(v)
        if d > date.today():
            raise ValueError("Sowing date cannot be in the future")
        return v

    @field_validator("crop")
    @classmethod
    def _crop(cls, v: str) -> str:
        v = v.strip().lower()
        if not v:
            raise ValueError("crop is required")
        return v


class ActivityRequest(BaseModel):
    activity_type: str
    description: str = ""

    @field_validator("activity_type")
    @classmethod
    def _type(cls, v: str) -> str:
        if v not in ACTIVITY_TYPES:
            raise ValueError(f"activity_type must be one of {sorted(ACTIVITY_TYPES)}")
        return v


def cycle_payload(cycle: CropCycle) -> dict:
    days = (date.today() - date.fromisoformat(cycle.sowing_date)).days
    duration = CROP_DURATION_DAYS.get(cycle.crop)
    return {
        "cycle_id": cycle.cycle_id,
        "land_id": cycle.land_id,
        "crop": cycle.crop,
        "season": cycle.season,
        "sowing_date": cycle.sowing_date,
        "status": cycle.status,
        "days_since_sowing": days,
        "typical_duration_days": duration,
        "growth_stage": growth_stage_for(cycle.crop, days),
        "growth_stage_basis": "estimated from days since sowing and a typical crop duration; actual stage depends on variety and weather",
        "activities": cycle.activities or [],
    }


def _owned_cycle(db: Session, cycle_id: str, farmer: Farmer) -> CropCycle:
    cycle = db.query(CropCycle).filter(CropCycle.cycle_id == cycle_id).first()
    if cycle is None:
        raise HTTPException(status_code=404, detail="Crop cycle not found")
    land = db.query(Land).filter(Land.land_id == cycle.land_id).first()
    if land is None or land.farmer_id != farmer.farmer_id:
        raise HTTPException(status_code=404, detail="Crop cycle not found")
    return cycle


@router.post("/start")
def start_cycle(data: CropCycleRequest, farmer: Farmer = Depends(require_verified_farmer), db: Session = Depends(get_db)):
    land = get_owned_land(db, data.land_id, farmer)
    cycle = CropCycle(land_id=land.land_id, crop=data.crop, season=data.season, sowing_date=data.sowing_date, activities=[])
    db.add(cycle)

    history = list(land.crop_history or [])
    history.append({"crop": data.crop, "season": data.season, "sowing_date": data.sowing_date})
    land.crop_history = history

    db.commit()
    db.refresh(cycle)
    return cycle_payload(cycle)


@router.get("/mine")
def my_cycles(farmer: Farmer = Depends(require_verified_farmer), db: Session = Depends(get_db)):
    land_ids = [l.land_id for l in db.query(Land).filter(Land.farmer_id == farmer.farmer_id).all()]
    if not land_ids:
        return {"cycles": []}
    cycles = db.query(CropCycle).filter(CropCycle.land_id.in_(land_ids)).order_by(CropCycle.created_at.desc()).all()
    return {"cycles": [cycle_payload(c) for c in cycles]}


@router.post("/{cycle_id}/activity")
def log_activity(cycle_id: str, data: ActivityRequest, farmer: Farmer = Depends(require_verified_farmer), db: Session = Depends(get_db)):
    cycle = _owned_cycle(db, cycle_id, farmer)
    activities = list(cycle.activities or [])
    activities.append({
        "type": data.activity_type,
        "description": data.description.strip()[:500],
        "at": datetime.utcnow().isoformat(timespec="seconds"),
    })
    cycle.activities = activities
    db.commit()
    db.refresh(cycle)
    return cycle_payload(cycle)


@router.post("/{cycle_id}/complete")
def complete_cycle(cycle_id: str, farmer: Farmer = Depends(require_verified_farmer), db: Session = Depends(get_db)):
    cycle = _owned_cycle(db, cycle_id, farmer)
    cycle.status = "completed"
    db.commit()
    db.refresh(cycle)
    return cycle_payload(cycle)
