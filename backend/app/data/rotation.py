"""
Crop rotation knowledge table (documented, rule-based).

Rules applied (each one is reported back in the API response when it fires):
  R1 same crop again            -> -3  (builds up crop-specific pests/diseases, mines the same nutrients)
  R2 same botanical family      -> -2  (families share many pests and pathogens)
  R3 legume after non-legume    -> +2  (biological nitrogen fixation benefits the next crop)
  R4 cereal after legume        -> +1  (cereal uses residual nitrogen)
  R5 known good sequence        -> +2  (widely practiced Indian cropping sequences)
  R6 shared serious disease     -> -2  (see SHARED_DISEASES)
  R7 break crop for previous    -> +1  (see BREAK_CROPS)
Scores are relative rankings, not agronomic certainties.
"""

LEGUMES = {"chickpea", "pigeonpea", "greengram", "blackgram", "soybean", "groundnut"}
CEREALS = {"rice", "wheat", "maize", "bajra", "jowar"}

GOOD_SEQUENCES = {
    ("rice", "wheat"), ("rice", "chickpea"), ("rice", "mustard"), ("rice", "potato"), ("rice", "greengram"),
    ("maize", "wheat"), ("maize", "chickpea"), ("maize", "potato"),
    ("soybean", "wheat"), ("soybean", "chickpea"), ("cotton", "wheat"), ("cotton", "chickpea"),
    ("groundnut", "wheat"), ("pigeonpea", "wheat"), ("bajra", "mustard"), ("bajra", "chickpea"),
    ("wheat", "greengram"), ("mustard", "greengram"), ("potato", "greengram"), ("chickpea", "maize"),
}

SHARED_DISEASES = {
    frozenset({"tomato", "potato"}): "late blight (Phytophthora infestans), early blight and bacterial wilt",
    frozenset({"cotton", "okra"}): "cotton leaf curl virus vectors (whitefly)",
    frozenset({"maize", "jowar"}): "stem borers and downy mildew",
}

BREAK_CROPS = {
    "mustard": "brassica residues have a biofumigant effect against some soil-borne pathogens",
    "onion": "breaks solanaceous and cereal disease cycles",
    "chickpea": "non-host for cereal diseases and adds nitrogen",
    "greengram": "short legume that breaks cereal pest cycles and adds nitrogen",
    "maize": "non-host for solanaceous wilt pathogens",
}


def rotation_score(previous: str, candidate: str, family_of) -> tuple[int, list[str]]:
    score, reasons = 0, []
    if candidate == previous:
        score -= 3
        reasons.append("R1: same crop as previous season - higher pest/disease carry-over")
    elif family_of(candidate) == family_of(previous):
        score -= 2
        reasons.append(f"R2: same family ({family_of(candidate)}) as {previous} - shared pests and pathogens")
    if candidate in LEGUMES and previous not in LEGUMES:
        score += 2
        reasons.append("R3: legume after a non-legume adds biologically fixed nitrogen")
    if candidate in CEREALS and previous in LEGUMES:
        score += 1
        reasons.append(f"R4: cereal can use residual nitrogen left by {previous}")
    if (previous, candidate) in GOOD_SEQUENCES:
        score += 2
        reasons.append(f"R5: {previous} followed by {candidate} is a widely practiced sequence")
    shared = SHARED_DISEASES.get(frozenset({previous, candidate}))
    if shared:
        score -= 2
        reasons.append(f"R6: shares {shared}")
    if candidate in BREAK_CROPS and candidate != previous:
        score += 1
        reasons.append(f"R7: break crop - {BREAK_CROPS[candidate]}")
    return score, reasons
