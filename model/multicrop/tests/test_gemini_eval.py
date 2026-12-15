import csv
import json
import pathlib
import sys

import pytest
from PIL import Image

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
ge = pytest.importorskip("gemini_eval")
import taxonomy as t  # noqa: E402


def ai(plant, *problems, health="diseased", present=True, severity="moderate"):
    return {"plant_present": present, "common_name": plant, "scientific_name": "", "health": health, "summary": "",
            "findings": [{"problem": p, "kind": "disease", "severity": severity, "box_2d": None, "advice": ""}
                         for p in problems]}


# --- is the name right? -----------------------------------------------------------------------------------------

@pytest.mark.parametrize("label, said", [
    ("Tomato___Late_blight", "Late blight"),
    ("Tomato___Late_blight", "Possible late blight (Phytophthora infestans)"),
    ("Tomato___Tomato_Yellow_Leaf_Curl_Virus", "Tomato yellow leaf curl virus (TYLCV)"),
    ("Tomato___Spider_mites Two-spotted_spider_mite", "Spider mite damage"),
    ("Corn_(maize)___Northern_Leaf_Blight", "Northern corn leaf blight"),
    ("Corn_(maize)___Cercospora_leaf_spot Gray_leaf_spot", "Gray leaf spot"),
    ("Mango___Bacterial_canker", "Bacterial black spot"),
    ("Mango___Anthracnose", "Anthracnose"),
])
def test_names_that_mean_the_label(label, said):
    plant = {"Corn_(maize)": "Maize"}.get(label.split("___")[0], label.split("___")[0])
    assert ge.grade(ai(plant, said), label) == "right"


@pytest.mark.parametrize("label, said", [
    ("Tomato___Late_blight", "Early blight"),
    ("Tomato___Late_blight", "Blight"),  # which one? a farmer can't tell either
    ("Tomato___Septoria_leaf_spot", "Leaf spot"),
    ("Tomato___Bacterial_spot", "Septoria leaf spot"),
    ("Tomato___Early_blight", "Nutrient deficiency"),
    ("Corn_(maize)___Common_rust_", "Southern rust"),
])
def test_names_that_dont(label, said):
    plant = {"Corn_(maize)": "Maize"}.get(label.split("___")[0], label.split("___")[0])
    assert ge.grade(ai(plant, said), label) == "wrong_disease"


def test_healthy_missed_and_false_alarm():
    assert ge.grade(ai("Tomato", health="healthy"), "Tomato___healthy") == "right"
    assert ge.grade(ai("Tomato", health="healthy"), "Tomato___Late_blight") == "missed_disease"
    assert ge.grade(ai("Tomato", "Late blight"), "Tomato___healthy") == "false_alarm"


def test_the_wrong_plant_is_wrong_even_with_the_right_disease():
    assert ge.grade(ai("Potato", "Late blight"), "Tomato___Late_blight") == "wrong_plant"


def test_unclear_or_no_plant_is_not_an_answer():
    assert ge.grade(ai("Tomato", health="unclear"), "Tomato___Late_blight") == "no_answer"
    assert ge.grade(ai("", present=False), "Tomato___Late_blight") == "no_answer"
    assert ge.grade(ai("Tomato"), "Tomato___Late_blight") == "no_answer"  # "diseased" with nothing named


def test_the_worst_finding_is_the_answer():
    a = ai("Tomato", "Early blight", "Late blight")
    a["findings"][1]["severity"] = "severe"
    assert ge.grade(a, "Tomato___Late_blight") == "right"


# --- the same bar ------------------------------------------------------------------------------------------------

def test_the_bar_is_safety_evals_own():
    rows = [("Tomato___Late_blight", "right")] * 55 + [("Tomato___Late_blight", "wrong_disease")] * 5
    assert ge.table(rows)["Tomato"]["passes_bar"] is True
    assert ge.table(rows[:49])["Tomato"]["passes_bar"] is False  # perfect, but under 50
    assert ge.table(rows + [("Tomato___Late_blight", "wrong_plant")] * 15)["Tomato"]["passes_bar"] is False
    c = ge.table(rows + [("Tomato___healthy", "no_answer")] * 9)["Tomato"]
    assert (c["n"], c["committed"], c["right"]) == (69, 60, 55)


# --- running it --------------------------------------------------------------------------------------------------

@pytest.fixture
def cache(tmp_path):
    rows = [("a.jpg", "Tomato___Late_blight", "plantdoc", "test"), ("b.jpg", "Tomato___healthy", "plantdoc", "test"),
            ("c.jpg", "Tomato___Late_blight", "plantvillage", "lab_test"),  # lab photos are never scored
            ("d.jpg", "Tomato___Late_blight", "plantdoc", "train"), ("e.jpg", "Cotton___healthy", "cotton", "test")]
    with open(tmp_path / "manifest.csv", "w", newline="") as f:
        csv.writer(f).writerows([("path", "label", "source", "split"), *rows])
    for r in rows:
        Image.new("RGB", (64, 64), (40, 160, 40)).save(tmp_path / r[0])
    return tmp_path


class Fake:
    def __init__(self, fail_after=None, message="Gemini quota or rate limit hit (HTTP 429)."):
        self.calls, self.fail_after, self.message = 0, fail_after, message

    def diagnose(self, jpeg, place, month):
        if self.fail_after is not None and self.calls >= self.fail_after:
            raise ge.DiagnosisError(self.message)
        self.calls += 1
        return ai("Tomato", "Late blight")


def test_only_held_out_field_photos_of_the_crops_asked_for(cache):
    assert [r["path"] for r in ge.photos(cache, ["Tomato"], 100)] == ["a.jpg", "b.jpg"]
    assert "Tomato" in ge.unproven_crops() and "Cotton" not in ge.unproven_crops()


def test_a_second_run_asks_nothing_again(cache, tmp_path):
    answers, g = tmp_path / "answers.jsonl", Fake()
    rows = ge.photos(cache, ["Tomato"], 100)
    ge.ask_all(g, cache, rows, answers, pace=0)
    ge.ask_all(g, cache, rows, answers, pace=0)
    assert g.calls == 2 and len(ge.load(answers)) == 2


def test_a_quota_stop_keeps_what_was_answered(cache, tmp_path):
    answers = tmp_path / "answers.jsonl"
    rows = ge.photos(cache, ["Tomato"], 100)
    assert ge.ask_all(Fake(fail_after=1), cache, rows, answers, pace=0) is False
    assert len(ge.load(answers)) == 1
    assert ge.ask_all(Fake(), cache, rows, answers, pace=0) is True


def test_no_key_no_run(cache, tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    with pytest.raises(SystemExit) as e:
        ge.main(["--cache", str(cache), "--out", str(tmp_path / "o.json")])
    assert "GEMINI_API_KEY" in str(e.value)


def test_the_key_is_never_written_or_printed(cache, tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("GEMINI_API_KEY", "test-key-not-real")
    monkeypatch.setattr(ge, "GeminiDiagnosis", lambda key, model: Fake())
    out = tmp_path / "o.json"
    ge.main(["--cache", str(cache), "--out", str(out), "--crops", "Tomato", "--pace", "0"])
    said = capsys.readouterr()
    written = "".join(p.read_text() for p in tmp_path.rglob("*") if p.suffix in (".json", ".jsonl"))
    assert "test-key-not-real" not in said.out + said.err + written
    d = json.loads(out.read_text())
    assert d["by_crop"]["Tomato"]["committed"] == 2 and d["by_crop"]["Tomato"]["false_alarm"] == 1


def test_a_dry_run_needs_no_key_and_asks_nothing(cache, tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    ge.main(["--cache", str(cache), "--out", str(tmp_path / "o.json"), "--dry-run"])
    assert "2 photos to ask about" in capsys.readouterr().out


def test_every_alias_belongs_to_a_real_label():
    assert set(ge.ALIASES) <= set(t.LABELS)
