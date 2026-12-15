"""Which source folder becomes which AgriBot label.

Labels use the PlantVillage "Crop___Disease" form so the field map, trends and pins (api/app/fieldmap) take them
as they are. Three crops PlantVillage lacks are added for Telangana: Chilli, Cotton, Groundnut.

Chilli and bell pepper are the same species (Capsicum annuum) and bacterial spot is the same Xanthomonas on both,
so PlantVillage's bell-pepper folders train the Chilli labels. The other Indian crops (rice, wheat, sugarcane, red gram
and more) come from india_sets.py.
"""
from __future__ import annotations

import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).parent))
import india_sets as _india  # noqa: E402

BASE_LABELS: tuple[str, ...] = (
    "Chilli___Bacterial_spot", "Chilli___Cercospora_leaf_spot", "Chilli___Leaf_curl_(mites_thrips)",
    "Chilli___Nutrient_deficiency", "Chilli___Powdery_mildew", "Chilli___healthy",
    "Corn_(maize)___Cercospora_leaf_spot Gray_leaf_spot", "Corn_(maize)___Common_rust_",
    "Corn_(maize)___Northern_Leaf_Blight", "Corn_(maize)___healthy",
    "Cotton___Diseased", "Cotton___healthy",
    "Groundnut___Alternaria_leaf_spot", "Groundnut___Leaf_spot_(early_and_late)", "Groundnut___Rosette",
    "Groundnut___Rust", "Groundnut___healthy",
    "Potato___Early_blight", "Potato___Late_blight", "Potato___healthy",
    "Soybean___healthy",
    "Tomato___Bacterial_spot", "Tomato___Early_blight", "Tomato___Late_blight", "Tomato___Leaf_Mold",
    "Tomato___Septoria_leaf_spot", "Tomato___Spider_mites Two-spotted_spider_mite", "Tomato___Target_Spot",
    "Tomato___Tomato_Yellow_Leaf_Curl_Virus", "Tomato___Tomato_mosaic_virus", "Tomato___healthy",
)
# More Indian crops (india_sets.py): appended after the first six so older code that only knows those still lines up.
INDIA_LABELS: tuple[str, ...] = tuple(sorted({f"{src.crop}___{d}" for src in _india.SOURCES
                                              for d in src.folders.values()} - set(BASE_LABELS)))
LABELS: tuple[str, ...] = (*BASE_LABELS, *INDIA_LABELS, "Other___unknown_plant")
# A plant AgriBot has no labels for (a weed, a border tree, another crop). It gives the model somewhere to put a leaf
# that isn't the season's crop instead of forcing it into one of that crop's diseases.
OTHER = "Other___unknown_plant"
CROPS: tuple[str, ...] = tuple(dict.fromkeys(label.split("___")[0] for label in LABELS))

# PlantVillage raw/color folder -> label. Folders not listed (apple, grape...) are left out: not Telangana crops.
PLANTVILLAGE: dict[str, str] = {
    "Pepper,_bell___Bacterial_spot": "Chilli___Bacterial_spot",
    "Pepper,_bell___healthy": "Chilli___healthy",
    **{f: f for f in LABELS if f.split("___")[0] in ("Corn_(maize)", "Potato", "Soybean", "Tomato")},
}
# PlantDoc folder -> label (its own names). Field photos from the web.
PLANTDOC: dict[str, str] = {
    "Bell_pepper leaf": "Chilli___healthy",
    "Bell_pepper leaf spot": "Chilli___Bacterial_spot",
    "Corn Gray leaf spot": "Corn_(maize)___Cercospora_leaf_spot Gray_leaf_spot",
    "Corn leaf blight": "Corn_(maize)___Northern_Leaf_Blight",
    "Corn rust leaf": "Corn_(maize)___Common_rust_",
    "Potato leaf early blight": "Potato___Early_blight",
    "Potato leaf late blight": "Potato___Late_blight",
    "Soyabean leaf": "Soybean___healthy",
    "Tomato Early blight leaf": "Tomato___Early_blight",
    "Tomato Septoria leaf spot": "Tomato___Septoria_leaf_spot",
    "Tomato leaf": "Tomato___healthy",
    "Tomato leaf bacterial spot": "Tomato___Bacterial_spot",
    "Tomato leaf late blight": "Tomato___Late_blight",
    "Tomato leaf mosaic virus": "Tomato___Tomato_mosaic_virus",
    "Tomato leaf yellow virus": "Tomato___Tomato_Yellow_Leaf_Curl_Virus",
    "Tomato mold leaf": "Tomato___Leaf_Mold",
    "Tomato two spotted spider mites leaf": "Tomato___Spider_mites Two-spotted_spider_mite",
}
CHILLI: dict[str, str] = {
    "cercospora": "Chilli___Cercospora_leaf_spot", "healthy": "Chilli___healthy",
    "murda_complex_mites_trips": "Chilli___Leaf_curl_(mites_thrips)", "nutritional": "Chilli___Nutrient_deficiency",
    "powdery_mildew": "Chilli___Powdery_mildew",
}
COTTON: dict[str, str] = {
    "diseased cotton leaf": "Cotton___Diseased", "diseased cotton plant": "Cotton___Diseased",
    "fresh cotton leaf": "Cotton___healthy", "fresh cotton plant": "Cotton___healthy",
}
GROUNDNUT: dict[str, str] = {
    "ALTERNARIA LEAF SPOT": "Groundnut___Alternaria_leaf_spot", "HEALTHY": "Groundnut___healthy",
    "LEAF SPOT (EARLY AND LATE)": "Groundnut___Leaf_spot_(early_and_late)", "ROSETTE": "Groundnut___Rosette",
    "RUST": "Groundnut___Rust",
}


# Plants that train "Other". Strawberry, blueberry and raspberry are kept out on purpose: safety_eval.py tests on them
# as plants the model has never seen in any form, which is what a weed in a Warangal field is.
OTHER_PLANTVILLAGE: tuple[str, ...] = (
    "Apple___Apple_scab", "Apple___Black_rot", "Apple___Cedar_apple_rust", "Apple___healthy",
    "Cherry_(including_sour)___Powdery_mildew", "Cherry_(including_sour)___healthy",
    "Grape___Black_rot", "Grape___Esca_(Black_Measles)", "Grape___Leaf_blight_(Isariopsis_Leaf_Spot)",
    "Grape___healthy", "Orange___Haunglongbing_(Citrus_greening)", "Peach___Bacterial_spot", "Peach___healthy",
    "Squash___Powdery_mildew",
)
OTHER_PLANTDOC: tuple[str, ...] = (
    "Apple Scab Leaf", "Apple leaf", "Apple rust leaf", "Cherry leaf", "Peach leaf", "Squash Powdery mildew leaf",
    "grape leaf", "grape leaf black rot",
)
UNSEEN_PLANTDOC: tuple[str, ...] = ("Blueberry leaf", "Raspberry leaf", "Strawberry leaf")
UNSEEN_PLANTVILLAGE: tuple[str, ...] = ("Blueberry___healthy", "Raspberry___healthy", "Strawberry___Leaf_scorch",
                                        "Strawberry___healthy")
CROPS_FOR_SEASON: tuple[str, ...] = tuple(c for c in CROPS if c != "Other")


def crop_of(label: str) -> str:
    return label.split("___")[0]


def crop_mask(crop: str) -> list[bool]:
    """True for the labels a season of this crop can produce."""
    if crop not in CROPS:
        raise ValueError(f"model has no labels for crop {crop!r}")
    return [crop_of(label) == crop for label in LABELS]
