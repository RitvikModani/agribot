"""Unsure rules, PlantVillage labels and per-cell aggregation (field map, phase 2)."""
from __future__ import annotations

import numpy as np
import pytest
from PIL import Image

from app.fieldmap import plantvillage as pv
from app.fieldmap.aggregate import (Observation, Resolution, apply_resolutions, season_trend, summarize_session,
                                    unsure_pins)
from app.fieldmap.grid import FieldGeometry
from app.fieldmap.unsure import FrameQuality, UnsureRules, frame_quality, judge_frame

LB, EB, OK = "Tomato___Late_blight", "Tomato___Early_blight", "Tomato___healthy"
GOOD = FrameQuality(sharpness=500.0, brightness=120.0)
RULES = UnsureRules()


# --- PlantVillage labels ----------------------------------------------------------------------------------------

def test_the_38_plantvillage_labels():
    assert len(pv.LABELS) == 38 and len(set(pv.LABELS)) == 38
    assert pv.crop_of("Pepper,_bell___Bacterial_spot") == "Pepper,_bell"
    assert pv.is_healthy(OK) and not pv.is_healthy(LB)


def test_a_crop_only_lists_its_own_diseases():
    tomato = pv.diseases_of("Tomato")
    assert len(tomato) == 9 and all(d.startswith("Tomato___") for d in tomato) and OK not in tomato
    assert "Potato___Late_blight" not in tomato
    with pytest.raises(ValueError):
        pv.diseases_of("Coconut")  # no labelled data for it (model/multicrop/india_sets.py LEFT_OUT)


def test_every_tomato_model_label_maps_to_plantvillage():
    from app.labels import LABELS
    assert {pv.from_tomato_model(k) for k in LABELS} <= set(pv.diseases_of("Tomato")) | {OK}


def test_plant_names_from_gemini_become_crops():
    assert pv.crop_from_name("Tomato plant") == "Tomato"
    assert pv.crop_from_name("Solanum lycopersicum (tomato)") == "Tomato"
    assert pv.crop_from_name("bell pepper") == "Pepper,_bell"
    assert pv.crop_from_name("Chilli") == "Chilli"  # its own crop now (multicrop model), never bell pepper
    assert pv.crop_from_name("Pineapple") is None  # not "apple"


def test_display_names():
    assert pv.display("Tomato___Tomato_Yellow_Leaf_Curl_Virus") == "Yellow leaf curl virus"
    assert pv.display("Tomato___Spider_mites Two-spotted_spider_mite") == "Spider mites (two-spotted)"
    assert pv.display("Corn_(maize)___Common_rust_") == "Common rust"


# --- one frame --------------------------------------------------------------------------------------------------

def test_a_clear_confident_frame_is_decided():
    assert judge_frame([(OK, 0.9), (LB, 0.05)], GOOD, "Tomato", RULES).outcome == "healthy"
    r = judge_frame([(LB, 0.85), (EB, 0.1)], GOOD, "Tomato", RULES)
    assert (r.outcome, r.label, r.reason) == ("diseased", LB, None)


@pytest.mark.parametrize("ranked, quality, reason", [
    ([(LB, 0.5), (EB, 0.2)], GOOD, "low_confidence"),
    ([(LB, 0.62), (EB, 0.5)], GOOD, "close_call"),
    ([("Potato___Late_blight", 0.95), (LB, 0.03)], GOOD, "wrong_crop"),
    ([(LB, 0.95), (EB, 0.03)], FrameQuality(sharpness=5.0, brightness=120.0), "blurry"),
    ([(LB, 0.95), (EB, 0.03)], FrameQuality(sharpness=500.0, brightness=10.0), "dark"),
])
def test_each_unsure_reason(ranked, quality, reason):
    r = judge_frame(ranked, quality, "Tomato", RULES)
    assert (r.outcome, r.reason) == ("unsure", reason)


def test_a_bad_frame_is_judged_on_quality_before_anything_else():
    r = judge_frame([("Potato___Late_blight", 0.3)], FrameQuality(2.0, 5.0), "Tomato", RULES)
    assert r.reason == "dark"


def test_a_wrong_crop_frame_keeps_what_it_saw():
    r = judge_frame([("Potato___Late_blight", 0.95)], GOOD, "Tomato", RULES)
    assert r.label == "Potato___Late_blight"


def test_thresholds_are_configurable():
    loose = UnsureRules(min_confidence=0.4, min_margin=0.05)
    assert judge_frame([(LB, 0.5), (EB, 0.2)], GOOD, "Tomato", loose).outcome == "diseased"
    assert judge_frame([(LB, 0.62), (EB, 0.5)], GOOD, "Tomato", loose).outcome == "diseased"


def test_thresholds_come_from_the_environment(monkeypatch):
    monkeypatch.setenv("UNSURE_MIN_CONFIDENCE", "0.75")
    monkeypatch.setenv("UNSURE_MIN_MARGIN", "0.2")
    monkeypatch.setenv("UNSURE_MIN_SHARPNESS", "80")
    monkeypatch.setenv("UNSURE_MIN_BRIGHTNESS", "30")
    monkeypatch.setenv("UNSURE_MIN_VOTES", "3")
    r = UnsureRules.from_env()
    assert (r.min_confidence, r.min_margin, r.min_sharpness, r.min_brightness, r.min_votes) == (0.75, 0.2, 80, 30, 3)


def test_frame_quality_spots_blur_and_darkness():
    flat = Image.new("RGB", (320, 240), (120, 140, 90))
    checks = Image.fromarray((np.indices((240, 320)).sum(axis=0) % 2 * 255).astype(np.uint8)).convert("RGB")
    black = Image.new("RGB", (320, 240), (4, 4, 4))
    assert frame_quality(flat).sharpness < RULES.min_sharpness
    assert frame_quality(checks).sharpness > RULES.min_sharpness
    assert frame_quality(black).brightness < RULES.min_brightness
    assert frame_quality(flat).brightness == pytest.approx(128.3, abs=1)  # ITU-R 601 luma of (120, 140, 90)


# --- many frames per cell ---------------------------------------------------------------------------------------

G = FieldGeometry(length_m=6, width_m=4, cell_m=2)  # 2 rows x 3 cols
T = 1_700_000_000


def obs(row, col, outcome, label=None, conf=0.9, reason=None, at=T, x=None, y=None) -> Observation:
    cx, cy = G.cell_centre(row, col)
    return Observation(at=at, x=cx if x is None else x, y=cy if y is None else y, row=row, col=col,
                       outcome=outcome, label=label, confidence=conf, reason=reason)


def cell(cells, row, col):
    return cells[row * G.cols + col]


def test_every_cell_is_listed_and_unscanned_ones_say_so():
    cells = summarize_session([], G, RULES)
    assert len(cells) == 6 and {c.status for c in cells} == {"unscanned"}
    assert (cells[0].scans, cells[0].last_at, cells[0].dominant) == (0, 0, None)


def test_a_diseased_cell_and_its_dominant_disease():
    cells = summarize_session([obs(0, 0, "diseased", LB, 0.9, at=T), obs(0, 0, "diseased", LB, 0.8, at=T + 5),
                               obs(0, 0, "diseased", EB, 0.7, at=T + 9)], G, RULES)
    c = cell(cells, 0, 0)
    assert (c.status, c.dominant, c.scans, c.diseased, c.healthy, c.unsure) == ("diseased", LB, 3, 3, 0, 0)
    assert c.mean_conf == pytest.approx(0.8) and c.last_at == T + 9


def test_a_mostly_healthy_cell_keeps_its_minor_disease_for_the_mild_colour():
    cells = summarize_session([obs(1, 2, "healthy", OK), obs(1, 2, "healthy", OK), obs(1, 2, "diseased", EB)], G, RULES)
    c = cell(cells, 1, 2)
    assert (c.status, c.dominant, c.healthy, c.diseased) == ("healthy", EB, 2, 1)


def test_one_frame_is_not_enough_to_decide():
    c = cell(summarize_session([obs(0, 1, "diseased", LB)], G, RULES), 0, 1)
    assert (c.status, c.reason) == ("unsure", "too_few_frames")


def test_a_tied_cell_is_diseased_not_a_pin():
    # Half the confident frames saw disease: some plants there are sick. That is a mild cell (heat 0.5), not a job for
    # a person; pins are only for frames the AI couldn't read (spec: low confidence, close call, wrong crop, blur, dark).
    c = cell(summarize_session([obs(0, 1, "diseased", LB), obs(0, 1, "healthy", OK)], G, RULES), 0, 1)
    assert (c.status, c.reason, c.dominant, c.diseased, c.healthy) == ("diseased", None, LB, 1, 1)


def unproven(n):
    return [obs(0, 1, "unsure", LB, 0.9, reason="crop_not_validated") for _ in range(n)]


@pytest.mark.parametrize("healthy, flagged, status", [(2, 3, "unsure"), (2, 2, "unsure"), (3, 2, "healthy"), (0, 2, "unsure")])
def test_a_suspected_disease_on_an_unproven_crop_is_outvoted_only_like_a_named_one(healthy, flagged, status):
    # The same vote a named disease gets (a tie goes to the sick side), but the winner is a person, not a name.
    c = cell(summarize_session([obs(0, 1, "healthy", OK)] * healthy + unproven(flagged), G, RULES), 0, 1)
    assert (c.status, c.dominant, c.diseased) == (status, None, 0)
    assert c.reason == ("crop_not_validated" if status == "unsure" else None)


def test_other_unsure_frames_still_dont_vote():
    frames = [obs(0, 1, "healthy", OK)] * 2 + [obs(0, 1, "unsure", LB, reason="blurry")] * 5
    assert cell(summarize_session(frames, G, RULES), 0, 1).status == "healthy"


def test_unsure_frames_dont_vote_and_the_commonest_reason_wins():
    frames = [obs(1, 0, "unsure", "Potato___Late_blight", reason="wrong_crop"),
              obs(1, 0, "unsure", "Potato___Late_blight", reason="wrong_crop"), obs(1, 0, "unsure", reason="blurry")]
    c = cell(summarize_session(frames, G, RULES), 1, 0)
    assert (c.status, c.reason, c.unsure, c.scans) == ("unsure", "wrong_crop", 3, 3)


def test_frames_off_the_field_are_ignored():
    frames = [Observation(at=T, x=-1, y=-1, row=None, col=None, outcome="diseased", label=LB, confidence=0.9)]
    assert {c.status for c in summarize_session(frames, G, RULES)} == {"unscanned"}


def test_unsure_cells_get_a_geotag():
    anchored = FieldGeometry(length_m=6, width_m=4, cell_m=2, origin_lat=17.98, origin_lng=79.53)
    frames = [obs(1, 0, "unsure", reason="dark", at=T, x=0.5, y=2.5), obs(1, 0, "unsure", reason="dark", at=T + 4, x=1.5, y=3.5)]
    cells = summarize_session(frames, anchored, RULES)
    [pin] = unsure_pins(cells, frames, anchored)
    assert (pin.row, pin.col, pin.reason, pin.at) == (1, 0, "dark", T + 4)
    assert (pin.x, pin.y) == pytest.approx((1.0, 3.0))
    assert pin.lat == pytest.approx(anchored.to_latlng(1.0, 3.0)[0]) and pin.lng is not None
    assert pin.resolution is None


def test_without_gps_a_pin_has_field_metres_only():
    frames = [obs(0, 2, "unsure", reason="close_call")]
    [pin] = unsure_pins(summarize_session(frames, G, RULES), frames, G)
    assert (pin.lat, pin.lng) == (None, None) and (pin.x, pin.y) == (5.0, 1.0)


def test_a_person_resolves_a_pin_and_the_cell_follows():
    frames = [obs(0, 0, "unsure", reason="blurry"), obs(1, 1, "unsure", reason="dark")]
    cells = summarize_session(frames, G, RULES)
    pins = unsure_pins(cells, frames, G)
    cells, pins = apply_resolutions(cells, pins, [Resolution(0, 0, "diseased", LB, T + 60),
                                                  Resolution(1, 1, "healthy", None, T + 70)], "Tomato")
    a, b = cell(cells, 0, 0), cell(cells, 1, 1)
    assert (a.status, a.dominant, a.resolved) == ("diseased", LB, True)
    assert (b.status, b.resolved) == ("healthy", True)
    assert [(p.resolution, p.resolved_label, p.resolved_at) for p in pins] == [("diseased", LB, T + 60), ("healthy", None, T + 70)]


def test_a_resolution_must_name_a_disease_of_this_crop():
    frames = [obs(0, 0, "unsure", reason="blurry")]
    cells = summarize_session(frames, G, RULES)
    pins = unsure_pins(cells, frames, G)
    for bad in (Resolution(0, 0, "diseased", None, T), Resolution(0, 0, "diseased", "Potato___Late_blight", T),
                Resolution(0, 0, "sick", None, T)):
        with pytest.raises(ValueError):
            apply_resolutions(cells, pins, [bad], "Tomato")


def test_season_trend_counts_cells_per_disease_per_session():
    s1 = summarize_session([obs(0, 0, "diseased", LB), obs(0, 0, "diseased", LB),
                            obs(0, 1, "healthy", OK), obs(0, 1, "healthy", OK)], G, RULES)
    s2 = summarize_session([obs(0, 0, "diseased", LB), obs(0, 0, "diseased", LB),
                            obs(0, 1, "diseased", LB), obs(0, 1, "diseased", LB),
                            obs(1, 1, "diseased", EB), obs(1, 1, "diseased", EB)], G, RULES)
    diseases = pv.diseases_of("Tomato")
    t1, t2 = season_trend([(T, s1), (T + 86_400, s2)], diseases)
    assert (t1.started_at, t1.scanned, t1.diseased) == (T, 2, 1)
    assert t1.affected[diseases.index(LB)] == 1 and sum(t1.affected) == 1
    assert (t2.scanned, t2.diseased) == (3, 3)
    assert (t2.affected[diseases.index(LB)], t2.affected[diseases.index(EB)]) == (2, 1)


def test_a_disease_on_a_crop_not_yet_proven_is_unsure_on_the_map():
    gated = UnsureRules(named_crops=("Chilli",))
    r = judge_frame([(LB, 0.85), (EB, 0.1)], GOOD, "Tomato", gated)
    assert r.outcome == "unsure" and r.reason == "crop_not_validated" and r.label == LB
    assert judge_frame([(OK, 0.9), (LB, 0.05)], GOOD, "Tomato", gated).outcome == "healthy"


def test_the_new_reason_is_appended_so_old_maps_still_decode():
    from app.fieldmap.unsure import REASONS
    assert REASONS[:7] == ("low_confidence", "close_call", "wrong_crop", "blurry", "dark", "too_few_frames",
                           "split_votes")
    assert REASONS[7] == "crop_not_validated"


def test_the_api_passes_its_naming_crops_to_the_map():
    from app.config import Settings
    from app.main import map_rules
    assert map_rules(Settings(disease_naming_crops=("Chilli",))).named_crops == ("Chilli",)


def test_the_database_accepts_every_unsure_reason():
    """The newest migration's observations_reason_check must list every reason, or the DB refuses unsure frames."""
    import re
    from pathlib import Path

    migrations = sorted((Path(__file__).resolve().parents[2] / "supabase" / "migrations").glob("*.sql"))
    latest = None
    for path in migrations:
        for m in re.finditer(r"observations_reason_check\s+check\s*\(\s*reason\s+in\s*\((.*?)\)\s*\)", path.read_text(), re.S | re.I):
            latest = set(re.findall(r"'([a-z_]+)'", m.group(1)))
    if latest is None:  # 0006 declares it inline, unnamed
        text = (migrations[0].parent / "0006_field_map.sql").read_text()
        latest = set(re.findall(r"'([a-z_]+)'", re.search(r"reason\s+text check \(reason in \((.*?)\)\)", text, re.S).group(1)))
    from app.fieldmap.unsure import REASONS
    assert set(REASONS) <= latest, f"missing from the database: {set(REASONS) - latest}"


def test_a_crop_can_need_more_confidence_on_the_map():
    rules = UnsureRules()
    good = FrameQuality(sharpness=500, brightness=120)
    chilli = judge_frame([("Chilli___Powdery_mildew", 0.70), ("Chilli___healthy", 0.30)], good, "Chilli", rules)
    assert chilli.outcome == "unsure" and chilli.reason == "low_confidence"
    assert rules.confidence_for("Chilli") == 0.75 and rules.confidence_for("Cotton") == 0.6


def test_crop_bars_come_from_the_environment(monkeypatch):
    monkeypatch.setenv("UNSURE_CROP_CONFIDENCE", "Chilli=0.8, Tomato=0.95")
    rules = UnsureRules.from_env()
    assert rules.confidence_for("Chilli") == 0.8 and rules.confidence_for("Tomato") == 0.95
    monkeypatch.setenv("UNSURE_CROP_CONFIDENCE", "Chilli=1.5")
    with pytest.raises(ValueError):
        UnsureRules.from_env()
