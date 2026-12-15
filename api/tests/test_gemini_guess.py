"""Gemini as a fallback for crops our own model can't speak for (docs/SAFETY.md section 4).

When AgriBot is unsure on a crop whose disease names aren't proven, or on a plant it doesn't know, Gemini's answer is
saved marked as a guess. The app shows it as "AI guess", never as a diagnosis, and the field map never hears the name.
"""
from __future__ import annotations

import pytest

from app.config import Settings
from app.diagnosis import as_guess
from app.fieldmap import plantvillage as pv
from app.fieldmap.codec import decode
from app.safety import OTHER, capture_verdict, gemini_only_guesses
from conftest import jpeg
from test_ask_gemini import ME, app_with as ask_app, old_capture
from test_capture_ai import RESULT, FakeDiagnosis, app_with, post
from test_fieldmap_api import FakeDiagnosis as MapDiagnosis
from test_fieldmap_api import EB, capture, finish, make, ready

BLIGHT = {"plant_present": True, "common_name": "Okra", "scientific_name": "Abelmoschus esculentus",
          "health": "diseased", "summary": "Veins are yellow.",
          "findings": [{"problem": "Yellow vein mosaic", "kind": "disease", "severity": "severe", "box_2d": None,
                        "advice": "Remove affected plants."}]}


class Ranked:
    """A model that ranks exactly these labels."""

    def __init__(self, *pairs):
        self.pairs = list(pairs)

    def predict(self, x):
        return self.pairs


def saved(store, r):
    return store.diagnoses[r.json()["id"]]


# ───────────── which answers are guesses ─────────────

def ranked_verdict(*pairs, crop=None, settings=Settings()):
    v = capture_verdict(list(pairs), leaf=0.5, settings=settings, crop=crop)
    return v, gemini_only_guesses(v.label, v.verdict, settings)


def test_both_reasons_in_the_brief_make_it_a_guess():
    v, guess = ranked_verdict((OTHER, 0.9), ("Tomato___healthy", 0.1))
    assert v.reason == "not_a_known_crop" and guess
    v, guess = ranked_verdict(("Tomato___Late_blight", 0.97), ("Tomato___healthy", 0.03))
    assert v.reason == "crop_not_validated" and guess


def test_a_shakier_photo_of_the_same_crop_is_not_trusted_more():
    # 0.97 on tomato is only a guess, so 0.5 on tomato can't come out as a diagnosis.
    v, guess = ranked_verdict(("Tomato___Late_blight", 0.5), ("Tomato___healthy", 0.5))
    assert v.reason == "low_confidence" and guess


def test_an_unknown_plant_in_a_scan_is_a_guess_too():
    # With a season running, an unknown plant is reported as wrong_crop.
    v, guess = ranked_verdict((OTHER, 0.9), ("Cotton___healthy", 0.1), crop="Cotton")
    assert v.reason == "wrong_crop" and guess


def test_old_tomato_keys_are_tomato():
    assert gemini_only_guesses("early_blight", "uncertain", Settings())


def test_a_crop_with_proven_names_and_a_sure_answer_are_left_alone():
    assert not gemini_only_guesses("Chilli___Powdery_mildew", "uncertain", Settings())
    assert not gemini_only_guesses("Tomato___healthy", "confident", Settings())
    assert not gemini_only_guesses("Tomato___healthy", "no_leaf", Settings())


def test_switching_a_crop_on_ends_the_guessing():
    on = Settings(disease_naming_crops=("Tomato",))
    assert not gemini_only_guesses("Tomato___Late_blight", "uncertain", on)
    assert gemini_only_guesses(OTHER, "uncertain", on)


def test_a_guess_never_names_a_chemical():
    f = BLIGHT["findings"][0]
    ai = as_guess({**BLIGHT, "findings": [{**f, "problem": "Mancozeb burn"}, f]})
    assert ai["guess"] is True
    assert [x["problem"] for x in ai["findings"]] == ["Yellow vein mosaic"]
    assert "guess" not in BLIGHT  # the answer it was given is untouched


# ───────────── what is saved on the capture ─────────────

@pytest.mark.parametrize("pairs", [
    ((OTHER, 0.9), ("Tomato___healthy", 0.1)),  # not_a_known_crop
    (("Tomato___Late_blight", 0.95), ("Tomato___healthy", 0.05)),  # crop_not_validated
])
def test_geminis_answer_is_saved_as_a_guess(store, clock, pairs):
    r = post(app_with(store, Ranked(*pairs), clock, FakeDiagnosis(BLIGHT)))
    assert r.json()["verdict"] == "uncertain"
    assert saved(store, r) == ("done", {**BLIGHT, "guess": True}, "gemini-x")


def test_a_named_disease_keeps_geminis_plain_answer(store, clock):
    r = post(app_with(store, Ranked(("Chilli___Powdery_mildew", 0.95), ("Chilli___healthy", 0.05)), clock,
                      FakeDiagnosis(RESULT)))
    assert r.json()["verdict"] == "confident" and saved(store, r)[1] == RESULT


@pytest.mark.parametrize("error", ["Gemini quota or rate limit hit (HTTP 429).", "Couldn't reach Gemini (ConnectError).",
                                   "Gemini didn't answer within 30 s."])
def test_when_gemini_fails_the_answer_stays_unsure(store, clock, error):
    r = post(app_with(store, Ranked((OTHER, 0.9), ("Tomato___healthy", 0.1)), clock, FakeDiagnosis(error=error)))
    assert r.json()["verdict"] == "uncertain"
    assert saved(store, r) == ("failed", {"reason": error}, "gemini-x")  # no guess in it


def test_without_gemini_or_past_its_daily_limit_the_answer_stays_unsure(store, clock):
    model = Ranked((OTHER, 0.9), ("Tomato___healthy", 0.1))
    r = post(app_with(store, model, clock, None))
    assert (r.json()["verdict"], r.json()["ai_status"]) == ("uncertain", "skipped")
    clock.advance(2)
    r = post(app_with(store, model, clock, FakeDiagnosis(BLIGHT), ai_daily_limit=0))
    assert (r.json()["verdict"], r.json()["ai_status"]) == ("uncertain", "skipped") and store.diagnoses == {}


def test_asking_gemini_later_gives_a_guess_too(store, classifier, clock):
    from dataclasses import replace
    cid = old_capture(store, photo=jpeg())
    store.captures[cid] = replace(store.captures[cid], verdict="uncertain")
    r = ask_app(store, classifier, clock, FakeDiagnosis(BLIGHT)).post(f"/v1/captures/{cid}/gemini", headers=ME)
    assert r.json()["ai"] == {**BLIGHT, "guess": True} == store.diagnoses[cid][1]


# ───────────── the field map: a person, never a name ─────────────

def unproven(store, classifier, clock, diagnosis):
    from app.config import Settings as S
    return make(store, classifier, clock, diagnosis=diagnosis, settings=S(rover_speed_mps=0.5))  # tomato names off


@pytest.mark.parametrize("gemini_says", [("Tomato", "Solanum lycopersicum"), ("Black nightshade", "Solanum nigrum")])
def test_the_spot_is_pinned_for_a_person_whatever_gemini_calls_it(store, classifier, clock, gemini_says):
    fm = unproven(store, classifier, clock, MapDiagnosis(*gemini_says))
    _, _, session_id = ready(fm)
    for _ in range(3):
        capture(fm)
        clock.advance(2)
    assert {(o.outcome, o.reason) for o in fm.fields.observations([session_id])} == {("unsure", "crop_not_validated")}
    finish(fm, session_id)
    m = decode(fm.maps.get(fm.fields.get_session(session_id).map_path))
    assert m.pins and {p.reason for p in m.pins} == {"crop_not_validated"}
    assert all(c.status in ("unsure", "unscanned") and c.dominant is None for c in m.cells)
    assert all(sum(t.affected) == 0 and t.diseased == 0 for t in m.trend)
    assert EB in pv.diseases_of("Tomato")  # the name existed; the map just never used it
