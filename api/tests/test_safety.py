"""What a farmer is told about one photo. Wrong advice costs a crop or a sprayer's health, so the default is
"a person should check" and every looser path has to be switched on and earned."""
from __future__ import annotations

import pytest

from app.config import Settings
from app.fieldmap.unsure import FrameQuality, UnsureRules, judge_frame
from app.main import map_rules
from app.safety import OTHER, capture_verdict, gemini_only_guesses

GATED = Settings(disease_naming_crops=("Chilli",))


def ranked(*pairs):
    return sorted(pairs, key=lambda kp: -kp[1])


def test_no_leaf_beats_everything():
    v = capture_verdict(ranked(("Chilli___Powdery_mildew", 0.95)), leaf=0.01, settings=GATED)
    assert v.verdict == "no_leaf"


def test_unknown_plant_is_never_named():
    v = capture_verdict(ranked((OTHER, 0.9), ("Tomato___Early_blight", 0.1)), leaf=0.5, settings=GATED)
    assert v.verdict == "uncertain" and v.reason == "not_a_known_crop"


def test_disease_on_a_crop_that_has_not_earned_naming_goes_to_a_person():
    v = capture_verdict(ranked(("Tomato___Late_blight", 0.97), ("Tomato___healthy", 0.03)), leaf=0.5, settings=GATED)
    assert v.verdict == "uncertain" and v.reason == "crop_not_validated"
    assert v.label == "Tomato___Late_blight"  # kept for the person who reviews it


def test_disease_on_a_validated_crop_is_named():
    v = capture_verdict(ranked(("Chilli___Powdery_mildew", 0.9), ("Chilli___healthy", 0.1)), leaf=0.5, settings=GATED)
    assert v.verdict == "confident" and v.label == "Chilli___Powdery_mildew" and v.reason is None


def test_healthy_can_be_said_for_any_known_crop():
    v = capture_verdict(ranked(("Tomato___healthy", 0.9), ("Tomato___Early_blight", 0.1)), leaf=0.5, settings=GATED)
    assert v.verdict == "confident"


def test_close_call_goes_to_a_person():
    v = capture_verdict(ranked(("Chilli___Powdery_mildew", 0.5), ("Chilli___Bacterial_spot", 0.45),
                               ("Chilli___healthy", 0.05)), leaf=0.5,
                        settings=Settings(disease_naming_crops=("Chilli",), low_confidence=0.4,
                                          unsure_rules=UnsureRules(crop_confidence=())))
    assert v.verdict == "uncertain" and v.reason == "close_call"


def test_low_confidence_goes_to_a_person():
    v = capture_verdict(ranked(("Chilli___Powdery_mildew", 0.55), ("Chilli___healthy", 0.25),
                               ("Tomato___healthy", 0.2)), leaf=0.5, settings=GATED)
    assert v.verdict == "uncertain" and v.reason == "low_confidence"


def test_belief_spread_over_crops_is_unsure():
    # Top label is chilli, but the model gives chilli as a crop under half its belief.
    v = capture_verdict(ranked(("Chilli___Powdery_mildew", 0.40), ("Tomato___healthy", 0.35),
                               ("Cotton___healthy", 0.25)), leaf=0.5, settings=GATED)
    assert v.verdict == "uncertain" and v.reason == "wrong_crop"


def test_season_crop_decides_which_diseases_count():
    # A cotton field: the model's top answer is a tomato disease, which can't be right here.
    v = capture_verdict(ranked(("Tomato___Early_blight", 0.6), ("Cotton___healthy", 0.4)), leaf=0.5,
                        settings=GATED, crop="Cotton")
    assert v.verdict == "uncertain" and v.reason == "wrong_crop"


def test_confidence_is_the_plain_probability_not_the_conditioned_one():
    v = capture_verdict(ranked(("Chilli___Powdery_mildew", 0.7), ("Chilli___healthy", 0.1), ("Tomato___healthy", 0.2)),
                        leaf=0.5, settings=GATED)
    assert v.confidence == 0.7


def test_old_tomato_model_keys_still_work():
    v = capture_verdict(ranked(("early_blight", 0.9), ("healthy", 0.1)), leaf=0.5,
                        settings=Settings(disease_naming_crops=("Tomato",)))
    assert v.verdict == "confident" and v.label == "early_blight"


def test_naming_crops_come_from_the_environment(monkeypatch):
    monkeypatch.setenv("DISEASE_NAMING_CROPS", "Chilli, Cotton")
    assert Settings.from_env().disease_naming_crops == ("Chilli", "Cotton")
    monkeypatch.setenv("DISEASE_NAMING_CROPS", "")
    assert Settings.from_env().disease_naming_crops == ()


def test_default_names_only_crops_that_passed_the_bar():
    assert "Tomato" not in Settings().disease_naming_crops
    assert "Potato" not in Settings().disease_naming_crops
    assert "Corn_(maize)" not in Settings().disease_naming_crops


def test_chilli_needs_more_confidence_than_other_crops():
    # 0.70 clears the general 0.6 bar but not chilli's 0.75 (picked on validation photos, docs/SAFETY.md).
    chilli = capture_verdict(ranked(("Chilli___Powdery_mildew", 0.70), ("Chilli___healthy", 0.30)), leaf=0.5,
                             settings=Settings(disease_naming_crops=("Chilli", "Cotton")))
    cotton = capture_verdict(ranked(("Cotton___Bacterial_blight", 0.70), ("Cotton___healthy", 0.30)), leaf=0.5,
                             settings=Settings(disease_naming_crops=("Chilli", "Cotton")))
    assert chilli.verdict == "uncertain" and chilli.reason == "low_confidence"
    assert cotton.verdict == "confident"


def test_a_crop_bar_never_lowers_the_general_bar():
    s = Settings(disease_naming_crops=("Chilli",), low_confidence=0.8,
                 unsure_rules=UnsureRules(crop_confidence=(("Chilli", 0.7),)))
    v = capture_verdict(ranked(("Chilli___Powdery_mildew", 0.75), ("Chilli___healthy", 0.25)), leaf=0.5, settings=s)
    assert v.verdict == "uncertain" and v.reason == "low_confidence"


# ───────────── crops where even "healthy" isn't trusted ─────────────

TEA_OK = (("Tea___healthy", 0.97), ("Tea___Blight", 0.03))


@pytest.mark.parametrize("season_crop", [None, "Tea"])
def test_tea_is_never_called_healthy(season_crop):
    # The model called 148 of 303 sick Nilgiris tea leaves healthy (docs/SAFETY.md, round 5).
    v = capture_verdict(ranked(*TEA_OK), leaf=0.5, settings=Settings(), crop=season_crop)
    assert v.verdict == "uncertain" and v.reason == "crop_not_validated"
    assert v.label == "Tea___healthy"  # kept for the person who reviews it


def test_geminis_healthy_on_tea_is_only_a_guess():
    v = capture_verdict(ranked(*TEA_OK), leaf=0.5, settings=Settings())
    assert gemini_only_guesses(v.label, v.verdict, Settings())


def test_the_map_never_paints_tea_healthy():
    rules, good = map_rules(Settings()), FrameQuality(sharpness=500.0, brightness=120.0)
    r = judge_frame(ranked(*TEA_OK), good, "Tea", rules)
    assert (r.outcome, r.reason, r.label) == ("unsure", "crop_not_validated", "Tea___healthy")
    assert judge_frame(ranked(("Mango___healthy", 0.97), ("Mango___Anthracnose", 0.03)), good, "Mango",
                       rules).outcome == "healthy"


def test_tea_stays_unsure_even_if_someone_switches_its_disease_names_on():
    # The two lists are separate: proving the names says nothing about "healthy".
    s = Settings(disease_naming_crops=("Tea",))
    v = capture_verdict(ranked(*TEA_OK), leaf=0.5, settings=s)
    assert v.verdict == "uncertain" and gemini_only_guesses(v.label, v.verdict, s)
    assert capture_verdict(ranked(("Tea___Blight", 0.97), ("Tea___healthy", 0.03)), leaf=0.5,
                           settings=s).verdict == "confident"


def test_the_no_healthy_list_comes_from_the_environment(monkeypatch):
    monkeypatch.setenv("NO_HEALTHY_CROPS", "Tea, Mango")
    assert Settings.from_env().no_healthy_crops == ("Tea", "Mango") == map_rules(Settings.from_env()).no_healthy_crops
    monkeypatch.setenv("NO_HEALTHY_CROPS", "")
    assert Settings.from_env().no_healthy_crops == ()
    monkeypatch.delenv("NO_HEALTHY_CROPS")
    assert Settings.from_env().no_healthy_crops == ("Tea",)


def test_a_misspelt_crop_stops_the_server_instead_of_switching_healthy_back_on(monkeypatch):
    monkeypatch.setenv("NO_HEALTHY_CROPS", "tea")
    with pytest.raises(ValueError, match="NO_HEALTHY_CROPS"):
        Settings.from_env()
