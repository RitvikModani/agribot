"""Where to get expert help near the user (KVK, agriculture office) via Gemini Grounding with Google Maps (Interactions API).

No chemical or product is ever named: what to spray is for the agriculture officer to say (docs/SAFETY.md).
Places are taken only from `place_citation` annotations, so every listed shop is a
real Google Maps place; the model's own text is shown as a note, never as a list.
"""
from __future__ import annotations

from typing import Protocol

from .diagnosis import mentions_chemical
from .fieldmap import plantvillage as pv

import httpx

MAX_SHOPS = 6


class ShopsError(Exception):
    """Gemini or Maps grounding failed."""


class ShopFinder(Protocol):
    def find(self, label: str, lat: float, lon: float) -> tuple[str, list[dict]]: ...


def disease_of(label: str) -> tuple[str, str]:
    """A disease label (old tomato key or PlantVillage form) -> (crop, disease) for display. ValueError otherwise."""
    try:
        full = pv.to_plantvillage(label)
    except KeyError:
        raise ValueError(f"not a disease label: {label!r}") from None
    if full not in pv.ALL_LABELS or pv.is_healthy(full):
        raise ValueError(f"not a disease label: {label!r}")
    return pv.crop_display(pv.crop_of(full)), pv.display(full)


def build_prompt(label: str) -> str:
    crop, disease = disease_of(label)
    return (
        "Find up to 5 places near me where a farmer can get expert advice on a crop disease: the nearest "
        "Krishi Vigyan Kendra (KVK), government agriculture or horticulture department offices, farmer "
        f"facilitation centres, or agricultural university extension centres. The problem looks like {disease} "
        f"on {crop}. For each place, give one short line on what kind of office it is. Only include real places "
        "from Google Maps. Keep the whole answer under 80 words."
    )


def parse_place_citations(interaction: dict) -> tuple[str, list[dict]]:
    """Model text plus deduplicated Maps places from `place_citation` annotations."""
    texts: list[str] = []
    shops: list[dict] = []
    seen: set[str] = set()
    for step in interaction.get("steps") or []:
        if step.get("type") != "model_output":
            continue
        for block in step.get("content") or []:
            if block.get("type") != "text":
                continue
            if block.get("text"):
                texts.append(block["text"].strip())
            for note in block.get("annotations") or []:
                name, url = note.get("name"), note.get("url")
                if note.get("type") != "place_citation" or not name or not url or not str(url).startswith("https://"):
                    continue
                if url in seen or len(shops) >= MAX_SHOPS:
                    continue
                seen.add(url)
                shops.append({"name": name, "url": url})
    summary = "\n\n".join(texts)
    return ("" if mentions_chemical(summary) else summary), shops


class GeminiShops:
    def __init__(self, api_key: str, model: str, timeout: float = 45.0) -> None:
        self._model = model
        self._http = httpx.Client(
            base_url="https://generativelanguage.googleapis.com",
            headers={"x-goog-api-key": api_key, "Content-Type": "application/json"},
            timeout=timeout,
        )

    def find(self, label: str, lat: float, lon: float) -> tuple[str, list[dict]]:
        body = {
            "model": self._model,
            "input": build_prompt(label),
            "tools": [{"type": "google_maps", "latitude": lat, "longitude": lon}],
        }
        try:
            response = self._http.post("/v1beta/interactions", json=body)
        except httpx.HTTPError as exc:
            raise ShopsError(f"Gemini unreachable: {exc}") from exc
        if response.status_code >= 400:
            raise ShopsError(f"Gemini HTTP {response.status_code}: {response.text[:200]}")
        return parse_place_citations(response.json())
