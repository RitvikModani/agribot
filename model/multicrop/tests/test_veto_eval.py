"""The weed veto's arithmetic: a vetoed photo goes to a person, and nothing else about the table changes."""
import pathlib
import sys

import numpy as np

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
import safety_eval as s  # noqa: E402
import veto_eval as v  # noqa: E402

OLD = ["Chilli___healthy", "Chilli___Powdery_mildew", "Cotton___healthy"]
NEW = ["Chilli___healthy", s.t.OTHER]


def test_the_veto_fires_at_half_belief_in_an_unknown_plant():
    assert v.veto(NEW, np.array([[0.5, 0.5], [0.51, 0.49], [0.0, 1.0]])).tolist() == [True, False, True]


def test_a_vetoed_photo_is_sent_to_a_person_not_scored():
    judge, p = s.Judge(OLD, 0.6), np.array([[0.1, 0.9, 0.0], [0.1, 0.9, 0.0]])
    c = v.crops_with_veto(OLD, judge, p, np.array([1, 0]), ["chilli"] * 2, np.array([False, True]))["Chilli"]
    assert (c["committed"], c["right"], c["false_alarm"], c["sent_to_person"]) == (1, 1, 0, 1)


def test_weeds_are_counted_per_crop_and_vetoed_ones_are_not_named():
    judge, p = s.Judge(OLD, 0.6), np.array([[0.1, 0.9, 0.0], [0.95, 0.05, 0.0], [0.1, 0.9, 0.0]])
    out = v.weeds_named(judge, p, np.array([False, False, True]))
    assert out["Chilli"] == {"given_a_disease_name": 1, "called_healthy_crop": 1}
    assert out["photos"] == 3 and out["given_a_disease_name"] == 1
