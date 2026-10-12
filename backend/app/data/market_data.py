"""
Market price sources.

LIVE: Agmarknet daily mandi prices via the Government of India Open Government
Data platform (data.gov.in), resource 9ef84268-d588-465a-a308-a864a43d0070
"Current Daily Price of Various Commodities from Various Markets (Mandi)".
Requires a free API key in the DATA_GOV_API_KEY environment variable.

STATIC FALLBACK: when no key is configured (or the API fails), the module shows
reference prices only - MSP values from app/data/crop_knowledge.py and wide
illustrative ranges for crops without MSP. These are clearly labeled and are
NOT current mandi prices.
"""

AGMARKNET_RESOURCE = "9ef84268-d588-465a-a308-a864a43d0070"
AGMARKNET_URL = f"https://api.data.gov.in/resource/{AGMARKNET_RESOURCE}"

# Commodity names as used by Agmarknet, keyed by our crop ids
AGMARKNET_NAMES = {
    "rice": "Paddy(Dhan)(Common)", "wheat": "Wheat", "maize": "Maize", "bajra": "Bajra(Pearl Millet/Cumbu)",
    "jowar": "Jowar(Sorghum)", "cotton": "Cotton", "chickpea": "Bengal Gram(Gram)(Whole)", "pigeonpea": "Arhar (Tur/Red Gram)(Whole)",
    "greengram": "Green Gram (Moong)(Whole)", "blackgram": "Black Gram (Urd Beans)(Whole)", "soybean": "Soyabean",
    "groundnut": "Groundnut", "mustard": "Mustard", "tomato": "Tomato", "potato": "Potato", "onion": "Onion",
    "sugarcane": "Sugarcane",
}
