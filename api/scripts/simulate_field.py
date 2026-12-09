"""DEMO DATA: a simulated field with spreading disease patches, for the Field Map tab without driving the rover.

Nothing here comes from the rover. It runs the real pipeline on made-up frames:
  * the rover drives the real coverage path, its true speed wobbling per row (a battery, wheel slip);
  * its position is estimated by the same dead-reckoning localizer the server uses, re-anchored at each row end,
    so frames land where the estimate (not the truth) says, as they would for real;
  * every frame is judged by the same unsure rules (dark, blurry, wrong crop, low confidence, close call);
  * cells are aggregated, unsure cells pinned, a person resolves two pins, and each scan becomes an .agbm v2 file.

Three seasons on one field: a potato crop (archived), a tomato crop (archived) and the current tomato crop.

Run from api/:  python scripts/simulate_field.py   (writes web/public/fieldmaps/index.json and one file per scan)
"""
from __future__ import annotations

import argparse
import bisect
import json
import math
import pathlib
import random
import sys
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

API_DIR = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(API_DIR))

from app.fieldmap import plantvillage as pv  # noqa: E402
from app.fieldmap.build import publish  # noqa: E402
from app.fieldmap.codec import decode  # noqa: E402
from app.fieldmap.coverage import CoveragePath  # noqa: E402
from app.fieldmap.localizer import DeadReckoningLocalizer  # noqa: E402
from app.fieldmap.repo import (Field, MemoryFieldStore, ObservationRow, ResolutionRow, RowEnd,  # noqa: E402
                               ScanSession, Season)
from app.fieldmap.storage import MemoryMapStorage  # noqa: E402
from app.fieldmap.unsure import FrameQuality, UnsureRules, judge_frame  # noqa: E402

OUT = API_DIR.parent / "web" / "public" / "fieldmaps"
NS = uuid.UUID("6f1c2a52-8d0e-4b8f-9a51-3d2e7c4b9a10")
SPEED = 0.3  # m/s, what the server assumes
CAPTURE_EVERY = 3.0  # s, the camera's patrol interval
STEP = 0.5  # s, simulation time step
IST = timezone(timedelta(hours=5, minutes=30))


def uid(*parts: object) -> str:
    return str(uuid.uuid5(NS, "/".join(map(str, parts))))


OWNER = uid("demo-owner")
DEVICE = uid("demo-rover")
FIELD = Field(id=uid("field", "north-plot"), owner=OWNER, name="Demo plot (simulated)", length_m=40, width_m=24,
              cell_m=2, rotation_deg=32, origin_lat=17.98, origin_lng=79.53, row_spacing_m=1.0)


@dataclass(frozen=True)
class Patch:
    disease: str  # PlantVillage label
    x: float  # centre, field metres
    y: float
    start: int  # first scan it shows in
    r0: float  # radius then, metres
    growth: float  # metres per scan


@dataclass(frozen=True)
class Plan:
    key: str
    crop: str
    scans: tuple[datetime, ...]
    ended: datetime | None
    patches: tuple[Patch, ...]
    coverage: tuple[float, ...]  # share of rows driven each scan (a flat battery cuts a scan short)
    stray: tuple[float, float, str] | None  # a plant of another crop: where, and what the model calls it
    resolve: bool = False  # a person resolves two pins on the last scan


def day(y: int, m: int, d: int) -> datetime:
    return datetime(y, m, d, 7, 0, tzinfo=IST)


T, P = "Tomato___", "Potato___"
PLANS = (
    Plan("potato-2026-rabi", "Potato", tuple(day(2026, 1, d) for d in (20, 30)) + (day(2026, 2, 9),),
         day(2026, 4, 5), (Patch(P + "Late_blight", 14, 12, 0, 2.5, 3.0), Patch(P + "Early_blight", 32, 18, 1, 2, 1.2)),
         (1, 1, 1), (26, 4, T + "Early_blight")),
    Plan("tomato-2026-kharif", "Tomato", tuple(day(2026, m, d) for m, d in ((7, 10), (7, 24), (8, 7), (8, 21))),
         day(2026, 9, 20), (Patch(T + "Early_blight", 25, 10, 0, 2.5, 1.6), Patch(T + "Bacterial_spot", 9, 5, 1, 1.5, 1.0)),
         (1, 1, 0.9, 1), None),
    Plan("tomato-2026-rabi", "Tomato", tuple(day(2026, m, d) for m, d in ((11, 1), (11, 8), (11, 15), (11, 22),
                                                                          (11, 29), (12, 6))),
         None, (Patch(T + "Late_blight", 30, 6, 1, 2.0, 2.2), Patch(T + "Early_blight", 8, 16, 0, 3.0, 0.8),
                Patch(T + "Septoria_leaf_spot", 22, 20, 3, 1.5, 1.5), Patch(T + "Target_Spot", 12, 21, 2, 1.5, 0.6)),
         (0.6, 1, 1, 1, 0.85, 1), (17, 9, P + "Late_blight"), resolve=True),
)
CONFUSED = {T + "Early_blight": T + "Target_Spot", T + "Target_Spot": T + "Early_blight",
            P + "Early_blight": P + "Late_blight", P + "Late_blight": P + "Early_blight"}


def truth(plan: Plan, k: int, x: float, y: float, rng: random.Random) -> str:
    for p in plan.patches:
        if k < p.start:
            continue
        r = p.r0 + p.growth * (k - p.start)
        d = math.hypot(x - p.x, y - p.y)
        if d < r and rng.random() < (0.9 if d < 0.6 * r else 0.5):  # dense core, patchy edge
            return p.disease
    return f"{plan.crop}___healthy"


def model_says(plan: Plan, label: str, x: float, y: float, rng: random.Random) -> list[tuple[str, float]]:
    """What a leaf model might answer: usually right and sure, sometimes unsure, sometimes torn between two."""
    if plan.stray and math.hypot(x - plan.stray[0], y - plan.stray[1]) < 1.2:
        return [(plan.stray[2], rng.uniform(0.8, 0.95)), (label, 0.03)]
    own = [lb for lb in pv.LABELS if pv.crop_of(lb) == plan.crop]
    if rng.random() < 0.06:  # wrong
        label = rng.choice([lb for lb in own if lb != label])
    top = rng.uniform(0.35, 0.6) if rng.random() < 0.08 else rng.uniform(0.66, 0.97)
    if label in CONFUSED and rng.random() < 0.3:
        return [(label, top), (CONFUSED[label], top - rng.uniform(0.0, 0.12))]
    other = rng.choice([lb for lb in own if lb != label])
    return [(label, top), (other, rng.uniform(0.0, min(0.2, 1 - top)))]


def camera(x: float, y: float, rng: random.Random) -> FrameQuality:
    shaded = x < 6 and y > 19  # a corner under a neem tree: early-morning frames there are dark
    brightness = rng.uniform(18, 42) if shaded and rng.random() < 0.75 else rng.uniform(70, 160)
    sharpness = rng.uniform(15, 55) if rng.random() < 0.04 else rng.uniform(90, 700)  # a bump: motion blur
    return FrameQuality(sharpness, brightness)


def drive(plan: Plan, k: int, session: ScanSession, field: Field, rules: UnsureRules,
          rng: random.Random) -> tuple[list[ObservationRow], tuple[RowEnd, ...], datetime]:
    g = field.geometry()
    path = CoveragePath(g, field.row_spacing_m)
    lanes = max(1, round(len(path.lanes) * plan.coverage[k]))
    stop = path.row_end_distances[lanes - 1]
    speeds = [SPEED * rng.uniform(0.88, 1.05) for _ in path.lanes]  # the truth: never quite the nominal speed
    t0 = session.started_at.timestamp()
    t, d, next_shot = t0, 0.0, t0 + CAPTURE_EVERY
    row_ends: list[RowEnd] = []
    shots: list[tuple[float, float, float]] = []  # (time, true x, true y)
    while d < stop:
        lane = min(bisect.bisect_left(path.row_end_distances, d), len(speeds) - 1)
        nd = d + speeds[lane] * STEP
        t += STEP
        end = path.row_end_distances[lane]
        if d < end <= nd:  # reached a row end: the driver taps "row end" a moment later
            row_ends.append(RowEnd(round(t + rng.uniform(0, 1.0), 2), None))
        d = min(nd, stop)
        if t >= next_shot:
            next_shot += CAPTURE_EVERY
            x, y, heading = path.point_at(d)
            if heading % 180 == 0:  # along a row; on a headland turn the camera sees no crop
                shots.append((t, x, y))
    loc = DeadReckoningLocalizer(path, session.speed_mps, t0)
    for e in row_ends:
        loc.reanchor(e.t, e.index)
    rows = []
    for i, (at, x, y) in enumerate(shots):
        pose = loc.pose_at(at)  # where the server would think the rover was
        result = judge_frame(model_says(plan, truth(plan, k, x, y, rng), x, y, rng), camera(x, y, rng), plan.crop, rules)
        rows.append(ObservationRow(session.id, OWNER, uid(session.id, "frame", i), at, round(pose.x, 3),
                                   round(pose.y, 3), result.outcome, result.label, round(result.confidence, 4),
                                   result.reason))
    return rows, tuple(row_ends), datetime.fromtimestamp(t, timezone.utc)


def iso(ts: datetime | None) -> str | None:
    return ts.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ") if ts else None


def simulate(out: pathlib.Path = OUT, rules: UnsureRules | None = None) -> dict:
    rules = rules or UnsureRules()
    fields, maps = MemoryFieldStore(), MemoryMapStorage()
    fields.upsert_field(FIELD)
    for plan in PLANS:
        season = Season(uid("season", plan.key), OWNER, FIELD.id, plan.crop, plan.scans[0] - timedelta(days=10),
                        plan.ended)
        fields.insert_season(season)
        last = None
        for k, start in enumerate(plan.scans):
            rng = random.Random(f"{plan.key}/{k}")
            s = ScanSession(uid(season.id, "scan", k), OWNER, FIELD.id, season.id, DEVICE, k, start, SPEED)
            fields.insert_session(s)
            observations, row_ends, finished = drive(plan, k, s, FIELD, rules, rng)
            for o in observations:
                fields.insert_observation(o)
            fields.update_session(s.id, row_ends=row_ends)
            last = publish(fields, maps, fields.get_session(s.id), rules, finished)
        if plan.resolve and last is not None:  # a person walks out to two pins on the last scan
            pins = decode(maps.get(last.map_path)).pins
            dark = next(p for p in pins if p.reason == "dark")
            stray = next(p for p in pins if p.reason == "wrong_crop")
            at = last.finished_at + timedelta(hours=3)
            fields.insert_resolution(ResolutionRow(last.id, OWNER, dark.row, dark.col, "diseased", T + "Early_blight",
                                                   at.timestamp()))
            fields.insert_resolution(ResolutionRow(last.id, OWNER, stray.row, stray.col, "healthy", None,
                                                   at.timestamp() + 600))
            publish(fields, maps, fields.get_session(last.id), rules, at + timedelta(minutes=10))
    return write(fields, maps, out)


def write(fields: MemoryFieldStore, maps: MemoryMapStorage, out: pathlib.Path) -> dict:
    out.mkdir(parents=True, exist_ok=True)
    sessions = sorted(fields.sessions.values(), key=lambda s: s.started_at)
    for s in sessions:
        (out / f"{s.id}.agbm.gz").write_bytes(maps.get(s.map_path))
    f = FIELD
    index = {
        "demo": True,
        "note": "Simulated demo data (api/scripts/simulate_field.py), not readings from the rover.",
        "fields": [{"id": f.id, "name": f.name, "lengthM": f.length_m, "widthM": f.width_m, "cellM": f.cell_m,
                    "rotationDeg": f.rotation_deg, "originLat": f.origin_lat, "originLng": f.origin_lng,
                    "rowSpacingM": f.row_spacing_m}],
        "seasons": [{"id": s.id, "fieldId": s.field_id, "crop": s.crop, "startedAt": iso(s.started_at),
                     "endedAt": iso(s.ended_at)} for s in sorted(fields.seasons.values(), key=lambda s: s.started_at)],
        "sessions": [{"id": s.id, "fieldId": s.field_id, "seasonId": s.season_id, "seq": s.seq,
                      "startedAt": iso(s.started_at), "finishedAt": iso(s.finished_at), "mapPath": f"{s.id}.agbm.gz",
                      "mapVersion": s.map_version, "mapBytes": s.map_bytes, "cellsScanned": s.cells_scanned,
                      "unsureCount": s.unsure_count} for s in sessions],
    }
    (out / "index.json").write_text(json.dumps(index, indent=1) + "\n", encoding="utf-8", newline="\n")
    return index


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", type=pathlib.Path, default=OUT)
    args = ap.parse_args()
    index = simulate(args.out)
    total = sum(s["mapBytes"] for s in index["sessions"])
    print(f"wrote {len(index['sessions'])} scans ({total} bytes of map files) to {args.out}")


if __name__ == "__main__":
    main()
