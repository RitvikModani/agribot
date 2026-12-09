"""The Supabase field store's requests and parsing, against a fake PostgREST (the real one needs migration 0006)."""
from __future__ import annotations

import json
from datetime import datetime, timezone

import httpx
import pytest

from app.fieldmap.repo import ObservationRow, RowEnd
from app.fieldmap.supabase_repo import PAGE, SupabaseFieldStore
from app.store import StoreError

FIELD = {"id": "f1", "owner": "u1", "name": "North", "length_m": 9.0, "width_m": 5.0, "cell_m": 2.0,
         "rotation_deg": 30.0, "origin_lat": 17.98, "origin_lng": 79.53, "row_spacing_m": 1.0,
         "created_at": "2026-12-01T00:00:00+00:00"}
SEASON = {"id": "s1", "owner": "u1", "field_id": "f1", "crop": "Tomato", "started_at": "2026-12-01T00:00:00+00:00",
          "ended_at": None}
SESSION = {"id": "x1", "owner": "u1", "field_id": "f1", "season_id": "s1", "device_id": "d1", "seq": 2,
           "started_at": "2026-12-09T05:00:00+00:00", "speed_mps": 0.3, "finished_at": None,
           "row_ends": [{"t": 1765256422.5, "i": None}, {"t": 1765256460.0, "i": 1}], "map_path": None,
           "map_version": None, "map_bytes": None, "cells_scanned": None, "unsure_count": None}


def store_with(handler):
    seen: list[httpx.Request] = []

    def record(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return handler(request)

    return SupabaseFieldStore("https://x.supabase.co", "service", transport=httpx.MockTransport(record)), seen


def test_the_open_session_comes_with_its_field_and_season_in_one_request():
    store, seen = store_with(lambda r: httpx.Response(200, json=[SESSION | {"field": FIELD, "season": SEASON}]))
    active = store.open_session("d1")
    assert len(seen) == 1 and seen[0].url.params["finished_at"] == "is.null"
    assert active.session.row_ends == (RowEnd(1765256422.5, None), RowEnd(1765256460.0, 1))
    assert active.session.started_at == datetime(2026, 12, 9, 5, tzinfo=timezone.utc)
    assert active.field.geometry().cols == 5 and active.season.crop == "Tomato"


def test_session_updates_are_sent_as_json():
    store, seen = store_with(lambda r: httpx.Response(204))
    store.update_session("x1", finished_at=datetime(2026, 12, 9, 6, tzinfo=timezone.utc),
                         row_ends=(RowEnd(1.5, None),), map_version="abc")
    body = json.loads(seen[0].content)
    assert seen[0].method == "PATCH" and seen[0].url.params["id"] == "eq.x1"
    assert body == {"finished_at": "2026-12-09T06:00:00+00:00", "row_ends": [{"t": 1.5, "i": None}],
                    "map_version": "abc"}


def test_observations_are_read_page_by_page():
    row = {"session_id": "x1", "owner": "u1", "capture_id": None, "at": "2026-12-09T05:00:01+00:00", "x": 1.0,
           "y": 0.5, "outcome": "healthy", "label": "Tomato___healthy", "confidence": 0.9, "reason": None}

    def pages(request):
        offset = int(request.url.params["offset"])
        return httpx.Response(200, json=[row] * (PAGE if offset == 0 else 7))

    store, seen = store_with(pages)
    got = store.observations(["x1", "x2"])
    assert len(got) == PAGE + 7 and len(seen) == 2
    assert seen[0].url.params["session_id"] == "in.(x1,x2)"
    assert got[0].at == datetime(2026, 12, 9, 5, 0, 1, tzinfo=timezone.utc).timestamp()


def test_an_observation_is_written_once_per_capture():
    store, seen = store_with(lambda r: httpx.Response(201))
    at = datetime(2026, 12, 9, 5, tzinfo=timezone.utc).timestamp()
    store.insert_observation(ObservationRow("x1", "u1", "c1", at, 1.0, 0.5, "unsure", None, 0.4, "dark"))
    assert seen[0].url.params["on_conflict"] == "capture_id"
    assert "ignore-duplicates" in seen[0].headers["Prefer"]
    assert json.loads(seen[0].content)["at"] == "2026-12-09T05:00:00+00:00"


def test_marking_wrong_crop_returns_its_session():
    store, seen = store_with(lambda r: httpx.Response(200, json=[{"session_id": "x1"}]))
    assert store.mark_wrong_crop("c1") == "x1"
    assert json.loads(seen[0].content) == {"outcome": "unsure", "reason": "wrong_crop"}


def test_supabase_errors_become_store_errors():
    store, _ = store_with(lambda r: httpx.Response(500, text="boom"))
    with pytest.raises(StoreError):
        store.get_field("f1")
