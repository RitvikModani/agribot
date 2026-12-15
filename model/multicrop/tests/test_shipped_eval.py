"""How the farmers' photos are marked: an expert's list of problems against the one label the app shows."""
import pathlib
import sys

import pytest

pytest.importorskip("fastapi")
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
import shipped_eval as e  # noqa: E402

BRINJAL = e.CROPS["Brinjal"][1]


@pytest.mark.parametrize("said,expert,ok", [
    ("Mite_damage_(pest)", "Mites", True),
    ("Mite_damage_(pest)", "Phomopsis Blight_ Mites", True),  # any of the listed problems counts as right
    ("Wilt", "Mites", False),
    ("Wilt", "Potassium Deficiency", False)])
def test_our_label_is_right_if_it_matches_any_problem_the_expert_listed(said, expert, ok):
    assert e.right(said, expert, BRINJAL) is ok


def test_cottons_only_label_is_right_on_any_sick_plant():
    assert e.right("Diseased", "Whiteflies", {})


def test_every_label_we_look_for_exists_in_a_shipped_model():
    import json
    ours = {lab for v in ("v1", "v4")
            for lab in json.loads((e.REPO / f"model/agribot_multicrop_{v}.json").read_text())["labels"]}
    for crop, words in e.CROPS.values():
        for m in words.values():
            for label in (m if isinstance(m, tuple) else (m,)):
                assert f"{crop}___{label}" in ours
