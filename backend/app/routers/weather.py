from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.data.crop_calendar import UI_GROWTH_STAGES
from app.database import get_db
from app.models import Farmer
from app.security import allow_guest, get_owned_land
from app.services import weather

router = APIRouter(prefix="/weather", tags=["weather"])


def resolve_location(db: Session, farmer: Farmer | None, land_id: str | None, city: str | None,
                     lat: float | None, lon: float | None) -> tuple[float, float, str, object]:
    land = None
    if land_id:
        if farmer is None:
            raise HTTPException(status_code=401, detail="Log in to use a saved land's location")
        land = get_owned_land(db, land_id, farmer)
        if land.latitude is not None and land.longitude is not None:
            return land.latitude, land.longitude, land.location or land.name, land
        city = city or land.location
    if lat is not None and lon is not None:
        return lat, lon, f"{round(lat, 3)}, {round(lon, 3)}", land
    if not city and farmer is not None:
        city = farmer.district
    if not city:
        raise HTTPException(status_code=422, detail="Choose a city, or a land with a location")
    try:
        place = weather.geocode(city)
    except LookupError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except weather.WeatherUnavailable:
        raise HTTPException(status_code=503, detail=UNAVAILABLE)
    return place["latitude"], place["longitude"], place["label"], land


UNAVAILABLE = "The weather service is not available right now. Please try again later."


@router.get("/report")
def report(
    city: str | None = Query(default=None, max_length=80),
    land_id: str | None = None,
    lat: float | None = Query(default=None, ge=-90, le=90),
    lon: float | None = Query(default=None, ge=-180, le=180),
    crop: str | None = None,
    stage: str | None = None,
    farmer: Farmer | None = Depends(allow_guest),
    db: Session = Depends(get_db),
):
    if stage and stage not in UI_GROWTH_STAGES:
        raise HTTPException(status_code=422, detail=f"stage must be one of {UI_GROWTH_STAGES}")
    la, lo, label, land = resolve_location(db, farmer, land_id, city, lat, lon)
    try:
        raw = weather.fetch_forecast(la, lo)
    except weather.WeatherUnavailable:
        raise HTTPException(status_code=503, detail=UNAVAILABLE)
    return weather.build_report(
        raw, label, crop=(crop or "").lower() or None, stage=stage,
        soil_type=getattr(land, "soil_type", None), irrigation_type=getattr(land, "irrigation_type", None),
    )
