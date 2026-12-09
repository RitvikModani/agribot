"""The field-map records and the store behind them (Supabase in production, memory in tests).

Nothing here holds an image: a frame survives only as an `ObservationRow` (where, when, what the model said).
"""
from __future__ import annotations

from dataclasses import dataclass, field, replace
from datetime import datetime
from typing import Protocol

from .grid import FieldGeometry


@dataclass(frozen=True)
class Field:
    id: str
    owner: str
    name: str
    length_m: float  # along the crop rows
    width_m: float  # across them
    cell_m: float = 2.0
    rotation_deg: float = 0.0  # compass bearing of the rows, clockwise from north
    origin_lat: float | None = None  # the anchor corner, where the first row starts
    origin_lng: float | None = None
    row_spacing_m: float = 1.0  # distance between the rover's passes

    def geometry(self) -> FieldGeometry:
        return FieldGeometry(self.length_m, self.width_m, self.cell_m, self.rotation_deg, self.origin_lat,
                             self.origin_lng)


@dataclass(frozen=True)
class Season:
    """One crop on one field between two dates. Trends never cross seasons; an ended season is read-only."""
    id: str
    owner: str
    field_id: str
    crop: str  # PlantVillage crop key, e.g. "Tomato"
    started_at: datetime
    ended_at: datetime | None = None

    @property
    def archived(self) -> bool:
        return self.ended_at is not None


@dataclass(frozen=True)
class RowEnd:
    t: float  # Unix seconds
    index: int | None  # which row end, or None for "the next one"


@dataclass(frozen=True)
class ScanSession:
    id: str
    owner: str
    field_id: str
    season_id: str
    device_id: str
    seq: int  # 0 = the season's first scan
    started_at: datetime
    speed_mps: float
    finished_at: datetime | None = None
    row_ends: tuple[RowEnd, ...] = ()
    map_path: str | None = None
    map_version: str | None = None
    map_bytes: int | None = None
    cells_scanned: int | None = None
    unsure_count: int | None = None


@dataclass(frozen=True)
class ActiveSession:
    session: ScanSession
    field: Field
    season: Season


@dataclass(frozen=True)
class ObservationRow:
    session_id: str
    owner: str
    capture_id: str | None
    at: float  # Unix seconds
    x: float  # field metres
    y: float
    outcome: str  # healthy | diseased | unsure
    label: str | None  # PlantVillage
    confidence: float
    reason: str | None = None


@dataclass(frozen=True)
class ResolutionRow:
    session_id: str
    owner: str
    row: int
    col: int
    status: str  # healthy | diseased
    label: str | None
    at: float


class FieldStore(Protocol):
    def upsert_field(self, f: Field) -> None: ...
    def get_field(self, field_id: str) -> Field | None: ...
    def get_season(self, season_id: str) -> Season | None: ...
    def active_seasons(self, field_id: str) -> list[Season]: ...
    def end_season(self, season_id: str, at: datetime) -> None: ...
    def insert_season(self, s: Season) -> None: ...
    def get_session(self, session_id: str) -> ScanSession | None: ...
    def open_session(self, device_id: str) -> ActiveSession | None: ...
    def sessions_of_season(self, season_id: str) -> list[ScanSession]: ...
    def insert_session(self, s: ScanSession) -> None: ...
    def update_session(self, session_id: str, **changes) -> None: ...
    def insert_observation(self, o: ObservationRow) -> None: ...
    def observations(self, session_ids: list[str]) -> list[ObservationRow]: ...
    def mark_wrong_crop(self, capture_id: str) -> str | None: ...
    def insert_resolution(self, r: ResolutionRow) -> None: ...
    def resolutions(self, session_id: str) -> list[ResolutionRow]: ...


@dataclass
class MemoryFieldStore:
    """For tests and laptop runs. Not durable."""

    fields: dict[str, Field] = field(default_factory=dict)
    seasons: dict[str, Season] = field(default_factory=dict)
    sessions: dict[str, ScanSession] = field(default_factory=dict)
    observation_rows: list[ObservationRow] = field(default_factory=list)
    resolution_rows: list[ResolutionRow] = field(default_factory=list)

    def upsert_field(self, f: Field) -> None:
        self.fields[f.id] = f

    def get_field(self, field_id: str) -> Field | None:
        return self.fields.get(field_id)

    def get_season(self, season_id: str) -> Season | None:
        return self.seasons.get(season_id)

    def active_seasons(self, field_id: str) -> list[Season]:
        return [s for s in self.seasons.values() if s.field_id == field_id and not s.archived]

    def end_season(self, season_id: str, at: datetime) -> None:
        self.seasons[season_id] = replace(self.seasons[season_id], ended_at=at)

    def insert_season(self, s: Season) -> None:
        self.seasons[s.id] = s

    def get_session(self, session_id: str) -> ScanSession | None:
        return self.sessions.get(session_id)

    def open_session(self, device_id: str) -> ActiveSession | None:
        open_ = [s for s in self.sessions.values() if s.device_id == device_id and s.finished_at is None]
        if not open_:
            return None
        s = max(open_, key=lambda x: x.started_at)
        return ActiveSession(s, self.fields[s.field_id], self.seasons[s.season_id])

    def sessions_of_season(self, season_id: str) -> list[ScanSession]:
        return sorted((s for s in self.sessions.values() if s.season_id == season_id), key=lambda s: (s.seq, s.started_at))

    def insert_session(self, s: ScanSession) -> None:
        self.sessions[s.id] = s

    def update_session(self, session_id: str, **changes) -> None:
        self.sessions[session_id] = replace(self.sessions[session_id], **changes)

    def insert_observation(self, o: ObservationRow) -> None:
        self.observation_rows.append(o)

    def observations(self, session_ids: list[str]) -> list[ObservationRow]:
        wanted = set(session_ids)
        return [o for o in self.observation_rows if o.session_id in wanted]

    def mark_wrong_crop(self, capture_id: str) -> str | None:
        for i, o in enumerate(self.observation_rows):
            if o.capture_id == capture_id:
                self.observation_rows[i] = replace(o, outcome="unsure", reason="wrong_crop")
                return o.session_id
        return None

    def insert_resolution(self, r: ResolutionRow) -> None:
        self.resolution_rows.append(r)

    def resolutions(self, session_id: str) -> list[ResolutionRow]:
        return [r for r in self.resolution_rows if r.session_id == session_id]
