"""
Crop reference knowledge used by planning, rotation, yield and profit modules.

BASIS AND LIMITS (also returned in API responses):
- Yield ranges (t/ha) are approximate typical farm-level ranges for India,
  informed by national average yields published in the Government of India
  "Agricultural Statistics at a Glance" series. Actual yields vary widely by
  state, variety, irrigation and season. They are reference ranges, NOT a
  trained yield model.
- Prices: for crops with a Minimum Support Price (MSP) the reference price is
  the MSP announced by the Government of India (Kharif 2024-25 / Rabi
  marketing season 2025-26; sugarcane = FRP 2024-25). Market prices can be
  above or below MSP; verify the current season's MSP at https://agriwelfare.gov.in.
  Crops without MSP (vegetables) use a wide illustrative range and are labeled so.
- Water need (mm per season) is an approximate crop water requirement range.
"""

CROPS = {
    # name: family, seasons, water class, seasonal water need mm, yield t/ha (low, high), price Rs/quintal (low, high), price basis
    "rice":      {"family": "Poaceae (cereal)", "seasons": ["kharif"], "water": "very high", "water_mm": (1100, 1300), "yield_t_ha": (2.5, 4.5), "price_q": (2300, 2300), "price_basis": "MSP 2024-25 (common paddy)"},
    "wheat":     {"family": "Poaceae (cereal)", "seasons": ["rabi"], "water": "medium", "water_mm": (450, 650), "yield_t_ha": (3.0, 4.5), "price_q": (2425, 2425), "price_basis": "MSP RMS 2025-26"},
    "maize":     {"family": "Poaceae (cereal)", "seasons": ["kharif", "rabi"], "water": "medium", "water_mm": (500, 800), "yield_t_ha": (2.5, 4.5), "price_q": (2225, 2225), "price_basis": "MSP 2024-25"},
    "bajra":     {"family": "Poaceae (millet)", "seasons": ["kharif"], "water": "low", "water_mm": (250, 400), "yield_t_ha": (1.2, 2.0), "price_q": (2625, 2625), "price_basis": "MSP 2024-25"},
    "jowar":     {"family": "Poaceae (millet)", "seasons": ["kharif", "rabi"], "water": "low", "water_mm": (400, 500), "yield_t_ha": (0.9, 1.5), "price_q": (3371, 3371), "price_basis": "MSP 2024-25 (hybrid)"},
    "sugarcane": {"family": "Poaceae (grass)", "seasons": ["annual"], "water": "very high", "water_mm": (1500, 2500), "yield_t_ha": (60, 90), "price_q": (340, 340), "price_basis": "FRP 2024-25"},
    "cotton":    {"family": "Malvaceae", "seasons": ["kharif"], "water": "medium-high", "water_mm": (700, 1300), "yield_t_ha": (1.0, 2.0), "price_q": (7121, 7121), "price_basis": "MSP 2024-25 (medium staple kapas)"},
    "chickpea":  {"family": "Fabaceae (legume)", "seasons": ["rabi"], "water": "low", "water_mm": (250, 350), "yield_t_ha": (0.8, 1.4), "price_q": (5650, 5650), "price_basis": "MSP RMS 2025-26 (gram)"},
    "pigeonpea": {"family": "Fabaceae (legume)", "seasons": ["kharif"], "water": "low", "water_mm": (350, 650), "yield_t_ha": (0.7, 1.1), "price_q": (7550, 7550), "price_basis": "MSP 2024-25 (tur/arhar)"},
    "greengram": {"family": "Fabaceae (legume)", "seasons": ["kharif", "zaid"], "water": "low", "water_mm": (250, 350), "yield_t_ha": (0.4, 0.8), "price_q": (8682, 8682), "price_basis": "MSP 2024-25 (moong)"},
    "blackgram": {"family": "Fabaceae (legume)", "seasons": ["kharif", "zaid"], "water": "low", "water_mm": (250, 350), "yield_t_ha": (0.5, 0.8), "price_q": (7400, 7400), "price_basis": "MSP 2024-25 (urad)"},
    "soybean":   {"family": "Fabaceae (legume)", "seasons": ["kharif"], "water": "medium", "water_mm": (450, 700), "yield_t_ha": (0.9, 1.5), "price_q": (4892, 4892), "price_basis": "MSP 2024-25 (yellow)"},
    "groundnut": {"family": "Fabaceae (legume)", "seasons": ["kharif", "zaid"], "water": "medium", "water_mm": (500, 700), "yield_t_ha": (1.2, 2.2), "price_q": (6783, 6783), "price_basis": "MSP 2024-25"},
    "mustard":   {"family": "Brassicaceae", "seasons": ["rabi"], "water": "low", "water_mm": (240, 400), "yield_t_ha": (1.0, 1.6), "price_q": (5950, 5950), "price_basis": "MSP RMS 2025-26 (rapeseed-mustard)"},
    "tomato":    {"family": "Solanaceae", "seasons": ["rabi", "kharif", "zaid"], "water": "medium", "water_mm": (600, 800), "yield_t_ha": (20, 35), "price_q": (800, 2500), "price_basis": "illustrative range only - no MSP, prices are highly volatile"},
    "potato":    {"family": "Solanaceae", "seasons": ["rabi"], "water": "medium", "water_mm": (500, 700), "yield_t_ha": (20, 30), "price_q": (800, 1800), "price_basis": "illustrative range only - no MSP, prices are volatile"},
    "onion":     {"family": "Amaryllidaceae", "seasons": ["rabi", "kharif"], "water": "medium", "water_mm": (350, 550), "yield_t_ha": (15, 25), "price_q": (1000, 2500), "price_basis": "illustrative range only - no MSP, prices are highly volatile"},
}

SEASON_INFO = {
    "kharif": {"label": "Kharif (monsoon)", "sowing": "June - July", "harvest": "September - October", "months": [6, 7, 8, 9, 10]},
    "rabi": {"label": "Rabi (winter)", "sowing": "October - December", "harvest": "February - April", "months": [10, 11, 12, 1, 2, 3]},
    "zaid": {"label": "Zaid (summer)", "sowing": "March - April", "harvest": "May - June", "months": [3, 4, 5, 6]},
}

NEXT_SEASON = {"kharif": "rabi", "rabi": "zaid", "zaid": "kharif"}

WATER_RANK = {"low": 1, "medium": 2, "medium-high": 3, "high": 3, "very high": 4}

# Water availability the farmer reports -> highest water class that is realistic
WATER_AVAILABILITY_MAX = {"rainfed": 2, "limited": 2, "moderate": 3, "assured": 4}


def current_season(month: int) -> str:
    if month in (6, 7, 8, 9):
        return "kharif"
    if month in (10, 11, 12, 1, 2):
        return "rabi"
    return "zaid"
