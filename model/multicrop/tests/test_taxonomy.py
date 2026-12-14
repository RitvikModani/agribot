import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
import taxonomy as t  # noqa: E402


def test_every_mapped_label_is_a_model_label():
    for table in (t.PLANTVILLAGE, t.PLANTDOC, t.CHILLI, t.COTTON, t.GROUNDNUT):
        assert set(table.values()) <= set(t.LABELS)


def test_every_label_has_training_data():
    seen = set()
    for table in (t.PLANTVILLAGE, t.PLANTDOC, t.CHILLI, t.COTTON, t.GROUNDNUT):
        seen |= set(table.values())
    assert seen == set(t.LABELS)


def test_labels_are_unique_and_plantvillage_shaped():
    assert len(set(t.LABELS)) == len(t.LABELS)
    assert all(label.count("___") == 1 for label in t.LABELS)


def test_crop_mask_selects_only_that_crop():
    mask = t.crop_mask("Groundnut")
    assert sum(mask) == 5
    assert all(t.crop_of(l) == "Groundnut" for l, m in zip(t.LABELS, mask) if m)


def test_crop_mask_rejects_unknown_crop():
    import pytest
    with pytest.raises(ValueError):
        t.crop_mask("Apple")
