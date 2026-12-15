"""Open leaf-disease photo sets for more Indian crops (Dec 2026), and which folder becomes which label.

Every set here was found on GitHub (Kaggle, Mendeley and Hugging Face copies were out of reach). Paths are relative
to the folder the sets were downloaded into (build_india.py --root). Sources, licences and what is wrong with each
set are in DATA.md. `kind` says what the photos are: "field" (leaves on the plant, phone photos), "web" (scraped,
mixed) or "lab" (picked leaves on a plain sheet). Only field and web test photos count towards a crop's safety bar:
a model that works on leaves laid on paper has not shown it works in a field.
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Source:
    name: str  # manifest "source" column
    crop: str  # label prefix
    base: str  # folder under --root
    folders: dict[str, str]  # sub-folder (searched recursively, case-insensitive) -> disease part of the label
    kind: str  # field | web | lab
    split: str | None = None  # force every photo into one split (train-only or test-only sets)
    only_prefix: str | None = None  # keep only files whose name starts with this (drops "aug_" copies)


SOURCES: tuple[Source, ...] = (
    Source("rice_paddydoctor", "Rice", "rice/ai-agriculture-circuits-and-systems__paddy_disease_classification/paddies", {
        "bacterial_leaf_blight": "Bacterial_leaf_blight", "bacterial_leaf_streak": "Bacterial_leaf_streak",
        "bacterial_panicle_blight": "Bacterial_panicle_blight", "blast": "Blast", "brown_spot": "Brown_spot",
        "dead_heart": "Dead_heart_(stem_borer)", "downy_mildew": "Downy_mildew", "hispa": "Hispa_(pest)",
        "normal": "healthy", "tungro": "Tungro_(virus)"}, "field"),
    Source("wheat_mixed", "Wheat", "wheat/aman-kumar29__Wheat-Disease-Detection-Dataset/Wheat-Disease-Dataset", {
        "Brown_Rust": "Brown_rust", "Healthy": "healthy", "Loose_Smut": "Loose_smut",
        "Septoria": "Septoria_leaf_blotch", "Yellow_Rust": "Yellow_rust"}, "web"),
    Source("sugarcane_maharashtra", "Sugarcane", "sugarcane/Rhea0427__Crop-Defect-Detection-V1/dataset", {
        "Healthy": "healthy", "Mosaic": "Mosaic_(virus)", "RedRot": "Red_rot", "Rust": "Rust",
        "Yellow": "Yellow_leaf"}, "field"),
    Source("sugarcane_smut", "Sugarcane", "sugarcane/Shabinaja__sugarcane-disease-true-dataset", {
        "Smut": "Smut", "Ringspot": "Ring_spot"}, "field"),
    Source("soybean_alabama", "Soybean", "soybean/Ishu2224__Soybean-AI-Research-Project/disease_data", {
        "Bacterial Blight": "Bacterial_blight", "Cercospora Leaf Blight": "Cercospora_leaf_blight",
        "Healthy": "healthy", "Rust": "Rust", "Sudden Death Syndrome": "Sudden_death_syndrome"}, "field"),
    Source("mango_leafbd", "Mango", "mango/DeepshikhaKeshri__MangoLeaf_Disease_Detection_CNN", {
        "Anthracnose": "Anthracnose", "Bacterial Canker": "Bacterial_canker", "Cutting Weevil": "Cutting_weevil_(pest)",
        "Die Back": "Die_back", "Gall Midge": "Gall_midge_(pest)", "Healthy": "healthy",
        "Powdery Mildew": "Powdery_mildew", "Sooty Mould": "Sooty_mould"}, "lab"),
    Source("mango_maharashtra", "Mango", "mango/poorvan26__Leaf-Disease-Dataset/LDD Dataset/mango", {
        "Bacterial_Leaf_Spot": "Bacterial_canker", "Powderly_Mildew": "Powdery_mildew", "healthy": "healthy"},
        "field", split="test"),
    Source("banana_lsd", "Banana", "banana/srinivas028__banana-leaf-disease-/banana_disease_dataset/Training", {
        "cordana": "Cordana_leaf_spot", "healthy": "healthy", "pestalotiopsis": "Pestalotiopsis_leaf_spot",
        "sigatoka": "Sigatoka"}, "field"),
    Source("banana_tanzania", "Banana", "banana/AIBananaVision__Banana-Vision-Resnet152/data", {
        "BLACK SIGATOKA_1": "Sigatoka", "BLACK SIGATOKA_2": "Sigatoka", "FUSARIUM WILT_1": "Fusarium_wilt",
        "FUSARIUM WILT_2": "Fusarium_wilt", "HEALTHY_1": "healthy", "HEALTHY_2": "healthy"}, "field"),
    Source("banana_recognition", "Banana", "banana/adityamathur456__banana-disease-classificator/Banana/input/"
           "Banana Disease Recognition Dataset/Original Images/Original Images", {
        "Banana Black Sigatoka Disease": "Sigatoka", "Banana Bract Mosaic Virus Disease": "Bract_mosaic_virus",
        "Banana Healthy Leaf": "healthy", "Banana Insect Pest Disease": "Insect_pest_damage",
        "Banana Moko Disease": "Moko_(bacterial_wilt)", "Banana Panama Disease": "Fusarium_wilt",
        "Banana Yellow Sigatoka Disease": "Sigatoka"}, "field"),
    Source("citrus_orange", "Citrus", "citrus/ai-agriculture-circuits-and-systems__orange_leaf_disease_classification/oranges", {
        "citrus_canker": "Canker", "citrus_greening": "Greening_(HLB)", "yellow_dragon": "Greening_(HLB)",
        "citrus_mealybugs": "Mealybug_(pest)", "die_back": "Die_back", "healthy_leaf": "healthy",
        "powdery_mildew": "Powdery_mildew", "shot_hole": "Shot_hole", "spiny_whitefly": "Spiny_whitefly_(pest)"}, "lab"),
    Source("citrus_sargodha", "Citrus", "citrus/ai-agriculture-circuits-and-systems__citrus_leaves/leaves", {
        "black_spot": "Black_spot", "canker": "Canker", "greening": "Greening_(HLB)", "healthy": "healthy"},
        "lab"),  # melanose left out: 13 photos
    Source("guava_bugl", "Guava", "guava/MHR12__BU_Guava_Leaf-BUGL2018", {
        "Algal leaf spot": "Algal_leaf_spot", "Healthy leaf": "healthy", "Rust": "Rust",
        "Whitefly": "Whitefly_(pest)"}, "lab"),
    Source("papaya_bd", "Papaya", "papaya/ai-agriculture-circuits-and-systems__papaya_leaf_disease_classification/"
           "data/origin/Original Images", {
        "Anthracnose": "Anthracnose", "BacterialSpot": "Bacterial_spot", "Curl": "Leaf_curl", "Healthy": "healthy",
        "RingSpot": "Ring_spot_virus"}, "field"),
    Source("brinjal_bd", "Brinjal", "brinjal/freelancerreduan__Brinjal-Dataset-", {
        "Cercospora Leaf Spot _Cercospora solani -melongenae, C. solani": "Cercospora_leaf_spot",
        "Little Leaf of Brinjal": "Little_leaf_(phytoplasma)", "Bacterial Wilt_ Pseudomonas solanacearum": "Wilt",
        "Collar rot": "Collar_rot", "Tobacco mosaic virus (TMV)": "Mosaic_virus",
        "Mites (Carmine mite, Two-spotted spider mite) Tetranychus cinnabarinus": "Mite_damage_(pest)",
        "Aphids (Peach aphid, Potato aphid) Myzus persicae Macrosiphon euphorbiae": "Aphids_(pest)"}, "field"),
    Source("brinjal_pooled", "Brinjal", "brinjal/KanishkaDhodduraj__Brinjal-Disease-Scanner/data/train", {
        "Fresh Brinjal Leaf": "healthy", "brinjal_healthy": "healthy", "Eggplant_Healthy": "healthy",
        "Diseased Brinjal Leaf - Cercospora Leaf Spot": "Cercospora_leaf_spot", "Eggplant_Mosaic_Virus": "Mosaic_virus",
        "Eggplant_White_Mold": "White_mold", "Eggplant_Wilt": "Wilt"}, "field"),
    Source("cabbage_srilanka", "Cabbage_cauliflower", "cauliflower_cabbage/"
           "Jayaninadeera99__Deep_Learning_Based_Mobile_App_for_Automated_Plant_Disease_Detection/cabbage", {
        "alternaria_leaf_spot": "Alternaria_leaf_spot", "bacterial_spot_rot": "Bacterial_soft_rot",
        "black_Rot": "Black_rot", "cabbage_aphid_colony": "Aphids_(pest)", "club_root": "Club_root",
        "downy_mildew": "Downy_mildew", "healthy_cabbage": "healthy", "ring_spot": "Ring_spot"}, "web",
           only_prefix="orig_"),
    Source("cauliflower_web", "Cabbage_cauliflower", "cauliflower_cabbage/"
           "Samitha-Chowdari__AI-Based-CauliflowerDiseaseDetectionSystem/Couliflower_Disease", {
        "Alternaria Leaf Spot": "Alternaria_leaf_spot", "Bacterial Soft Rot": "Bacterial_soft_rot",
        "Black Leg": "Black_leg", "Black Rot": "Black_rot", "Cabbage Aphid Colony": "Aphids_(pest)",
        "Cauliflower Mosaic": "Mosaic_virus", "Club Root": "Club_root", "Downy Mildew": "Downy_mildew",
        "Powdery Mildew": "Powdery_mildew", "Ring Spot": "Ring_spot", "White Rust": "White_rust"}, "web"),
    Source("cucumber_field", "Cucumber", "cucumber_gourds/JohnnyKoshev__cucumber-disease-classification/dataset", {
        "Anthracnose": "Anthracnose", "Bacterial Wilt": "Bacterial_wilt", "Downy Mildew": "Downy_mildew",
        "Gummy Stem Blight": "Gummy_stem_blight", "Fresh Leaf": "healthy"}, "field"),
    Source("cucumber_sheet", "Cucumber", "cucumber_gourds/RaghuNova__cucumber_disease/cucumber_Leaf_Disease", {
        "Downy_mildew": "Downy_mildew", "Healthy_leaves": "healthy", "Powdery_mildew": "Powdery_mildew"},
        "lab", split="train"),
    Source("snakegourd", "Snake_gourd", "cucumber_gourds/Reyad02__snake-gourd-leaf-disease-prediction", {
        "Anthracnose": "Anthracnose", "Healthy": "healthy", "Yellow": "Yellowing"}, "field"),
    Source("blackgram_india", "Black_gram", "pulses/ai-agriculture-circuits-and-systems__blackgram_plant_leaf_disease_classification/blackgrams", {
        "anthracnose": "Anthracnose", "healthy": "healthy", "leaf_crinckle": "Leaf_crinkle_virus",
        "powdery_mildew": "Powdery_mildew", "yellow_mosaic": "Yellow_mosaic_virus"}, "field"),
    Source("bean_uganda", "Bean", "pulses/ai-agriculture-circuits-and-systems__bean_disease_uganda/beans", {
        "angular_leaf_spot": "Angular_leaf_spot", "bean_rust": "Rust", "healthy": "healthy"}, "field"),
    Source("pigeonpea", "Pigeon_pea", "pulses/Santoshparagond81__Pigeon-pea-leaf-detection/Dataset", {
        "Healthy": "healthy", "Leaf_Spot": "Leaf_spot", "Leaf_webber": "Leaf_webber_(pest)",
        "Sterilic_mosaic": "Sterility_mosaic"}, "lab"),
    Source("tea_sheet", "Tea", "tea/ai-agriculture-circuits-and-systems__tea_leaf_disease_classification/tea_leaves", {
        "algal_spot": "Algal_leaf_spot", "brown_blight": "Brown_blight", "gray_blight": "Grey_blight",
        "healthy": "healthy", "helopeltis": "Helopeltis_(pest)", "red_spot": "Red_leaf_spot"}, "lab"),
    Source("tea_sickness", "Tea", "tea/XaingHui__Tea-Leaf-Disease/tea sickness dataset", {
        "Anthracnose": "Anthracnose", "algal leaf": "Algal_leaf_spot", "bird eye spot": "Bird_eye_spot",
        "brown blight": "Brown_blight", "gray light": "Grey_blight", "healthy": "healthy",
        "red leaf spot": "Red_leaf_spot", "white spot": "White_spot"}, "lab"),
    Source("tea_nilgiris", "Tea", "tea/Balasubramaniam077__Tea_Leaf_Disease_Dataset/Dataset/Original Data", {
        "Healthy": "healthy"}, "field"),
    Source("cassava_uganda", "Cassava", "cassava/ai-agriculture-circuits-and-systems__cassava/cassava", {
        "cbb": "Bacterial_blight", "cbsd": "Brown_streak", "cgm": "Green_mottle", "cmd": "Mosaic_disease",
        "healthy": "healthy"}, "field"),
    Source("potato_pld", "Potato", "potato/231230059__potato-disease-leaf-datasetpld/PLD_3_Classes_256", {
        "Early_Blight": "Early_blight", "Late_Blight": "Late_blight", "Healthy": "healthy"}, "lab"),
)
KIND = {s.name: s.kind for s in SOURCES}
# Crops left out, and why (reported in docs/SAFETY.md):
LEFT_OUT: dict[str, str] = {
    "Coconut": "the only usable set has no healthy leaves, so the model could never say a palm is fine",
    "Pomegranate": "only fruit photos; the leaf sets have 20 to 35 photos per disease",
    "Okra": "no labelled leaf photos outside Kaggle and Mendeley, which this build could not reach",
    "Onion": "only about 10 photos per disease, mostly of bulbs",
    "Chickpea": "no labelled leaf photos found", "Green_gram": "no labelled leaf photos found",
    "Pearl_millet": "no labelled leaf photos found", "Sorghum": "no labelled leaf photos found",
    "Bitter_gourd": "no labelled leaf photos found", "Bottle_gourd": "no labelled leaf photos found",
}
TRAIN_CAP = 800  # per label per source: the biggest sets would otherwise swamp the small crops
