"""Round 5: the field-photo collections found for the crops that fail the bar, and what each folder in them shows.

Nothing here is committed or downloaded by this file. Put a set's photos at ROOT/<name>/<folder>/ (DATA.md has the
links) and unseen_eval.py reads them.

kind   field: the leaf is where it grew. lab: picked, on paper, cloth or a table. Lab photos may teach, never prove.
use    teach: openly licensed, may train a head and be scored. test: scored only (no licence, no healthy leaves, or
       too few photos).
A folder mapped to a label no teaching set has is a disease the head was never taught: naming it anything is wrong.
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class FieldSet:
    name: str
    crop: str
    kind: str
    use: str
    folders: dict[str, str]


# Sick leaves whose disease the set doesn't name: no name can be checked, but "healthy" is plainly wrong.
UNNAMED_SICK = {"Tea": ("tea_nilgiris", "Disease")}  # 303 leaves on the bush, Kotagiri, Tamil Nadu

PLANTDOC = {
    "Tomato": {"Tomato Early blight leaf": "Early_blight", "Tomato leaf": "healthy",
               "Tomato Septoria leaf spot": "Septoria_leaf_spot", "Tomato leaf bacterial spot": "Bacterial_spot",
               "Tomato leaf late blight": "Late_blight", "Tomato leaf mosaic virus": "Mosaic_virus",
               "Tomato leaf yellow virus": "Leaf_curl_virus", "Tomato mold leaf": "Leaf_mold",
               "Tomato two spotted spider mites leaf": "Spider_mites"},
    "Potato": {"Potato leaf early blight": "Fungal_leaf_spot", "Potato leaf late blight": "Late_blight"},
    "Maize": {"Corn leaf blight": "Leaf_blight", "Corn rust leaf": "Common_rust",
              "Corn Gray leaf spot": "Gray_leaf_spot"},
}


def plantdoc(crop: str) -> FieldSet:
    folders = {f"{split}/{d}": label for split in ("train", "test") for d, label in PLANTDOC[crop].items()}
    return FieldSet("plantdoc", crop, "field", "teach", folders)


SETS: tuple[FieldSet, ...] = (
    FieldSet("tomato_plantcity", "Tomato", "field", "teach", {
        "tomato_bacterial_spot": "Bacterial_spot", "tomato_early_blight": "Early_blight",
        "tomato_healthy_leaf": "healthy", "tomato_late_blight": "Late_blight", "tomato_leaf_curl": "Leaf_curl_virus",
        "tomato_leaf_miner": "Leaf_miner", "tomato_leaf_mold": "Leaf_mold",
        "tomato_septoria_leaf": "Septoria_leaf_spot", "tomato_spider_mites": "Spider_mites",
        "tomato_verticillium_wilt": "Wilt"}),  # tomato_fusarium_wilt left out: picked leaves on green cloth
    plantdoc("Tomato"),
    FieldSet("tomato_slif", "Tomato", "field", "teach", {
        "Bacterial_Spot": "Bacterial_spot", "Early_Blight": "Early_blight", "Healthy": "healthy",
        "Late_Blight": "Late_blight", "Mosaic": "Mosaic_virus", "Septoria": "Septoria_leaf_spot", "Wilt": "Wilt",
        "Powdery_Mildew": "Powdery_mildew"}),
    FieldSet("digigreen_tomato", "Tomato", "field", "test", {
        "Healthy": "healthy", "Leaf Curl Virus": "Leaf_curl_virus", "Leaf Curl Virus_ Whiteflies": "Leaf_curl_virus",
        "Leaf Miner": "Leaf_miner", "Early Blight": "Early_blight", "Late Blight": "Late_blight"}),

    FieldSet("potato_java", "Potato", "field", "teach", {
        "Healthy": "healthy", "Phytopthora": "Late_blight", "Fungi": "Fungal_leaf_spot", "Virus": "Virus",
        "Bacteria": "Bacterial_disease", "Pest": "Pest_damage", "Nematode": "Nematode"}),
    FieldSet("potato_cip", "Potato", "field", "teach", {
        "Africa_Late_Blight": "Late_blight", "Peru_Late_Blight": "Late_blight",
        "Africa_Potato_Healthy_Leaves": "healthy", "Peru_Potato_Healthy_Leaves": "healthy",
        "Peru_Alternaria_Early_Blight": "Fungal_leaf_spot", "Peru_Virus": "Virus"}),
    FieldSet("potato_peru", "Potato", "field", "teach", {"Health": "healthy", "Phytophthora": "Late_blight"}),
    plantdoc("Potato"),
    FieldSet("digigreen_potato", "Potato", "field", "test", {
        "Healthy": "healthy", "Early Blight": "Fungal_leaf_spot", "Late Blight": "Late_blight",
        "Bacterial Wilt": "Bacterial_disease", "Aphids": "Pest_damage"}),

    FieldSet("maize_mahindi", "Maize", "field", "teach", {"Fall Armyworm": "Fall_armyworm", "Healthy Maize": "healthy"}),
    FieldSet("maize_plantcity", "Maize", "field", "teach", {"corn_normal_leaf": "healthy"}),
    plantdoc("Maize"),
    FieldSet("digigreen_maize", "Maize", "field", "test", {
        "Healthy": "healthy", "Fall Armyworm": "Fall_armyworm", "Stem Borer_ Fall Armyworm": "Fall_armyworm",
        "Turcicum Leaf Blight": "Leaf_blight"}),

    FieldSet("mango_2025", "Mango", "lab", "teach", {
        "ANTHRECNOSE": "Anthracnose", "DIEBACK": "Dieback", "GALL MILDGE DAMAGE": "Gall_midge", "HEALTHY": "healthy",
        "INSECT DAMAGE WEBBER": "Leaf_webber", "LEAF BLIGHT": "Leaf_blight"}),
    FieldSet("mango_kruthi", "Mango", "field", "test", {
        "Diseased-Anthracnose/field": "Anthracnose", "Healthy/field": "healthy"}),
    FieldSet("digigreen_mango", "Mango", "field", "test", {
        "Healthy": "healthy", "Anthracnose": "Anthracnose", "Powdery Mildew": "Powdery_mildew"}),

    FieldSet("tea_field", "Tea", "field", "teach", {
        "Blight": "Blight", "Helopeltis": "Helopeltis", "Red_Rust": "Red_rust", "Healthy_Leaf": "healthy"}),
    FieldSet("tea_china", "Tea", "field", "teach", {
        "Brown_blight": "Blight", "Leaf_rust": "Red_rust", "Mosquito_bug": "Helopeltis", "Healthy": "healthy",
        "Red_spider": "Red_spider", "Black_rot": "Black_rot", "White_spot": "White_spot"}),
    FieldSet("tea_lab", "Tea", "lab", "teach", {
        "Gray Blight": "Blight", "Brown Blight": "Blight", "Helopeltis": "Helopeltis",
        "Tea algal leaf spot": "Red_rust", "Healthy leaf": "healthy"}),

    FieldSet("okra_bd", "Okra", "field", "teach", {
        "Healthy_Leaf": "healthy", "Yellow_Vein_Mosaic_Virus": "Yellow_vein_mosaic", "Leaf_Curl": "Leaf_curl",
        "Leaf_Spot": "Leaf_spot", "Insects_Eaten_Leaf": "Insect_damage"}),
    FieldSet("okra_tn", "Okra", "field", "teach", {
        "Healthy": "healthy", "Leaf curly virus": "Leaf_curl", "Alternaria Leaf Spot": "Leaf_spot",
        "Cercospora Leaf Spot": "Leaf_spot", "Phyllosticta leaf spot": "Leaf_spot", "Downy Mildew": "Downy_mildew"}),
    FieldSet("okra_yvm", "Okra", "field", "test", {
        "diseased okra leaf": "Yellow_vein_mosaic", "fresh okra leaf": "healthy"}),

    FieldSet("onion_cold", "Onion", "field", "teach", {
        "healthy": "healthy", "Iris yellow virus": "Iris_yellow_spot", "purple blotch": "Purple_blotch",
        "Stemphylium leaf blight and collectrichum leaf blight": "Stemphylium_blight"}),
    FieldSet("onion_kaggle", "Onion", "field", "test", {
        "Alternaria_D": "Purple_blotch", "Fusarium-D": "Fusarium", "Virosis-D": "Virus"}),
    FieldSet("digigreen_onion", "Onion", "field", "test", {
        "Healthy": "healthy", "Purple Blotch": "Purple_blotch", "Thrips": "Thrips", "Downy Mildew": "Downy_mildew"}),
)
