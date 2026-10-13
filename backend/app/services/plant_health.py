"""
Plant Health Score: combines the image result with soil, weather and growth-stage
inputs when they are available. Documented formula (kept server-side; the API returns only the score):

    components (each 0-100, higher = healthier):
      image   = image health score from the leaf photo                      weight 0.50
      stage   = 100 - (100 - image) x stage_sensitivity                     weight 0.15
                (damage matters more at flowering than at maturity)
      soil    = % of tested soil parameters in the favorable range          weight 0.20
      weather = 100 / 60 / 25 for low / medium / high weather disease risk  weight 0.15
                (risk for the predicted pathogen group, or the highest risk if healthy)

    Plant Health Score = sum(weight x component) / sum(weights of AVAILABLE components)

Missing components are left out and the remaining weights are re-normalized.
This is a transparent prototype index, not a validated agronomic measure.
"""
from app.data.crop_calendar import STAGE_SENSITIVITY

WEIGHTS = {"image": 0.50, "stage": 0.15, "soil": 0.20, "weather": 0.15}
RISK_SCORE = {"low": 100, "medium": 60, "high": 25}
FORMULA = ("weighted mean of available components: image 0.50, growth stage 0.15, soil 0.20, weather 0.15; "
           "missing components are excluded and weights re-normalized")

PATHOGEN_TO_RISK_GROUP = {
    "oomycete (water mould)": "late_blight",
    "fungus": "fungal_leaf",
    "bacterium": "bacterial",
    "virus": "viral_vectors",
}


def combine(image_score: int | None, growth_stage: str | None, soil_score: int | None,
            weather_risk: dict | None, pathogen_type: str | None) -> dict:
    components = []

    def add(name, label, value, detail):
        components.append({"name": name, "label": label, "value": value, "weight": WEIGHTS[name], "used": value is not None, "detail": detail})

    add("image", "Leaf photo", image_score, "image health score from the leaf analysis")

    stage_value, stage_detail = None, "growth stage not provided"
    if image_score is not None and growth_stage in STAGE_SENSITIVITY:
        sens = STAGE_SENSITIVITY[growth_stage]
        stage_value = round(100 - (100 - image_score) * sens)
        stage_detail = f"{growth_stage} stage, sensitivity {sens}"
    add("stage", "Growth stage", stage_value, stage_detail)

    add("soil", "Soil test", soil_score, "share of tested soil parameters in favorable range" if soil_score is not None else "no soil test saved for this land")

    weather_value, weather_detail = None, "no location / weather unavailable"
    if weather_risk:
        group = PATHOGEN_TO_RISK_GROUP.get(pathogen_type or "")
        if group and group in weather_risk:
            level = weather_risk[group]
            weather_detail = f"{level} weather risk for {group.replace('_', ' ')} in the next 72 hours"
        else:
            order = ["low", "medium", "high"]
            level = max(weather_risk.values(), key=order.index)
            weather_detail = f"highest weather disease risk in the next 72 hours is {level}"
        weather_value = RISK_SCORE[level]
    add("weather", "Weather", weather_value, weather_detail)

    used = [c for c in components if c["used"]]
    if not used:
        return {"score": None, "components": components, "formula": FORMULA, "basis": "not computed - no inputs available"}
    total_w = sum(c["weight"] for c in used)
    score = round(sum(c["weight"] * c["value"] for c in used) / total_w)
    for c in components:
        c["effective_weight"] = round(c["weight"] / total_w, 3) if c["used"] else 0
    return {
        "score": score,
        "band": "good" if score >= 75 else "fair" if score >= 50 else "poor",
        "components": components,
        "formula": FORMULA,
        "basis": "transparent prototype index combining image, growth stage, soil and weather inputs - not a validated agronomic measure",
    }


def public_view(result: dict | None) -> dict | None:
    """What the app shows: the score, its band and which inputs were available - not the weights or the formula."""
    if not result:
        return result
    return {
        "score": result.get("score"),
        "band": result.get("band"),
        "components": [{"name": c["name"], "label": c["label"], "value": c["value"], "used": c["used"]}
                       for c in result.get("components", [])],
    }
