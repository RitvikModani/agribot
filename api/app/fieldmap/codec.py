"""The .agbm field-map file, version 2: one per field + season + scan session. Little-endian, then gzipped.

HEADER (92 bytes, then the crop name)
  0   4s  magic "AGBM"
  4   B   version (2)
  5   B   flags: bit 0 = the field has an anchor lat/lng
  6   16s field id (UUID bytes)
  22  16s season id
  38  16s scan session id
  54  d   anchor lat (NaN when none)
  62  d   anchor lng
  70  f   rotation of the crop rows, degrees clockwise from north
  74  H   rows
  76  H   cols
  78  f   cell size, metres
  82  I   written at (Unix seconds)
  86  I   session started at
  90  H   session number in the season (0 = first)
  92  B+  crop (PlantVillage crop key, length-prefixed UTF-8)
CELLS (rows x cols, row-major, 16 bytes each)
  H scans, H healthy, H diseased, H unsure (frame counts, saturating), B dominant disease id (255 = none),
  B mean confidence (0-255 = 0-1), I last scanned (0 = never),
  B status (bits 0-1: 0 unscanned, 1 healthy, 2 diseased, 3 unsure; bit 7: decided by a person),
  B unsure reason id (255 = none; see unsure.REASONS)
UNSURE PINS: H count, then 40 bytes each
  H row, H col, f x m, f y m, d lat, d lng (NaN without an anchor), I at, B reason id,
  B resolution (0 open, 1 healthy, 2 diseased), B resolved disease id (255 = none), 1 pad byte, I resolved at
TREND (this season, every session up to and including this one): H sessions, B diseases (D), then per session
  I started at, H cells scanned, H cells diseased, D x H cells affected per disease (name-table order)
NAMES: B count, then each disease label (PlantVillage, B length + UTF-8). Disease ids index this table, which lists
  the season crop's diseases only.

gzip is written with no timestamp, so the same map always gives the same bytes and their hash works as a version.
"""
from __future__ import annotations

import gzip
import math
import struct
import uuid
import zlib
from dataclasses import dataclass

from .aggregate import STATUSES, CellSummary, SessionTrend, UnsurePin
from .unsure import REASONS

MAGIC = b"AGBM"
VERSION = 2
NONE = 255
U16 = 65_535
_HEADER = struct.Struct("<4sBB16s16s16sddfHHfIIH")
_CELL = struct.Struct("<HHHHBBIBB")
_PIN = struct.Struct("<HHffddIBBBxI")
_TREND_HEAD = struct.Struct("<IHH")
_RESOLUTIONS = (None, "healthy", "diseased")


class FormatError(ValueError):
    """Not a readable field map. The message is safe to show."""


@dataclass(frozen=True)
class MapFile:
    field_id: str
    season_id: str
    session_id: str
    crop: str
    origin_lat: float | None
    origin_lng: float | None
    rotation_deg: float
    rows: int
    cols: int
    cell_m: float
    created_at: int
    session_started_at: int
    session_index: int
    cells: list[CellSummary]
    pins: list[UnsurePin]
    trend: list[SessionTrend]
    diseases: list[str]


def _u16(n: int) -> int:
    return max(0, min(int(n), U16))


def _text(s: str) -> bytes:
    raw = s.encode("utf-8")
    if len(raw) > 255:
        raise ValueError(f"name too long for the map file: {s[:40]}")
    return bytes([len(raw)]) + raw


def _id(table: dict[str, int], label: str | None) -> int:
    if label is None:
        return NONE
    if label not in table:
        raise ValueError(f"{label} is not one of this season's diseases")
    return table[label]


def _nan(v: float | None) -> float:
    return math.nan if v is None else float(v)


def encode(m: MapFile) -> bytes:
    if len(m.cells) != m.rows * m.cols:
        raise ValueError("one summary per cell, row-major")
    if len(m.diseases) >= NONE:
        raise ValueError("too many diseases")
    table = {d: i for i, d in enumerate(m.diseases)}
    has_anchor = m.origin_lat is not None and m.origin_lng is not None
    out = bytearray(_HEADER.pack(
        MAGIC, VERSION, 1 if has_anchor else 0, uuid.UUID(m.field_id).bytes, uuid.UUID(m.season_id).bytes,
        uuid.UUID(m.session_id).bytes, _nan(m.origin_lat if has_anchor else None),
        _nan(m.origin_lng if has_anchor else None), m.rotation_deg, m.rows, m.cols, m.cell_m, m.created_at,
        m.session_started_at, m.session_index))
    out += _text(m.crop)
    for c in m.cells:
        status = STATUSES.index(c.status) | (0x80 if c.resolved else 0)
        out += _CELL.pack(_u16(c.scans), _u16(c.healthy), _u16(c.diseased), _u16(c.unsure), _id(table, c.dominant),
                          max(0, min(255, round(c.mean_conf * 255))), c.last_at, status,
                          REASONS.index(c.reason) if c.reason else NONE)
    out += struct.pack("<H", len(m.pins))
    for p in m.pins:
        out += _PIN.pack(p.row, p.col, p.x, p.y, _nan(p.lat), _nan(p.lng), p.at, REASONS.index(p.reason),
                         _RESOLUTIONS.index(p.resolution), _id(table, p.resolved_label), p.resolved_at)
    out += struct.pack("<HB", len(m.trend), len(m.diseases))
    for t in m.trend:
        if len(t.affected) != len(m.diseases):
            raise ValueError("the trend needs one count per disease")
        out += _TREND_HEAD.pack(t.started_at, _u16(t.scanned), _u16(t.diseased))
        out += struct.pack(f"<{len(t.affected)}H", *(_u16(a) for a in t.affected))
    out += bytes([len(m.diseases)])
    for d in m.diseases:
        out += _text(d)
    return gzip.compress(bytes(out), compresslevel=9, mtime=0)


class _Reader:
    def __init__(self, raw: bytes) -> None:
        self.raw, self.at = raw, 0

    def take(self, s: struct.Struct | str) -> tuple:
        s = struct.Struct(s) if isinstance(s, str) else s
        if self.at + s.size > len(self.raw):
            raise FormatError("field map is cut short")
        values = s.unpack_from(self.raw, self.at)
        self.at += s.size
        return values

    def text(self) -> str:
        (n,) = self.take("<B")
        if self.at + n > len(self.raw):
            raise FormatError("field map is cut short")
        try:
            s = self.raw[self.at:self.at + n].decode("utf-8")
        except UnicodeDecodeError as exc:
            raise FormatError("field map is damaged") from exc
        self.at += n
        return s


def _opt(v: float) -> float | None:
    return None if math.isnan(v) else v


def decode(data: bytes) -> MapFile:
    if data[:2] != b"\x1f\x8b":
        raise FormatError("not an AgriBot field map")
    try:
        raw = gzip.decompress(data)
    except (OSError, EOFError, zlib.error) as exc:
        raise FormatError("field map is damaged") from exc
    if raw[:4] != MAGIC:
        raise FormatError("not an AgriBot field map")
    if len(raw) > 4 and raw[4] != VERSION:
        raise FormatError(f"field map version {raw[4]} isn't supported (this reader knows {VERSION})")
    r = _Reader(raw)
    (_, _, flags, field_id, season_id, session_id, lat, lng, rotation, rows, cols, cell_m, created, started,
     index) = r.take(_HEADER)
    crop = r.text()
    raw_cells = [r.take(_CELL) for _ in range(rows * cols)]
    (pin_count,) = r.take("<H")
    raw_pins = [r.take(_PIN) for _ in range(pin_count)]
    sessions, disease_count = r.take("<HB")
    trend = []
    for _ in range(sessions):
        t_started, scanned, diseased = r.take(_TREND_HEAD)
        trend.append(SessionTrend(t_started, scanned, diseased, list(r.take(f"<{disease_count}H"))))
    (name_count,) = r.take("<B")
    diseases = [r.text() for _ in range(name_count)]
    if r.at != len(raw):
        raise FormatError("field map has extra bytes at the end")
    if name_count != disease_count:
        raise FormatError("field map's disease table doesn't match its trend")

    def name(i: int) -> str | None:
        if i == NONE:
            return None
        if i >= len(diseases):
            raise FormatError("field map names a disease it doesn't list")
        return diseases[i]

    def reason(i: int) -> str | None:
        return None if i == NONE else REASONS[i] if i < len(REASONS) else "unknown"

    cells = [CellSummary(i // cols, i % cols, scans, h, d, u, name(dom), conf / 255, last, STATUSES[status & 3],
                         reason(why), bool(status & 0x80))
             for i, (scans, h, d, u, dom, conf, last, status, why) in enumerate(raw_cells)]
    pins = [UnsurePin(row, col, x, y, _opt(plat), _opt(plng), at, reason(why) or "too_few_frames",
                      _RESOLUTIONS[res] if res < len(_RESOLUTIONS) else None, name(label), res_at)
            for row, col, x, y, plat, plng, at, why, res, label, res_at in raw_pins]
    has_anchor = bool(flags & 1)
    return MapFile(str(uuid.UUID(bytes=field_id)), str(uuid.UUID(bytes=season_id)), str(uuid.UUID(bytes=session_id)),
                   crop, lat if has_anchor else None, lng if has_anchor else None, rotation, rows, cols, cell_m,
                   created, started, index, cells, pins, trend, diseases)
