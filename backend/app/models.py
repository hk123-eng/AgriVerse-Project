import uuid
from datetime import datetime
from sqlalchemy import Column, String, Float, DateTime, ForeignKey, Integer, JSON, Text
from sqlalchemy.orm import relationship
from app.database import Base


def short_id(prefix: str) -> str:
    return f"{prefix}{uuid.uuid4().hex[:8].upper()}"


ACCOUNT_TYPES = ("farmer", "home_grower")
VERIFICATION_STATUSES = ("unverified", "pending", "verified", "rejected")
PLOT_TYPES = ("field", "garden", "pot")


class Farmer(Base):
    """A user account. role is 'farmer' (default) or 'admin' (district agriculture officer).
    Admins can only be created server-side (see app/cli.py), never via /auth/register.

    account_type: 'farmer' (farms for a living) or 'home_grower' (garden / pots).
    verification_status: a farmer becomes 'verified' only after an officer of the same district
    reviews a submitted soil health card. It is NOT proof of land ownership."""
    __tablename__ = "farmers"

    farmer_id = Column(String, primary_key=True, default=lambda: short_id("F"))
    name = Column(String, nullable=False)
    username = Column(String, unique=True, index=True, nullable=False)
    password_hash = Column(String, nullable=False)
    phone = Column(String, unique=True, index=True, nullable=False)
    state = Column(String, nullable=True)
    district = Column(String, nullable=True, index=True)
    language = Column(String, default="en")
    role = Column(String, default="farmer", nullable=False)
    account_type = Column(String, default="farmer", nullable=False, server_default="farmer")
    verification_status = Column(String, default="unverified", nullable=False, server_default="unverified")
    created_at = Column(DateTime, default=datetime.utcnow)

    @property
    def is_verified_farmer(self) -> bool:
        return self.role == "farmer" and self.account_type == "farmer" and self.verification_status == "verified"

    lands = relationship("Land", back_populates="farmer", cascade="all, delete-orphan")
    complaints = relationship("Complaint", back_populates="farmer", cascade="all, delete-orphan")


class Land(Base):
    __tablename__ = "lands"

    land_id = Column(String, primary_key=True, default=lambda: short_id("L"))
    farmer_id = Column(String, ForeignKey("farmers.farmer_id"), nullable=False, index=True)
    name = Column(String, nullable=True)
    location = Column(String, nullable=True)  # free-text village/city, used for weather geocoding
    latitude = Column(Float, nullable=True)
    longitude = Column(Float, nullable=True)
    area = Column(Float, nullable=False)
    soil_type = Column(String, nullable=False)
    irrigation_type = Column(String, nullable=False)
    crop_history = Column(JSON, default=list)
    plot_type = Column(String, default="field", nullable=False, server_default="field")  # field | garden | pot
    created_at = Column(DateTime, default=datetime.utcnow)

    farmer = relationship("Farmer", back_populates="lands")


class CropCycle(Base):
    __tablename__ = "crop_cycles"

    cycle_id = Column(String, primary_key=True, default=lambda: short_id("C"))
    land_id = Column(String, ForeignKey("lands.land_id"), nullable=False, index=True)
    crop = Column(String, nullable=False)
    season = Column(String, nullable=False)
    sowing_date = Column(String, nullable=False)
    status = Column(String, default="active")
    activities = Column(JSON, default=list)
    created_at = Column(DateTime, default=datetime.utcnow)


class Complaint(Base):
    __tablename__ = "complaints"

    id = Column(String, primary_key=True, default=lambda: short_id("CMP"))
    farmer_id = Column(String, ForeignKey("farmers.farmer_id"), nullable=False)
    category = Column(String, nullable=False)
    subject = Column(String, nullable=False)
    description = Column(String, nullable=False)
    urgency = Column(String, default="low")
    status = Column(String, default="pending")  # pending | in-progress | resolved
    admin_response = Column(String, nullable=True)
    resolved_by = Column(String, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)

    farmer = relationship("Farmer", back_populates="complaints")


class PlantScan(Base):
    """One analyzed leaf image (Farm Context: plantHealth.history)."""
    __tablename__ = "plant_scans"

    scan_id = Column(String, primary_key=True, default=lambda: short_id("SCAN"))
    farmer_id = Column(String, ForeignKey("farmers.farmer_id"), index=True, nullable=True)
    farm_id = Column(String, index=True, nullable=True)  # land_id the scan belongs to (optional)
    crop = Column(String, nullable=True)
    growth_stage = Column(String, nullable=True)
    timestamp = Column(DateTime, default=datetime.utcnow)
    image_path = Column(String, nullable=True)  # relative to UPLOAD_DIR

    status = Column(String)  # healthy | diseased | inconclusive
    prediction_condition = Column(String)
    prediction_confidence = Column(Float)
    uncertainty_level = Column(String)

    severity_level = Column(String, nullable=True)
    affected_area_percent = Column(Float, nullable=True)

    health_score = Column(Integer, nullable=True)  # image-only score
    combined_health = Column(JSON, nullable=True)  # Plant Health Score with components
    model_version = Column(String, nullable=True)

    recommendations = Column(JSON, default=dict)


class SoilReport(Base):
    """Soil test values for a land - extracted from an uploaded report or entered manually."""
    __tablename__ = "soil_reports"

    report_id = Column(String, primary_key=True, default=lambda: short_id("SOIL"))
    farmer_id = Column(String, ForeignKey("farmers.farmer_id"), index=True, nullable=False)
    land_id = Column(String, ForeignKey("lands.land_id"), index=True, nullable=True)
    source = Column(String, default="manual")  # manual | pdf-text | image-ocr (values then confirmed by farmer)
    file_path = Column(String, nullable=True)
    values = Column(JSON, default=dict)  # {"ph": 6.8, "nitrogen": 240, ...} in canonical units
    created_at = Column(DateTime, default=datetime.utcnow)


class VerificationRequest(Base):
    """A farmer's soil health card submitted for review by an officer of the farmer's district.
    Approval means the card was submitted and reviewed - not proof of land ownership."""
    __tablename__ = "verification_requests"

    request_id = Column(String, primary_key=True, default=lambda: short_id("VR"))
    farmer_id = Column(String, ForeignKey("farmers.farmer_id"), index=True, nullable=False)
    soil_report_id = Column(String, ForeignKey("soil_reports.report_id"), nullable=True)
    file_path = Column(String, nullable=False)  # the uploaded card, relative to UPLOAD_DIR
    district = Column(String, index=True, nullable=True)  # farmer's district at submission time
    status = Column(String, default="pending", nullable=False)  # pending | verified | rejected
    officer_note = Column(Text, nullable=True)
    reviewed_by = Column(String, nullable=True)  # officer farmer_id
    reviewed_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)


class Equipment(Base):
    __tablename__ = "equipment"

    equipment_id = Column(String, primary_key=True, default=lambda: short_id("EQ"))
    owner_id = Column(String, ForeignKey("farmers.farmer_id"), index=True, nullable=False)
    name = Column(String, nullable=False)
    category = Column(String, nullable=False)  # tractor | harvester | sprayer | tiller | pump | other
    description = Column(Text, nullable=True)
    rate_per_day = Column(Float, nullable=False)
    district = Column(String, index=True, nullable=True)
    available = Column(Integer, default=1)
    created_at = Column(DateTime, default=datetime.utcnow)


class EquipmentBooking(Base):
    __tablename__ = "equipment_bookings"

    booking_id = Column(String, primary_key=True, default=lambda: short_id("BK"))
    equipment_id = Column(String, ForeignKey("equipment.equipment_id"), index=True, nullable=False)
    requester_id = Column(String, ForeignKey("farmers.farmer_id"), index=True, nullable=False)
    start_date = Column(String, nullable=False)
    end_date = Column(String, nullable=False)
    message = Column(Text, nullable=True)
    status = Column(String, default="requested")  # requested | accepted | declined | cancelled
    created_at = Column(DateTime, default=datetime.utcnow)


class InputOrder(Base):
    """Order *request* for farm inputs. No payment is taken; the request is a record only."""
    __tablename__ = "input_orders"

    order_id = Column(String, primary_key=True, default=lambda: short_id("ORD"))
    farmer_id = Column(String, ForeignKey("farmers.farmer_id"), index=True, nullable=False)
    items = Column(JSON, default=list)  # [{"product_id", "name", "quantity", "unit"}]
    status = Column(String, default="requested")  # requested | cancelled
    note = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)


class StorageLot(Base):
    __tablename__ = "storage_lots"

    lot_id = Column(String, primary_key=True, default=lambda: short_id("LOT"))
    farmer_id = Column(String, ForeignKey("farmers.farmer_id"), index=True, nullable=False)
    crop = Column(String, nullable=False)
    quantity_kg = Column(Float, nullable=False)
    location = Column(String, nullable=False)
    storage_type = Column(String, default="ambient")  # ambient | cold | warehouse | silo
    stored_on = Column(String, nullable=False)  # ISO date
    note = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
