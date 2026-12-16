"""What one photo's verdict is allowed to say.

"uncertain" means a person looks before anyone acts. A photo goes there when the model can't tell the crop, isn't
sure, has two close answers, sees a plant it doesn't know, or names a disease on a crop whose disease names haven't
been proven on field photos (Settings.disease_naming_crops). Saying "healthy" is allowed for every known crop except
those in Settings.no_healthy_crops, where the model was caught calling sick leaves healthy (docs/SAFETY.md, round 5).
"""
from __future__ import annotations

from dataclasses import dataclass

from .config import Settings
from .fieldmap import plantvillage as pv

OTHER = "Other___unknown_plant"


@dataclass(frozen=True)
class CaptureVerdict:
    label: str  # model key as stored (old tomato short key, or PlantVillage form)
    confidence: float  # the model's plain probability for `label`
    verdict: str  # confident | uncertain | no_leaf
    reason: str | None  # why uncertain: not_a_known_crop, wrong_crop, low_confidence, close_call, crop_not_validated


def _pv(key: str) -> str:
    try:
        return pv.to_plantvillage(key)
    except KeyError:
        return key


def gemini_only_guesses(label: str, verdict: str, settings: Settings) -> bool:
    """Is Gemini's answer on this photo only a guess? Yes when AgriBot is unsure and the plant is one it doesn't know
    or a crop whose disease names (or whose "healthy") aren't proven: nothing we have measured stands behind it there.

    Every not_a_known_crop and crop_not_validated photo lands here. So does a shakier photo of the same crops (low
    confidence, close call), or the photo the model is less sure of would get the firmer answer.
    """
    crop = pv.crop_of(_pv(label))
    return verdict == "uncertain" and (crop not in settings.disease_naming_crops or crop in settings.no_healthy_crops)


def capture_verdict(ranked: list[tuple[str, float]], leaf: float, settings: Settings,
                    crop: str | None = None) -> CaptureVerdict:
    """`ranked`: model labels with probabilities, highest first. `crop`: this field's season crop, if known."""
    top, top_p = ranked[0]
    if leaf < settings.min_leaf_fraction:
        return CaptureVerdict(top, top_p, "no_leaf", None)
    if _pv(top) == OTHER and crop is None:
        return CaptureVerdict(top, top_p, "uncertain", "not_a_known_crop")
    crop = crop or pv.crop_of(_pv(top))
    own = [(k, p) for k, p in ranked if pv.crop_of(_pv(k)) == crop]
    crop_p = sum(p for _, p in own)
    if not own or crop_p < settings.unsure_rules.min_crop_probability:
        return CaptureVerdict(top, top_p, "uncertain", "wrong_crop")
    label, p = own[0]
    # Judged within the crop (the field map does the same), reported as the plain probability.
    cond = p / crop_p
    runner = own[1][1] / crop_p if len(own) > 1 else 0.0
    bar = max(settings.low_confidence, settings.unsure_rules.crop_bar(crop))
    if cond < bar or p < bar:
        return CaptureVerdict(label, p, "uncertain", "low_confidence")
    if cond - runner < settings.unsure_rules.min_margin:
        return CaptureVerdict(label, p, "uncertain", "close_call")
    healthy = pv.is_healthy(_pv(label))
    if (crop in settings.no_healthy_crops) if healthy else (crop not in settings.disease_naming_crops):
        return CaptureVerdict(label, p, "uncertain", "crop_not_validated")
    return CaptureVerdict(label, p, "confident", None)
