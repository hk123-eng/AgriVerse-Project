"""
Weather & environment intelligence on top of Open-Meteo (https://open-meteo.com, no API key).

Everything derived here (alerts, spray windows, disease risk, irrigation) is
RULE-BASED. Thresholds are documented next to each rule and returned in the
API response so the UI can show them.

Threshold sources:
- Rainfall categories: India Meteorological Department (IMD) daily rainfall
  terminology - heavy 64.5-115.5 mm, very heavy 115.6-204.4 mm, extremely heavy >= 204.5 mm.
- Heat: IMD heat-wave guidance uses max temperature >= 40 C in the plains; we
  flag >= 40 C as heat stress and >= 45 C as extreme heat.
- Cold: IMD cold-wave guidance uses min temperature <= 4 C in the plains; we
  flag <= 4 C as cold stress and <= 2 C as frost risk.
- Irrigation: FAO-56 approach, crop water use ETc = Kc x ET0 (ET0 from
  Open-Meteo), compared against effective rainfall (80% of forecast rain).
- Disease weather windows: simplified versions of commonly used rules (e.g.
  late-blight risk with >= 90% relative humidity for many hours at 10-25 C).
"""
import time
from datetime import date

import httpx

from app.config import OFFLINE_MODE

FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
GEOCODE_URL = "https://geocoding-api.open-meteo.com/v1/search"

_cache: dict = {}
CACHE_SECONDS = 30 * 60


class WeatherUnavailable(Exception):
    pass


WEATHER_CODES = {
    0: "Clear sky", 1: "Mainly clear", 2: "Partly cloudy", 3: "Overcast", 45: "Fog", 48: "Rime fog",
    51: "Light drizzle", 53: "Drizzle", 55: "Dense drizzle", 61: "Light rain", 63: "Moderate rain", 65: "Heavy rain",
    71: "Light snow", 73: "Snow", 75: "Heavy snow", 80: "Rain showers", 81: "Heavy showers", 82: "Violent showers",
    95: "Thunderstorm", 96: "Thunderstorm with hail", 99: "Severe thunderstorm with hail",
}

# FAO-56 style crop coefficients by generic stage (typical values)
KC = {"seedling": 0.5, "vegetative": 0.8, "flowering": 1.1, "fruiting": 1.0, "maturity": 0.7}
KC_RICE = {"seedling": 1.05, "vegetative": 1.1, "flowering": 1.2, "fruiting": 1.1, "maturity": 0.9}  # flooded rice

# Readily available water in the root zone before stress (mm), by soil texture (approximate)
SOIL_RAW_MM = {"sandy": 25, "red": 35, "laterite": 35, "loamy": 45, "alluvial": 50, "black": 60, "clay": 60}


def _get(url: str, params: dict) -> dict:
    if OFFLINE_MODE:
        raise WeatherUnavailable("Weather service disabled (OFFLINE_MODE=1)")
    key = url + str(sorted(params.items()))
    hit = _cache.get(key)
    if hit and time.time() - hit[0] < CACHE_SECONDS:
        return hit[1]
    try:
        r = httpx.get(url, params=params, timeout=10)
        r.raise_for_status()
        data = r.json()
    except (httpx.HTTPError, ValueError) as e:
        raise WeatherUnavailable(f"Could not reach the Open-Meteo weather service: {e}") from e
    _cache[key] = (time.time(), data)
    return data


def geocode(name: str) -> dict:
    data = _get(GEOCODE_URL, {"name": name, "count": 5, "language": "en", "format": "json", "countryCode": "IN"})
    results = data.get("results") or []
    if not results:
        data = _get(GEOCODE_URL, {"name": name, "count": 1, "language": "en", "format": "json"})
        results = data.get("results") or []
    if not results:
        raise LookupError(f"Location '{name}' was not found")
    r = results[0]
    label = ", ".join(x for x in (r.get("name"), r.get("admin1"), r.get("country")) if x)
    return {"latitude": r["latitude"], "longitude": r["longitude"], "label": label}


def fetch_forecast(lat: float, lon: float) -> dict:
    return _get(FORECAST_URL, {
        "latitude": round(lat, 3), "longitude": round(lon, 3), "timezone": "auto", "forecast_days": 7,
        "current": "temperature_2m,relative_humidity_2m,apparent_temperature,precipitation,weather_code,wind_speed_10m",
        "hourly": "temperature_2m,relative_humidity_2m,precipitation",
        "daily": "weather_code,temperature_2m_max,temperature_2m_min,precipitation_sum,precipitation_probability_max,"
                 "wind_speed_10m_max,wind_gusts_10m_max,relative_humidity_2m_mean,et0_fao_evapotranspiration",
    })


# ---------------------------------------------------------------------------
# Pure rule functions (unit-tested with fixture data)
# ---------------------------------------------------------------------------

def _daily_rows(raw: dict) -> list[dict]:
    d = raw["daily"]
    rows = []
    for i, day in enumerate(d["time"]):
        def g(k, default=None):
            v = d.get(k, [])
            return v[i] if i < len(v) and v[i] is not None else default
        rows.append({
            "date": day, "weather": WEATHER_CODES.get(g("weather_code"), "Unknown"), "weather_code": g("weather_code"),
            "temp_max": g("temperature_2m_max"), "temp_min": g("temperature_2m_min"),
            "rain_mm": round(g("precipitation_sum", 0.0), 1), "rain_probability": g("precipitation_probability_max"),
            "wind_max_kmh": g("wind_speed_10m_max"), "gust_max_kmh": g("wind_gusts_10m_max"),
            "humidity_mean": g("relative_humidity_2m_mean"), "et0_mm": g("et0_fao_evapotranspiration"),
        })
    return rows


def alerts(days: list[dict]) -> list[dict]:
    out = []
    for d in days:
        rain, tmax, tmin = d["rain_mm"] or 0, d["temp_max"], d["temp_min"]
        gust = d["gust_max_kmh"] or d["wind_max_kmh"] or 0
        if rain >= 204.5:
            out.append(_alert(d, "severe", "Extremely heavy rain", f"{rain} mm forecast (IMD: extremely heavy >= 204.5 mm)", "Clear drainage channels, move harvested produce and inputs to safe storage, avoid field work."))
        elif rain >= 115.6:
            out.append(_alert(d, "severe", "Very heavy rain", f"{rain} mm forecast (IMD: very heavy 115.6-204.4 mm)", "Open field drains, postpone sowing, spraying and fertilizer application."))
        elif rain >= 64.5:
            out.append(_alert(d, "warning", "Heavy rain", f"{rain} mm forecast (IMD: heavy 64.5-115.5 mm)", "Postpone spraying and top-dressing; check field drainage."))
        if tmax is not None and tmax >= 45:
            out.append(_alert(d, "severe", "Extreme heat", f"Maximum {tmax} C (threshold 45 C)", "Irrigate in early morning or evening, avoid field work 11am-4pm, provide shade and water for livestock."))
        elif tmax is not None and tmax >= 40:
            out.append(_alert(d, "warning", "Heat stress", f"Maximum {tmax} C (threshold 40 C, IMD heat-wave basis)", "Keep soil moist with light, frequent irrigation; mulch to reduce evaporation."))
        if tmin is not None and tmin <= 2:
            out.append(_alert(d, "severe", "Frost risk", f"Minimum {tmin} C (threshold 2 C)", "Light irrigation in the evening and smoke/cover for sensitive crops like potato, tomato and mustard."))
        elif tmin is not None and tmin <= 4:
            out.append(_alert(d, "warning", "Cold stress", f"Minimum {tmin} C (threshold 4 C, IMD cold-wave basis)", "Protect nurseries and sensitive crops; avoid irrigation late at night in very cold spells."))
        if gust >= 62:
            out.append(_alert(d, "severe", "Gale-force wind", f"Gusts up to {gust} km/h (threshold 62 km/h)", "Stake tall crops, secure polyhouses and stored produce; do not spray."))
        elif gust >= 40:
            out.append(_alert(d, "warning", "Strong wind", f"Gusts up to {gust} km/h (threshold 40 km/h)", "Do not spray; support tall crops like sugarcane and banana."))
    total_rain = sum(d["rain_mm"] or 0 for d in days)
    hot = max((d["temp_max"] or 0) for d in days) if days else 0
    if days and total_rain < 2 and hot > 32:
        out.append({"date": days[0]["date"], "level": "warning", "title": "Dry spell", "detail": f"Only {round(total_rain, 1)} mm rain in 7 days with maximum up to {hot} C (rule: < 2 mm and > 32 C)", "action": "Plan irrigation; mulch to conserve soil moisture."})
    return out


def _alert(d, level, title, detail, action):
    return {"date": d["date"], "level": level, "title": title, "detail": detail, "action": action}


def spray_windows(days: list[dict]) -> list[dict]:
    """Rule: wind < 15 km/h, rain < 1 mm, rain probability < 40%, and no >= 5 mm rain the next day."""
    out = []
    for i, d in enumerate(days):
        nxt = days[i + 1]["rain_mm"] if i + 1 < len(days) else 0
        reasons = []
        if (d["wind_max_kmh"] or 0) >= 15:
            reasons.append(f"wind up to {d['wind_max_kmh']} km/h")
        if (d["rain_mm"] or 0) >= 1:
            reasons.append(f"{d['rain_mm']} mm rain")
        if (d["rain_probability"] or 0) >= 40:
            reasons.append(f"{d['rain_probability']}% rain chance")
        if (nxt or 0) >= 5:
            reasons.append("rain expected next day may wash off the spray")
        out.append({"date": d["date"], "suitable": not reasons, "reasons": reasons})
    return out


def disease_risk(raw: dict, days: list[dict]) -> list[dict]:
    """Next-72-hour rule-based weather risk for broad disease groups."""
    h = raw.get("hourly", {})
    temps = (h.get("temperature_2m") or [])[:72]
    rhs = (h.get("relative_humidity_2m") or [])[:72]
    pairs = [(t, r) for t, r in zip(temps, rhs) if t is not None and r is not None]
    rain3 = sum((d["rain_mm"] or 0) for d in days[:3])
    mean_t = sum(t for t, _ in pairs) / len(pairs) if pairs else None
    humid_hours = sum(1 for t, r in pairs if r >= 90 and 10 <= t <= 25)
    wet_warm_hours = sum(1 for t, r in pairs if r >= 85 and 15 <= t <= 30)
    rust_hours = sum(1 for t, r in pairs if r >= 95 and 15 <= t <= 25)
    mild_dry_hours = sum(1 for t, r in pairs if 50 <= r <= 85 and 15 <= t <= 28)

    def level(score):
        return "high" if score >= 2 else "medium" if score == 1 else "low"

    risks = [
        ("late_blight", "Late blight / downy mildew (water moulds)",
         2 if humid_hours >= 22 else 1 if humid_hours >= 11 else 0,
         f"{humid_hours} hours with humidity >= 90% at 10-25 C in the next 72 h (high >= 22, medium >= 11)"),
        ("fungal_leaf", "Fungal leaf spots and blights",
         (2 if wet_warm_hours >= 36 else 1 if wet_warm_hours >= 18 else 0) + (1 if rain3 >= 10 and wet_warm_hours >= 18 else 0),
         f"{wet_warm_hours} hours with humidity >= 85% at 15-30 C; {round(rain3, 1)} mm rain in 3 days (high >= 36 h, medium >= 18 h)"),
        ("rust", "Rusts",
         2 if rust_hours >= 18 else 1 if rust_hours >= 8 else 0,
         f"{rust_hours} hours with humidity >= 95% (leaf wetness proxy) at 15-25 C (high >= 18 h, medium >= 8 h)"),
        ("powdery_mildew", "Powdery mildew",
         (2 if mild_dry_hours >= 48 else 1 if mild_dry_hours >= 24 else 0) - (1 if rain3 >= 10 else 0),
         f"{mild_dry_hours} hours at 15-28 C with moderate humidity 50-85%; rain lowers risk (high >= 48 h, medium >= 24 h)"),
        ("bacterial", "Bacterial spots and blights",
         (2 if rain3 >= 20 and (mean_t or 0) >= 24 else 1 if rain3 >= 5 and (mean_t or 0) >= 22 else 0),
         f"{round(rain3, 1)} mm rain in 3 days, mean temperature {round(mean_t, 1) if mean_t is not None else 'n/a'} C (splash spread; high: >= 20 mm and >= 24 C)"),
        ("viral_vectors", "Virus vectors (whitefly, aphids, thrips)",
         (2 if rain3 < 2 and (mean_t or 0) >= 27 else 1 if rain3 < 5 and (mean_t or 0) >= 24 else 0),
         f"Warm ({round(mean_t, 1) if mean_t is not None else 'n/a'} C mean) and dry ({round(rain3, 1)} mm) weather favors sucking-pest vectors"),
    ]
    return [{"group": g, "label": lbl, "risk": level(max(s, 0)), "reason": why} for g, lbl, s, why in risks]


def irrigation_advice(days: list[dict], crop: str | None, stage: str | None, soil_type: str | None, irrigation_type: str | None) -> dict:
    stage = stage if stage in KC else "vegetative"
    kc_table = KC_RICE if crop == "rice" else KC
    kc = kc_table[stage]
    next3 = days[:3]
    et0 = sum((d["et0_mm"] or 0) for d in next3)
    etc = kc * et0
    eff_rain = 0.8 * sum((d["rain_mm"] or 0) for d in next3)
    deficit = round(etc - eff_rain, 1)
    raw = SOIL_RAW_MM.get(soil_type or "", 45)

    if crop == "rice" and stage in ("seedling", "vegetative", "flowering"):
        advice = "Keep 2-5 cm standing water; " + ("rain should maintain it." if eff_rain >= etc else "top up if the field dries.")
        status = "maintain"
    elif deficit <= 0:
        advice, status = "No irrigation needed in the next 3 days - forecast rain covers crop water use.", "skip"
    elif deficit < raw * 0.5:
        advice, status = f"Low need: about {deficit} mm water deficit over 3 days. Check soil moisture before irrigating.", "monitor"
    else:
        advice, status = f"Irrigate: about {deficit} mm water deficit over 3 days, more than half of what a {soil_type or 'typical'} soil holds readily (~{raw} mm).", "irrigate"
    if irrigation_type == "rainfed" and status == "irrigate":
        advice += " Your land is rainfed: consider protective irrigation if any source is available, and mulching."
    if irrigation_type == "drip" and status in ("irrigate", "monitor"):
        advice += " With drip, apply in short daily sets rather than one large irrigation."
    if soil_type == "sandy" and status == "irrigate":
        advice += " Sandy soil: irrigate lightly and more often."
    return {
        "status": status, "advice": advice, "crop": crop, "stage": stage, "kc": kc,
        "et0_3day_mm": round(et0, 1), "crop_water_use_3day_mm": round(etc, 1), "effective_rain_3day_mm": round(eff_rain, 1),
        "deficit_mm": deficit,
        "basis": "FAO-56 water balance estimate: crop water use (Kc x ET0 from Open-Meteo) minus 80% of forecast rain. Rule-based, not a sensor reading.",
    }


def farming_advice(days: list[dict], sprays: list[dict]) -> list[dict]:
    out = []
    ok = [s["date"] for s in sprays if s["suitable"]]
    out.append({"title": "Spraying", "text": f"Suitable days for spraying: {', '.join(ok[:4])}." if ok else "No suitable spray day in the next 7 days (wind or rain)."})
    rain3 = sum((d["rain_mm"] or 0) for d in days[:3])
    if rain3 >= 30:
        out.append({"title": "Harvest", "text": f"{round(rain3)} mm rain expected in 3 days. Harvest mature crops and cover stored produce before the rain."})
    if 15 <= rain3 < 60 and days and 20 <= (days[0]["temp_max"] or 0) <= 35:
        out.append({"title": "Sowing", "text": "Moderate rain with favorable temperature: good soil moisture for sowing or transplanting."})
    if rain3 >= 10:
        out.append({"title": "Fertilizer", "text": "Avoid top-dressing nitrogen just before heavy rain; it can be washed away."})
    return out


def build_report(raw: dict, location_label: str, crop: str | None = None, stage: str | None = None,
                 soil_type: str | None = None, irrigation_type: str | None = None) -> dict:
    days = _daily_rows(raw)
    sprays = spray_windows(days)
    cur = raw.get("current", {})
    return {
        "location": location_label,
        "fetched_at": cur.get("time"),
        "current": {
            "temperature": cur.get("temperature_2m"), "feels_like": cur.get("apparent_temperature"),
            "humidity": cur.get("relative_humidity_2m"), "precipitation": cur.get("precipitation"),
            "wind_kmh": cur.get("wind_speed_10m"), "weather": WEATHER_CODES.get(cur.get("weather_code"), "Unknown"),
        },
        "daily": days,
        "alerts": alerts(days),
        "spray_windows": sprays,
        "disease_risk": disease_risk(raw, days),
        "irrigation": irrigation_advice(days, crop, stage, soil_type, irrigation_type),
        "advice": farming_advice(days, sprays),
        "source": "Open-Meteo forecast API (live)",
        "basis": "Forecast is live data from Open-Meteo. Alerts, spray windows, disease risk and irrigation advice are rule-based estimates with the thresholds shown.",
    }


def summary_for_context(report: dict) -> dict:
    return {
        "location": report["location"],
        "date": date.today().isoformat(),
        "alerts": [a["title"] for a in report["alerts"]],
        "disease_risk": {r["group"]: r["risk"] for r in report["disease_risk"]},
    }
