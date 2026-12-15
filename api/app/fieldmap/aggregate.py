"""Many frames per cell -> one answer per cell, the unsure pins (geotagged) and the season's per-disease trend.

A cell is decided only on frames that were themselves decided (unsure frames don't vote) and only once it has
`min_votes` of them. At least as many diseased as healthy votes -> diseased; fewer -> healthy. One exception: a
suspected disease on a crop whose names aren't proven (crop_not_validated) votes like a diseased frame, but when it
wins the cell is unsure, for a person, and no disease is named. A cell that stays unsure gets a pin where its frames
were taken: field metres always, lat/lng too when the field is anchored.
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, replace

from . import plantvillage as pv
from .grid import FieldGeometry
from .unsure import UnsureRules

STATUSES: tuple[str, ...] = ("unscanned", "healthy", "diseased", "unsure")  # by number in the .agbm file


@dataclass(frozen=True)
class Observation:
    """What is kept of one frame once the image is gone."""
    at: float  # Unix seconds
    x: float  # field metres
    y: float
    row: int | None  # None when the pose was off the field
    col: int | None
    outcome: str  # healthy | diseased | unsure
    label: str | None  # PlantVillage
    confidence: float
    reason: str | None = None


@dataclass(frozen=True)
class CellSummary:
    row: int
    col: int
    scans: int = 0
    healthy: int = 0
    diseased: int = 0
    unsure: int = 0
    dominant: str | None = None  # commonest disease among its diseased frames (also on a mostly healthy cell)
    mean_conf: float = 0.0
    last_at: int = 0
    status: str = "unscanned"
    reason: str | None = None  # why it is unsure
    resolved: bool = False  # a person decided it


@dataclass(frozen=True)
class UnsurePin:
    row: int
    col: int
    x: float
    y: float
    lat: float | None
    lng: float | None
    at: int
    reason: str
    resolution: str | None = None  # healthy | diseased, once a person has looked
    resolved_label: str | None = None
    resolved_at: int = 0


@dataclass(frozen=True)
class Resolution:
    row: int
    col: int
    status: str  # healthy | diseased
    label: str | None  # the disease, when diseased
    at: int


@dataclass(frozen=True)
class SessionTrend:
    started_at: int
    scanned: int  # cells with at least one frame
    diseased: int  # cells called diseased
    affected: list[int]  # cells per disease, in the season's disease order


def _summarize(row: int, col: int, frames: list[Observation], rules: UnsureRules) -> CellSummary:
    if not frames:
        return CellSummary(row, col)
    by = Counter(f.outcome for f in frames)
    healthy, diseased, unsure = by["healthy"], by["diseased"], by["unsure"]
    sick = [f for f in frames if f.outcome == "diseased" and f.label]
    dominant = None
    if sick:
        votes = Counter(f.label for f in sick)
        conf = {k: sum(f.confidence for f in sick if f.label == k) / n for k, n in votes.items()}
        dominant = max(votes, key=lambda k: (votes[k], conf[k], k))
    decided = [f for f in frames if f.outcome != "unsure"]
    pool = decided or frames
    mean_conf = sum(f.confidence for f in pool) / len(pool)
    reasons = Counter(f.reason for f in frames if f.outcome == "unsure" and f.reason)
    unproven = reasons["crop_not_validated"]
    if len(decided) < rules.min_votes:
        status, reason = "unsure", (reasons.most_common(1)[0][0] if reasons else "too_few_frames")
    elif unproven and diseased + unproven >= healthy:
        # Without this, two healthy frames would hide any number of suspected-disease frames.
        status, reason = "unsure", "crop_not_validated"
    else:
        # A tie goes to diseased: sick plants were seen there (heat 0.5 draws it mild). Pins are for frames the AI
        # couldn't read, not for patch edges. "split_votes" stays a reason code so older map files still decode.
        status, reason = ("diseased" if diseased >= healthy else "healthy"), None
    return CellSummary(row, col, len(frames), healthy, diseased, unsure, dominant, mean_conf,
                       int(max(f.at for f in frames)), status, reason)


def _in_grid(o: Observation, geometry: FieldGeometry) -> bool:
    return o.row is not None and o.col is not None and 0 <= o.row < geometry.rows and 0 <= o.col < geometry.cols


def summarize_session(observations: list[Observation], geometry: FieldGeometry, rules: UnsureRules) -> list[CellSummary]:
    """Every cell of the grid, row-major."""
    frames: dict[tuple[int, int], list[Observation]] = {}
    for o in observations:
        if _in_grid(o, geometry):
            frames.setdefault((o.row, o.col), []).append(o)
    return [_summarize(r, c, frames.get((r, c), []), rules) for r in range(geometry.rows) for c in range(geometry.cols)]


def unsure_pins(cells: list[CellSummary], observations: list[Observation], geometry: FieldGeometry) -> list[UnsurePin]:
    pins = []
    for cell in cells:
        if cell.status != "unsure":
            continue
        here = [o for o in observations if _in_grid(o, geometry) and (o.row, o.col) == (cell.row, cell.col)]
        x = sum(o.x for o in here) / len(here)
        y = sum(o.y for o in here) / len(here)
        latlng = geometry.to_latlng(x, y)
        pins.append(UnsurePin(cell.row, cell.col, x, y, latlng[0] if latlng else None, latlng[1] if latlng else None,
                              cell.last_at, cell.reason or "too_few_frames"))
    return pins


def apply_resolutions(cells: list[CellSummary], pins: list[UnsurePin], resolutions: list[Resolution],
                      crop: str) -> tuple[list[CellSummary], list[UnsurePin]]:
    """A person's verdict wins over the model's, on the cell and on its pin."""
    diseases = set(pv.diseases_of(crop))
    cells, pins = list(cells), list(pins)
    index = {(c.row, c.col): i for i, c in enumerate(cells)}
    for res in sorted(resolutions, key=lambda r: r.at):
        if res.status not in ("healthy", "diseased"):
            raise ValueError("a pin is resolved as healthy or diseased")
        if res.status == "diseased" and res.label not in diseases:
            raise ValueError(f"name one of this crop's diseases ({pv.crop_display(crop)})")
        label = res.label if res.status == "diseased" else None
        i = index.get((res.row, res.col))
        if i is not None:
            cells[i] = replace(cells[i], status=res.status, dominant=label, reason=None, resolved=True)
        pins = [replace(p, resolution=res.status, resolved_label=label, resolved_at=res.at)
                if (p.row, p.col) == (res.row, res.col) else p for p in pins]
    return cells, pins


def season_trend(sessions: list[tuple[int, list[CellSummary]]], diseases: list[str]) -> list[SessionTrend]:
    out = []
    for started_at, cells in sessions:
        sick = [c for c in cells if c.status == "diseased"]
        out.append(SessionTrend(int(started_at), sum(c.status != "unscanned" for c in cells), len(sick),
                                [sum(c.dominant == d for c in sick) for d in diseases]))
    return out
