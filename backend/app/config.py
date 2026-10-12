"""
Central configuration, read from environment variables (see ../.env.example).

APP_ENV=dev   -> convenient defaults (dev JWT secret, localhost CORS)
APP_ENV=prod  -> JWT_SECRET is REQUIRED and must be >= 32 chars; the app
                 refuses to start otherwise.
"""
import os
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent


def _load_dotenv() -> None:
    """Minimal .env loader (no extra dependency). Real env vars win."""
    env_file = BACKEND_DIR / ".env"
    if not env_file.exists():
        return
    for line in env_file.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        value = value.strip().strip('"').strip("'")
        if value:  # an empty "KEY=" line means "use the default"
            os.environ.setdefault(key.strip(), value)


def env(name: str, default: str = "") -> str:
    """Environment value, treating an empty string as unset."""
    return os.environ.get(name) or default


_load_dotenv()

APP_ENV = env("APP_ENV", "dev").lower()
IS_DEV = APP_ENV in ("dev", "development", "test")

_DEV_SECRET = "dev-only-secret-not-for-production-use-000000"
JWT_SECRET = env("JWT_SECRET") or (_DEV_SECRET if IS_DEV else "")
if not IS_DEV and (not JWT_SECRET or len(JWT_SECRET) < 32 or JWT_SECRET == _DEV_SECRET):
    raise RuntimeError(
        "JWT_SECRET must be set to a random string of at least 32 characters when APP_ENV is not 'dev'. "
        "Generate one with: python -c \"import secrets; print(secrets.token_urlsafe(48))\""
    )
JWT_EXPIRE_MINUTES = int(env("JWT_EXPIRE_MINUTES", str(60 * 24 * 7)))

_default_origins = "http://127.0.0.1:8000,http://localhost:8000,http://127.0.0.1:5500,http://localhost:5500"
CORS_ORIGINS = [o.strip() for o in env("CORS_ORIGINS", _default_origins).split(",") if o.strip()]

DATABASE_URL = env("DATABASE_URL", f"sqlite:///{(BACKEND_DIR / 'backend.db').as_posix()}")
UPLOAD_DIR = Path(env("UPLOAD_DIR", str(BACKEND_DIR / "uploads")))
FRONTEND_DIR = Path(env("FRONTEND_DIR", str(BACKEND_DIR.parent / "frontend")))

PLANT_DISEASE_MODEL = env("PLANT_DISEASE_MODEL", "linkanjarad/mobilenet_v2_1.0_224-plant-disease-identification")

# Optional: data.gov.in API key for live Agmarknet mandi prices. Without it the
# market module serves clearly labeled static reference data.
DATA_GOV_API_KEY = env("DATA_GOV_API_KEY")

# External HTTP calls (Open-Meteo, data.gov.in) can be switched off for tests/offline demos.
OFFLINE_MODE = env("OFFLINE_MODE", "0") == "1"

MAX_UPLOAD_MB = 10

# Per-IP rate limits for requests made WITHOUT an account (guest mode). In-memory, per server
# process. 0 disables a limit. Logged-in users are not counted against these limits.
GUEST_RATE_LIMIT_PER_MINUTE = int(env("GUEST_RATE_LIMIT_PER_MINUTE", "60"))  # any guest-allowed endpoint
GUEST_UPLOAD_LIMIT_PER_HOUR = int(env("GUEST_UPLOAD_LIMIT_PER_HOUR", "30"))  # leaf photo / soil report uploads
