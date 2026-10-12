"""
Shared Farm Context - one object per land (farmId = land_id) that every module
can read. It is ASSEMBLED from the relational tables (lands, crop cycles, soil
reports, plant scans) so there is a single source of truth; only the farmer's
current selection (crop + growth stage) is stored separately.

Owner-only: a farmer can read/write the context of their own lands only.
"""
from datetime import date

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import Column, JSON, String
from sqlalchemy.orm import Session

from app.data.crop_calendar import UI_GROWTH_STAGES, to_ui_stage
from app.database import Base, get_db
from app.models import CropCycle, Farmer, PlantScan, SoilReport
from app.routers.cropcycle import cycle_payload
from app.routers.disease import scan_summary
from app.routers.farmer import land_payload
from app.security import get_owned_land, require_registered
from app.services import soil

router = APIRouter(prefix="/farm-context", tags=["farm-context"])


class FarmContextRow(Base):
    __tablename__ = "farm_context"
    farm_id = Column(String, primary_key=True)
    context = Column(JSON, nullable=False)


class SelectionUpdate(BaseModel):
    selectedCrop: str | None = None
    growthStage: str | None = None


def build_context(db: Session, farmer: Farmer, land) -> dict:
    row = db.query(FarmContextRow).filter(FarmContextRow.farm_id == land.land_id).first()
    selection = (row.context if row else {}) or {}

    cycles = db.query(CropCycle).filter(CropCycle.land_id == land.land_id).order_by(CropCycle.created_at.desc()).all()
    active = [cycle_payload(c) for c in cycles if c.status == "active"]
    selected_crop = selection.get("selectedCrop") or (active[0]["crop"] if active else None)
    growth_stage = selection.get("growthStage") or (to_ui_stage(active[0]["growth_stage"]) if active else None)

    report = (db.query(SoilReport).filter(SoilReport.farmer_id == farmer.farmer_id, SoilReport.land_id == land.land_id)
              .order_by(SoilReport.created_at.desc()).first())
    soil_block = {}
    if report:
        analysis = soil.analyze(report.values)
        soil_block = {"reportId": report.report_id, "date": report.created_at.date().isoformat(), "source": report.source,
                      "values": report.values, "deficiencies": analysis["deficiencies"], "soilScore": analysis["soil_score"]}

    scans = (db.query(PlantScan).filter(PlantScan.farmer_id == farmer.farmer_id, PlantScan.farm_id == land.land_id)
             .order_by(PlantScan.timestamp.desc()).limit(20).all())
    history = [scan_summary(s) for s in scans]

    return {
        "farmId": land.land_id,
        "farmer": {"farmerId": farmer.farmer_id, "name": farmer.name},
        "land": land_payload(land),
        "location": {"state": farmer.state, "district": farmer.district, "place": land.location,
                     "latitude": land.latitude, "longitude": land.longitude},
        "crop": {"selectedCrop": selected_crop, "growthStage": growth_stage, "activeCycles": active},
        "soil": soil_block,
        "plantHealth": {"latestScan": history[0] if history else None, "history": history},
        "generatedAt": date.today().isoformat(),
    }


@router.get("/{farm_id}")
def get_farm_context(farm_id: str, farmer: Farmer = Depends(require_registered), db: Session = Depends(get_db)):
    land = get_owned_land(db, farm_id, farmer)
    return build_context(db, farmer, land)


@router.put("/{farm_id}/selection")
def update_selection(farm_id: str, data: SelectionUpdate, farmer: Farmer = Depends(require_registered), db: Session = Depends(get_db)):
    land = get_owned_land(db, farm_id, farmer)
    if data.growthStage and data.growthStage not in UI_GROWTH_STAGES:
        raise HTTPException(status_code=422, detail=f"growthStage must be one of {UI_GROWTH_STAGES}")
    row = db.query(FarmContextRow).filter(FarmContextRow.farm_id == land.land_id).first()
    value = {"selectedCrop": (data.selectedCrop or "").strip().lower() or None, "growthStage": data.growthStage}
    if row:
        row.context = value
    else:
        db.add(FarmContextRow(farm_id=land.land_id, context=value))
    db.commit()
    return build_context(db, farmer, land)
