from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, field_validator
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import PLOT_TYPES, Farmer, Land
from app.security import get_owned_land, require_officer, require_registered

router = APIRouter(prefix="/farmer", tags=["farmer"])

SOIL_TYPES = {"black", "red", "alluvial", "sandy", "loamy", "clay", "laterite"}
IRRIGATION_TYPES = {"rainfed", "canal", "borewell", "drip", "sprinkler"}


class LandRequest(BaseModel):
    name: str | None = None
    location: str | None = None
    latitude: float | None = None
    longitude: float | None = None
    area: float
    soil_type: str
    irrigation_type: str
    plot_type: str = "field"  # field | garden | pot

    @field_validator("plot_type")
    @classmethod
    def _plot(cls, v: str) -> str:
        if v not in PLOT_TYPES:
            raise ValueError(f"plot_type must be one of {list(PLOT_TYPES)}")
        return v

    @field_validator("area")
    @classmethod
    def _area(cls, v: float) -> float:
        if not 0 < v <= 10000:
            raise ValueError("Area must be between 0 and 10000 acres")
        return v

    @field_validator("soil_type")
    @classmethod
    def _soil(cls, v: str) -> str:
        if v not in SOIL_TYPES:
            raise ValueError(f"soil_type must be one of {sorted(SOIL_TYPES)}")
        return v

    @field_validator("irrigation_type")
    @classmethod
    def _irr(cls, v: str) -> str:
        if v not in IRRIGATION_TYPES:
            raise ValueError(f"irrigation_type must be one of {sorted(IRRIGATION_TYPES)}")
        return v


def land_payload(land: Land) -> dict:
    return {
        "land_id": land.land_id,
        "farmer_id": land.farmer_id,
        "name": land.name,
        "location": land.location,
        "latitude": land.latitude,
        "longitude": land.longitude,
        "area": land.area,
        "soil_type": land.soil_type,
        "irrigation_type": land.irrigation_type,
        "plot_type": land.plot_type or "field",
        "crop_history": land.crop_history or [],
    }


@router.post("/land/register")
def register_land(data: LandRequest, farmer: Farmer = Depends(require_registered), db: Session = Depends(get_db)):
    count = db.query(Land).filter(Land.farmer_id == farmer.farmer_id).count()
    land = Land(
        farmer_id=farmer.farmer_id,  # always the authenticated farmer, never from the body
        name=(data.name or "").strip() or f"Land {count + 1}",
        location=(data.location or "").strip() or None,
        latitude=data.latitude,
        longitude=data.longitude,
        area=data.area,
        soil_type=data.soil_type,
        irrigation_type=data.irrigation_type,
        plot_type=data.plot_type,
    )
    db.add(land)
    db.commit()
    db.refresh(land)
    return land_payload(land)


@router.get("/land/mine")
def my_lands(farmer: Farmer = Depends(require_registered), db: Session = Depends(get_db)):
    lands = db.query(Land).filter(Land.farmer_id == farmer.farmer_id).order_by(Land.created_at).all()
    return {"lands": [land_payload(l) for l in lands]}


@router.get("/land/farmer/{farmer_id}")
def list_lands(farmer_id: str, farmer: Farmer = Depends(require_registered), db: Session = Depends(get_db)):
    if farmer_id != farmer.farmer_id:
        raise HTTPException(status_code=403, detail="You can only view your own lands")
    return my_lands(farmer, db)


@router.put("/land/{land_id}")
def update_land(land_id: str, data: LandRequest, farmer: Farmer = Depends(require_registered), db: Session = Depends(get_db)):
    land = get_owned_land(db, land_id, farmer)
    land.name = (data.name or "").strip() or land.name
    land.location = (data.location or "").strip() or None
    land.latitude, land.longitude = data.latitude, data.longitude
    land.area, land.soil_type, land.irrigation_type = data.area, data.soil_type, data.irrigation_type
    land.plot_type = data.plot_type
    db.commit()
    db.refresh(land)
    return land_payload(land)


@router.delete("/land/{land_id}")
def delete_land(land_id: str, farmer: Farmer = Depends(require_registered), db: Session = Depends(get_db)):
    land = get_owned_land(db, land_id, farmer)
    db.delete(land)
    db.commit()
    return {"deleted": land_id}


@router.get("/all")
def list_farmers(admin: Farmer = Depends(require_officer), db: Session = Depends(get_db)):
    """Admin only, and only farmers in the admin's own district."""
    farmers = (
        db.query(Farmer)
        .filter(Farmer.district == admin.district, Farmer.role == "farmer")
        .order_by(Farmer.name)
        .all()
    )
    return [
        {
            "farmer_id": f.farmer_id,
            "name": f.name,
            "phone": f.phone,
            "district": f.district,
            "state": f.state,
            "account_type": f.account_type,
            "verification_status": f.verification_status,
            "lands": [land_payload(l) for l in f.lands],
        }
        for f in farmers
    ]
