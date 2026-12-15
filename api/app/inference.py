"""ONNX classifier. A model may carry a sidecar JSON (same name, .json) that says what it is:

    {"version": "...", "labels": ["Crop___Disease", ...], "input": "0_255" | "minus1_1",
     "output": "logits" | "probs", "temperature": 1.3}

Without one it is the Teachable Machine tomato model: app/labels.py keys, input in [-1, 1], softmax already applied.
Callers always pass the [-1, 1] tensor that preprocess.to_tensor makes; the classifier rescales for its model.
Tomato labels come back as the short keys the dashboard knows ("early_blight"); other crops keep the full
PlantVillage-style label ("Chilli___Powdery_mildew").
"""
from __future__ import annotations

import json
import os
import pathlib
from dataclasses import dataclass
from typing import Protocol

import numpy as np
import onnxruntime as ort

from .labels import LABELS

_TOMATO_SHORT = {
    "Tomato___Bacterial_spot": "bacterial_spot", "Tomato___Early_blight": "early_blight", "Tomato___healthy": "healthy",
    "Tomato___Late_blight": "late_blight", "Tomato___Leaf_Mold": "leaf_mold",
    "Tomato___Tomato_mosaic_virus": "mosaic_virus", "Tomato___Septoria_leaf_spot": "septoria_leaf_spot",
    "Tomato___Spider_mites Two-spotted_spider_mite": "spider_mites", "Tomato___Target_Spot": "target_spot",
    "Tomato___Tomato_Yellow_Leaf_Curl_Virus": "yellow_leaf_curl_virus",
}
INPUTS = ("minus1_1", "0_255")
OUTPUTS = ("probs", "logits")
UNKNOWN_PLANT = "Other___unknown_plant"


def storage_key(label: str) -> str:
    """What a capture row stores: the short key for tomato, the full label for every other crop."""
    return _TOMATO_SHORT.get(label, label)


@dataclass(frozen=True)
class ModelSpec:
    labels: tuple[str, ...]
    input: str = "minus1_1"
    output: str = "probs"
    temperature: float = 1.0
    version: str | None = None

    @classmethod
    def for_model(cls, path: str | pathlib.Path) -> ModelSpec:
        sidecar = pathlib.Path(path).with_suffix(".json")
        if not sidecar.exists():
            return cls(labels=LABELS)
        raw = json.loads(sidecar.read_text())
        spec = cls(labels=tuple(raw["labels"]), input=raw.get("input", "minus1_1"),
                   output=raw.get("output", "probs"), temperature=float(raw.get("temperature", 1.0)),
                   version=raw.get("version"))
        if spec.input not in INPUTS or spec.output not in OUTPUTS or spec.temperature <= 0 or not spec.labels:
            raise ValueError(f"bad model sidecar {sidecar}")
        return spec


class Classifier(Protocol):
    def predict(self, x: np.ndarray) -> list[tuple[str, float]]:
        """All labels with probabilities, highest first."""


def _softmax(z: np.ndarray) -> np.ndarray:
    z = z - z.max(axis=-1, keepdims=True)
    e = np.exp(z)
    return e / e.sum(axis=-1, keepdims=True)


class OnnxClassifier:
    def __init__(self, path: str | pathlib.Path, threads: int | None = None) -> None:
        opts = ort.SessionOptions()
        opts.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
        threads = threads or int(os.environ.get("MODEL_THREADS", "0"))
        if threads:  # a small Render/HF box: pinning threads stops them fighting the web workers
            opts.intra_op_num_threads = threads
        self._session = ort.InferenceSession(str(path), opts, providers=["CPUExecutionProvider"])
        self._input = self._session.get_inputs()[0].name
        self.spec = ModelSpec.for_model(path)
        self._keys = [storage_key(label) for label in self.spec.labels]

    def _probs(self, x: np.ndarray) -> np.ndarray:
        if self.spec.input == "0_255":
            x = (x + 1.0) * 127.5
        out = self._session.run(None, {self._input: x.astype(np.float32, copy=False)})[0]
        if self.spec.output == "logits":
            return _softmax(out / self.spec.temperature)
        return out

    def _rank(self, probs: np.ndarray) -> list[tuple[str, float]]:
        order = np.argsort(probs)[::-1]
        return [(self._keys[i], float(probs[i])) for i in order]

    def predict(self, x: np.ndarray) -> list[tuple[str, float]]:
        return self._rank(self._probs(x)[0])

    def predict_batch(self, x: np.ndarray) -> list[list[tuple[str, float]]]:
        """Several frames in one call (N, 224, 224, 3): an offline backlog drains faster this way."""
        return [self._rank(p) for p in self._probs(x)]


class CropRouter:
    """One answer from two models: the all-India model for most crops, an older model where its field record is
    better (docs/SAFETY.md, round 4). A season's crop picks the model. Without one, a photo the all-India model
    puts on a specialist crop is judged again by that crop's model, so a crop never loses the model that passed.

    The older model has no "unknown plant" class, so it can give a weed a disease name. With `weed_veto` set (0.5 to
    1, env WEED_VETO), the all-India model looks too: when it puts at least that much on "unknown plant", its own
    answer stands, which always reads as unsure. Costs one more model run on those crops, so it is off by default."""

    def __init__(self, general: Classifier, general_version: str,
                 specialists: dict[str, tuple[Classifier, str]] | None = None,
                 weed_veto: float | None = None) -> None:
        self.weed_veto = weed_veto
        self.general = general
        self.general_version = general_version
        self.specialists = dict(specialists or {})

    def route(self, x: np.ndarray, crop: str | None) -> tuple[list[tuple[str, float]], str]:
        if crop in self.specialists:
            if self.weed_veto is not None:
                ranked = self.general.predict(x)
                if dict(ranked).get(UNKNOWN_PLANT, 0.0) >= self.weed_veto:
                    return ranked, self.general_version
            model, version = self.specialists[crop]
            return model.predict(x), version
        ranked = self.general.predict(x)
        if crop is None and ranked:
            top = ranked[0][0]
            guess = top.split("___")[0] if "___" in top else None
            if guess in self.specialists:
                model, version = self.specialists[guess]
                return model.predict(x), version
        return ranked, self.general_version

    def predict(self, x: np.ndarray) -> list[tuple[str, float]]:
        return self.route(x, None)[0]
