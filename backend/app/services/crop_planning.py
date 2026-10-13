"""Crop recommendation, rotation, seasonal planning, yield and profit estimates."""
import json
from datetime import date
from functools import lru_cache
from pathlib import Path

from app.data import crop_calendar, crop_knowledge as ck, rotation
from app.data.crop_rules import CROP_RANGES, score_crop

ARTIFACTS = Path(__file__).resolve().parent.parent / "ml" / "artifacts"

# Season / water info for the 22 crops in the ML training dataset
DATASET_CROPS = {
    "rice": ("Rice", ["kharif"], "very high"), "maize": ("Maize", ["kharif", "rabi"], "medium"),
    "chickpea": ("Chickpea", ["rabi"], "low"), "kidneybeans": ("Kidney beans (rajma)", ["rabi", "kharif"], "medium"),
    "pigeonpeas": ("Pigeonpea (tur)", ["kharif"], "low"), "mothbeans": ("Moth bean", ["kharif"], "low"),
    "mungbean": ("Green gram (moong)", ["kharif", "zaid"], "low"), "blackgram": ("Black gram (urad)", ["kharif", "zaid"], "low"),
    "lentil": ("Lentil (masoor)", ["rabi"], "low"), "pomegranate": ("Pomegranate", ["perennial"], "medium"),
    "banana": ("Banana", ["perennial"], "very high"), "mango": ("Mango", ["perennial"], "medium"),
    "grapes": ("Grapes", ["perennial"], "medium-high"), "watermelon": ("Watermelon", ["zaid"], "medium"),
    "muskmelon": ("Muskmelon", ["zaid"], "medium"), "apple": ("Apple", ["perennial"], "medium"),
    "orange": ("Orange", ["perennial"], "medium-high"), "papaya": ("Papaya", ["perennial"], "medium-high"),
    "coconut": ("Coconut", ["perennial"], "high"), "cotton": ("Cotton", ["kharif"], "medium-high"),
    "jute": ("Jute", ["kharif"], "high"), "coffee": ("Coffee", ["perennial"], "high"),
}
FEATURES = ["N", "P", "K", "temperature", "humidity", "ph", "rainfall"]
MIN_MODEL_SUITABILITY = 1.0  # %, model probability below which a crop is not listed


@lru_cache(maxsize=1)
def _model_bundle():
    path = ARTIFACTS / "crop_model.joblib"
    if not path.exists():
        return None
    import joblib
    bundle = joblib.load(path)
    metrics_path = ARTIFACTS / "crop_model_metrics.json"
    bundle["metrics"] = json.loads(metrics_path.read_text()) if metrics_path.exists() else {}
    return bundle


def _fits(seasons: list[str], water: str, season: str | None, water_availability: str | None) -> tuple[bool | None, bool | None, list[str]]:
    notes = []
    season_fit = None
    if season:
        season_fit = season in seasons or "perennial" in seasons or "annual" in seasons
        if "perennial" in seasons:
            notes.append("perennial/orchard crop - a multi-year decision")
        elif not season_fit:
            notes.append(f"usually grown in {', '.join(seasons)}, not {season}")
    water_fit = None
    if water_availability:
        water_fit = ck.WATER_RANK.get(water, 2) <= ck.WATER_AVAILABILITY_MAX.get(water_availability, 4)
        if not water_fit:
            notes.append(f"needs {water} water; your availability is {water_availability}")
    return season_fit, water_fit, notes


def recommend(inputs: dict, season: str | None, water_availability: str | None, top_n: int = 6) -> dict:
    bundle = _model_bundle()
    rows = []
    if bundle:
        x = [[inputs[f] for f in FEATURES]]
        proba = bundle["model"].predict_proba(x)[0]
        ood = [f for f in FEATURES if not (bundle["ranges"][f][0] <= inputs[f] <= bundle["ranges"][f][1])]
        for cls, p in sorted(zip(bundle["classes"], proba), key=lambda t: -t[1]):
            name, seasons, water = DATASET_CROPS.get(cls, (cls.title(), [], "medium"))
            season_fit, water_fit, notes = _fits(seasons, water, season, water_availability)
            rows.append({"crop": cls, "crop_name": name, "suitability": round(float(p) * 100, 1), "seasons": seasons,
                         "water_requirement": water, "season_fit": season_fit, "water_fit": water_fit, "notes": notes})
        m = bundle.get("metrics", {})
        method = {
            "type": "trained model",
            "model": m.get("model", "RandomForestClassifier"),
            "dataset": (m.get("dataset") or {}).get("name"),
            "test_accuracy": m.get("test_accuracy"),
            "test_accuracy_with_measurement_noise": m.get("test_accuracy_with_measurement_noise"),
            "crops_covered": len(bundle["classes"]),
            "out_of_range_inputs": ood,
            "warning": (f"Inputs outside the training data range: {', '.join(ood)}. The model is extrapolating - treat results as unreliable."
                        if ood else None),
            "limitations": m.get("limitations", []),
            "metrics_file": "backend/app/ml/artifacts/crop_model_metrics.json",
        }
        basis = ("Suitability = probability from a Random Forest trained on the public Crop Recommendation Dataset "
                 "(soil N-P-K, pH, temperature, humidity, rainfall). Season and water fit are rule-based checks added on top.")
    else:
        for name, rng in CROP_RANGES.items():
            s = score_crop(rng, inputs["N"], inputs["P"], inputs["K"], inputs["temperature"], inputs["humidity"], inputs["ph"], inputs["rainfall"])
            seasons = [x.strip().lower() for x in rng["season"].split("/")]
            season_fit, water_fit, notes = _fits(seasons, rng["water"].lower(), season, water_availability)
            rows.append({"crop": name.lower(), "crop_name": name, "suitability": round(s * 100, 1), "seasons": seasons,
                         "water_requirement": rng["water"].lower(), "season_fit": season_fit, "water_fit": water_fit, "notes": notes})
        rows.sort(key=lambda r: -r["suitability"])
        method = {"type": "rule-based heuristic", "warning": "Trained model artifact not found - run ml_training/train_crop_model.py."}
        basis = "rule-based nearest-range match over published agronomic ranges - not a trained model"

    if bundle:
        # Crops the model gives (almost) no chance are not matches at all, so the season / water penalty below
        # must never lift them above a likely crop. Probabilities sum to 100% over 22 crops, so one always remains.
        rows = [r for r in rows if r["suitability"] >= MIN_MODEL_SUITABILITY]

    def rank_key(r):
        penalty = (r["season_fit"] is False) + (r["water_fit"] is False)
        return (penalty, -r["suitability"])

    rows.sort(key=rank_key)
    return {"recommendations": rows[:top_n], "method": method, "basis": basis, "season": season, "water_availability": water_availability}


def rotation_plan(previous_crop: str, next_season: str | None, water_availability: str | None) -> dict:
    prev = previous_crop.strip().lower()
    if prev not in ck.CROPS:
        raise ValueError(f"Unknown crop '{previous_crop}'. Known crops: {', '.join(sorted(ck.CROPS))}")
    prev_seasons = ck.CROPS[prev]["seasons"]
    season = next_season or (ck.NEXT_SEASON.get(prev_seasons[0]) if prev_seasons[0] != "annual" else ck.current_season(date.today().month))
    family_of = lambda c: ck.CROPS[c]["family"].split(" (")[0]  # noqa: E731
    options = []
    for crop, info in ck.CROPS.items():
        if season not in info["seasons"]:
            continue
        score, reasons = rotation.rotation_score(prev, crop, family_of)
        _, water_fit, notes = _fits(info["seasons"], info["water"], None, water_availability)
        options.append({"crop": crop, "family": info["family"], "score": score, "reasons": reasons, "water_fit": water_fit, "notes": notes})
    options.sort(key=lambda o: ((o["water_fit"] is False), -o["score"]))
    return {
        "previous_crop": prev, "previous_family": ck.CROPS[prev]["family"], "next_season": season,
        "recommended": [o for o in options if o["score"] > 0][:5], "avoid": [o for o in options if o["score"] < 0],
        "all_options": options, "rules": rotation.__doc__.strip(),
        "basis": "documented rule-based knowledge table (crop families, legumes, break crops, common Indian sequences) - not a trained model",
    }


def season_plan(season: str | None, water_availability: str | None, soil_type: str | None) -> dict:
    season = season or ck.current_season(date.today().month)
    info = ck.SEASON_INFO[season]
    crops = []
    for crop, c in ck.CROPS.items():
        if season not in c["seasons"] and "annual" not in c["seasons"]:
            continue
        _, water_fit, notes = _fits(c["seasons"], c["water"], None, water_availability)
        crops.append({
            "crop": crop, "family": c["family"], "water_requirement": c["water"], "water_mm": list(c["water_mm"]),
            "duration_days": crop_calendar.CROP_DURATION_DAYS.get(crop), "water_fit": water_fit, "notes": notes,
        })
    crops.sort(key=lambda r: ((r["water_fit"] is False), ck.WATER_RANK.get(r["water_requirement"], 2)))
    tasks = [
        {"when": "4-6 weeks before sowing", "task": "Get a soil test (Soil Health Card) and plan fertilizer from it."},
        {"when": "2-3 weeks before sowing", "task": "Apply well-decomposed farmyard manure or compost; prepare the field."},
        {"when": "At sowing", "task": f"Sow in the {info['sowing']} window; use certified seed and seed treatment."},
        {"when": "During the season", "task": "Scout weekly for pests and diseases; follow weather alerts before spraying or irrigating."},
        {"when": "Before harvest", "task": f"Plan harvest for {info['harvest']}; check storage and market prices."},
    ]
    if soil_type == "sandy":
        tasks.append({"when": "Throughout", "task": "Sandy soil: split fertilizer into more doses and irrigate lightly but often."})
    if soil_type in ("black", "clay"):
        tasks.append({"when": "Throughout", "task": "Heavy soil: ensure drainage during heavy rain to avoid waterlogging."})
    return {"season": season, "season_label": info["label"], "sowing_window": info["sowing"], "harvest_window": info["harvest"],
            "crops": crops, "tasks": tasks,
            "basis": "reference crop calendar for India (typical windows; local timing varies by state and rainfall onset)"}


def yield_profit(crop: str, area_acres: float, costs: dict) -> dict:
    crop = crop.strip().lower()
    c = ck.CROPS.get(crop)
    if c is None:
        raise ValueError(f"No yield/price reference data for '{crop}'. Known crops: {', '.join(sorted(ck.CROPS))}")
    area_ha = area_acres / 2.471
    y_lo, y_hi = c["yield_t_ha"]
    p_lo, p_hi = c["price_q"]
    yield_kg = (round(y_lo * 1000 * area_ha), round(y_hi * 1000 * area_ha))
    revenue = (round(yield_kg[0] / 100 * p_lo), round(yield_kg[1] / 100 * p_hi))
    total_cost = round(sum(max(float(v or 0), 0) for v in costs.values()))
    profit = (revenue[0] - total_cost, revenue[1] - total_cost)
    breakdown = [{"category": k.replace("_cost", "").title(), "amount": round(float(v or 0)),
                  "percentage": round(100 * float(v or 0) / total_cost, 1) if total_cost else 0} for k, v in costs.items()]
    break_even = [round(total_cost / yield_kg[1] * 100) if yield_kg[1] else None,
                  round(total_cost / yield_kg[0] * 100) if yield_kg[0] else None]
    return {
        "crop": crop, "area_acres": area_acres,
        "yield_kg": {"low": yield_kg[0], "high": yield_kg[1]},
        "yield_basis": f"typical range {y_lo}-{y_hi} t/ha for India (reference data, not a trained yield model)",
        "price_per_quintal": {"low": p_lo, "high": p_hi, "basis": c["price_basis"]},
        "revenue": {"low": revenue[0], "high": revenue[1]},
        "total_cost": total_cost,
        "cost_per_acre": round(total_cost / area_acres) if area_acres else None,
        "profit": {"low": profit[0], "high": profit[1]},
        "break_even_price_per_quintal": {"low": break_even[0], "high": break_even[1]},
        "expense_breakdown": breakdown,
        "risk": "loss likely" if profit[1] < 0 else "loss possible" if profit[0] < 0 else "profit likely within the reference range",
        "basis": "Ranges, not predictions: yield range x reference price range minus your entered costs. "
                 "Weather, pests, variety and the actual market price can move the result outside this range.",
    }
