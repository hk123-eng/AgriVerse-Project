"""Equipment rental, input order requests and storage tracking (Phase F - minimal but real)."""
from datetime import date, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field, field_validator
from sqlalchemy.orm import Session

from app.data.inputs_catalog import CATALOG, CATALOG_BY_ID, SHELF_LIFE_BASIS, SHELF_LIFE_DAYS
from app.database import get_db
from app.models import Equipment, EquipmentBooking, Farmer, InputOrder, StorageLot
from app.security import require_verified_farmer

router = APIRouter(tags=["marketplace"])

EQUIPMENT_CATEGORIES = {"tractor", "harvester", "sprayer", "tiller", "pump", "seed_drill", "other"}
STORAGE_TYPES = {"ambient", "cold", "warehouse", "silo"}


def _iso(v: str) -> str:
    date.fromisoformat(v)
    return v


# ---------------------------------------------------------------- equipment

class EquipmentCreate(BaseModel):
    name: str = Field(min_length=2, max_length=80)
    category: str
    description: str | None = Field(default=None, max_length=1000)
    rate_per_day: float = Field(gt=0, le=1_000_000)

    @field_validator("category")
    @classmethod
    def _cat(cls, v):
        if v not in EQUIPMENT_CATEGORIES:
            raise ValueError(f"category must be one of {sorted(EQUIPMENT_CATEGORIES)}")
        return v


class BookingCreate(BaseModel):
    start_date: str
    end_date: str
    message: str | None = Field(default=None, max_length=500)

    @field_validator("start_date", "end_date")
    @classmethod
    def _dates(cls, v):
        return _iso(v)


class BookingDecision(BaseModel):
    status: str = Field(pattern="^(accepted|declined|cancelled)$")


def _equipment(e: Equipment, owner: Farmer | None, me: Farmer) -> dict:
    return {
        "equipment_id": e.equipment_id, "name": e.name, "category": e.category, "description": e.description,
        "rate_per_day": e.rate_per_day, "district": e.district, "available": bool(e.available),
        "owner_name": owner.name if owner else None, "is_mine": e.owner_id == me.farmer_id,
    }


def _booking(b: EquipmentBooking, db: Session) -> dict:
    e = db.query(Equipment).filter(Equipment.equipment_id == b.equipment_id).first()
    requester = db.query(Farmer).filter(Farmer.farmer_id == b.requester_id).first()
    return {
        "booking_id": b.booking_id, "equipment_id": b.equipment_id, "equipment_name": e.name if e else None,
        "start_date": b.start_date, "end_date": b.end_date, "message": b.message, "status": b.status,
        "requester_name": requester.name if requester else None,
        # phone shared only after the owner accepts
        "requester_phone": requester.phone if requester and b.status == "accepted" else None,
        "created_at": b.created_at.isoformat(),
    }


@router.get("/equipment")
def list_equipment(district: str | None = Query(default=None), farmer: Farmer = Depends(require_verified_farmer), db: Session = Depends(get_db)):
    q = db.query(Equipment)
    district = district or farmer.district
    if district:
        q = q.filter(Equipment.district == district)
    items = q.order_by(Equipment.created_at.desc()).all()
    owners = {f.farmer_id: f for f in db.query(Farmer).filter(Farmer.farmer_id.in_([i.owner_id for i in items])).all()} if items else {}
    return {"district": district, "equipment": [_equipment(e, owners.get(e.owner_id), farmer) for e in items]}


@router.post("/equipment")
def create_equipment(data: EquipmentCreate, farmer: Farmer = Depends(require_verified_farmer), db: Session = Depends(get_db)):
    e = Equipment(owner_id=farmer.farmer_id, name=data.name.strip(), category=data.category,
                  description=(data.description or "").strip() or None, rate_per_day=data.rate_per_day, district=farmer.district)
    db.add(e)
    db.commit()
    db.refresh(e)
    return _equipment(e, farmer, farmer)


@router.post("/equipment/{equipment_id}/book")
def book_equipment(equipment_id: str, data: BookingCreate, farmer: Farmer = Depends(require_verified_farmer), db: Session = Depends(get_db)):
    e = db.query(Equipment).filter(Equipment.equipment_id == equipment_id).first()
    if e is None:
        raise HTTPException(status_code=404, detail="Equipment not found")
    if e.owner_id == farmer.farmer_id:
        raise HTTPException(status_code=400, detail="You cannot book your own equipment")
    start, end = date.fromisoformat(data.start_date), date.fromisoformat(data.end_date)
    if start < date.today() or end < start:
        raise HTTPException(status_code=422, detail="Choose a start date from today and an end date on or after it")
    overlap = db.query(EquipmentBooking).filter(
        EquipmentBooking.equipment_id == equipment_id, EquipmentBooking.status == "accepted",
        EquipmentBooking.start_date <= data.end_date, EquipmentBooking.end_date >= data.start_date).first()
    if overlap:
        raise HTTPException(status_code=409, detail="Already booked for part of those dates")
    b = EquipmentBooking(equipment_id=equipment_id, requester_id=farmer.farmer_id, start_date=data.start_date,
                         end_date=data.end_date, message=(data.message or "").strip() or None)
    db.add(b)
    db.commit()
    db.refresh(b)
    return _booking(b, db)


@router.get("/equipment/bookings")
def my_bookings(farmer: Farmer = Depends(require_verified_farmer), db: Session = Depends(get_db)):
    mine = db.query(EquipmentBooking).filter(EquipmentBooking.requester_id == farmer.farmer_id).order_by(EquipmentBooking.created_at.desc()).all()
    my_eq = [e.equipment_id for e in db.query(Equipment).filter(Equipment.owner_id == farmer.farmer_id).all()]
    incoming = db.query(EquipmentBooking).filter(EquipmentBooking.equipment_id.in_(my_eq)).order_by(EquipmentBooking.created_at.desc()).all() if my_eq else []
    return {"requested": [_booking(b, db) for b in mine], "incoming": [_booking(b, db) for b in incoming]}


@router.put("/equipment/bookings/{booking_id}")
def decide_booking(booking_id: str, data: BookingDecision, farmer: Farmer = Depends(require_verified_farmer), db: Session = Depends(get_db)):
    b = db.query(EquipmentBooking).filter(EquipmentBooking.booking_id == booking_id).first()
    if b is None:
        raise HTTPException(status_code=404, detail="Booking not found")
    e = db.query(Equipment).filter(Equipment.equipment_id == b.equipment_id).first()
    is_owner = e is not None and e.owner_id == farmer.farmer_id
    is_requester = b.requester_id == farmer.farmer_id
    if data.status in ("accepted", "declined") and not is_owner:
        raise HTTPException(status_code=404, detail="Booking not found")
    if data.status == "cancelled" and not is_requester:
        raise HTTPException(status_code=404, detail="Booking not found")
    if b.status != "requested":
        raise HTTPException(status_code=409, detail=f"Booking is already {b.status}")
    b.status = data.status
    db.commit()
    db.refresh(b)
    return _booking(b, db)


# ---------------------------------------------------------------- inputs

class OrderItem(BaseModel):
    product_id: str
    quantity: float = Field(gt=0, le=10000)


class OrderCreate(BaseModel):
    items: list[OrderItem] = Field(min_length=1, max_length=20)
    note: str | None = Field(default=None, max_length=500)


@router.get("/inputs/catalog", dependencies=[Depends(require_verified_farmer)])
def input_catalog():
    return {"products": CATALOG, "sample_data": True,
            "note": "SAMPLE catalogue of generic input categories. No brands, no prices and no payment - an order is a request that a dealer would confirm."}


@router.post("/inputs/orders")
def create_order(data: OrderCreate, farmer: Farmer = Depends(require_verified_farmer), db: Session = Depends(get_db)):
    items = []
    for it in data.items:
        p = CATALOG_BY_ID.get(it.product_id)
        if p is None:
            raise HTTPException(status_code=422, detail=f"Unknown product '{it.product_id}'")
        items.append({"product_id": p["product_id"], "name": p["name"], "quantity": it.quantity, "unit": p["unit"]})
    o = InputOrder(farmer_id=farmer.farmer_id, items=items, note=(data.note or "").strip() or None)
    db.add(o)
    db.commit()
    db.refresh(o)
    return _order(o)


def _order(o: InputOrder) -> dict:
    return {"order_id": o.order_id, "items": o.items, "status": o.status, "note": o.note, "created_at": o.created_at.isoformat(),
            "payment": "none - this is an order request only"}


@router.get("/inputs/orders")
def my_orders(farmer: Farmer = Depends(require_verified_farmer), db: Session = Depends(get_db)):
    return {"orders": [_order(o) for o in db.query(InputOrder).filter(InputOrder.farmer_id == farmer.farmer_id).order_by(InputOrder.created_at.desc()).all()]}


@router.post("/inputs/orders/{order_id}/cancel")
def cancel_order(order_id: str, farmer: Farmer = Depends(require_verified_farmer), db: Session = Depends(get_db)):
    o = db.query(InputOrder).filter(InputOrder.order_id == order_id, InputOrder.farmer_id == farmer.farmer_id).first()
    if o is None:
        raise HTTPException(status_code=404, detail="Order not found")
    o.status = "cancelled"
    db.commit()
    db.refresh(o)
    return _order(o)


# ---------------------------------------------------------------- storage

class LotCreate(BaseModel):
    crop: str = Field(min_length=2, max_length=40)
    quantity_kg: float = Field(gt=0, le=10_000_000)
    location: str = Field(min_length=2, max_length=120)
    storage_type: str = "ambient"
    stored_on: str
    note: str | None = Field(default=None, max_length=500)

    @field_validator("storage_type")
    @classmethod
    def _st(cls, v):
        if v not in STORAGE_TYPES:
            raise ValueError(f"storage_type must be one of {sorted(STORAGE_TYPES)}")
        return v

    @field_validator("stored_on")
    @classmethod
    def _d(cls, v):
        if date.fromisoformat(v) > date.today():
            raise ValueError("Storage date cannot be in the future")
        return v


class LotUpdate(BaseModel):
    quantity_kg: float = Field(ge=0, le=10_000_000)


def lot_payload(lot: StorageLot, today: date | None = None) -> dict:
    today = today or date.today()
    crop = lot.crop.strip().lower()
    life = SHELF_LIFE_DAYS.get(crop, {}).get(lot.storage_type)
    stored = date.fromisoformat(lot.stored_on)
    alerts = []
    expected_until = None
    days_left = None
    if life is not None:
        expected = stored + timedelta(days=life)
        expected_until = expected.isoformat()
        days_left = (expected - today).days
        if days_left < 0:
            alerts.append({"level": "severe", "text": f"Past the expected safe storage life ({life} days). Inspect now and sell or use."})
        elif days_left <= 14:
            alerts.append({"level": "warning", "text": f"Expected safe storage life ends in {days_left} days. Plan to sell or use."})
    else:
        alerts.append({"level": "info", "text": "No shelf-life reference for this crop and storage type."})
    if (today - stored).days >= 30 and lot.storage_type != "cold":
        alerts.append({"level": "info", "text": "Inspect monthly for insects, moisture and mould."})
    return {
        "lot_id": lot.lot_id, "crop": lot.crop, "quantity_kg": lot.quantity_kg, "location": lot.location,
        "storage_type": lot.storage_type, "stored_on": lot.stored_on, "note": lot.note,
        "expected_shelf_life_days": life, "expected_until": expected_until, "days_left": days_left, "alerts": alerts,
        "shelf_life_basis": SHELF_LIFE_BASIS,
    }


@router.get("/storage/lots")
def list_lots(farmer: Farmer = Depends(require_verified_farmer), db: Session = Depends(get_db)):
    lots = db.query(StorageLot).filter(StorageLot.farmer_id == farmer.farmer_id).order_by(StorageLot.stored_on).all()
    payloads = [lot_payload(l) for l in lots]
    return {"lots": payloads, "total_kg": round(sum(l.quantity_kg for l in lots), 1),
            "alert_count": sum(1 for p in payloads for a in p["alerts"] if a["level"] in ("warning", "severe"))}


@router.post("/storage/lots")
def create_lot(data: LotCreate, farmer: Farmer = Depends(require_verified_farmer), db: Session = Depends(get_db)):
    lot = StorageLot(farmer_id=farmer.farmer_id, crop=data.crop.strip().lower(), quantity_kg=data.quantity_kg,
                     location=data.location.strip(), storage_type=data.storage_type, stored_on=data.stored_on,
                     note=(data.note or "").strip() or None)
    db.add(lot)
    db.commit()
    db.refresh(lot)
    return lot_payload(lot)


def _owned_lot(db, lot_id, farmer):
    lot = db.query(StorageLot).filter(StorageLot.lot_id == lot_id, StorageLot.farmer_id == farmer.farmer_id).first()
    if lot is None:
        raise HTTPException(status_code=404, detail="Storage lot not found")
    return lot


@router.put("/storage/lots/{lot_id}")
def update_lot(lot_id: str, data: LotUpdate, farmer: Farmer = Depends(require_verified_farmer), db: Session = Depends(get_db)):
    lot = _owned_lot(db, lot_id, farmer)
    lot.quantity_kg = data.quantity_kg
    db.commit()
    db.refresh(lot)
    return lot_payload(lot)


@router.delete("/storage/lots/{lot_id}")
def delete_lot(lot_id: str, farmer: Farmer = Depends(require_verified_farmer), db: Session = Depends(get_db)):
    lot = _owned_lot(db, lot_id, farmer)
    db.delete(lot)
    db.commit()
    return {"deleted": lot_id}
