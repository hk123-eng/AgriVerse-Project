"""
Heuristic crop-suitability reference data.

NOTE ON HONESTY: This is a rule-based nearest-match heuristic over commonly
published agronomic ranges (N/P/K, temperature, humidity, pH, rainfall) —
NOT a trained ML model. The original project plan scopes "AI Crop
Recommendation & Planning" as a later module; this table exists only so the
Crop Advisor screen already present in the frontend has a working,
transparent backend instead of being broken or silently mocked. Replace with
a properly trained/evaluated model when that module is built for real.
"""

CROP_RANGES = {
    "Rice":      {"N": (80, 120), "P": (35, 60), "K": (35, 45), "temp": (20, 35), "humidity": (70, 90), "ph": (5.5, 7.0), "rainfall": (100, 300), "season": "Kharif", "water": "High", "yield": "3.5-5.5 t/acre"},
    "Wheat":     {"N": (100, 150), "P": (40, 60), "K": (30, 50), "temp": (10, 25), "humidity": (50, 70), "ph": (6.0, 7.5), "rainfall": (50, 100), "season": "Rabi", "water": "Medium", "yield": "1.8-2.5 t/acre"},
    "Maize":     {"N": (80, 120), "P": (40, 60), "K": (20, 40), "temp": (18, 32), "humidity": (50, 75), "ph": (5.8, 7.0), "rainfall": (60, 110), "season": "Kharif", "water": "Medium", "yield": "2.5-3.5 t/acre"},
    "Cotton":    {"N": (100, 140), "P": (30, 50), "K": (30, 50), "temp": (21, 35), "humidity": (50, 80), "ph": (6.0, 8.0), "rainfall": (60, 110), "season": "Kharif", "water": "Medium", "yield": "0.6-0.9 t/acre"},
    "Sugarcane": {"N": (150, 200), "P": (40, 70), "K": (60, 100), "temp": (20, 38), "humidity": (60, 85), "ph": (6.0, 7.5), "rainfall": (100, 200), "season": "Kharif", "water": "Very High", "yield": "30-45 t/acre"},
    "Tomato":    {"N": (60, 100), "P": (40, 60), "K": (40, 60), "temp": (18, 29), "humidity": (50, 70), "ph": (6.0, 6.8), "rainfall": (40, 90), "season": "Rabi/Zaid", "water": "Medium", "yield": "8-12 t/acre"},
    "Potato":    {"N": (100, 140), "P": (50, 70), "K": (100, 140), "temp": (15, 24), "humidity": (60, 80), "ph": (5.0, 6.5), "rainfall": (40, 80), "season": "Rabi", "water": "Medium", "yield": "8-10 t/acre"},
    "Onion":     {"N": (60, 100), "P": (40, 60), "K": (40, 60), "temp": (13, 28), "humidity": (55, 75), "ph": (6.0, 7.0), "rainfall": (35, 80), "season": "Rabi", "water": "Medium", "yield": "6-9 t/acre"},
}


def score_crop(rng: dict, n: float, p: float, k: float, temp: float, humidity: float, ph: float, rainfall: float) -> float:
    """Simple nearest-range match: 1.0 if inside range, decays as inputs move
    away from the range boundary. Averaged across all 7 factors."""
    def factor(value, lo, hi):
        if lo <= value <= hi:
            return 1.0
        span = max(hi - lo, 1e-6)
        dist = min(abs(value - lo), abs(value - hi))
        return max(0.0, 1.0 - dist / (span * 1.5))

    scores = [
        factor(n, *rng["N"]),
        factor(p, *rng["P"]),
        factor(k, *rng["K"]),
        factor(temp, *rng["temp"]),
        factor(humidity, *rng["humidity"]),
        factor(ph, *rng["ph"]),
        factor(rainfall, *rng["rainfall"]),
    ]
    return sum(scores) / len(scores)
