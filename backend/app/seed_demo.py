"""
Create demo accounts for local development / demos (refuses to run unless APP_ENV=dev).

    python -m app.seed_demo

Passwords come from DEMO_FARMER_PASSWORD and DEMO_ADMIN_PASSWORD (see .env.example).
Creates: farmer 'demo_farmer' (district Pune) with one land, and officer 'demo_officer' for Pune.
demo_farmer starts UNVERIFIED: to try the verified-only features, upload a soil health card in Account
and approve it as demo_officer (Officer dashboard -> Farmer verification requests).
"""
import os
import sys

from app import config
from app.cli import create_admin
from app.database import Base, SessionLocal, engine
from app.models import Farmer, Land
from app.security import hash_password


def main() -> int:
    if not config.IS_DEV:
        print("Refusing to seed demo accounts outside APP_ENV=dev", file=sys.stderr)
        return 1
    farmer_pw = os.environ.get("DEMO_FARMER_PASSWORD")
    admin_pw = os.environ.get("DEMO_ADMIN_PASSWORD")
    if not farmer_pw or not admin_pw:
        print("Set DEMO_FARMER_PASSWORD and DEMO_ADMIN_PASSWORD (copy .env.example to backend/.env)", file=sys.stderr)
        return 1
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        farmer = db.query(Farmer).filter(Farmer.username == "demo_farmer").first()
        if farmer is None:
            farmer = Farmer(name="Demo Farmer", username="demo_farmer", phone="9000000101", state="Maharashtra",
                            district="Pune", language="en", password_hash=hash_password(farmer_pw))
            db.add(farmer)
            db.flush()
            db.add(Land(farmer_id=farmer.farmer_id, name="North field", location="Pune", area=2.5,
                        soil_type="black", irrigation_type="borewell", crop_history=[]))
        else:
            farmer.password_hash = hash_password(farmer_pw)
        db.commit()
    finally:
        db.close()
    create_admin("demo_officer", "Pune Agriculture Officer", "9000000102", "Pune", "Maharashtra", admin_pw)
    print("Demo accounts ready: demo_farmer (farmer, Pune) and demo_officer (officer, Pune).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
