"""Soil health analysis and fertilizer planning (rule-based; see app/data/fertilizer_rules.py for sources)."""
from app.data import fertilizer_rules as fr

SAFETY_NOTE = (
    "These are nutrient RANGES and fertilizer CATEGORIES, not a prescription. Confirm the exact quantity "
    "with your Soil Health Card, the product label and your local Krishi Vigyan Kendra (KVK) or "
    "agriculture officer before buying or applying fertilizer."
)


def validate_values(values: dict) -> tuple[dict, list[str]]:
    """Keep known keys with plausible numeric values; report anything dropped."""
    clean, problems = {}, []
    for key, raw in (values or {}).items():
        if key not in fr.PLAUSIBLE or raw is None or raw == "":
            continue
        try:
            v = float(raw)
        except (TypeError, ValueError):
            problems.append(f"{fr.NUTRIENT_LABELS[key]}: '{raw}' is not a number")
            continue
        lo, hi = fr.PLAUSIBLE[key]
        if not lo <= v <= hi:
            problems.append(f"{fr.NUTRIENT_LABELS[key]}: {v} is outside the plausible range {lo}-{hi} {fr.NUTRIENT_UNITS[key]}")
            continue
        clean[key] = v
    return clean, problems


def analyze(values: dict) -> dict:
    values, problems = validate_values(values)
    findings, deficiencies = [], []

    if "ph" in values:
        cls, note = fr.ph_class(values["ph"])
        findings.append({"parameter": "ph", "label": fr.NUTRIENT_LABELS["ph"], "value": values["ph"], "unit": "", "rating": cls, "note": note,
                         "status": "ok" if cls in ("neutral", "slightly acidic") else "attention"})
    if "ec" in values:
        cls, note = fr.ec_class(values["ec"])
        findings.append({"parameter": "ec", "label": fr.NUTRIENT_LABELS["ec"], "value": values["ec"], "unit": "dS/m", "rating": cls, "note": note,
                         "status": "ok" if cls == "normal" else "attention"})

    for key in ("organic_carbon", "nitrogen", "phosphorus", "potassium"):
        if key in values:
            r = fr.rate(key, values[key])
            band = fr.RATINGS[key]
            findings.append({
                "parameter": key, "label": fr.NUTRIENT_LABELS[key], "value": values[key], "unit": band["unit"], "rating": r,
                "note": f"Low below {band['low']}, high above {band['high']} {band['unit']} (Soil Health Card ranges).",
                "status": "deficient" if r == "low" else "ok",
            })
            if r == "low":
                deficiencies.append(key)

    for key, critical in fr.MICRO_CRITICAL.items():
        if key in values:
            deficient = values[key] < critical
            findings.append({
                "parameter": key, "label": fr.NUTRIENT_LABELS[key], "value": values[key], "unit": "mg/kg",
                "rating": "deficient" if deficient else "sufficient",
                "note": f"Critical limit about {critical} mg/kg.", "status": "deficient" if deficient else "ok",
            })
            if deficient:
                deficiencies.append(key)

    scored = [f for f in findings]
    ok = sum(1 for f in scored if f["status"] == "ok")
    soil_score = round(100 * ok / len(scored)) if scored else None

    return {
        "values": values,
        "findings": findings,
        "deficiencies": deficiencies,
        "soil_score": soil_score,
        "soil_score_basis": "percentage of tested parameters within the favorable range (rule-based)",
        "missing": [k for k in ("ph", "nitrogen", "phosphorus", "potassium", "organic_carbon") if k not in values],
        "problems": problems,
        "basis": "rule-based interpretation using Soil Health Card rating ranges and common critical limits - not a trained model",
    }


def fertilizer_plan(crop: str, values: dict, growth_stage: str | None = None) -> dict:
    crop = (crop or "").strip().lower()
    analysis = analyze(values)
    vals = analysis["values"]

    base = fr.CROP_NPK.get(crop)
    nutrient_needs = []
    if base:
        for key, oxide, nutrient in (("N", "N", "nitrogen"), ("P2O5", "P2O5", "phosphorus"), ("K2O", "K2O", "potassium")):
            lo, hi = base[key]
            rating = fr.rate(nutrient, vals[nutrient]) if nutrient in vals else None
            factor = fr.ADJUST.get(rating, 1.0)
            nutrient_needs.append({
                "nutrient": oxide,
                "soil_rating": rating or "not tested",
                "range_kg_per_ha": [round(lo * factor), round(hi * factor)],
                "range_kg_per_acre": [round(lo * factor / 2.471), round(hi * factor / 2.471)],
                "category": fr.MACRO_CATEGORY[nutrient],
                "adjustment": {"low": "+25% because soil test is low", "high": "-25% because soil test is high",
                               "medium": "general recommended range"}.get(rating, "soil not tested - general range shown, a soil test is strongly advised"),
            })

    schedule_template = fr.LEGUME_SCHEDULE if crop in fr.LEGUMES else fr.SCHEDULES.get(crop, fr.DEFAULT_SCHEDULE)
    schedule = []
    for timing, stage, n_share, p_share, k_share in schedule_template:
        parts = []
        if n_share:
            parts.append(f"{round(n_share * 100)}% of N")
        if p_share:
            parts.append(f"{round(p_share * 100)}% of P2O5")
        if k_share:
            parts.append(f"{round(k_share * 100)}% of K2O")
        schedule.append({"timing": timing, "stage": stage, "apply": ", ".join(parts) or "-", "current": growth_stage == stage})

    micronutrients = [
        {"nutrient": fr.NUTRIENT_LABELS[k], "category": fr.MICRO_CATEGORY[k],
         "note": "Apply only because the soil test shows a deficiency; follow the label and KVK advice for quantity."}
        for k in analysis["deficiencies"] if k in fr.MICRO_CATEGORY
    ]

    amendments = []
    if "ph" in vals and vals["ph"] < 5.5:
        amendments.append("Acidic soil: liming material (agricultural lime / dolomite class), quantity from a lab lime-requirement test.")
    if "ph" in vals and vals["ph"] > 8.5:
        amendments.append("Alkaline/sodic soil: gypsum class amendment, quantity from a lab gypsum-requirement test.")
    if "organic_carbon" in vals and vals["organic_carbon"] < 0.5:
        amendments.append("Low organic carbon: add well-decomposed farmyard manure or compost before sowing; consider green manure crops.")
    if crop in fr.LEGUMES:
        amendments.append("Legume: treat seed with Rhizobium and phosphate-solubilizing bacteria (PSB) cultures; only a small starter dose of N is needed.")

    stage_note = None
    if growth_stage:
        current = [s for s in schedule if s["current"]]
        stage_note = (f"At the {growth_stage} stage the schedule calls for: {current[0]['apply']} ({current[0]['timing']})."
                      if current else f"No scheduled fertilizer application at the {growth_stage} stage for {crop or 'this crop'}; focus on irrigation and monitoring.")

    return {
        "crop": crop,
        "crop_supported": base is not None,
        "growth_stage": growth_stage,
        "stage_note": stage_note,
        "soil": analysis,
        "nutrient_needs": nutrient_needs,
        "schedule": schedule,
        "micronutrients": micronutrients,
        "amendments": amendments,
        "safety": SAFETY_NOTE,
        "basis": "rule-based: general recommended dose ranges from state agricultural university packages of practice, adjusted by Soil Health Card ratings (+/-25%). Not a trained model.",
    }
