import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
import taxonomy as t  # noqa: E402


def test_every_mapped_label_is_a_model_label():
    for table in (t.PLANTVILLAGE, t.PLANTDOC, t.CHILLI, t.COTTON, t.GROUNDNUT):
        assert set(table.values()) <= set(t.LABELS)


def test_every_label_has_training_data():
    seen = {t.OTHER} if t.OTHER_PLANTVILLAGE and t.OTHER_PLANTDOC else set()
    for table in (t.PLANTVILLAGE, t.PLANTDOC, t.CHILLI, t.COTTON, t.GROUNDNUT):
        seen |= set(table.values())
    seen |= {f"{src.crop}___{d}" for src in t._india.SOURCES for d in src.folders.values()}
    assert seen == set(t.LABELS)


def test_first_crops_keep_their_label_order_and_other_is_last():
    assert t.LABELS[:len(t.BASE_LABELS)] == t.BASE_LABELS and t.LABELS[-1] == t.OTHER
    assert {"Rice", "Wheat", "Sugarcane", "Pigeon_pea", "Brinjal"} <= set(t.CROPS_FOR_SEASON)


def test_unseen_test_plants_never_train_other():
    """safety_eval tests "a plant the model has never seen" on these, so none may leak into training."""
    trained = {f.split("___")[0].split("_")[0].lower() for f in t.OTHER_PLANTVILLAGE}
    trained |= {f.split()[0].lower() for f in t.OTHER_PLANTDOC}
    unseen = {f.split("___")[0].lower() for f in t.UNSEEN_PLANTVILLAGE} | {f.split()[0].lower() for f in t.UNSEEN_PLANTDOC}
    assert unseen == {"blueberry", "raspberry", "strawberry"}
    assert not trained & unseen


def test_other_is_not_a_season_crop():
    assert "Other" in t.CROPS and "Other" not in t.CROPS_FOR_SEASON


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
