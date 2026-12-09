"""A small, hand-made field map used to test the .agbm v2 codec in Python and in the web app.

Run `python tests/agbm_sample.py` from api/ to rewrite web/tests/fixtures/agbm-sample.agbm.gz and the JSON of what
it must decode to. The Python tests fail if the committed file and the encoder ever disagree.
"""
from __future__ import annotations

import dataclasses
import json
import pathlib
import re
import sys

API_DIR = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(API_DIR))

from app.fieldmap import plantvillage as pv  # noqa: E402
from app.fieldmap.aggregate import CellSummary, SessionTrend, UnsurePin  # noqa: E402
from app.fieldmap.codec import MapFile, decode, encode  # noqa: E402

FIXTURE_DIR = API_DIR.parent / "web" / "tests" / "fixtures"
GZ = FIXTURE_DIR / "agbm-sample.agbm.gz"
JSON = FIXTURE_DIR / "agbm-sample.json"
T = 1_765_000_000
LB, EB, SEP = "Tomato___Late_blight", "Tomato___Early_blight", "Tomato___Septoria_leaf_spot"


def sample() -> MapFile:
    diseases = pv.diseases_of("Tomato")
    c = CellSummary
    cells = [
        c(0, 0, 4, 4, 0, 0, None, 0.91, T + 10, "healthy"),
        c(0, 1, 5, 1, 4, 0, LB, 0.83, T + 20, "diseased"),
        c(0, 2, 3, 2, 1, 0, EB, 0.77, T + 30, "healthy"),
        c(0, 3),
        c(1, 0, 2, 0, 0, 2, None, 0.41, T + 40, "unsure", "blurry"),
        c(1, 1, 6, 0, 6, 0, LB, 0.88, T + 50, "diseased"),
        c(1, 2, 2, 0, 0, 2, LB, 0.52, T + 60, "diseased", None, True),  # a person called this one
        c(1, 3, 70_000, 70_000, 0, 0, None, 1.0, T + 70, "healthy"),  # counts beyond 16 bits saturate
        c(2, 0),
        c(2, 1, 1, 0, 1, 0, SEP, 0.64, T + 80, "unsure", "too_few_frames"),
        c(2, 2, 3, 0, 0, 3, None, 0.95, T + 90, "unsure", "wrong_crop"),
        c(2, 3),
    ]
    pins = [
        UnsurePin(1, 0, 1.25, 2.5, 17.9801234, 79.5309876, T + 40, "blurry"),
        UnsurePin(1, 2, 5.0, 3.0, 17.9802, 79.531, T + 60, "low_confidence", "diseased", LB, T + 3600),
        UnsurePin(2, 1, 2.75, 4.5, 17.9803, 79.5311, T + 80, "too_few_frames"),
        UnsurePin(2, 2, 5.5, 5.25, 17.9804, 79.5312, T + 90, "wrong_crop"),
    ]
    trend = [
        SessionTrend(T - 86_400, 7, 1, [0] * 9),
        SessionTrend(T, 9, 3, [0] * 9),
    ]
    trend[0].affected[diseases.index(LB)] = 1
    trend[1].affected[diseases.index(LB)] = 3
    return MapFile(
        field_id="2f0c5b3e-4c8e-4f6a-9b1d-6a1e0c9d7a11", season_id="7d3b9a20-1f4e-4c55-8a2b-3c9e5f0d4b22",
        session_id="c4e8f1a6-9b2d-4e7f-a3c5-1d8b6e2f9a33", crop="Tomato", origin_lat=17.98, origin_lng=79.53,
        rotation_deg=37.5, rows=3, cols=4, cell_m=2.0, created_at=T + 100, session_started_at=T,
        session_index=1, cells=cells, pins=pins, trend=trend, diseases=diseases,
    )


def _camel(key: str) -> str:
    return re.sub(r"_([a-z])", lambda m: m.group(1).upper(), key)


def as_json(m: MapFile) -> object:
    def walk(v: object) -> object:
        if isinstance(v, dict):
            return {_camel(k): walk(x) for k, x in v.items()}
        if isinstance(v, list):
            return [walk(x) for x in v]
        return v
    return walk(dataclasses.asdict(m))


def write() -> None:
    FIXTURE_DIR.mkdir(parents=True, exist_ok=True)
    data = encode(sample())
    GZ.write_bytes(data)
    JSON.write_text(json.dumps(as_json(decode(data)), indent=1) + "\n", encoding="utf-8", newline="\n")
    print(f"wrote {GZ.name} ({len(data)} bytes) and {JSON.name}")


if __name__ == "__main__":
    write()
