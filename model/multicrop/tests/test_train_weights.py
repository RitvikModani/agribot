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


def test_lab_photos_of_new_crops_get_no_field_bonus():
    # guava_bugl is leaves picked onto a sheet (lab); papaya_bd is photographed on the tree (field)
    r = rows(("Guava___healthy", "guava_bugl"), ("Guava___healthy", "plantvillage"))
    w = train.sample_weights(r, field_weight=3.0)
    assert w[0] / w[1] == pytest.approx(1.0)
    r = rows(("Papaya___healthy", "papaya_bd"), ("Papaya___healthy", "plantvillage"))
    w = train.sample_weights(r, field_weight=3.0)
    assert w[0] / w[1] == pytest.approx(3.0)


def test_new_head_keeps_the_backbone_and_covers_every_label():
    keras = train.keras
    inp = keras.Input((8, 8, 3))
    x = keras.layers.Conv2D(4, 3, name="conv")(inp)
    x = keras.layers.GlobalAveragePooling2D()(x)
    x = keras.layers.Dropout(0.3)(x)
    old = keras.Model(inp, keras.layers.Dense(5, name="logits")(x))
    model, backbone = train.new_head(old)
    assert model.output_shape == (None, len(train.t.LABELS))
    assert [layer.name for layer in backbone][-1] == old.layers[-3].name
    assert all(layer.name not in ("logits",) for layer in backbone)
    assert (model.get_layer("conv").get_weights()[0] == old.get_layer("conv").get_weights()[0]).all()
