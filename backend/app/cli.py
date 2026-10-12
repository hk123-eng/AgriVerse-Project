"""
Server-side admin management. Admin accounts can NOT be created through the API.

    python -m app.cli create-admin --username officer_pune --name "Pune Agriculture Officer" \
        --phone 9000000001 --district Pune --state Maharashtra

The password is read from the ADMIN_PASSWORD environment variable if set,
otherwise prompted for interactively (never passed on the command line).
"""
import argparse
import getpass
import os
import sys

from app.database import Base, SessionLocal, engine
from app.models import Farmer
from app.security import hash_password


def create_admin(username: str, name: str, phone: str, district: str, state: str | None, password: str) -> Farmer:
    if len(password) < 10:
        raise ValueError("Admin password must be at least 10 characters")
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        existing = db.query(Farmer).filter(Farmer.username == username.lower()).first()
        if existing:
            existing.role = "admin"
            existing.district = district
            existing.password_hash = hash_password(password)
            db.commit()
            return existing
        admin = Farmer(
            name=name, username=username.lower(), phone=phone, district=district, state=state,
            password_hash=hash_password(password), role="admin",
        )
        db.add(admin)
        db.commit()
        db.refresh(admin)
        return admin
    finally:
        db.close()


def main(argv=None):
    parser = argparse.ArgumentParser(prog="python -m app.cli")
    sub = parser.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("create-admin", help="Create or promote a district admin account")
    p.add_argument("--username", required=True)
    p.add_argument("--name", required=True)
    p.add_argument("--phone", required=True)
    p.add_argument("--district", required=True)
    p.add_argument("--state")
    args = parser.parse_args(argv)

    if args.cmd == "create-admin":
        password = os.environ.get("ADMIN_PASSWORD") or getpass.getpass("Admin password (min 10 chars): ")
        try:
            admin = create_admin(args.username, args.name, args.phone, args.district, args.state, password)
        except ValueError as e:
            print(f"Error: {e}", file=sys.stderr)
            return 1
        print(f"Admin '{admin.username}' ready for district '{admin.district}' (id {admin.farmer_id}).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
