"""The all-India model's crops: the API must know every label it can say, and the plant names Gemini uses for them."""
import importlib.util
import pathlib
import re

import pytest

from app.fieldmap import plantvillage as pv

REPO = pathlib.Path(__file__).resolve().parents[2]


def model_labels() -> tuple[str, ...]:
    spec = importlib.util.spec_from_file_location("taxonomy", REPO / "model" / "multicrop" / "taxonomy.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.LABELS


def test_every_label_of_the_all_india_model_is_known_to_the_api():
    missing = [lab for lab in model_labels() if lab != "Other___unknown_plant" and lab not in pv.ALL_LABELS]
    assert missing == []


@pytest.mark.parametrize("name,crop", [
    ("Paddy", "Rice"), ("Oryza sativa (rice)", "Rice"), ("Wheat plant", "Wheat"), ("Sugarcane", "Sugarcane"),
    ("Banana", "Banana"), ("Musa acuminata", "Banana"), ("Brinjal", "Brinjal"), ("Eggplant", "Brinjal"),
    ("Cauliflower", "Cabbage_cauliflower"), ("Cabbage", "Cabbage_cauliflower"), ("Cassava", "Cassava"),
    ("Lemon tree", "Citrus"), ("Sweet orange (Citrus sinensis)", "Citrus"), ("Cucumber", "Cucumber"),
    ("Guava", "Guava"), ("Mango tree", "Mango"), ("Mangoes", "Mango"), ("Papaya", "Papaya"),
    ("Pigeon pea", "Pigeon_pea"), ("Red gram", "Pigeon_pea"), ("Black gram (urad)", "Black_gram"),
    ("Common bean", "Bean"), ("Snake gourd", "Snake_gourd"), ("Tea plant (Camellia sinensis)", "Tea"),
    ("Chillies", "Chilli"), ("Tomatoes", "Tomato"),
])
def test_indian_plant_names_from_gemini_become_crops(name, crop):
    assert pv.crop_from_name(name) == crop


@pytest.mark.parametrize("name", ["Teak", "Mangosteen", "Turnip", "Pineapple", "Nature reserve grass"])
def test_lookalike_words_are_not_crops(name):
    assert pv.crop_from_name(name) is None


def test_new_crops_have_readable_names():
    assert pv.crop_display("Pigeon_pea") == "Pigeon pea (red gram)"
    assert pv.crop_display("Black_gram") == "Black gram"
    assert pv.crop_display("Rice") == "Rice (paddy)"
    assert pv.display("Rice___Tungro_(virus)") == "Tungro (virus)"


def test_database_allows_every_new_crop_for_a_season():
    sql = (REPO / "supabase" / "migrations" / "0009_india_crops.sql").read_text()
    crops = set(re.findall(r"'([^']+)'", sql.split("seasons_crop_check check")[1]))
    assert set(pv.CROPS) <= crops
