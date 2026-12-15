import pathlib
import sys

import numpy as np
import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
se = pytest.importorskip("safety_eval")
import taxonomy as t  # noqa: E402

LABELS = ["Chilli___healthy", "Chilli___leaf_curl", "Tomato___healthy", t.OTHER]


def test_a_photo_the_model_calls_other_goes_to_a_person_not_a_chilli_disease():
    judge = se.Judge(LABELS, 0.6)
    _, _, reason = judge(np.array([0.05, 0.25, 0.0, 0.70]), "Chilli")
    assert reason == "wrong_crop"


def test_unseen_plants_are_counted_apart_from_the_trained_other_families():
    seen = [d for d in se.OTHER_PLANTDOC if d not in t.UNSEEN_PLANTDOC]
    assert set(t.UNSEEN_PLANTDOC) <= set(se.OTHER_PLANTDOC)
    assert not set(seen) & set(t.UNSEEN_PLANTDOC)


def test_other_plants_counts_a_confident_disease_name_as_a_failure():
    judge = se.Judge(LABELS, 0.6)
    out = se.other_plants(judge, np.array([[0.0, 0.95, 0.0, 0.05], [0.0, 0.0, 0.0, 1.0]]))
    assert out["Chilli"]["given_a_disease_name"] == 1


def test_wilson_low_matches_round_three():
    assert se.wilson_low(55, 60) == pytest.approx(0.819, abs=1e-3)
    assert se.wilson_low(60, 68) == pytest.approx(0.785, abs=1e-3)
    assert se.wilson_low(0, 0) == 0.0


def test_the_bar_needs_fifty_committed_and_a_wilson_low_of_three_quarters():
    assert se.passes_bar(55, 60)
    assert not se.passes_bar(49, 49)  # perfect, but too few to trust
    assert not se.passes_bar(58, 69)  # v2 chilli: 0.737


def test_field_and_web_sets_of_new_crops_are_scored_but_lab_sets_are_not():
    assert {"plantdoc", "chilli", "cotton", "groundnut", "rice_paddydoctor", "wheat_mixed"} <= set(se.FIELD_SOURCES)
    assert "guava_bugl" not in se.FIELD_SOURCES and "potato_pld" not in se.FIELD_SOURCES
    assert "Rice" in se.SEASON_CROPS and "Other" not in se.SEASON_CROPS


def test_thresholds_fit_on_val_pick_the_lowest_that_reaches_the_target():
    labels = ["Chilli___healthy", "Chilli___leaf_curl", t.OTHER]
    # one right answer at 0.65 confidence, one wrong at 0.62: at 0.63 and above only the right one is committed
    p = np.array([[0.65, 0.35, 0.0], [0.62, 0.38, 0.0], [0.1, 0.9, 0.0]])
    y = np.array([0, 1, 1])
    thr = se.fit_thresholds(labels, p, y, target=0.95)
    assert thr["Chilli"] == pytest.approx(0.63)
    assert thr["default"] == 0.6
