"""Two models, one answer: the all-India model for every crop, the older model where its field record is better."""
import numpy as np

from app.config import Settings
from app.inference import CropRouter

X = np.zeros((1, 224, 224, 3), np.float32)


class Fixed:
    def __init__(self, *ranked):
        self.ranked = list(ranked)
        self.calls = 0

    def predict(self, x):
        self.calls += 1
        return self.ranked


def router():
    general = Fixed(("Rice___Blast", 0.9), ("Chilli___healthy", 0.1))
    old = Fixed(("Chilli___Powdery_mildew", 0.8), ("Chilli___healthy", 0.2))
    return CropRouter(general, "v4", {"Chilli": (old, "v1"), "Cotton": (old, "v1")}), general, old


def test_a_chilli_season_uses_the_chilli_model_only():
    r, general, old = router()
    assert r.route(X, "Chilli") == (old.ranked, "v1")
    assert general.calls == 0


def test_a_rice_season_uses_the_all_india_model():
    r, general, old = router()
    assert r.route(X, "Rice") == (general.ranked, "v4")
    assert old.calls == 0


def test_without_a_season_a_photo_that_looks_like_chilli_is_judged_by_the_chilli_model():
    general = Fixed(("Chilli___Leaf_curl_(mites_thrips)", 0.7), ("Rice___Blast", 0.3))
    old = Fixed(("Chilli___Powdery_mildew", 0.8), ("Chilli___healthy", 0.2))
    r = CropRouter(general, "v4", {"Chilli": (old, "v1")})
    assert r.route(X, None) == (old.ranked, "v1")
    assert r.predict(X) == old.ranked


def test_without_a_season_other_crops_keep_the_all_india_answer():
    r, general, old = router()
    assert r.route(X, None) == (general.ranked, "v4")
    assert old.calls == 0


def test_tomato_short_keys_still_route_by_crop():
    general = Fixed(("late_blight", 0.9), ("Rice___Blast", 0.1))
    r = CropRouter(general, "v4", {"Chilli": (Fixed(), "v1")})
    assert r.route(X, None) == (general.ranked, "v4")


def test_default_settings_route_the_three_proven_crops_to_v1():
    s = Settings()
    assert s.model_path == "model/agribot_multicrop_v4.onnx" and s.model_version == "multicrop-mnv3-v4"
    v1 = ("model/agribot_multicrop_v1.onnx", "multicrop-mnv3-v1", ("Chilli", "Cotton", "Groundnut"))
    assert s.crop_models == (v1,)


def test_crop_models_from_env(monkeypatch):
    monkeypatch.setenv("CROP_MODELS", "Chilli, Cotton=model/a.onnx@va; Rice=model/b.onnx@vb")
    assert Settings.from_env().crop_models == (("model/a.onnx", "va", ("Chilli", "Cotton")),
                                               ("model/b.onnx", "vb", ("Rice",)))
    monkeypatch.setenv("CROP_MODELS", "")
    assert Settings.from_env().crop_models == ()


def test_default_crop_bars_include_the_round_4_fits():
    from app.fieldmap.unsure import UnsureRules
    bars = dict(UnsureRules().crop_confidence)
    assert bars == {"Chilli": 0.75, "Cassava": 0.84, "Cucumber": 0.71, "Papaya": 0.72, "Rice": 0.69}


def routed(store, classifier, clock):
    """The all-India model (the shared test classifier) plus a chilli specialist that always says powdery mildew."""
    import test_fieldmap_api as fmt
    chilli = Fixed(("Chilli___Powdery_mildew", 0.97), ("Chilli___healthy", 0.03))
    fm = fmt.make(store, CropRouter(classifier, "multicrop-mnv3-v4", {"Chilli": (chilli, "multicrop-mnv3-v1")}), clock)
    return fmt, fm, chilli


def test_a_chilli_season_capture_is_judged_and_labelled_by_the_chilli_model(store, classifier, clock):
    fmt, fm, chilli = routed(store, classifier, clock)
    fmt.ready(fm, crop="Chilli")
    row = fm.store.captures[fmt.capture(fm)]
    assert chilli.calls == 1
    assert row.model_version == "multicrop-mnv3-v1"
    assert row.top3[0]["label"] == "Chilli___Powdery_mildew"


def test_a_tomato_season_capture_uses_the_all_india_model(store, classifier, clock):
    fmt, fm, chilli = routed(store, classifier, clock)
    fmt.ready(fm, crop="Tomato")
    row = fm.store.captures[fmt.capture(fm)]
    assert chilli.calls == 0 and row.model_version == "multicrop-mnv3-v4"


def test_the_docker_image_loads_the_default_model():
    """A MODEL_PATH baked into the image with the default MODEL_VERSION would label v1 answers as v4."""
    import pathlib
    import re
    docker = (pathlib.Path(__file__).resolve().parents[1] / "Dockerfile").read_text()
    baked = re.search(r"MODEL_PATH=(\S+)", docker)
    assert baked is None or baked.group(1) == Settings().model_path


# The weed veto (WEED_VETO, off by default): the all-India model may say "that isn't a crop I know" over a specialist.
WEED = "Other___unknown_plant"


def vetoing(other: float, veto: float | None = 0.5):
    general = Fixed(*sorted([(WEED, other), ("Chilli___healthy", round(1 - other, 3))], key=lambda r: -r[1]))
    old = Fixed(("Chilli___Powdery_mildew", 0.97), ("Chilli___healthy", 0.03))
    return CropRouter(general, "v4", {"Chilli": (old, "v1")}, weed_veto=veto), general, old


def test_the_weed_veto_is_off_by_default_and_costs_no_extra_model_run():
    assert Settings().weed_veto is None
    r, general, old = vetoing(0.99, veto=None)
    assert r.route(X, "Chilli") == (old.ranked, "v1")
    assert general.calls == 0


def test_with_the_veto_on_a_likely_weed_gets_the_all_india_answer():
    r, general, old = vetoing(0.5)
    assert r.route(X, "Chilli") == (general.ranked, "v4")


def test_with_the_veto_on_a_likely_crop_keeps_the_specialists_answer():
    r, general, old = vetoing(0.49)
    assert r.route(X, "Chilli") == (old.ranked, "v1")


def test_the_veto_never_touches_crops_without_a_specialist():
    r, general, old = vetoing(0.9)
    assert r.route(X, "Rice") == (general.ranked, "v4")
    assert general.calls == 1 and old.calls == 0


def test_a_vetoed_photo_is_always_unsure():
    """Below 0.5 the all-India model could still put a chilli disease on top, the very names it failed the bar on."""
    from app.safety import capture_verdict
    for other in (0.5, 0.7, 1.0):
        ranked, _ = vetoing(other)[0].route(X, "Chilli")
        v = capture_verdict(ranked, 1.0, Settings(), "Chilli")
        assert v.verdict == "uncertain"


def test_weed_veto_from_env(monkeypatch):
    import pytest
    for off in ("", "off", "0"):
        monkeypatch.setenv("WEED_VETO", off)
        assert Settings.from_env().weed_veto is None
    monkeypatch.setenv("WEED_VETO", "0.5")
    assert Settings.from_env().weed_veto == 0.5
    for bad in ("0.49", "1.01", "-1", "nan"):
        monkeypatch.setenv("WEED_VETO", bad)
        with pytest.raises(ValueError, match="WEED_VETO"):
            Settings.from_env()


def test_the_built_classifier_gets_the_setting():
    import dataclasses
    import pathlib
    from app.main import build_classifier
    root = pathlib.Path(__file__).resolve().parents[2]
    s = Settings(model_path=str(root / "model/agribot_multicrop_v4.onnx"), crop_models=(
        (str(root / "model/agribot_multicrop_v1.onnx"), "multicrop-mnv3-v1", ("Chilli",)),))
    assert build_classifier(s).weed_veto is None
    assert build_classifier(dataclasses.replace(s, weed_veto=0.5)).weed_veto == 0.5


def test_a_weed_in_a_chilli_scan_goes_to_a_person_and_never_gets_a_chilli_disease(store, clock):
    import test_fieldmap_api as fmt
    r, general, old = vetoing(0.9)
    fm = fmt.make(store, r, clock, settings=Settings(rover_speed_mps=0.5))
    fmt.ready(fm, crop="Chilli")
    row = fm.store.captures[fmt.capture(fm)]
    assert (row.verdict, row.label, row.model_version) == ("uncertain", WEED, "v4")
    [seen] = fm.fields.observation_rows
    assert (seen.outcome, seen.reason) == ("unsure", "wrong_crop")
