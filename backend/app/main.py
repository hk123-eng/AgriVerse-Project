from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from app import config
from app.migrate import check_schema
from app.database import Base, engine
from app import models  # noqa: F401 - registers models before create_all
from app.routers import (auth, complaints, crop, cropcycle, disease, expense, farm_context, farmer, fertilizer,
                         market, marketplace, soil, verification, weather)

check_schema(engine)  # old database without the new columns -> stop BEFORE touching it; run `python -m app.migrate`
Base.metadata.create_all(bind=engine)
config.UPLOAD_DIR.mkdir(parents=True, exist_ok=True)

app = FastAPI(title="AgriVerse API", version="0.2.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=config.CORS_ORIGINS,  # explicit list from CORS_ORIGINS - never "*" with credentials
    allow_credentials=False,  # auth uses a bearer token header, not cookies
    allow_methods=["GET", "POST", "PUT", "DELETE"],
    allow_headers=["Authorization", "Content-Type"],
    expose_headers=["Retry-After"],
)


@app.exception_handler(RequestValidationError)
async def validation_error_handler(request: Request, exc: RequestValidationError):
    """Return readable messages ("nitrogen: Field required") instead of raw pydantic error lists."""
    messages = []
    for err in exc.errors():
        loc = [str(p) for p in err.get("loc", []) if p not in ("body", "query", "path", "form")]
        msg = err.get("msg", "Invalid value").replace("Value error, ", "")
        messages.append(f"{'.'.join(loc)}: {msg}" if loc else msg)
    return JSONResponse(status_code=422, content={"detail": "; ".join(messages), "errors": jsonable(exc.errors())})


def jsonable(errors):
    return [{k: (str(v) if k == "ctx" else v) for k, v in e.items() if k != "input"} for e in errors]


API_PREFIX = "/api/v1"
for r in (auth, farmer, crop, cropcycle, disease, soil, fertilizer, weather, expense, market, complaints, farm_context, verification):
    app.include_router(r.router, prefix=API_PREFIX)
app.include_router(marketplace.router, prefix=API_PREFIX)


@app.get("/health")
def health():
    from app.ml import disease_model
    return {"status": "ok", "env": config.APP_ENV, "disease_model_loaded": disease_model.is_loaded()}


class FrontendFiles(StaticFiles):
    """The frontend has no build step, so file names never change between releases. "no-cache" makes the browser
    revalidate every file (a cheap 304 via ETag when unchanged) instead of running a stale copy after an update."""

    async def get_response(self, path, scope):
        response = await super().get_response(path, scope)
        response.headers["Cache-Control"] = "no-cache"
        return response


# Serve the vanilla-JS frontend from the same origin (no CORS needed in that setup).
if config.FRONTEND_DIR.is_dir():
    app.mount("/", FrontendFiles(directory=str(config.FRONTEND_DIR), html=True), name="frontend")
