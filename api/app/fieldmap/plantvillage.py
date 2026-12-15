"""The 38 PlantVillage classes ("Crop___Disease") plus the Indian crops PlantVillage lacks (chilli, cotton,
groundnut, and the all-India model's rice, wheat, sugarcane, pulses, vegetables and fruit trees). A season's crop
decides which diseases its map and trends can show."""
from __future__ import annotations

import re

LABELS: tuple[str, ...] = (
    "Apple___Apple_scab", "Apple___Black_rot", "Apple___Cedar_apple_rust", "Apple___healthy",
    "Blueberry___healthy",
    "Cherry_(including_sour)___Powdery_mildew", "Cherry_(including_sour)___healthy",
    "Corn_(maize)___Cercospora_leaf_spot Gray_leaf_spot", "Corn_(maize)___Common_rust_",
    "Corn_(maize)___Northern_Leaf_Blight", "Corn_(maize)___healthy",
    "Grape___Black_rot", "Grape___Esca_(Black_Measles)", "Grape___Leaf_blight_(Isariopsis_Leaf_Spot)", "Grape___healthy",
    "Orange___Haunglongbing_(Citrus_greening)",
    "Peach___Bacterial_spot", "Peach___healthy",
    "Pepper,_bell___Bacterial_spot", "Pepper,_bell___healthy",
    "Potato___Early_blight", "Potato___Late_blight", "Potato___healthy",
    "Raspberry___healthy", "Soybean___healthy", "Squash___Powdery_mildew",
    "Strawberry___Leaf_scorch", "Strawberry___healthy",
    "Tomato___Bacterial_spot", "Tomato___Early_blight", "Tomato___Late_blight", "Tomato___Leaf_Mold",
    "Tomato___Septoria_leaf_spot", "Tomato___Spider_mites Two-spotted_spider_mite", "Tomato___Target_Spot",
    "Tomato___Tomato_Yellow_Leaf_Curl_Virus", "Tomato___Tomato_mosaic_virus", "Tomato___healthy",
)
# Not in PlantVillage; the multicrop model (model/multicrop) knows them. Chilli shares bacterial spot with bell pepper.
EXTRA_LABELS: tuple[str, ...] = (
    "Chilli___Bacterial_spot", "Chilli___Cercospora_leaf_spot", "Chilli___Leaf_curl_(mites_thrips)",
    "Chilli___Nutrient_deficiency", "Chilli___Powdery_mildew", "Chilli___healthy",
    "Cotton___Diseased", "Cotton___healthy",
    "Groundnut___Alternaria_leaf_spot", "Groundnut___Leaf_spot_(early_and_late)", "Groundnut___Rosette",
    "Groundnut___Rust", "Groundnut___healthy",
)
# The all-India model's other crops (model/multicrop/india_sets.py). Knowing a label is not permission to show it:
# a crop's disease names stay "unsure" until the crop is on DISEASE_NAMING_CROPS (docs/SAFETY.md).
INDIA_LABELS: tuple[str, ...] = (
    "Banana___Bract_mosaic_virus", "Banana___Cordana_leaf_spot", "Banana___Fusarium_wilt",
    "Banana___Insect_pest_damage", "Banana___Moko_(bacterial_wilt)", "Banana___Pestalotiopsis_leaf_spot",
    "Banana___Sigatoka", "Banana___healthy",
    "Bean___Angular_leaf_spot", "Bean___Rust", "Bean___healthy",
    "Black_gram___Anthracnose", "Black_gram___Leaf_crinkle_virus", "Black_gram___Powdery_mildew",
    "Black_gram___Yellow_mosaic_virus", "Black_gram___healthy",
    "Brinjal___Aphids_(pest)", "Brinjal___Cercospora_leaf_spot", "Brinjal___Collar_rot",
    "Brinjal___Little_leaf_(phytoplasma)", "Brinjal___Mite_damage_(pest)", "Brinjal___Mosaic_virus",
    "Brinjal___White_mold", "Brinjal___Wilt", "Brinjal___healthy",
    "Cabbage_cauliflower___Alternaria_leaf_spot", "Cabbage_cauliflower___Aphids_(pest)",
    "Cabbage_cauliflower___Bacterial_soft_rot", "Cabbage_cauliflower___Black_leg", "Cabbage_cauliflower___Black_rot",
    "Cabbage_cauliflower___Club_root", "Cabbage_cauliflower___Downy_mildew", "Cabbage_cauliflower___Mosaic_virus",
    "Cabbage_cauliflower___Powdery_mildew", "Cabbage_cauliflower___Ring_spot", "Cabbage_cauliflower___White_rust",
    "Cabbage_cauliflower___healthy",
    "Cassava___Bacterial_blight", "Cassava___Brown_streak", "Cassava___Green_mottle", "Cassava___Mosaic_disease",
    "Cassava___healthy",
    "Citrus___Black_spot", "Citrus___Canker", "Citrus___Die_back", "Citrus___Greening_(HLB)",
    "Citrus___Mealybug_(pest)", "Citrus___Powdery_mildew", "Citrus___Shot_hole", "Citrus___Spiny_whitefly_(pest)",
    "Citrus___healthy",
    "Cucumber___Anthracnose", "Cucumber___Bacterial_wilt", "Cucumber___Downy_mildew", "Cucumber___Gummy_stem_blight",
    "Cucumber___Powdery_mildew", "Cucumber___healthy",
    "Guava___Algal_leaf_spot", "Guava___Rust", "Guava___Whitefly_(pest)", "Guava___healthy",
    "Mango___Anthracnose", "Mango___Bacterial_canker", "Mango___Cutting_weevil_(pest)", "Mango___Die_back",
    "Mango___Gall_midge_(pest)", "Mango___Powdery_mildew", "Mango___Sooty_mould", "Mango___healthy",
    "Papaya___Anthracnose", "Papaya___Bacterial_spot", "Papaya___Leaf_curl", "Papaya___Ring_spot_virus",
    "Papaya___healthy",
    "Pigeon_pea___Leaf_spot", "Pigeon_pea___Leaf_webber_(pest)", "Pigeon_pea___Sterility_mosaic",
    "Pigeon_pea___healthy",
    "Rice___Bacterial_leaf_blight", "Rice___Bacterial_leaf_streak", "Rice___Bacterial_panicle_blight", "Rice___Blast",
    "Rice___Brown_spot", "Rice___Dead_heart_(stem_borer)", "Rice___Downy_mildew", "Rice___Hispa_(pest)",
    "Rice___Tungro_(virus)", "Rice___healthy",
    "Snake_gourd___Anthracnose", "Snake_gourd___Yellowing", "Snake_gourd___healthy",
    "Soybean___Bacterial_blight", "Soybean___Cercospora_leaf_blight", "Soybean___Rust",
    "Soybean___Sudden_death_syndrome",
    "Sugarcane___Mosaic_(virus)", "Sugarcane___Red_rot", "Sugarcane___Ring_spot", "Sugarcane___Rust",
    "Sugarcane___Smut", "Sugarcane___Yellow_leaf", "Sugarcane___healthy",
    "Tea___Algal_leaf_spot", "Tea___Anthracnose", "Tea___Bird_eye_spot", "Tea___Brown_blight", "Tea___Grey_blight",
    "Tea___Helopeltis_(pest)", "Tea___Red_leaf_spot", "Tea___White_spot", "Tea___healthy",
    "Wheat___Brown_rust", "Wheat___Loose_smut", "Wheat___Septoria_leaf_blotch", "Wheat___Yellow_rust",
    "Wheat___healthy",
)
ALL_LABELS: tuple[str, ...] = LABELS + EXTRA_LABELS + INDIA_LABELS
CROPS: tuple[str, ...] = tuple(dict.fromkeys(label.split("___")[0] for label in ALL_LABELS))

# Our on-server model knows only tomato, with its own short keys (app/labels.py).
_TOMATO_MODEL = {
    "bacterial_spot": "Tomato___Bacterial_spot", "early_blight": "Tomato___Early_blight", "healthy": "Tomato___healthy",
    "late_blight": "Tomato___Late_blight", "leaf_mold": "Tomato___Leaf_Mold",
    "mosaic_virus": "Tomato___Tomato_mosaic_virus", "septoria_leaf_spot": "Tomato___Septoria_leaf_spot",
    "spider_mites": "Tomato___Spider_mites Two-spotted_spider_mite", "target_spot": "Tomato___Target_Spot",
    "yellow_leaf_curl_virus": "Tomato___Tomato_Yellow_Leaf_Curl_Virus",
}
# Plant names (Gemini's common or scientific name) -> crop. Checked in order: chilli before bell pepper, and
# pineapple before apple. "Capsicum annuum" alone stays bell pepper; Gemini names a chilli "chilli". Whole words only
# (a plural is fine), so "teak" is not tea and "turnip" is not tur dal.
_NAMES: tuple[tuple[tuple[str, ...], str | None], ...] = (
    (("pineapple", "mangosteen"), None),
    (("chilli", "chili", "mirchi"), "Chilli"), (("cotton", "gossypium"), "Cotton"),
    (("groundnut", "peanut", "arachis"), "Groundnut"),
    (("tomato", "lycopersicum"), "Tomato"), (("potato", "tuberosum"), "Potato"),
    (("bell pepper", "sweet pepper", "capsicum"), "Pepper,_bell"), (("maize", "corn"), "Corn_(maize)"),
    (("rice", "paddy", "oryza"), "Rice"), (("wheat", "triticum"), "Wheat"),
    (("sugarcane", "sugar cane", "saccharum"), "Sugarcane"), (("banana", "plantain", "musa"), "Banana"),
    (("brinjal", "eggplant", "aubergine", "solanum melongena"), "Brinjal"),
    (("cabbage", "cauliflower", "brassica oleracea"), "Cabbage_cauliflower"),
    (("cassava", "tapioca", "manihot"), "Cassava"),
    (("citrus", "orange", "lemon", "lime", "mosambi", "sweet lime", "mandarin"), "Citrus"),
    (("cucumber", "cucumis sativus"), "Cucumber"), (("guava", "psidium"), "Guava"),
    (("mango", "mangifera"), "Mango"), (("papaya", "carica"), "Papaya"),
    (("pigeon pea", "pigeonpea", "red gram", "redgram", "arhar", "toor", "cajanus"), "Pigeon_pea"),
    (("black gram", "blackgram", "urad", "vigna mungo"), "Black_gram"),
    (("snake gourd", "trichosanthes"), "Snake_gourd"),
    (("tea", "camellia sinensis"), "Tea"),
    (("common bean", "kidney bean", "french bean", "phaseolus"), "Bean"),
    (("apple", "malus"), "Apple"), (("grape", "vitis"), "Grape"),
    (("cherry", "cherries", "prunus avium"), "Cherry_(including_sour)"), (("peach",), "Peach"),
    (("strawberry", "strawberries"), "Strawberry"), (("raspberry", "raspberries"), "Raspberry"),
    (("blueberry", "blueberries"), "Blueberry"),
    (("soybean", "soya", "glycine max"), "Soybean"), (("squash", "cucurbita"), "Squash"),
)
_DISPLAY = {
    "Spider_mites Two-spotted_spider_mite": "Spider mites (two-spotted)",
    "Cercospora_leaf_spot Gray_leaf_spot": "Cercospora (gray) leaf spot",
    "Haunglongbing_(Citrus_greening)": "Huanglongbing (citrus greening)",
}


def crop_of(label: str) -> str:
    return label.split("___")[0]


def is_healthy(label: str) -> bool:
    return label.endswith("___healthy")


def diseases_of(crop: str) -> list[str]:
    """This crop's disease labels, in PlantVillage order (no "healthy")."""
    if crop not in CROPS:
        raise ValueError(f"not a PlantVillage crop: {crop}")
    return [label for label in ALL_LABELS if crop_of(label) == crop and not is_healthy(label)]


def from_tomato_model(key: str) -> str:
    return _TOMATO_MODEL[key]


def to_plantvillage(key: str) -> str:
    """A capture's model label -> PlantVillage form. Tomato rows keep the short keys the dashboard knows."""
    return key if "___" in key else _TOMATO_MODEL[key]


def _word(w: str) -> re.Pattern[str]:
    return re.compile(r"\b" + re.escape(w) + r"(?:s|es)?\b")


_NAME_PATTERNS = tuple((tuple(_word(w) for w in words), crop) for words, crop in _NAMES)


def crop_from_name(name: str | None) -> str | None:
    text = (name or "").lower()
    for patterns, crop in _NAME_PATTERNS:
        if any(p.search(text) for p in patterns):
            return crop
    return None


def display(label: str) -> str:
    """"Tomato___Tomato_Yellow_Leaf_Curl_Virus" -> "Yellow leaf curl virus"."""
    crop, _, part = label.partition("___")
    if part in _DISPLAY:
        return _DISPLAY[part]
    words = part.replace("_", " ").strip()
    first = crop.split("_")[0].split(",")[0]
    if words.lower().startswith(first.lower() + " "):
        words = words[len(first) + 1:]
    return words[:1].upper() + words[1:].lower()


_CROP_DISPLAY = {"Pepper,_bell": "Bell pepper", "Corn_(maize)": "Maize (corn)", "Cherry_(including_sour)": "Cherry",
                 "Rice": "Rice (paddy)", "Pigeon_pea": "Pigeon pea (red gram)", "Black_gram": "Black gram",
                 "Snake_gourd": "Snake gourd", "Cabbage_cauliflower": "Cabbage or cauliflower"}


def crop_display(crop: str) -> str:
    return _CROP_DISPLAY.get(crop, crop)
