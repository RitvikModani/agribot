import os
import pathlib
import sys

import pytest

os.environ.setdefault("KERAS_BACKEND", "torch")
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
train = pytest.importorskip("train")


def rows(*pairs):
    return [{"label": label, "source": source} for label, source in pairs]


def test_field_photos_weigh_more_by_the_given_factor():
    r = rows(("Chilli___healthy", "chilli"), ("Chilli___healthy", "plantvillage"))
    w = train.sample_weights(r, field_weight=6.0)
    assert w[0] / w[1] == pytest.approx(6.0)


def test_default_field_weight_is_unchanged():
    r = rows(("Chilli___healthy", "chilli"), ("Chilli___healthy", "plantvillage"))
    w = train.sample_weights(r)
    assert w[0] / w[1] == pytest.approx(train.FIELD_WEIGHT)
