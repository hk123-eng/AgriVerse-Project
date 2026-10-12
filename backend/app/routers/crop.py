from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.data import crop_knowledge as ck
from app.security import allow_guest
from app.services import crop_planning

# Guest-allowed: basic crop suggestions work without an account.
router = APIRouter(prefix="/crop", tags=["crop"], dependencies=[Depends(allow_guest)])

SEASON_PATTERN = "^(kharif|rabi|zaid)$"
WATER_PATTERN = "^(rainfed|limited|moderate|assured)$"


class CropRequest(BaseModel):
    # All inputs are required - the API never substitutes defaults for missing values.
    nitrogen: float = Field(ge=0, le=1000)
    phosphorus: float = Field(ge=0, le=1000)
    potassium: float = Field(ge=0, le=1000)
    temperature: float = Field(ge=-10, le=55)
    humidity: float = Field(ge=0, le=100)
    ph: float = Field(ge=3, le=11)
    rainfall: float = Field(ge=0, le=5000)
    season: str | None = Field(default=None, pattern=SEASON_PATTERN)
    water_availability: str | None = Field(default=None, pattern=WATER_PATTERN)


class RotationRequest(BaseModel):
    previous_crop: str
    next_season: str | None = Field(default=None, pattern=SEASON_PATTERN)
    water_availability: str | None = Field(default=None, pattern=WATER_PATTERN)


@router.post("/recommend")
def recommend_crop(data: CropRequest):
    inputs = {"N": data.nitrogen, "P": data.phosphorus, "K": data.potassium, "temperature": data.temperature,
              "humidity": data.humidity, "ph": data.ph, "rainfall": data.rainfall}
    return crop_planning.recommend(inputs, data.season, data.water_availability)


@router.post("/rotation")
def crop_rotation(data: RotationRequest):
    try:
        return crop_planning.rotation_plan(data.previous_crop, data.next_season, data.water_availability)
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))


@router.get("/season-plan")
def season_plan(season: str | None = None, water_availability: str | None = None, soil_type: str | None = None):
    if season and season not in ck.SEASON_INFO:
        raise HTTPException(status_code=422, detail="season must be kharif, rabi or zaid")
    if water_availability and water_availability not in ck.WATER_AVAILABILITY_MAX:
        raise HTTPException(status_code=422, detail="water_availability must be rainfed, limited, moderate or assured")
    return crop_planning.season_plan(season, water_availability, soil_type)


@router.get("/reference")
def reference():
    return {"crops": {k: {**v, "water_mm": list(v["water_mm"]), "yield_t_ha": list(v["yield_t_ha"]), "price_q": list(v["price_q"])}
                      for k, v in ck.CROPS.items()},
            "seasons": ck.SEASON_INFO, "basis": ck.__doc__.strip()}
