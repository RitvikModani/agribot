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
                            "split_votes")
QUALITY_WIDTH = 320  # frames are measured at one size, so the blur threshold means the same for every camera mode


@dataclass(frozen=True)
class UnsureRules:
    min_confidence: float = 0.6  # top answer's probability
    min_margin: float = 0.15  # top minus runner-up
    min_sharpness: float = 60.0  # variance of the Laplacian, 0-255 grey at 320 px wide
    min_brightness: float = 40.0  # mean luma, 0-255
    min_votes: int = 2  # confident frames a cell needs before it is called healthy or diseased

    @classmethod
    def from_env(cls) -> UnsureRules:
        env = os.environ
        return cls(
            min_confidence=float(env.get("UNSURE_MIN_CONFIDENCE", cls.min_confidence)),
            min_margin=float(env.get("UNSURE_MIN_MARGIN", cls.min_margin)),
            min_sharpness=float(env.get("UNSURE_MIN_SHARPNESS", cls.min_sharpness)),
            min_brightness=float(env.get("UNSURE_MIN_BRIGHTNESS", cls.min_brightness)),
            min_votes=int(env.get("UNSURE_MIN_VOTES", cls.min_votes)),
        )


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


def judge_frame(ranked: list[tuple[str, float]], quality: FrameQuality, season_crop: str,
                rules: UnsureRules) -> FrameResult:
    """`ranked`: PlantVillage labels with probabilities, highest first."""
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
    if p < rules.min_confidence:
        return unsure("low_confidence")
    if p - runner_up < rules.min_margin:
        return unsure("close_call")
    return FrameResult("healthy" if pv.is_healthy(label) else "diseased", label, p, None)
