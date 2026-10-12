"""
Typical crop durations and growth-stage boundaries.

BASIS: typical durations for common Indian varieties (sowing/transplanting to
harvest). Real durations vary by variety (short/medium/long duration),
sowing date and weather by several weeks - stage estimates derived from
these numbers are labeled as estimates everywhere they are shown.
"""

CROP_DURATION_DAYS = {
    "rice": 120, "wheat": 135, "maize": 105, "cotton": 170, "sugarcane": 365,
    "tomato": 120, "potato": 105, "onion": 130, "chickpea": 110, "soybean": 100,
    "groundnut": 115, "mustard": 120, "pigeonpea": 160, "greengram": 70, "blackgram": 80,
    "bajra": 85, "jowar": 110, "pepper": 130, "apple": 365, "grape": 365,
}

# Stage = (name, fraction of duration at which it ends). Generic template plus crop-specific overrides.
GENERIC_STAGES = [
    ("germination", 0.10),
    ("vegetative", 0.45),
    ("flowering", 0.65),
    ("fruiting", 0.90),
    ("maturity", 1.00),
]

CROP_STAGES = {
    "rice": [("seedling", 0.15), ("tillering", 0.45), ("panicle_initiation", 0.60), ("flowering", 0.75), ("grain_filling", 0.92), ("maturity", 1.0)],
    "wheat": [("germination", 0.12), ("tillering", 0.40), ("jointing", 0.55), ("flowering", 0.70), ("grain_filling", 0.92), ("maturity", 1.0)],
    "maize": [("germination", 0.10), ("vegetative", 0.50), ("tasseling", 0.62), ("silking", 0.70), ("grain_filling", 0.92), ("maturity", 1.0)],
    "potato": [("sprouting", 0.15), ("vegetative", 0.40), ("tuber_initiation", 0.55), ("tuber_bulking", 0.88), ("maturity", 1.0)],
    "cotton": [("germination", 0.08), ("vegetative", 0.30), ("squaring", 0.45), ("flowering", 0.65), ("boll_development", 0.90), ("maturity", 1.0)],
}

# Stages offered in the UI for disease scans / fertilizer schedule.
UI_GROWTH_STAGES = ["seedling", "vegetative", "flowering", "fruiting", "maturity"]

# Relative susceptibility of a plant to yield loss from foliar disease by stage
# (used in the documented Plant Health Score formula). 1.0 = most sensitive.
STAGE_SENSITIVITY = {
    "seedling": 0.9,      # young plants can be killed outright
    "vegetative": 0.6,
    "flowering": 1.0,     # disease at flowering hits yield hardest
    "fruiting": 0.8,
    "maturity": 0.3,      # little yield impact left
}


def growth_stage_for(crop: str, days_since_sowing: int) -> str:
    duration = CROP_DURATION_DAYS.get(crop)
    if duration is None:
        return "unknown"
    if days_since_sowing < 0:
        return "not_sown"
    frac = days_since_sowing / duration
    if frac > 1.0:
        return "harvest_due"
    for name, end in CROP_STAGES.get(crop, GENERIC_STAGES):
        if frac <= end:
            return name
    return "maturity"


def to_ui_stage(stage: str) -> str:
    """Map crop-specific stage names onto the 5 generic UI stages."""
    mapping = {
        "germination": "seedling", "sprouting": "seedling", "seedling": "seedling",
        "tillering": "vegetative", "jointing": "vegetative", "vegetative": "vegetative", "squaring": "vegetative",
        "tuber_initiation": "vegetative",
        "panicle_initiation": "flowering", "tasseling": "flowering", "silking": "flowering", "flowering": "flowering",
        "grain_filling": "fruiting", "fruiting": "fruiting", "boll_development": "fruiting", "tuber_bulking": "fruiting",
        "maturity": "maturity", "harvest_due": "maturity",
    }
    return mapping.get(stage, stage if stage in UI_GROWTH_STAGES else "vegetative")
