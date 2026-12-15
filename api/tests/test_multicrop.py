"""The multicrop model path: sidecar spec, calibrated probabilities, crop-aware unsure, fast decode."""
from __future__ import annotations

import hashlib
import io
import json
import pathlib
import shutil

import numpy as np
import pytest
from PIL import Image

from app.config import Settings
from app.fieldmap import plantvillage as pv
from app.fieldmap.unsure import FrameQuality, UnsureRules, condition_on_crop, judge_frame
from app.inference import ModelSpec, OnnxClassifier, storage_key
from app.preprocess import InvalidImage, decode_small, to_tensor

FIX = pathlib.Path(__file__).parent / "fixtures"
TINY = FIX / "tiny_multicrop.onnx"
GOOD = FrameQuality(sharpness=500.0, brightness=120.0)


def tensor(value: float) -> np.ndarray:
    return np.full((1, 224, 224, 3), value, dtype=np.float32)  # in the [-1, 1] the API's to_tensor makes


# ── model spec ──

def test_spec_defaults_to_the_tomato_teachable_machine_model_without_a_sidecar(tmp_path):
    spec = ModelSpec.for_model(tmp_path / "agribot_tomato_v1.onnx")
    assert spec.input == "minus1_1" and spec.output == "probs" and len(spec.labels) == 10


def test_spec_reads_the_sidecar_next_to_the_model():
    spec = ModelSpec.for_model(TINY)
    assert spec.labels[2] == "Chilli___healthy" and spec.input == "0_255" and spec.output == "logits"


def test_spec_rejects_a_sidecar_with_an_unknown_input_scale(tmp_path):
    shutil.copy(TINY, tmp_path / "m.onnx")
    (tmp_path / "m.json").write_text(json.dumps({"labels": ["Tomato___healthy"], "input": "0_1"}))
    with pytest.raises(ValueError):
        ModelSpec.for_model(tmp_path / "m.onnx")


# ── classifier ──

def test_multicrop_classifier_rescales_input_and_softmaxes_logits():
    clf = OnnxClassifier(TINY)
    white = clf.predict(tensor(1.0))
    black = clf.predict(tensor(-1.0))
    assert white[0][0] == "Chilli___healthy"
    assert black[0][0] == "healthy"  # tomato labels keep the short keys the dashboard knows
    assert sum(p for _, p in white) == pytest.approx(1.0, abs=1e-5)
    assert [p for _, p in white] == sorted((p for _, p in white), reverse=True)


def test_temperature_above_one_softens_confidence(tmp_path):
    shutil.copy(TINY, tmp_path / "m.onnx")
    spec = json.loads((FIX / "tiny_multicrop.json").read_text())
    (tmp_path / "m.json").write_text(json.dumps({**spec, "temperature": 3.0}))
    sharp = OnnxClassifier(TINY).predict(tensor(-1.0))[0][1]
    soft = OnnxClassifier(tmp_path / "m.onnx").predict(tensor(-1.0))[0][1]
    assert soft < sharp


def test_predict_batch_matches_single_predictions():
    clf = OnnxClassifier(TINY)
    batch = clf.predict_batch(np.concatenate([tensor(1.0), tensor(-1.0)]))
    assert batch[0][0][0] == clf.predict(tensor(1.0))[0][0]
    assert batch[1][0][0] == clf.predict(tensor(-1.0))[0][0]


def test_storage_key_shortens_tomato_and_keeps_other_crops_whole():
    assert storage_key("Tomato___Early_blight") == "early_blight"
    assert storage_key("Chilli___Powdery_mildew") == "Chilli___Powdery_mildew"


def test_to_plantvillage_takes_both_key_styles():
    assert pv.to_plantvillage("early_blight") == "Tomato___Early_blight"
    assert pv.to_plantvillage("Groundnut___Rust") == "Groundnut___Rust"


def test_new_telangana_crops_have_disease_lists():
    assert "Chilli___Leaf_curl_(mites_thrips)" in pv.diseases_of("Chilli")
    assert pv.diseases_of("Cotton") == ["Cotton___Diseased"]
    assert len(pv.diseases_of("Groundnut")) == 4
    assert pv.crop_from_name("Capsicum annuum (chilli)") == "Chilli"
    assert pv.crop_from_name("Gossypium hirsutum") == "Cotton"
    assert pv.crop_from_name("groundnut") == "Groundnut"


# ── crop-aware unsure ──

RANKED = [("Chilli___healthy", 0.50), ("Tomato___Early_blight", 0.30), ("Tomato___healthy", 0.20)]


def test_condition_on_crop_renormalises_within_the_season_crop():
    crop_p, within = condition_on_crop(RANKED, "Tomato")
    assert crop_p == pytest.approx(0.5)
    assert within[0] == ("Tomato___Early_blight", pytest.approx(0.6))
    assert [k for k, _ in within] == ["Tomato___Early_blight", "Tomato___healthy"]


def test_low_crop_probability_is_wrong_crop_even_when_within_crop_is_confident():
    rules = UnsureRules(min_crop_probability=0.6)
    crop_p, within = condition_on_crop(RANKED, "Tomato")
    assert judge_frame(within, GOOD, "Tomato", rules, crop_probability=crop_p).reason == "wrong_crop"


def test_enough_crop_probability_lets_the_within_crop_answer_stand():
    rules = UnsureRules(min_crop_probability=0.4, min_confidence=0.55, min_margin=0.1)
    crop_p, within = condition_on_crop(RANKED, "Tomato")
    result = judge_frame(within, GOOD, "Tomato", rules, crop_probability=crop_p)
    assert result.outcome == "diseased" and result.label == "Tomato___Early_blight"


# ── fast decode ──

def jpeg(size=(640, 480), orientation: int | None = None) -> bytes:
    img = Image.new("RGB", size, (60, 140, 50))
    img.paste((200, 30, 30), (0, 0, size[0] // 4, size[1] // 4))  # red top-left corner shows orientation
    buf = io.BytesIO()
    exif = Image.Exif()
    if orientation:
        exif[0x0112] = orientation
    img.save(buf, "JPEG", quality=85, exif=exif.tobytes())
    return buf.getvalue()


def test_decode_small_shrinks_vga_but_keeps_enough_pixels_for_model_and_quality():
    img = decode_small(jpeg((640, 480)), min_side=96)
    assert img.size == (320, 240)
    assert to_tensor(img).shape == (1, 224, 224, 3)


def test_decode_small_leaves_small_frames_alone():
    assert decode_small(jpeg((400, 300)), min_side=96).size == (400, 300)


def test_decode_small_checks_min_side_on_the_real_size():
    with pytest.raises(InvalidImage):
        decode_small(jpeg((90, 80)), min_side=96)
    with pytest.raises(InvalidImage):
        decode_small(b"not a jpeg", min_side=96)


def test_decode_small_still_applies_exif_rotation():
    img = decode_small(jpeg((640, 480), orientation=6), min_side=96)  # 6 = rotate 90 clockwise to display
    assert img.size == (240, 320)


# The shipped multicrop model ------------------------------------------------------------------------------------

API_DIR = pathlib.Path(__file__).resolve().parents[1]
REPO = API_DIR.parent
SHIPPED = API_DIR / "model" / "agribot_multicrop_v4.onnx"  # the all-India model, for every crop by default
SPECIALIST = API_DIR / "model" / "agribot_multicrop_v1.onnx"  # still answers for Chilli, Cotton and Groundnut
BOTH = pytest.mark.parametrize("name", ["agribot_multicrop_v4", "agribot_multicrop_v1"])


@BOTH
def test_api_multicrop_model_is_the_finalized_model(name):
    digest = lambda p: hashlib.sha256(p.read_bytes()).hexdigest()  # noqa: E731
    for ext in (".onnx", ".json"):
        assert digest(API_DIR / "model" / (name + ext)) == digest(REPO / "model" / (name + ext))


def test_default_settings_load_both_models():
    s = Settings()
    assert s.model_path == "model/agribot_multicrop_v4.onnx" and (API_DIR / s.model_path).exists()
    spec = ModelSpec.for_model(SHIPPED)
    assert spec.version == s.model_version == "multicrop-mnv3-v4"
    assert spec.input == "0_255" and spec.output == "logits" and spec.temperature > 0
    [(path, version, crops)] = s.crop_models
    assert (API_DIR / path).exists() and ModelSpec.for_model(API_DIR / path).version == version
    assert set(crops) <= {pv.crop_of(label) for label in ModelSpec.for_model(API_DIR / path).labels}


def test_every_shipped_label_is_a_known_crop_and_disease():
    for path, count, crops in ((SHIPPED, 148, 24), (SPECIALIST, 31, 7)):
        spec = ModelSpec.for_model(path)
        assert len(spec.labels) == count
        for label in spec.labels:
            assert label in pv.ALL_LABELS or label == "Other___unknown_plant", label
        assert len({pv.crop_of(label) for label in spec.labels} - {"Other"}) == crops
    assert {pv.crop_of(label) for label in ModelSpec.for_model(SPECIALIST).labels} == {
        "Chilli", "Corn_(maize)", "Cotton", "Groundnut", "Potato", "Soybean", "Tomato"}


def test_every_crop_named_by_default_is_a_crop_its_model_knows():
    s = Settings()
    specialist = {c for _, _, crops in s.crop_models for c in crops}
    general = {pv.crop_of(label) for label in ModelSpec.for_model(SHIPPED).labels}
    for crop in s.disease_naming_crops:
        assert crop in specialist or crop in general, crop
        assert pv.diseases_of(crop), crop


@pytest.mark.parametrize("path", [SHIPPED, SPECIALIST])
def test_shipped_model_ranks_a_real_tomato_photo(path):
    fixture = next(p for p in (REPO / "model" / "fixtures" / "late_blight").iterdir() if p.suffix.lower() == ".jpg")
    ranked = OnnxClassifier(path, threads=1).predict(to_tensor(decode_small(fixture.read_bytes(), 96)))
    probs = [p for _, p in ranked]
    assert len(ranked) == len(ModelSpec.for_model(path).labels) and probs == sorted(probs, reverse=True)
    assert abs(sum(probs) - 1) < 1e-4
    assert ranked[0][0] == "late_blight"  # tomato is stored under the short key the dashboard already knows
    total, within = condition_on_crop([(pv.to_plantvillage(k), p) for k, p in ranked], "Tomato")
    assert total > 0.5 and within[0][0] == "Tomato___Late_blight"  # the field map's view of the same frame


def test_database_accepts_every_label_and_crop_the_api_can_store():
    """supabase/migrations/0007_multicrop.sql must allow what the API writes, or inserts fail with 503."""
    import re
    sql = (REPO / "supabase" / "migrations" / "0007_multicrop.sql").read_text()
    pattern = re.search(r"label ~ '([^']+)'", sql).group(1)
    tomato_keys = set(re.findall(r"'([a-z_]+)'", sql.split("or (char_length")[0].split("check (")[1]))
    for label in ModelSpec.for_model(SHIPPED).labels + ModelSpec.for_model(SPECIALIST).labels + pv.ALL_LABELS:
        key = storage_key(label)
        assert key in tomato_keys or (len(key) <= 80 and re.fullmatch(pattern, key)), key
    # The season crop list is replaced by each migration that widens it; the newest one counts.
    newest = sorted((REPO / "supabase" / "migrations").glob("*.sql"))
    crop_sql = [m.read_text() for m in newest if "seasons_crop_check check" in m.read_text()][-1]
    crops = set(re.findall(r"'([^']+)'", crop_sql.split("seasons_crop_check check")[1]))
    assert set(pv.CROPS) <= crops
