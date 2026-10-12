"""
Soil-test interpretation and fertilizer guidance (rule-based, documented).

SOURCES / BASIS
- Rating limits for available N, P, K and organic carbon follow the ranges used
  on India's Soil Health Card (low / medium / high).
- Micronutrient critical limits are the commonly cited DTPA (Zn, Fe, Cu, Mn),
  hot-water (B) and CaCl2 (S) critical values used by Indian soil-testing labs.
- Crop nutrient ranges are typical "general recommended dose" ranges in kg/ha of
  N, P2O5 and K2O published by state agricultural universities; they differ by
  state, variety and irrigation. The soil-test adjustment (low +25%, high -25%)
  is the common soil-test-based rule of thumb.

WHAT THIS MODULE DOES NOT DO: it never names brands and never converts nutrient
needs into a product quantity. Output is a nutrient RANGE plus a fertilizer
CATEGORY and timing. Farmers must confirm with their Soil Health Card, the
product label and the local Krishi Vigyan Kendra (KVK).
"""

# Canonical units: N, P, K = available kg/ha (P as P, K as K); oc = %; ec = dS/m; micronutrients = mg/kg (ppm)
RATINGS = {
    "nitrogen": {"low": 280, "high": 560, "unit": "kg/ha"},
    "phosphorus": {"low": 10, "high": 25, "unit": "kg/ha"},
    "potassium": {"low": 110, "high": 280, "unit": "kg/ha"},
    "organic_carbon": {"low": 0.5, "high": 0.75, "unit": "%"},
}

MICRO_CRITICAL = {  # below this = deficient
    "zinc": 0.6, "iron": 4.5, "copper": 0.2, "manganese": 2.0, "boron": 0.5, "sulphur": 10.0,
}

NUTRIENT_LABELS = {
    "ph": "Soil pH", "ec": "Electrical conductivity (EC)", "organic_carbon": "Organic carbon (OC)",
    "nitrogen": "Available nitrogen (N)", "phosphorus": "Available phosphorus (P)", "potassium": "Available potassium (K)",
    "sulphur": "Sulphur (S)", "zinc": "Zinc (Zn)", "iron": "Iron (Fe)", "copper": "Copper (Cu)",
    "manganese": "Manganese (Mn)", "boron": "Boron (B)",
}

NUTRIENT_UNITS = {
    "ph": "", "ec": "dS/m", "organic_carbon": "%", "nitrogen": "kg/ha", "phosphorus": "kg/ha", "potassium": "kg/ha",
    "sulphur": "mg/kg", "zinc": "mg/kg", "iron": "mg/kg", "copper": "mg/kg", "manganese": "mg/kg", "boron": "mg/kg",
}

# Plausible value ranges, used to reject obviously wrong extractions / entries
PLAUSIBLE = {
    "ph": (3.0, 11.0), "ec": (0.0, 20.0), "organic_carbon": (0.0, 5.0), "nitrogen": (0, 1500),
    "phosphorus": (0, 300), "potassium": (0, 2000), "sulphur": (0, 200), "zinc": (0, 50),
    "iron": (0, 300), "copper": (0, 50), "manganese": (0, 200), "boron": (0, 20),
}

MICRO_CATEGORY = {
    "zinc": "Zinc sulphate-class fertilizer (soil application or foliar spray)",
    "iron": "Ferrous sulphate-class foliar spray (iron chlorosis is often worse in alkaline soils)",
    "copper": "Copper sulphate-class fertilizer",
    "manganese": "Manganese sulphate-class fertilizer",
    "boron": "Borax / boric acid-class fertilizer (narrow safe range - excess boron is toxic)",
    "sulphur": "Sulphur-supplying fertilizer (gypsum, single super phosphate or elemental sulphur class)",
}

MACRO_CATEGORY = {
    "nitrogen": "Nitrogenous fertilizer (urea or ammonium sulphate class)",
    "phosphorus": "Phosphatic fertilizer (DAP or single super phosphate class)",
    "potassium": "Potassic fertilizer (muriate of potash or sulphate of potash class)",
}

# General recommended dose ranges, kg/ha of N, P2O5, K2O
CROP_NPK = {
    "rice": {"N": (100, 120), "P2O5": (50, 60), "K2O": (40, 60)},
    "wheat": {"N": (120, 150), "P2O5": (50, 60), "K2O": (40, 60)},
    "maize": {"N": (120, 150), "P2O5": (60, 75), "K2O": (40, 60)},
    "bajra": {"N": (60, 80), "P2O5": (30, 40), "K2O": (20, 40)},
    "jowar": {"N": (80, 100), "P2O5": (40, 50), "K2O": (30, 40)},
    "sugarcane": {"N": (250, 300), "P2O5": (80, 100), "K2O": (60, 120)},
    "cotton": {"N": (100, 150), "P2O5": (50, 60), "K2O": (50, 60)},
    "chickpea": {"N": (20, 25), "P2O5": (40, 60), "K2O": (20, 40)},
    "pigeonpea": {"N": (20, 25), "P2O5": (40, 50), "K2O": (20, 30)},
    "greengram": {"N": (15, 20), "P2O5": (40, 50), "K2O": (20, 20)},
    "blackgram": {"N": (15, 20), "P2O5": (40, 50), "K2O": (20, 20)},
    "soybean": {"N": (20, 30), "P2O5": (60, 80), "K2O": (30, 40)},
    "groundnut": {"N": (20, 25), "P2O5": (40, 50), "K2O": (40, 50)},
    "mustard": {"N": (80, 100), "P2O5": (40, 60), "K2O": (20, 40)},
    "tomato": {"N": (100, 150), "P2O5": (60, 100), "K2O": (60, 100)},
    "potato": {"N": (150, 180), "P2O5": (80, 100), "K2O": (100, 150)},
    "onion": {"N": (100, 120), "P2O5": (50, 60), "K2O": (50, 80)},
}

# Split schedules: list of (timing, stage key, share of N, share of P, share of K)
SCHEDULES = {
    "rice": [("Basal, at transplanting", "seedling", 0.5, 1.0, 0.5), ("Active tillering (about 20-25 days after transplanting)", "vegetative", 0.25, 0, 0), ("Panicle initiation (about 45-50 days)", "flowering", 0.25, 0, 0.5)],
    "wheat": [("Basal, at sowing", "seedling", 0.5, 1.0, 1.0), ("Crown root initiation (about 21 days, with first irrigation)", "vegetative", 0.25, 0, 0), ("Late tillering / jointing (about 40-45 days)", "vegetative", 0.25, 0, 0)],
    "maize": [("Basal, at sowing", "seedling", 0.34, 1.0, 1.0), ("Knee-high stage (about 30 days)", "vegetative", 0.33, 0, 0), ("Just before tasseling (about 50-55 days)", "flowering", 0.33, 0, 0)],
    "cotton": [("Basal, at sowing", "seedling", 0.34, 1.0, 0.5), ("Squaring (about 45 days)", "vegetative", 0.33, 0, 0.5), ("Flowering (about 75 days)", "flowering", 0.33, 0, 0)],
    "sugarcane": [("Basal, at planting", "seedling", 0.0, 1.0, 0.5), ("About 30 days after planting", "vegetative", 0.34, 0, 0), ("About 60 days", "vegetative", 0.33, 0, 0), ("About 90 days (with earthing up)", "vegetative", 0.33, 0, 0.5)],
    "potato": [("Basal, at planting", "seedling", 0.5, 1.0, 1.0), ("Earthing up (about 25-30 days)", "vegetative", 0.5, 0, 0)],
    "tomato": [("Basal, at transplanting", "seedling", 0.34, 1.0, 0.5), ("About 30 days after transplanting", "vegetative", 0.33, 0, 0), ("Flowering / first fruit set", "flowering", 0.33, 0, 0.5)],
    "onion": [("Basal, at transplanting", "seedling", 0.5, 1.0, 1.0), ("About 30-45 days after transplanting", "vegetative", 0.5, 0, 0)],
    "mustard": [("Basal, at sowing", "seedling", 0.5, 1.0, 1.0), ("At first irrigation (about 25-30 days)", "vegetative", 0.5, 0, 0)],
}
LEGUME_SCHEDULE = [("Basal, at sowing (with Rhizobium + PSB seed treatment)", "seedling", 1.0, 1.0, 1.0)]
DEFAULT_SCHEDULE = [("Basal, at sowing", "seedling", 0.5, 1.0, 1.0), ("Active vegetative growth", "vegetative", 0.5, 0, 0)]
LEGUMES = {"chickpea", "pigeonpea", "greengram", "blackgram", "soybean", "groundnut"}

ADJUST = {"low": 1.25, "medium": 1.0, "high": 0.75}


def rate(nutrient: str, value: float) -> str:
    band = RATINGS[nutrient]
    if value < band["low"]:
        return "low"
    if value > band["high"]:
        return "high"
    return "medium"


def ph_class(ph: float) -> tuple[str, str]:
    if ph < 5.5:
        return "strongly acidic", "Most nutrients are less available; aluminium/iron toxicity possible. Liming (agricultural lime or dolomite class) based on a lab lime-requirement test is usually advised."
    if ph < 6.5:
        return "slightly acidic", "Suitable for most crops. Acid-sensitive crops may benefit from liming based on a lime-requirement test."
    if ph <= 7.5:
        return "neutral", "Ideal range for nutrient availability for most crops."
    if ph <= 8.5:
        return "slightly alkaline", "Zinc, iron and phosphorus availability may be reduced. Add organic matter; watch for micronutrient deficiency."
    return "strongly alkaline (possibly sodic)", "Likely sodic soil. Gypsum application based on a lab gypsum-requirement test and good drainage are usually advised."


def ec_class(ec: float) -> tuple[str, str]:
    if ec < 1.0:
        return "normal", "No salinity problem."
    if ec < 2.0:
        return "slightly saline", "Sensitive crops (e.g. beans, onion) may be affected."
    if ec < 4.0:
        return "moderately saline", "Yield of many crops is reduced; prefer salt-tolerant crops and improve drainage."
    return "strongly saline", "Only salt-tolerant crops perform; leaching and drainage are needed. Consult the local soil-testing lab."
