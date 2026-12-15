"""Round 5's rules: the bar is safety_eval's, an unseen collection can only keep a crop off the list, and a disease
the head was never taught counts against it."""
import pathlib
import sys

import numpy as np
import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
ue = pytest.importorskip("unseen_eval")
from field_sets import SETS  # noqa: E402


class Says:
    """A head that gives each photo the answer it is told to."""
    labels = ["Tea___Blight", "Tea___healthy", ue.OTHER]
    limit = 0.6

    def __init__(self, *answers):
        self.p = np.array([[0.98 if i == a else 0.01 for i in range(3)] for a in answers])

    def probs(self, f):
        return self.p


def test_a_disease_never_taught_is_wrong_when_named_and_fine_when_unsure():
    c = ue.score(Says(0, 2, 1), np.zeros((3, 1)), ["Tea___Black_rot"] * 3, ["t/a/1.jpg", "t/a/2.jpg", "t/a/3.jpg"])
    assert (c["n"], c["committed"], c["right"], c["wrong_disease"], c["missed_disease"]) == (3, 2, 0, 1, 1)


def test_the_bar_is_the_repos_own():
    good = ue.score(Says(*[0] * 60), np.zeros((60, 1)), ["Tea___Blight"] * 60, [f"t/a/{i}.jpg" for i in range(60)])
    few = ue.score(Says(*[0] * 49), np.zeros((49, 1)), ["Tea___Blight"] * 49, [f"t/a/{i}.jpg" for i in range(49)])
    assert good["passes_bar"] and not few["passes_bar"]
    assert good["one_vote_per_burst"]["bursts"] == 3  # 60 numbered shots are three bursts of twenty


def test_a_crop_needs_both_tests():
    ok, bad, small = ({"passes_bar": p, "committed": n} for p, n in ((True, 80), (False, 80), (False, 9)))
    assert ue.verdict(ok, {"a": ok}) == {"held_out": True, "unseen": True}
    assert ue.verdict(ok, {"a": ok, "b": bad})["unseen"] is False
    assert ue.verdict(ok, {"a": ok, "b": small})["unseen"] is True
    assert ue.verdict(ok, {})["unseen"] is False  # nobody else's photos to test on: not proven


@pytest.mark.parametrize("a,b,same", [
    ("s/x/IMG_20210607_1640.jpg", "s/x/IMG_20210607_1649.jpg", True),
    ("s/x/IMG_20210607_1640.jpg", "s/y/IMG_20210607_1640.jpg", False),
    ("s/x/101.jpg", "s/x/119.jpg", True), ("s/x/101.jpg", "s/x/121.jpg", False)])
def test_neighbouring_shots_share_a_split(a, b, same):
    assert (ue.burst(a) == ue.burst(b)) is same
    if same:
        assert ue.split_of(a) == ue.split_of(b)


def test_lab_sets_are_never_the_proof_and_every_crop_has_a_healthy_class():
    assert all(fs.kind in ("field", "lab") and fs.use in ("teach", "test") for fs in SETS)
    assert len({(fs.name, fs.crop) for fs in SETS}) == len(SETS)
    for crop in {fs.crop for fs in SETS}:
        assert any("healthy" in fs.folders.values() for fs in SETS if fs.crop == crop and fs.use == "teach")


def test_the_unseen_weeds_never_train_a_head():
    assert not set(ue.OTHER_LEAVES) & set(ue.s.t.UNSEEN_PLANTDOC)
