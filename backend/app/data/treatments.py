"""
Treatment knowledge table - one entry for EVERY label the disease classifier can output
(tests/test_treatments.py asserts full coverage against the model's id2label).

RULES FOLLOWED
- Control guidance is given as a control TYPE and ACTIVE-INGREDIENT CLASS
  (e.g. "copper-based", "mancozeb-class protectant"), never a brand name and
  never an exact dose. Doses, intervals and pre-harvest intervals must be
  taken from the registered product label.
- Healthy plants get no pesticide.
- Content summarizes widely published extension guidance (e.g. ICAR/state
  agricultural university packages of practice and university plant-pathology
  extension fact sheets). Product registration differs by country and crop:
  in India, use only products registered with the Central Insecticides Board
  & Registration Committee (CIB&RC) for that crop and pest.
"""

SAFETY = [
    "Use only a product registered for this crop and problem; read and follow the label for dose, mixing and spray interval.",
    "Wear protective equipment while mixing and spraying: gloves, mask, long sleeves, eye protection; wash afterwards.",
    "Check the pre-harvest interval (days between last spray and harvest) on the label before spraying a crop near harvest.",
    "Do not spray in strong wind, before rain, or near water sources; keep children and animals away; dispose of empty containers safely.",
    "Rotate products with different modes of action (FRAC/IRAC groups) to slow resistance.",
]

CONFIRM = "Confirm the diagnosis and treatment with your local Krishi Vigyan Kendra (KVK) or agriculture officer before applying any pesticide."

HEALTHY_ADVICE = {
    "status": "healthy",
    "pathogen_type": None,
    "pathogen": None,
    "control_type": "None needed - do not apply pesticide to a healthy crop.",
    "active_ingredient_classes": [],
    "organic": [],
    "cultural": ["Keep scouting weekly, especially after rain or humid spells.", "Maintain balanced nutrition and irrigation."],
    "prevention": ["Field sanitation: remove crop residue and weeds that host pests.", "Use certified seed or planting material."],
}


def _healthy(crop: str) -> dict:
    return {"crop": crop, "condition": "Healthy", **HEALTHY_ADVICE}


def _d(crop, condition, pathogen_type, pathogen, control_type, classes, organic, cultural, prevention, note=None):
    return {
        "crop": crop, "condition": condition, "status": "diseased", "pathogen_type": pathogen_type, "pathogen": pathogen,
        "control_type": control_type, "active_ingredient_classes": classes, "organic": organic,
        "cultural": cultural, "prevention": prevention, "note": note,
    }


FUNGAL_PROTECTANT = "Protectant fungicide applied before or at first symptoms; systemic fungicide if spreading"

TREATMENTS = {
    "Apple Scab": _d("Apple", "Apple scab", "fungus", "Venturia inaequalis", FUNGAL_PROTECTANT,
        ["Captan or dithiocarbamate (mancozeb-class) protectant fungicides", "Sterol-inhibitor (DMI / triazole-class) systemic fungicides", "Strobilurin (QoI-class) fungicides"],
        ["Sulphur-based fungicides", "Copper-based fungicide or Bordeaux mixture at green-tip stage only"],
        ["Collect and destroy fallen leaves - the fungus survives winter in leaf litter", "Prune to open the canopy so leaves dry quickly"],
        ["Plant scab-resistant varieties", "Begin protective sprays from bud break in wet weather"]),
    "Apple with Black Rot": _d("Apple", "Black rot", "fungus", "Botryosphaeria obtusa (Diplodia seriata)", FUNGAL_PROTECTANT,
        ["Captan-class protectant fungicides", "Strobilurin (QoI-class) fungicides"],
        ["Copper-based fungicide during dormancy"],
        ["Prune out dead wood and cankers in dry weather", "Remove mummified fruit from the tree and ground"],
        ["Avoid tree wounds; keep trees vigorous", "Destroy prunings away from the orchard"]),
    "Cedar Apple Rust": _d("Apple", "Cedar apple rust", "fungus", "Gymnosporangium juniperi-virginianae (needs juniper/red cedar as alternate host)",
        "Protective sprays in spring while juniper galls release spores",
        ["Sterol-inhibitor (DMI / triazole-class) fungicides", "Mancozeb-class protectant fungicides"],
        ["Sulphur-based fungicides"],
        ["Remove nearby juniper/red cedar hosts or cut out their galls"],
        ["Plant rust-resistant apple varieties"],
        note="Rare in India because the juniper alternate host is uncommon near orchards; confirm the diagnosis locally."),
    "Healthy Apple": _healthy("Apple"),
    "Healthy Blueberry Plant": _healthy("Blueberry"),
    "Cherry with Powdery Mildew": _d("Cherry", "Powdery mildew", "fungus", "Podosphaera clandestina", "Fungicide at first sign of white powdery growth",
        ["Sulphur-class fungicides", "Sterol-inhibitor (DMI / triazole-class) fungicides", "Strobilurin (QoI-class) fungicides"],
        ["Wettable sulphur", "Potassium bicarbonate sprays", "Neem oil"],
        ["Prune to improve airflow and sunlight", "Avoid excess nitrogen that drives soft growth"],
        ["Remove root suckers and water shoots that get infected first"]),
    "Healthy Cherry Plant": _healthy("Cherry"),
    "Corn (Maize) with Cercospora and Gray Leaf Spot": _d("Maize", "Gray leaf spot (Cercospora)", "fungus", "Cercospora zeae-maydis",
        "Foliar fungicide only if lesions reach the upper leaves before tasseling",
        ["Strobilurin (QoI-class) fungicides", "Sterol-inhibitor (DMI / triazole-class) fungicides"],
        ["No reliable organic spray - rely on rotation and residue management"],
        ["Rotate away from maize for at least one season", "Bury or remove infected crop residue"],
        ["Grow tolerant hybrids", "Avoid continuous maize in humid areas"]),
    "Corn (Maize) with Common Rust": _d("Maize", "Common rust", "fungus", "Puccinia sorghi",
        "Usually managed with resistant hybrids; fungicide only if severe before tasseling",
        ["Sterol-inhibitor (DMI / triazole-class) fungicides", "Strobilurin (QoI-class) fungicides", "Mancozeb-class protectant fungicides"],
        ["No reliable organic spray - use resistant hybrids"],
        ["Sow at the recommended time; late-sown crops are more affected"],
        ["Grow rust-resistant hybrids"]),
    "Corn (Maize) with Northern Leaf Blight": _d("Maize", "Northern leaf blight (Turcicum leaf blight)", "fungus", "Exserohilum turcicum",
        FUNGAL_PROTECTANT,
        ["Mancozeb-class protectant fungicides", "Sterol-inhibitor (DMI / triazole-class) fungicides", "Strobilurin (QoI-class) fungicides"],
        ["Trichoderma-based biocontrol for seed/soil (limited effect on leaves)"],
        ["Rotate crops and manage infected residue", "Avoid dense planting"],
        ["Grow resistant hybrids"]),
    "Healthy Corn (Maize) Plant": _healthy("Maize"),
    "Grape with Black Rot": _d("Grape", "Black rot", "fungus", "Guignardia bidwellii", "Protective sprays from early shoot growth to about 4 weeks after bloom",
        ["Mancozeb-class protectant fungicides", "Sterol-inhibitor (DMI / triazole-class) fungicides", "Strobilurin (QoI-class) fungicides"],
        ["Copper-based fungicides (limited effectiveness)"],
        ["Remove mummified berries and infected canes", "Open the canopy for airflow"],
        ["Destroy prunings and mummies before bud break"]),
    "Grape with Esca (Black Measles)": _d("Grape", "Esca (black measles)", "fungus (trunk disease complex)", "Phaeomoniella chlamydospora, Phaeoacremonium spp. and others",
        "No curative spray exists - manage by removing infected wood and protecting pruning wounds",
        ["Pruning-wound protectant fungicides registered for grapevine trunk diseases"],
        ["Trichoderma-based pruning-wound protectants"],
        ["Cut out infected wood well below symptoms; retrain a new trunk from a healthy shoot", "Prune in dry weather"],
        ["Protect large pruning wounds immediately", "Remove and burn dead vines"],
        note="Leaf symptoms come and go between years; the problem is in the wood."),
    "Grape with Isariopsis Leaf Spot": _d("Grape", "Leaf blight (Isariopsis leaf spot)", "fungus", "Pseudocercospora vitis", FUNGAL_PROTECTANT,
        ["Mancozeb-class protectant fungicides", "Copper-based fungicides"],
        ["Copper-based fungicide (Bordeaux mixture)"],
        ["Remove and destroy infected leaves", "Improve canopy airflow"],
        ["Field sanitation after harvest"]),
    "Healthy Grape Plant": _healthy("Grape"),
    "Orange with Citrus Greening": _d("Citrus", "Citrus greening (Huanglongbing)", "bacterium (phloem-limited)", "Candidatus Liberibacter asiaticus, spread by the Asian citrus psyllid",
        "No cure - remove infected trees and control the psyllid vector",
        ["Insecticide classes registered against citrus psyllid (for the vector, not the disease)"],
        ["Neem-based sprays and kaolin clay against psyllids"],
        ["Remove and destroy infected trees to protect neighbouring trees", "Control psyllids on new flush"],
        ["Plant certified disease-free nursery stock", "Inspect new flush regularly for psyllids"],
        note="Nutrient sprays can hide symptoms but do not cure the infection."),
    "Peach with Bacterial Spot": _d("Peach", "Bacterial spot", "bacterium", "Xanthomonas arboricola pv. pruni", "Copper-based bactericide sprays (mainly preventive)",
        ["Copper-based bactericides"],
        ["Copper-based sprays permitted in organic production"],
        ["Avoid excess nitrogen", "Use windbreaks to reduce leaf injury"],
        ["Plant tolerant varieties", "Avoid overhead irrigation"]),
    "Healthy Peach Plant": _healthy("Peach"),
    "Bell Pepper with Bacterial Spot": _d("Bell pepper", "Bacterial spot", "bacterium", "Xanthomonas spp. (X. euvesicatoria and related)",
        "Copper-based bactericide, often combined with a mancozeb-class protectant (copper-resistant strains are common)",
        ["Copper-based bactericides", "Copper plus mancozeb-class combinations"],
        ["Copper-based sprays", "Bacillus-based biological bactericides"],
        ["Remove infected plants and debris", "Avoid overhead irrigation and working in wet fields"],
        ["Use certified disease-free seed or hot-water treated seed", "Rotate 2-3 years away from pepper and tomato"]),
    "Healthy Bell Pepper Plant": _healthy("Bell pepper"),
    "Potato with Early Blight": _d("Potato", "Early blight", "fungus", "Alternaria solani", FUNGAL_PROTECTANT,
        ["Mancozeb or chlorothalonil-class protectant fungicides", "Strobilurin (QoI-class) fungicides", "Sterol-inhibitor (DMI / triazole-class) fungicides"],
        ["Copper-based fungicides", "Bacillus subtilis-based biofungicides"],
        ["Remove infected lower leaves and volunteer plants", "Give balanced nitrogen and potassium - stressed plants get more early blight"],
        ["Rotate 2-3 years away from potato and tomato", "Destroy haulms after harvest"]),
    "Potato with Late Blight": _d("Potato", "Late blight", "oomycete (water mould)", "Phytophthora infestans",
        "Urgent: protectant sprays before infection; oomycete-specific systemic fungicides when weather risk is high",
        ["Mancozeb or chlorothalonil-class protectant fungicides", "Phenylamide (metalaxyl-class) systemics - resistance is common, always in mixtures",
         "Cymoxanil-class and CAA (dimethomorph-class) anti-oomycete fungicides"],
        ["Copper-based fungicides"],
        ["Remove and destroy infected plants immediately; do not leave cull piles", "Earth up tubers well; kill haulms 2 weeks before harvest"],
        ["Plant certified disease-free seed tubers", "Watch late-blight weather alerts (cool, very humid days)"],
        note="Late blight can destroy a field within days in cool, wet weather - act quickly and warn neighbours."),
    "Healthy Potato Plant": _healthy("Potato"),
    "Healthy Raspberry Plant": _healthy("Raspberry"),
    "Healthy Soybean Plant": _healthy("Soybean"),
    "Squash with Powdery Mildew": _d("Squash", "Powdery mildew", "fungus", "Podosphaera xanthii", "Fungicide at first white spots on leaves",
        ["Sulphur-class fungicides", "Sterol-inhibitor (DMI / triazole-class) fungicides", "Strobilurin (QoI-class) fungicides"],
        ["Wettable sulphur (avoid above 32 C - can burn cucurbit leaves)", "Potassium bicarbonate sprays", "Neem oil"],
        ["Space plants for airflow", "Remove heavily infected leaves"],
        ["Grow tolerant varieties"]),
    "Strawberry with Leaf Scorch": _d("Strawberry", "Leaf scorch", "fungus", "Diplocarpon earlianum", FUNGAL_PROTECTANT,
        ["Captan-class protectant fungicides", "Strobilurin (QoI-class) fungicides"],
        ["Copper-based fungicides"],
        ["Remove old infected leaves after harvest (bed renovation)", "Use drip instead of overhead irrigation"],
        ["Plant disease-free runners", "Avoid overcrowded beds"]),
    "Healthy Strawberry Plant": _healthy("Strawberry"),
    "Tomato with Bacterial Spot": _d("Tomato", "Bacterial spot", "bacterium", "Xanthomonas spp.",
        "Copper-based bactericide, often combined with a mancozeb-class protectant (copper-resistant strains are common)",
        ["Copper-based bactericides", "Copper plus mancozeb-class combinations"],
        ["Copper-based sprays", "Bacillus-based biological bactericides"],
        ["Remove infected plants and debris", "Avoid overhead irrigation and handling wet plants"],
        ["Use certified or hot-water treated seed", "Rotate 2-3 years away from tomato and pepper"]),
    "Tomato with Early Blight": _d("Tomato", "Early blight", "fungus", "Alternaria solani / A. linariae", FUNGAL_PROTECTANT,
        ["Mancozeb or chlorothalonil-class protectant fungicides", "Strobilurin (QoI-class) fungicides", "Sterol-inhibitor (DMI / triazole-class) fungicides"],
        ["Copper-based fungicides", "Bacillus subtilis-based biofungicides"],
        ["Remove infected lower leaves", "Stake plants and mulch so soil does not splash onto leaves"],
        ["Rotate 2-3 years away from tomato, potato and brinjal", "Destroy crop residue after harvest"]),
    "Tomato with Late Blight": _d("Tomato", "Late blight", "oomycete (water mould)", "Phytophthora infestans",
        "Urgent: protectant sprays before infection; oomycete-specific systemic fungicides when weather risk is high",
        ["Mancozeb or chlorothalonil-class protectant fungicides", "Phenylamide (metalaxyl-class) systemics - resistance is common, always in mixtures",
         "Cymoxanil-class and CAA (dimethomorph-class) anti-oomycete fungicides"],
        ["Copper-based fungicides"],
        ["Remove and destroy infected plants immediately", "Do not grow tomato next to potato fields with late blight"],
        ["Use healthy transplants", "Watch late-blight weather alerts (cool, very humid days)"],
        note="Late blight spreads very fast in cool, wet weather - act quickly."),
    "Tomato with Leaf Mold": _d("Tomato", "Leaf mould", "fungus", "Passalora fulva (Cladosporium fulvum)", "Reduce humidity first; protectant fungicide if spreading",
        ["Chlorothalonil or mancozeb-class protectant fungicides", "Copper-based fungicides"],
        ["Copper-based fungicides"],
        ["Ventilate polyhouses and keep relative humidity below 85%", "Remove infected leaves; avoid wetting foliage"],
        ["Grow leaf-mould resistant varieties", "Clean and disinfect structures between crops"],
        note="Mostly a problem in polyhouses/greenhouses."),
    "Tomato with Septoria Leaf Spot": _d("Tomato", "Septoria leaf spot", "fungus", "Septoria lycopersici", FUNGAL_PROTECTANT,
        ["Chlorothalonil or mancozeb-class protectant fungicides", "Copper-based fungicides"],
        ["Copper-based fungicides"],
        ["Remove infected lower leaves", "Mulch and stake plants; avoid overhead watering"],
        ["Rotate 1-2 years away from tomato", "Control solanaceous weeds"]),
    "Tomato with Spider Mites or Two-spotted Spider Mite": _d("Tomato", "Two-spotted spider mite", "pest (mite)", "Tetranychus urticae",
        "Acaricide (miticide) only if mites are widespread; avoid broad-spectrum insecticides",
        ["Acaricide classes registered for mites on tomato (e.g. abamectin, spiromesifen or fenpyroximate classes) - rotate classes"],
        ["Strong water sprays on leaf undersides", "Neem oil or insecticidal soap", "Wettable sulphur", "Release of predatory mites where available"],
        ["Avoid water stress and dusty conditions", "Remove heavily infested leaves"],
        ["Avoid pyrethroid-class insecticides, which kill natural enemies and cause mite outbreaks"]),
    "Tomato with Target Spot": _d("Tomato", "Target spot", "fungus", "Corynespora cassiicola", FUNGAL_PROTECTANT,
        ["Chlorothalonil or mancozeb-class protectant fungicides", "Strobilurin (QoI-class) fungicides"],
        ["Copper-based fungicides"],
        ["Prune lower leaves for airflow", "Remove crop residue"],
        ["Rotate crops; avoid dense planting"]),
    "Tomato Yellow Leaf Curl Virus": _d("Tomato", "Tomato yellow leaf curl virus", "virus", "Begomovirus spread by whitefly (Bemisia tabaci)",
        "No cure - remove infected plants and manage the whitefly vector",
        ["Insecticide classes registered against whitefly on tomato (for the vector only)"],
        ["Yellow sticky traps", "Neem oil sprays against whitefly", "Insect-proof (40-50 mesh) net nurseries", "Reflective mulch"],
        ["Pull out and destroy infected plants early", "Remove weed hosts around the field"],
        ["Plant TYLCV-resistant varieties", "Raise whitefly-free seedlings under net"]),
    "Tomato Mosaic Virus": _d("Tomato", "Tomato mosaic virus", "virus", "Tobamovirus (ToMV), spread by hands, tools and seed",
        "No chemical control - sanitation is the only control",
        [],
        ["Disinfect tools and wash hands (soap, or a milk/skim-milk dip) between plants"],
        ["Remove and destroy infected plants", "Do not use tobacco products while handling plants"],
        ["Use certified or heat-treated seed", "Plant resistant varieties"]),
    "Healthy Tomato Plant": _healthy("Tomato"),
}

SUPPORTED_CROPS = sorted({t["crop"] for t in TREATMENTS.values()})
# Crops for which the model has at least one disease class (others are "healthy only")
CROPS_WITH_DISEASES = sorted({t["crop"] for t in TREATMENTS.values() if t["status"] == "diseased"})

# Map user-facing crop names to the classifier's crop names
CROP_ALIASES = {
    "maize": "Maize", "corn": "Maize", "tomato": "Tomato", "potato": "Potato", "apple": "Apple", "grape": "Grape",
    "pepper": "Bell pepper", "bell pepper": "Bell pepper", "capsicum": "Bell pepper", "orange": "Citrus", "citrus": "Citrus",
    "peach": "Peach", "cherry": "Cherry", "strawberry": "Strawberry", "squash": "Squash", "soybean": "Soybean",
    "blueberry": "Blueberry", "raspberry": "Raspberry",
}


def treatment_for(label: str) -> dict:
    entry = TREATMENTS.get(label)
    if entry is None:
        raise KeyError(f"No treatment entry for label '{label}'")
    return {**entry, "safety": SAFETY if entry["status"] == "diseased" else [], "confirm": CONFIRM}
