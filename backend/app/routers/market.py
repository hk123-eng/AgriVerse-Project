import time

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query

from app.config import DATA_GOV_API_KEY, OFFLINE_MODE
from app.data import crop_knowledge as ck
from app.data.market_data import AGMARKNET_NAMES, AGMARKNET_URL
from app.security import allow_guest

# Guest-allowed: prices are public reference / live mandi data.
router = APIRouter(prefix="/market", tags=["market"], dependencies=[Depends(allow_guest)])

_cache: dict = {}


def _reference(crop: str) -> dict:
    c = ck.CROPS[crop]
    lo, hi = c["price_q"]
    return {"crop": crop, "price_per_quintal": {"low": lo, "high": hi}, "basis": c["price_basis"],
            "is_msp": "MSP" in c["price_basis"] or "FRP" in c["price_basis"]}


def _live(crop: str, state: str | None) -> list[dict]:
    params = {"api-key": DATA_GOV_API_KEY, "format": "json", "limit": 100, "filters[commodity]": AGMARKNET_NAMES[crop]}
    if state:
        params["filters[state]"] = state
    key = str(sorted(params.items()))
    hit = _cache.get(key)
    if hit and time.time() - hit[0] < 3600:
        return hit[1]
    r = httpx.get(AGMARKNET_URL, params=params, timeout=15)
    r.raise_for_status()
    records = [
        {"market": x.get("market"), "district": x.get("district"), "state": x.get("state"), "variety": x.get("variety"),
         "arrival_date": x.get("arrival_date"), "min_price": _num(x.get("min_price")), "max_price": _num(x.get("max_price")),
         "modal_price": _num(x.get("modal_price"))}
        for x in r.json().get("records", [])
    ]
    _cache[key] = (time.time(), records)
    return records


def _num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


@router.get("/commodities")
def commodities():
    return {"commodities": sorted(ck.CROPS), "live_available": bool(DATA_GOV_API_KEY) and not OFFLINE_MODE}


@router.get("/prices")
def prices(commodity: str = Query(...), state: str | None = Query(default=None, max_length=60)):
    crop = commodity.strip().lower()
    if crop not in ck.CROPS:
        raise HTTPException(status_code=422, detail=f"Unknown commodity. Choose one of: {', '.join(sorted(ck.CROPS))}")
    reference = _reference(crop)
    if DATA_GOV_API_KEY and not OFFLINE_MODE:
        try:
            records = _live(crop, state)
            modal = [r["modal_price"] for r in records if r["modal_price"]]
            return {
                "source": "live", "source_name": "Agmarknet via data.gov.in", "commodity": crop, "state": state,
                "records": records,
                "summary": {"markets": len(records), "modal_min": min(modal) if modal else None,
                            "modal_max": max(modal) if modal else None,
                            "modal_median": sorted(modal)[len(modal) // 2] if modal else None},
                "reference": reference,
                "note": "Prices are in Rs per quintal as reported by mandis; arrival dates vary by market." if records
                        else "No mandi reported this commodity recently for the chosen filter.",
            }
        except (httpx.HTTPError, ValueError) as e:
            return {"source": "static", "commodity": crop, "state": state, "records": [], "reference": reference,
                    "note": f"Live prices are unavailable right now ({type(e).__name__}). Showing reference data only - NOT current mandi prices."}
    return {"source": "static", "commodity": crop, "state": state, "records": [], "reference": reference,
            "note": "Live mandi prices are not configured (set DATA_GOV_API_KEY). Showing reference data only - NOT current mandi prices."}
