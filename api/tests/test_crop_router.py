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
