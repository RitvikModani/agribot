"""The 38 PlantVillage classes ("Crop___Disease") plus the Telangana crops PlantVillage lacks (chilli, cotton,
groundnut). A season's crop decides which diseases its map and trends can show."""
from __future__ import annotations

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
ALL_LABELS: tuple[str, ...] = LABELS + EXTRA_LABELS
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
# pineapple before apple. "Capsicum annuum" alone stays bell pepper; Gemini names a chilli "chilli".
_NAMES: tuple[tuple[tuple[str, ...], str | None], ...] = (
    (("pineapple",), None),
    (("chilli", "chili", "mirchi"), "Chilli"), (("cotton", "gossypium"), "Cotton"),
    (("groundnut", "peanut", "arachis"), "Groundnut"),
    (("tomato", "lycopersicum"), "Tomato"), (("potato", "tuberosum"), "Potato"),
    (("bell pepper", "sweet pepper", "capsicum"), "Pepper,_bell"), (("maize", "corn"), "Corn_(maize)"),
    (("apple", "malus"), "Apple"), (("grape", "vitis"), "Grape"), (("cherry", "prunus avium"), "Cherry_(including_sour)"),
    (("peach",), "Peach"), (("strawberr",), "Strawberry"), (("raspberr",), "Raspberry"), (("blueberr",), "Blueberry"),
    (("soybean", "soya", "glycine max"), "Soybean"), (("squash", "cucurbita"), "Squash"),
    (("orange", "citrus"), "Orange"),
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


def crop_from_name(name: str | None) -> str | None:
    text = (name or "").lower()
    for words, crop in _NAMES:
        if any(w in text for w in words):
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


def crop_display(crop: str) -> str:
    return {"Pepper,_bell": "Bell pepper", "Corn_(maize)": "Maize (corn)",
            "Cherry_(including_sour)": "Cherry"}.get(crop, crop)
