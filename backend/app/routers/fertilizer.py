from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.data.crop_calendar import UI_GROWTH_STAGES
from app.data.fertilizer_rules import CROP_NPK
from app.database import get_db
from app.models import Farmer
from app.routers.soil import latest_values
from app.security import allow_guest
from app.services import soil

router = APIRouter(prefix="/fertilizer", tags=["fertilizer"])


class PlanRequest(BaseModel):
    crop: str
    growth_stage: str | None = None
    values: dict | None = None  # soil values; if omitted, the latest saved report is used (when logged in)
    land_id: str | None = None


@router.get("/crops", dependencies=[Depends(allow_guest)])
def supported_crops():
    return {"crops": sorted(CROP_NPK), "growth_stages": UI_GROWTH_STAGES}


@router.post("/plan")
def plan(data: PlanRequest, farmer: Farmer | None = Depends(allow_guest), db: Session = Depends(get_db)):
    if data.growth_stage and data.growth_stage not in UI_GROWTH_STAGES:
        raise HTTPException(status_code=422, detail=f"growth_stage must be one of {UI_GROWTH_STAGES}")
    values = data.values
    values_source = "entered"
    if not values and farmer:
        values = latest_values(db, farmer.farmer_id, data.land_id)
        values_source = "latest saved soil report" if values else "none"
    if not values:
        values, values_source = {}, "none"
    result = soil.fertilizer_plan(data.crop, values, data.growth_stage)
    if not result["crop_supported"]:
        raise HTTPException(status_code=422, detail=f"No fertilizer reference data for '{data.crop}'. Supported crops: {', '.join(sorted(CROP_NPK))}")
    result["values_source"] = values_source
    return result
