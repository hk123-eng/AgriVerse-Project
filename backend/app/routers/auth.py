import re

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, field_validator
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import ACCOUNT_TYPES, Farmer
from app.security import allow_guest, create_access_token, hash_password, require_registered, verify_password

router = APIRouter(prefix="/auth", tags=["auth"])

SUPPORTED_LANGUAGES = {"en", "hi", "mr", "ta", "te", "kn", "bn", "gu", "pa"}


class RegisterRequest(BaseModel):
    name: str
    username: str
    password: str
    phone: str
    state: str | None = None
    district: str | None = None
    language: str | None = "en"
    account_type: str = "farmer"  # farmer | home_grower

    @field_validator("account_type")
    @classmethod
    def _account_type(cls, v: str) -> str:
        if v not in ACCOUNT_TYPES:
            raise ValueError("account_type must be 'farmer' or 'home_grower'")
        return v

    @field_validator("name")
    @classmethod
    def _name(cls, v: str) -> str:
        v = v.strip()
        if not 2 <= len(v) <= 80:
            raise ValueError("Name must be 2-80 characters")
        return v

    @field_validator("username")
    @classmethod
    def _username(cls, v: str) -> str:
        v = v.strip().lower()
        if not re.fullmatch(r"[a-z0-9_]{4,30}", v):
            raise ValueError("Username must be 4-30 characters: lowercase letters, numbers, underscores")
        return v

    @field_validator("password")
    @classmethod
    def _password(cls, v: str) -> str:
        if len(v) < 8 or len(v) > 72:
            raise ValueError("Password must be 8-72 characters")
        if not re.search(r"[A-Za-z]", v) or not re.search(r"\d", v):
            raise ValueError("Password must contain at least one letter and one number")
        return v

    @field_validator("phone")
    @classmethod
    def _phone(cls, v: str) -> str:
        v = v.strip()
        if not re.fullmatch(r"[6-9]\d{9}", v):
            raise ValueError("Phone must be a valid 10-digit Indian mobile number")
        return v

    @field_validator("language")
    @classmethod
    def _language(cls, v: str | None) -> str:
        return v if v in SUPPORTED_LANGUAGES else "en"


class LoginRequest(BaseModel):
    username: str  # username OR phone
    password: str


def profile_payload(farmer: Farmer) -> dict:
    return {
        "farmer_id": farmer.farmer_id,
        "name": farmer.name,
        "phone": farmer.phone,
        "username": farmer.username,
        "state": farmer.state,
        "district": farmer.district,
        "language": farmer.language,
        "role": farmer.role,
        "account_type": farmer.account_type,
        "verification_status": farmer.verification_status,
        "is_verified_farmer": farmer.is_verified_farmer,
    }


@router.post("/register", dependencies=[Depends(allow_guest)])
def register(data: RegisterRequest, db: Session = Depends(get_db)):
    if db.query(Farmer).filter(or_(Farmer.username == data.username, Farmer.phone == data.phone)).first():
        raise HTTPException(status_code=400, detail="Username or phone already registered")

    farmer = Farmer(
        name=data.name,
        username=data.username,
        password_hash=hash_password(data.password),
        phone=data.phone,
        state=(data.state or "").strip() or None,
        district=(data.district or "").strip() or None,
        language=data.language,
        role="farmer",  # never settable by the client
        account_type=data.account_type,
        verification_status="unverified",  # only an officer review can change this
    )
    db.add(farmer)
    db.commit()
    db.refresh(farmer)

    token = create_access_token(farmer.farmer_id, farmer.role)
    return {"access_token": token, "token_type": "bearer", "user": profile_payload(farmer)}


@router.post("/login", dependencies=[Depends(allow_guest)])  # anonymous: per-IP rate limited
def login(data: LoginRequest, db: Session = Depends(get_db)):
    key = data.username.strip().lower()
    farmer = db.query(Farmer).filter(or_(Farmer.username == key, Farmer.phone == key)).first()

    if not farmer or not verify_password(data.password, farmer.password_hash):
        raise HTTPException(status_code=401, detail="Invalid username/phone or password")

    token = create_access_token(farmer.farmer_id, farmer.role)
    return {"access_token": token, "token_type": "bearer", "user": profile_payload(farmer)}


@router.get("/me")
def me(farmer: Farmer = Depends(require_registered)):
    return profile_payload(farmer)
