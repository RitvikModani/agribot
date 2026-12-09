"""The .agbm v2 field-map file (field map, phase 3): layout, round trips, damage, and the web fixture."""
from __future__ import annotations

import dataclasses
import gzip
import json
import struct

import pytest
from agbm_sample import GZ, JSON, as_json, sample

from app.fieldmap.codec import FormatError, decode, encode

RAW_CELL, RAW_PIN = 16, 40


def raw(m=None) -> bytes:
    return gzip.decompress(encode(m or sample()))


def test_header_is_little_endian_and_starts_agbm_v2():
    b = raw()
    assert b[:4] == b"AGBM" and b[4] == 2 and b[5] & 1  # has an anchor
    assert struct.unpack_from("<HH", b, 74) == (3, 4)  # rows, cols
    assert struct.unpack_from("<f", b, 78)[0] == 2.0  # cell size
    assert struct.unpack_from("<dd", b, 54) == (17.98, 79.53)
    assert b[92] == len("Tomato") and b[93:99] == b"Tomato"


def test_the_size_is_exactly_the_layout():
    m = sample()
    names = 1 + sum(1 + len(d.encode()) for d in m.diseases)
    trend = 3 + len(m.trend) * (8 + 2 * len(m.diseases))
    assert len(raw(m)) == 92 + 7 + 12 * RAW_CELL + 2 + 4 * RAW_PIN + trend + names


def test_round_trip_keeps_every_number():
    m = sample()
    back = decode(encode(m))
    head = ("field_id", "season_id", "session_id", "crop", "origin_lat", "origin_lng", "rows", "cols", "created_at",
            "session_started_at", "session_index", "diseases")
    assert {k: getattr(back, k) for k in head} == {k: getattr(m, k) for k in head}
    assert back.rotation_deg == pytest.approx(37.5) and back.cell_m == 2.0
    for want, got in zip(m.cells, back.cells):
        same = dataclasses.replace(got, mean_conf=want.mean_conf, scans=want.scans, healthy=want.healthy)
        assert same == want
        assert got.mean_conf == pytest.approx(want.mean_conf, abs=1 / 255)
    assert back.cells[7].scans == back.cells[7].healthy == 65_535  # saturated, not wrapped
    for want, got in zip(m.pins, back.pins):
        assert (got.x, got.y) == pytest.approx((want.x, want.y))
        assert (got.lat, got.lng) == (want.lat, want.lng)  # f64: exact
        assert dataclasses.replace(got, x=want.x, y=want.y) == want
    assert back.trend == m.trend


def test_a_field_without_gps_has_no_lat_lng():
    m = dataclasses.replace(sample(), origin_lat=None, origin_lng=None,
                            pins=[dataclasses.replace(p, lat=None, lng=None) for p in sample().pins])
    back = decode(encode(m))
    assert raw(m)[5] & 1 == 0
    assert (back.origin_lat, back.origin_lng) == (None, None)
    assert {(p.lat, p.lng) for p in back.pins} == {(None, None)}


def test_the_same_map_always_gives_the_same_bytes():
    assert encode(sample()) == encode(sample())  # gzip with no timestamp, so the content hash is a version


def test_a_whole_field_stays_small():
    m = sample()
    assert len(encode(m)) < 600  # 12 cells, 4 pins, 2 sessions, 9 disease names


@pytest.mark.parametrize("data, message", [
    (b"", "not an AgriBot field map"),
    (b"hello", "not an AgriBot field map"),
    (gzip.compress(b"NOPE" + bytes(200)), "not an AgriBot field map"),
    (gzip.compress(b"AGBM\x03" + bytes(200)), "version 3"),
    (gzip.compress(raw()[:150]), "cut short"),
    (gzip.compress(raw() + b"\x00"), "extra bytes"),
    (encode(sample())[:40], "damaged"),
])
def test_damaged_files_are_refused_clearly(data, message):
    with pytest.raises(FormatError, match=message):
        decode(data)


def test_the_encoder_refuses_what_the_file_cant_say():
    m = sample()
    with pytest.raises(ValueError, match="one summary per cell"):
        encode(dataclasses.replace(m, cells=m.cells[:-1]))
    wrong = dataclasses.replace(m.cells[1], dominant="Potato___Late_blight")
    with pytest.raises(ValueError, match="not one of this season's diseases"):
        encode(dataclasses.replace(m, cells=[m.cells[0], wrong, *m.cells[2:]]))


def test_the_web_fixture_matches_this_encoder():
    """web/tests/agbm.test.ts decodes this same file; if this fails, run `python tests/agbm_sample.py`."""
    assert gzip.decompress(GZ.read_bytes()) == raw()
    assert json.loads(JSON.read_text(encoding="utf-8")) == as_json(decode(GZ.read_bytes()))
