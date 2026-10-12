from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.security import allow_guest
from app.services import crop_planning

router = APIRouter(prefix="/expense", tags=["expense"], dependencies=[Depends(allow_guest)])


class ExpenseRequest(BaseModel):
    crop: str
    area_acres: float = Field(gt=0, le=10000)
    season: str | None = None
    seed_cost: float = Field(default=0, ge=0)
    fertilizer_cost: float = Field(default=0, ge=0)
    pesticide_cost: float = Field(default=0, ge=0)
    labor_cost: float = Field(default=0, ge=0)
    irrigation_cost: float = Field(default=0, ge=0)
    machinery_cost: float = Field(default=0, ge=0)


@router.post("/estimate")
def estimate_profit(data: ExpenseRequest):
    costs = {k: getattr(data, k) for k in ("seed_cost", "fertilizer_cost", "pesticide_cost", "labor_cost", "irrigation_cost", "machinery_cost")}
    try:
        return crop_planning.yield_profit(data.crop, data.area_acres, costs)
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))
