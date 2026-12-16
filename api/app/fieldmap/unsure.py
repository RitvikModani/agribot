"""One frame -> healthy, diseased or unsure. Unsure means a person has to look.

A frame is unsure when it is too dark or too blurry to trust, when the model thinks it's a different crop from this
season's, when the model isn't confident, or when its top two answers are too close to call. Every threshold is in
`UnsureRules` and can be set from the environment (UNSURE_MIN_CONFIDENCE and friends).
"""
from __future__ import annotations

import os
from dataclasses import dataclass

import numpy as np
from PIL import Image

from . import plantvillage as pv

# Stored by number in the .agbm file, so only ever append.
REASONS: tuple[str, ...] = ("low_confidence", "close_call", "wrong_crop", "blurry", "dark", "too_few_frames",
                            "split_votes", "crop_not_validated")
QUALITY_WIDTH = 320  # frames are measured at one size, so the blur threshold means the same for every camera mode


@dataclass(frozen=True)
class UnsureRules:
    min_confidence: float = 0.6  # top answer's probability
    min_margin: float = 0.15  # top minus runner-up
    min_sharpness: float = 60.0  # variance of the Laplacian, 0-255 grey at 320 px wide
    min_brightness: float = 40.0  # mean luma, 0-255
    min_votes: int = 2  # confident frames a cell needs before it is called healthy or diseased
    min_crop_probability: float = 0.5  # the model's total probability on the season's crop (multicrop model)
    # Crops whose disease names may be shown; None = all. The API sets it from DISEASE_NAMING_CROPS.
    named_crops: tuple[str, ...] | None = None
    # Crops whose "healthy" isn't trusted either. The API sets it from NO_HEALTHY_CROPS.
    no_healthy_crops: tuple[str, ...] = ()
    # Crops that need a higher min_confidence than the rest, as (crop, bar) pairs. A bar here only ever raises
    # min_confidence. Chilli's 0.75 was picked on validation field photos and kept its gain on the test photos
    # (docs/SAFETY.md, model/multicrop/EVAL.md). UNSURE_CROP_CONFIDENCE="Chilli=0.75,Tomato=0.9" replaces the list.
    # Round 4 (all-India model): bars fitted the same way on validation photos; other crops use min_confidence.
    crop_confidence: tuple[tuple[str, float], ...] = (
        ("Chilli", 0.75), ("Cassava", 0.84), ("Cucumber", 0.71), ("Papaya", 0.72), ("Rice", 0.69),
    )

    def crop_bar(self, crop: str | None) -> float:
        """The extra bar for this crop, 0 when it has none."""
        return max([0.0] + [bar for c, bar in self.crop_confidence if c == crop])

    def confidence_for(self, crop: str | None) -> float:
        return max(self.min_confidence, self.crop_bar(crop))

    @classmethod
    def from_env(cls) -> UnsureRules:
        env = os.environ
        return cls(
            min_confidence=float(env.get("UNSURE_MIN_CONFIDENCE", cls.min_confidence)),
            min_margin=float(env.get("UNSURE_MIN_MARGIN", cls.min_margin)),
            min_sharpness=float(env.get("UNSURE_MIN_SHARPNESS", cls.min_sharpness)),
            min_brightness=float(env.get("UNSURE_MIN_BRIGHTNESS", cls.min_brightness)),
            min_votes=int(env.get("UNSURE_MIN_VOTES", cls.min_votes)),
            min_crop_probability=float(env.get("UNSURE_MIN_CROP_PROBABILITY", cls.min_crop_probability)),
            crop_confidence=(_crop_bars(env["UNSURE_CROP_CONFIDENCE"]) if "UNSURE_CROP_CONFIDENCE" in env
                             else cls.crop_confidence),
        )


def _crop_bars(raw: str) -> tuple[tuple[str, float], ...]:
    bars = []
    for part in filter(None, (p.strip() for p in raw.split(","))):
        crop, _, value = part.partition("=")
        bar = float(value)
        if not crop.strip() or not 0.0 < bar < 1.0:
            raise ValueError(f"UNSURE_CROP_CONFIDENCE: bad entry {part!r}")
        bars.append((crop.strip(), bar))
    return tuple(bars)


@dataclass(frozen=True)
class FrameQuality:
    sharpness: float
    brightness: float


@dataclass(frozen=True)
class FrameResult:
    outcome: str  # healthy | diseased | unsure
    label: str | None  # what the model saw (PlantVillage), kept even when unsure
    confidence: float
    reason: str | None  # one of REASONS when unsure


def frame_quality(img: Image.Image) -> FrameQuality:
    """Measured on the frame in memory, before it is thrown away."""
    w, h = img.size
    grey = img.convert("L")
    if w != QUALITY_WIDTH:
        grey = grey.resize((QUALITY_WIDTH, max(1, round(h * QUALITY_WIDTH / w))), Image.Resampling.BILINEAR)
    g = np.asarray(grey, dtype=np.float32)
    lap = 4 * g[1:-1, 1:-1] - g[:-2, 1:-1] - g[2:, 1:-1] - g[1:-1, :-2] - g[1:-1, 2:]
    return FrameQuality(sharpness=float(lap.var()), brightness=float(g.mean()))


def condition_on_crop(ranked: list[tuple[str, float]], crop: str) -> tuple[float, list[tuple[str, float]]]:
    """How sure the model is that this is the season's crop, and its answer among that crop's labels only.

    A multicrop model splits its belief across crops; a tomato leaf in a tomato field should be judged on the
    tomato diseases, while a frame that is mostly "chilli" to the model is a wrong-crop frame, not a tomato one.
    """
    own = [(k, p) for k, p in ranked if pv.crop_of(k) == crop]
    total = sum(p for _, p in own)
    if total <= 0:
        return 0.0, []
    return total, [(k, p / total) for k, p in own]


def judge_frame(ranked: list[tuple[str, float]], quality: FrameQuality, season_crop: str,
                rules: UnsureRules, crop_probability: float | None = None) -> FrameResult:
    """`ranked`: PlantVillage labels with probabilities, highest first. With `crop_probability` (from
    condition_on_crop) `ranked` is already within the season's crop, and too little crop belief is wrong_crop."""
    label, p = ranked[0] if ranked else (None, 0.0)
    runner_up = ranked[1][1] if len(ranked) > 1 else 0.0

    def unsure(reason: str) -> FrameResult:
        return FrameResult("unsure", label, p, reason)

    if quality.brightness < rules.min_brightness:
        return unsure("dark")
    if quality.sharpness < rules.min_sharpness:
        return unsure("blurry")
    if label is None or pv.crop_of(label) != season_crop:
        return unsure("wrong_crop")
    if crop_probability is not None and crop_probability < rules.min_crop_probability:
        return unsure("wrong_crop")
    if p < rules.confidence_for(season_crop):
        return unsure("low_confidence")
    if p - runner_up < rules.min_margin:
        return unsure("close_call")
    if pv.is_healthy(label):
        if season_crop in rules.no_healthy_crops:
            return unsure("crop_not_validated")
        return FrameResult("healthy", label, p, None)
    if rules.named_crops is not None and season_crop not in rules.named_crops:
        return unsure("crop_not_validated")
    return FrameResult("diseased", label, p, None)
