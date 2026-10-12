"""
SAMPLE input catalogue for the order-request prototype.

These are generic product CATEGORIES (no brands, no prices). They are sample
data to demonstrate the order-request flow; they are not linked to any real
dealer, and no payment is taken. Price and availability are confirmed by the
dealer when the request is processed.
"""

CATALOG = [
    {"product_id": "SEED-PAD", "category": "Seeds", "name": "Paddy seed (certified, choose variety locally)", "unit": "kg"},
    {"product_id": "SEED-WHT", "category": "Seeds", "name": "Wheat seed (certified, choose variety locally)", "unit": "kg"},
    {"product_id": "SEED-CHK", "category": "Seeds", "name": "Chickpea seed (certified)", "unit": "kg"},
    {"product_id": "SEED-TOM", "category": "Seeds", "name": "Tomato seed (hybrid, certified)", "unit": "g"},
    {"product_id": "FERT-N", "category": "Fertilizer", "name": "Nitrogenous fertilizer (urea class)", "unit": "bag (45 kg)"},
    {"product_id": "FERT-P", "category": "Fertilizer", "name": "Phosphatic fertilizer (DAP / SSP class)", "unit": "bag (50 kg)"},
    {"product_id": "FERT-K", "category": "Fertilizer", "name": "Potassic fertilizer (MOP class)", "unit": "bag (50 kg)"},
    {"product_id": "FERT-ZN", "category": "Fertilizer", "name": "Zinc sulphate class micronutrient", "unit": "kg"},
    {"product_id": "ORG-VC", "category": "Organic inputs", "name": "Vermicompost", "unit": "bag (50 kg)"},
    {"product_id": "BIO-RHZ", "category": "Organic inputs", "name": "Rhizobium culture (seed treatment)", "unit": "packet"},
    {"product_id": "BIO-TRI", "category": "Organic inputs", "name": "Trichoderma-based biofungicide", "unit": "kg"},
    {"product_id": "BIO-NEEM", "category": "Organic inputs", "name": "Neem-based biopesticide", "unit": "litre"},
    {"product_id": "TOOL-TRAP", "category": "Tools", "name": "Yellow sticky traps", "unit": "pack of 10"},
    {"product_id": "TOOL-PPE", "category": "Tools", "name": "Spraying safety kit (gloves, mask, goggles)", "unit": "kit"},
    {"product_id": "TOOL-MULCH", "category": "Tools", "name": "Plastic mulch film", "unit": "roll"},
]

CATALOG_BY_ID = {p["product_id"]: p for p in CATALOG}

# Approximate safe storage life in days, by storage type. Depends heavily on moisture
# content at storage, pests and hygiene - these are planning estimates only.
SHELF_LIFE_DAYS = {
    "wheat": {"ambient": 270, "warehouse": 365, "silo": 365, "cold": 365},
    "rice": {"ambient": 270, "warehouse": 365, "silo": 365, "cold": 365},
    "maize": {"ambient": 150, "warehouse": 240, "silo": 270, "cold": 270},
    "bajra": {"ambient": 150, "warehouse": 240, "silo": 270, "cold": 270},
    "jowar": {"ambient": 180, "warehouse": 270, "silo": 300, "cold": 300},
    "chickpea": {"ambient": 180, "warehouse": 300, "silo": 300, "cold": 365},
    "pigeonpea": {"ambient": 180, "warehouse": 300, "silo": 300, "cold": 365},
    "greengram": {"ambient": 150, "warehouse": 270, "silo": 270, "cold": 365},
    "blackgram": {"ambient": 150, "warehouse": 270, "silo": 270, "cold": 365},
    "soybean": {"ambient": 150, "warehouse": 240, "silo": 240, "cold": 300},
    "groundnut": {"ambient": 120, "warehouse": 180, "silo": 180, "cold": 300},
    "mustard": {"ambient": 240, "warehouse": 300, "silo": 300, "cold": 365},
    "cotton": {"ambient": 270, "warehouse": 365, "silo": 365, "cold": 365},
    "potato": {"ambient": 60, "warehouse": 75, "silo": 60, "cold": 210},
    "onion": {"ambient": 120, "warehouse": 150, "silo": 120, "cold": 210},
    "tomato": {"ambient": 7, "warehouse": 7, "silo": 7, "cold": 21},
    "sugarcane": {"ambient": 2, "warehouse": 2, "silo": 2, "cold": 2},
}
SHELF_LIFE_BASIS = ("approximate planning values for well-dried, clean produce; actual storage life depends on moisture "
                    "content, temperature, pests and hygiene. Inspect stored produce regularly.")
