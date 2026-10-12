import threading
import time
from collections import deque
from datetime import datetime, timedelta
from typing import Optional

from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from jose import JWTError, jwt
import bcrypt
from sqlalchemy.orm import Session

from app import config
from app.config import JWT_SECRET, JWT_EXPIRE_MINUTES
from app.database import get_db
from app.models import Farmer, Land

ALGORITHM = "HS256"

bearer_scheme = HTTPBearer(auto_error=False)

# Using the `bcrypt` library directly (rather than passlib's CryptContext)
# to avoid a known passlib<->bcrypt>=4.1 version-detection incompatibility.


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode("utf-8")[:72], bcrypt.gensalt()).decode("utf-8")


def verify_password(plain: str, hashed: str) -> bool:
    return bcrypt.checkpw(plain.encode("utf-8")[:72], hashed.encode("utf-8"))


def create_access_token(farmer_id: str, role: str = "farmer") -> str:
    expire = datetime.utcnow() + timedelta(minutes=JWT_EXPIRE_MINUTES)
    payload = {"sub": farmer_id, "role": role, "exp": expire}
    return jwt.encode(payload, JWT_SECRET, algorithm=ALGORITHM)


def _farmer_from_credentials(credentials: Optional[HTTPAuthorizationCredentials], db: Session) -> Farmer:
    if credentials is None:
        raise HTTPException(status_code=401, detail="Not authenticated")
    try:
        payload = jwt.decode(credentials.credentials, JWT_SECRET, algorithms=[ALGORITHM])
        farmer_id = payload.get("sub")
        if farmer_id is None:
            raise HTTPException(status_code=401, detail="Invalid token")
    except JWTError:
        raise HTTPException(status_code=401, detail="Invalid or expired token")

    farmer = db.query(Farmer).filter(Farmer.farmer_id == farmer_id).first()
    if farmer is None:
        raise HTTPException(status_code=401, detail="Account not found")
    return farmer


# ---------------------------------------------------------------- access levels
# Every /api/v1 endpoint depends on exactly ONE of these (enforced by tests/test_access_levels.py):
#   allow_guest / allow_guest_upload  - works without an account (per-IP rate limited when anonymous)
#   require_registered                - any logged-in account
#   require_verified_farmer           - account_type=farmer whose soil health card an officer approved
#   require_officer                   - district agriculture officer (role=admin)


def _access(level: str):
    def tag(fn):
        fn.access_level = level
        return fn
    return tag


class RateLimiter:
    """Sliding-window counter per key, in memory (per server process; resets on restart)."""

    def __init__(self):
        self._hits: dict[str, deque] = {}
        self._lock = threading.Lock()

    def hit(self, key: str, limit: int, window_s: int) -> None:
        if limit <= 0:
            return
        now = time.monotonic()
        with self._lock:
            q = self._hits.setdefault(key, deque())
            while q and now - q[0] >= window_s:
                q.popleft()
            if len(q) >= limit:
                retry = max(1, int(window_s - (now - q[0])) + 1)
                raise HTTPException(
                    status_code=429,
                    detail=f"Too many requests without an account. Please wait {retry} seconds, or log in to continue.",
                    headers={"Retry-After": str(retry)},
                )
            q.append(now)

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()


guest_limiter = RateLimiter()


def _client_ip(request: Request) -> str:
    # The direct peer address. Behind a reverse proxy this is the proxy's address - see README.
    return request.client.host if request.client else "unknown"


def _guest_dependency(upload: bool):
    @_access("guest")
    def dependency(
        request: Request,
        credentials: Optional[HTTPAuthorizationCredentials] = Depends(bearer_scheme),
        db: Session = Depends(get_db),
    ) -> Optional[Farmer]:
        """Returns the account when a token is sent (invalid token -> 401), otherwise None after
        applying the per-IP guest limits."""
        if credentials is not None:
            return _farmer_from_credentials(credentials, db)
        ip = _client_ip(request)
        guest_limiter.hit(f"minute:{ip}", config.GUEST_RATE_LIMIT_PER_MINUTE, 60)
        if upload:
            guest_limiter.hit(f"upload:{ip}", config.GUEST_UPLOAD_LIMIT_PER_HOUR, 3600)
        return None
    return dependency


allow_guest = _guest_dependency(upload=False)
allow_guest_upload = _guest_dependency(upload=True)


@_access("registered")
def require_registered(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> Farmer:
    return _farmer_from_credentials(credentials, db)


VERIFICATION_MESSAGES = {
    "unverified": "This feature is for verified farmers. Submit your soil health card in Account for review by your district officer.",
    "pending": "Your soil health card is waiting for review by your district officer. This feature opens once it is approved.",
    "rejected": "Your verification was not approved. See the officer's note in Account and submit your soil health card again.",
}


@_access("verified")
def require_verified_farmer(farmer: Farmer = Depends(require_registered)) -> Farmer:
    if farmer.role != "farmer" or farmer.account_type != "farmer":
        raise HTTPException(status_code=403, detail="This feature is only for farmer accounts with a verified soil health card.")
    if farmer.verification_status != "verified":
        raise HTTPException(status_code=403, detail=VERIFICATION_MESSAGES.get(farmer.verification_status, VERIFICATION_MESSAGES["unverified"]))
    return farmer


@_access("officer")
def require_officer(farmer: Farmer = Depends(require_registered)) -> Farmer:
    # role is read from the database, not trusted from the token payload
    if farmer.role != "admin":
        raise HTTPException(status_code=403, detail="Admin access required")
    return farmer


def require_admin_district(admin: Farmer, district: str) -> None:
    if not admin.district or admin.district.strip().lower() != district.strip().lower():
        raise HTTPException(status_code=403, detail="You can only access data for your own district")


def get_owned_land(db: Session, land_id: str, farmer: Farmer) -> Land:
    """404 (not 403) for other farmers' lands, so land IDs can't be probed."""
    land = db.query(Land).filter(Land.land_id == land_id).first()
    if land is None or land.farmer_id != farmer.farmer_id:
        raise HTTPException(status_code=404, detail=f"No land found with ID '{land_id}' on your account")
    return land
