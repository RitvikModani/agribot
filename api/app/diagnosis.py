"""Whole-plant diagnosis from one photo with Gemini vision. Messages are user-safe (no secrets)."""
from __future__ import annotations

import base64
import json
import logging
import re
import time
from typing import Callable, Protocol

import httpx

from .guides import MONTHS, gemini_failure

log = logging.getLogger("agribot")
TIMEOUT_S = 30.0  # runs after the reply, so a slow answer costs nothing visible (20 s lost 1 in 3 on the bench)
# Google's "overloaded" answers (503 and friends) come back fast and usually clear within seconds: try once more.
# A timeout or a 429 quota error is not retried: waiting again wouldn't help.
RETRY_STATUS = frozenset({500, 502, 503, 504})
RETRY_AFTER_S = 1.5
MAX_FINDINGS = 6
MAX_TEXT = 200
HEALTH = ("healthy", "diseased", "unclear")
KINDS = ("disease", "pest", "nutrient", "other")
SEVERITY = ("mild", "moderate", "severe")

_TEXT = {"type": "string"}
_FINDING = {
    "type": "object",
    "properties": {
        "problem": _TEXT,
        "kind": {"type": "string", "enum": list(KINDS)},
        "severity": {"type": "string", "enum": list(SEVERITY)},
        "box_2d": {"type": "array", "items": {"type": "integer"}},
        "advice": _TEXT,
    },
}
# Require everything: lighter models skip optional fields.
_FINDING["required"] = list(_FINDING["properties"])
DIAGNOSIS_SCHEMA = {
    "type": "object",
    "properties": {
        "plant_present": {"type": "boolean"},
        "common_name": _TEXT,
        "scientific_name": _TEXT,
        "health": {"type": "string", "enum": list(HEALTH)},
        "summary": _TEXT,
        "findings": {"type": "array", "items": _FINDING},
    },
}
DIAGNOSIS_SCHEMA["required"] = list(DIAGNOSIS_SCHEMA["properties"])


class DiagnosisError(Exception):
    """Gemini failed or returned something unusable. The message is shown to the user."""


class DiagnosisWriter(Protocol):
    def diagnose(self, jpeg: bytes, place: str, month: int) -> dict: ...


def build_diagnosis_prompt(place: str, month: int) -> str:
    return (
        f"You are an agronomist looking at a photo taken by a small field rover in {place} in {MONTHS[month - 1]}. "
        "Identify the plant, judge its overall health, and list each visible problem (disease, pest damage, "
        "nutrient deficiency or other) with a box around the affected leaves. Boxes are [ymin, xmin, ymax, xmax] "
        "normalized to 0-1000. Give at most 6 findings, most severe first. Keep summary and advice under 30 words. "
        "Advice is non-chemical only (field hygiene, removing affected leaves, drainage, rotation, resistant seed). "
        "Do not name any pesticide, fungicide, insecticide, product, chemical or dose: a farmer acts on this, and "
        "spray advice must come from the local agriculture officer. "
        "If there is no plant in the photo, set plant_present to false, health to unclear and findings to []. "
        "If the plant looks healthy, set health to healthy and findings to []."
    )


# What a farmer sees from Gemini never names a chemical or a dose (docs/SAFETY.md). The prompt asks for that; this
# catches it when Gemini does it anyway. A false match only costs a generic line, so the net is wide.
SAFE_ADVICE = ("Ask your KVK or agriculture officer before spraying anything, or call the free Kisan Call Centre, "
               "1800-180-1551.")
_CHEMICAL = re.compile(
    r"\b(spray|sprays|spraying|pesticide|fungicide|insecticide|acaricide|miticide|bactericide|nematicide|herbicide|"
    r"chemical|systemic|ec|wp|wg|sc|sl|ws|dose|dosage|ppm|"
    r"copper|sulphur|sulfur|bordeaux|neem|streptocycline|streptomycin|tetracycline|"
    r"mancozeb|metiram|zineb|chlorothalonil|carbendazim|benomyl|captan|captafol|thiophanate|iprodione|"
    r"azoxystrobin|pyraclostrobin|trifloxystrobin|fluxapyroxad|cyazofamid|metalaxyl|cymoxanil|dimethomorph|"
    r"propineb|dinocap|tridemorph|fenarimol|"
    r"imidacloprid|thiamethoxam|acetamiprid|thiacloprid|clothianidin|fipronil|spinosad|emamectin|chlorfenapyr|"
    r"diafenthiuron|fenazaquin|fenpyroximate|hexythiazox|propargite|spiromesifen|milbemectin|abamectin|dicofol|"
    r"ethion|phosalone|quinalphos|buprofezin|profenofos|chlorpyrifos|cypermethrin|deltamethrin|lambda|"
    r"dimethoate|malathion|carbofuran|phorate|monocrotophos|oxydemeton|acephate|"
    r"\w+(?:conazole|cide|thrin|strobin|carb|fos|phos))\b"
    r"|\d\s*(?:ml|g|gm|kg|l)\s*(?:/|per)|\d+(?:\.\d+)?\s*%",
    re.IGNORECASE)


def mentions_chemical(text: str) -> bool:
    return bool(_CHEMICAL.search(text or ""))


def _safe(value: object) -> str:
    text = _text(value)
    return SAFE_ADVICE if mentions_chemical(text) else text


def _text(value: object) -> str:
    return str(value or "")[:MAX_TEXT]


def _box(raw: object) -> list[int] | None:
    """[ymin, xmin, ymax, xmax] on 0-1000, clamped; None when it isn't a usable box."""
    if not isinstance(raw, list) or len(raw) != 4 or not all(isinstance(v, (int, float)) for v in raw):
        return None
    ymin, xmin, ymax, xmax = (max(0, min(1000, int(v))) for v in raw)
    return [ymin, xmin, ymax, xmax] if ymin < ymax and xmin < xmax else None


def parse_diagnosis(interaction: dict) -> dict:
    if not isinstance(interaction, dict):
        raise DiagnosisError("Gemini's reply wasn't an interaction.")
    status = interaction.get("status")
    if status not in (None, "completed"):
        raise DiagnosisError(f"Gemini stopped before finishing (status '{str(status)[:30]}').")
    text = "".join(
        block.get("text", "")
        for step in interaction.get("steps") or [] if step.get("type") == "model_output"
        for block in step.get("content") or [] if block.get("type") == "text"
    )
    if not text.strip():
        raise DiagnosisError("Gemini's reply had no text in it.")
    try:
        raw = json.loads(text)
    except ValueError as exc:
        raise DiagnosisError("Gemini's reply wasn't valid JSON.") from exc
    missing = [k for k in DIAGNOSIS_SCHEMA["required"] if not isinstance(raw, dict) or k not in raw]
    if missing:
        raise DiagnosisError(f"Gemini's reply is missing {', '.join(missing)}.")
    if not isinstance(raw["plant_present"], bool) or raw["health"] not in HEALTH or not isinstance(raw["findings"], list):
        raise DiagnosisError("Gemini's reply had a bad plant_present, health or findings.")
    findings = []
    for f in raw["findings"][:MAX_FINDINGS] if raw["plant_present"] else []:
        if not isinstance(f, dict) or f.get("kind") not in KINDS or f.get("severity") not in SEVERITY:
            continue
        findings.append({"problem": _text(f.get("problem")), "kind": f["kind"], "severity": f["severity"],
                         "box_2d": _box(f.get("box_2d")), "advice": _safe(f.get("advice"))})
    return {"plant_present": raw["plant_present"], "common_name": _text(raw["common_name"]),
            "scientific_name": _text(raw["scientific_name"]), "health": raw["health"],
            "summary": _safe(raw["summary"]), "findings": findings}


def as_guess(ai: dict) -> dict:
    """The same answer marked "guess": the app shows it as an AI guess, never as a diagnosis (docs/SAFETY.md, 4).
    A problem whose name mentions a chemical is dropped: the name is all a guess shows."""
    return {**ai, "guess": True, "findings": [f for f in ai["findings"] if not mentions_chemical(f["problem"])]}


class GeminiDiagnosis:
    def __init__(self, api_key: str, model: str, timeout: float = TIMEOUT_S,
                 transport: httpx.BaseTransport | None = None, sleep: Callable[[float], None] = time.sleep) -> None:
        self._model = model
        self._timeout = timeout
        self._sleep = sleep
        self._http = httpx.Client(base_url="https://generativelanguage.googleapis.com", transport=transport,
                                  headers={"x-goog-api-key": api_key, "Content-Type": "application/json"},
                                  timeout=httpx.Timeout(timeout, connect=10.0))

    def diagnose(self, jpeg: bytes, place: str, month: int) -> dict:
        body = {
            "model": self._model,
            "input": [{"type": "text", "text": build_diagnosis_prompt(place, month)},
                      {"type": "image", "data": base64.b64encode(jpeg).decode(), "mime_type": "image/jpeg"}],
            "generation_config": {"thinking_level": "minimal"},  # Google's advice for detection
            "response_format": {"type": "text", "mime_type": "application/json", "schema": DIAGNOSIS_SCHEMA},
        }
        r = self._post(body)
        if r.status_code in RETRY_STATUS:
            log.info("gemini diagnosis HTTP %s, retrying once", r.status_code)
            self._sleep(RETRY_AFTER_S)
            r = self._post(body)
        if r.status_code >= 400:
            log.warning("gemini diagnosis HTTP %s: %s", r.status_code, r.text[:500])  # full detail stays in the log
            raise DiagnosisError(gemini_failure(r, self._model))
        try:
            return parse_diagnosis(r.json())
        except ValueError as exc:  # body itself wasn't JSON
            raise DiagnosisError("Gemini's reply wasn't JSON.") from exc
        except DiagnosisError:
            log.warning("unusable gemini diagnosis: %s", r.text[:1000])
            raise

    def _post(self, body: dict) -> httpx.Response:
        try:
            return self._http.post("/v1beta/interactions", json=body)
        except httpx.TimeoutException as exc:
            raise DiagnosisError(f"Gemini didn't answer within {self._timeout:.0f} s.") from exc
        except httpx.HTTPError as exc:
            raise DiagnosisError(f"Couldn't reach Gemini ({type(exc).__name__}).") from exc
