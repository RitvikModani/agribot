"""Frame -> observation at capture time; observations -> the session's .agbm file when a scan finishes.

The image itself is only ever in memory: `observe` measures it, judges it and keeps the numbers.
"""
from __future__ import annotations

import hashlib
from collections import defaultdict
from dataclasses import replace
from datetime import datetime

from PIL import Image

from . import plantvillage as pv
from .aggregate import Observation, Resolution, apply_resolutions, season_trend, summarize_session, unsure_pins
from .codec import MapFile, encode
from .coverage import CoveragePath
from .localizer import DeadReckoningLocalizer
from .repo import ActiveSession, FieldStore, ObservationRow, ScanSession
from .storage import MapStorage, map_path
from .unsure import UnsureRules, condition_on_crop, frame_quality, judge_frame


def localizer_for(active: ActiveSession) -> DeadReckoningLocalizer:
    s = active.session
    path = CoveragePath(active.field.geometry(), active.field.row_spacing_m)
    loc = DeadReckoningLocalizer(path, s.speed_mps, s.started_at.timestamp())
    for end in s.row_ends:
        loc.reanchor(end.t, end.index)
    return loc


def observe(active: ActiveSession, capture_id: str, at: datetime, img: Image.Image,
            ranked_model: list[tuple[str, float]], rules: UnsureRules, no_leaf: bool = False) -> ObservationRow | None:
    """What the map keeps of one frame: where the rover was, and healthy / diseased / unsure with the reason.

    A frame with no leaf in it is skipped, unless it is too dark to tell (the leaf check needs light): that one is
    an unsure "dark" frame, so the cell gets a person to look instead of quietly counting as empty.
    """
    pose = localizer_for(active).pose_at(at.timestamp())
    if pose is None:
        return None
    quality = frame_quality(img)
    if no_leaf and quality.brightness >= rules.min_brightness:
        return None
    ranked = [(pv.to_plantvillage(k), p) for k, p in ranked_model]
    crop_p, within = condition_on_crop(ranked, active.season.crop)
    # Within the crop when the model knows it; otherwise the raw ranking, which judge_frame calls wrong_crop.
    result = (judge_frame(within, quality, active.season.crop, rules, crop_probability=crop_p) if within
              else judge_frame(ranked, quality, active.season.crop, rules))
    return ObservationRow(active.session.id, active.session.owner, capture_id, at.timestamp(), round(pose.x, 3),
                          round(pose.y, 3), result.outcome, result.label, round(result.confidence, 4), result.reason)


def gemini_names_another_crop(ai: dict, crop: str) -> bool:
    """Gemini saw a plant and neither of its names is this season's crop (a chilli in a tomato field)."""
    if not ai.get("plant_present"):
        return False
    names = [n for n in (ai.get("common_name"), ai.get("scientific_name")) if n]
    return bool(names) and all(pv.crop_from_name(n) != crop for n in names)


def build_session_map(fields: FieldStore, session: ScanSession, rules: UnsureRules, now: datetime) -> MapFile:
    field = fields.get_field(session.field_id)
    season = fields.get_season(session.season_id)
    if field is None or season is None:
        raise LookupError("the session's field or season is gone")
    g = field.geometry()
    history = [s for s in fields.sessions_of_season(season.id) if s.seq <= session.seq]
    frames: dict[str, list[Observation]] = defaultdict(list)
    for o in fields.observations([s.id for s in history]):
        cell = g.cell_of(o.x, o.y)  # from the field as it is now, so a resized grid stays consistent
        frames[o.session_id].append(Observation(o.at, o.x, o.y, cell[0] if cell else None, cell[1] if cell else None,
                                                o.outcome, o.label, o.confidence, o.reason))

    def decided(s: ScanSession):
        obs = frames.get(s.id, [])
        cells = summarize_session(obs, g, rules)
        pins = unsure_pins(cells, obs, g)
        done = [Resolution(r.row, r.col, r.status, r.label, int(r.at)) for r in fields.resolutions(s.id)]
        return apply_resolutions(cells, pins, done, season.crop)

    per = {s.id: decided(s) for s in history}
    cells, pins = per[session.id]
    diseases = pv.diseases_of(season.crop)
    trend = season_trend([(int(s.started_at.timestamp()), per[s.id][0]) for s in history], diseases)
    return MapFile(field.id, season.id, session.id, season.crop, field.origin_lat, field.origin_lng,
                   field.rotation_deg, g.rows, g.cols, field.cell_m, int(now.timestamp()),
                   int(session.started_at.timestamp()), session.seq, cells, pins, trend, diseases)


def publish(fields: FieldStore, maps: MapStorage, session: ScanSession, rules: UnsureRules,
            now: datetime) -> ScanSession:
    """Build the file, upload it, and record where it is and its version (a hash of its bytes)."""
    m = build_session_map(fields, session, rules, now)
    data = encode(m)
    path = map_path(session.owner, session.field_id, session.season_id, session.id)
    maps.put(path, data)
    changes = {"map_path": path, "map_version": hashlib.sha256(data).hexdigest()[:16], "map_bytes": len(data),
               "cells_scanned": sum(c.status != "unscanned" for c in m.cells),
               "unsure_count": sum(p.resolution is None for p in m.pins)}
    if session.finished_at is None:
        changes["finished_at"] = now
    fields.update_session(session.id, **changes)
    return replace(session, **changes)
