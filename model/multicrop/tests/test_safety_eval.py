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
