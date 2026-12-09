"""Rover photos are kept for 15 days, then deleted. Photos taken before the rule started are left alone."""
from __future__ import annotations

import json
import uuid
from datetime import datetime, timedelta, timezone

import httpx
import pytest
from conftest import OWNER, TOKEN, jpeg

from app.config import PHOTO_RULE_FROM, Settings
from app.photos import PhotoSweeper
from app.store import CaptureRow, MemoryStore, StoreError
from app.supabase_store import SupabaseStore

DAY = timedelta(days=1)
LATER = PHOTO_RULE_FROM + 40 * DAY  # well into the rule


def stored(store: MemoryStore, at: datetime) -> str:
    """A capture with a photo, taken at `at`."""
    cid = str(uuid.uuid4())
    path = f"{OWNER}/dev/{cid}.jpg"
    store.put_image(path, b"jpeg")
    store.insert_capture(CaptureRow(id=cid, device_id="dev", owner=OWNER, image_path=path, label="healthy",
                                    confidence=0.9, verdict="confident", leaf_fraction=0.5, top3=[],
                                    model_version="m", plant_tag=None))
    store.created[cid] = at
    return cid


def has_photo(store: MemoryStore, cid: str) -> bool:
    path = store.captures[cid].image_path
    return path is not None and path in store.images


def sweeper(store: MemoryStore) -> PhotoSweeper:
    return PhotoSweeper(store, keep_days=15, since=PHOTO_RULE_FROM)


# ───────────────────────── keeping the photo ─────────────────────────

def post(client, capture_id: str, body: bytes):
    return client.post("/v1/captures", content=body, headers={
        "Content-Type": "image/jpeg", "X-Capture-Id": capture_id, "X-Trigger": "manual", "X-Device-Token": TOKEN})


def test_a_capture_keeps_its_photo(client, store):
    capture_id, body = str(uuid.uuid4()), jpeg()
    assert post(client, capture_id, body).status_code == 201
    row = store.captures[capture_id]
    assert row.image_path == f"{OWNER}/{store.device_id(TOKEN)}/{capture_id}.jpg"
    assert store.images[row.image_path] == body


def test_a_photo_that_could_not_be_saved_fails_the_capture_so_the_rover_retries(client, store, monkeypatch):
    def down(path, data):
        raise StoreError("storage down")
    monkeypatch.setattr(store, "put_image", down)
    capture_id = str(uuid.uuid4())
    assert post(client, capture_id, jpeg()).status_code == 503
    assert capture_id not in store.captures  # no row pointing at a photo that isn't there


# ───────────────────────── the 15 days ─────────────────────────

def test_photos_older_than_15_days_are_deleted_and_the_diagnosis_stays(store):
    old, young = stored(store, LATER - 16 * DAY), stored(store, LATER - 14 * DAY)
    old_path = store.captures[old].image_path
    assert sweeper(store).sweep(LATER) == 1
    assert store.captures[old].image_path is None and old_path not in store.images
    assert store.captures[old].label == "healthy"  # only the photo goes
    assert has_photo(store, young)


def test_a_photo_is_kept_for_the_whole_15_days(store):
    cid = stored(store, LATER - 15 * DAY + timedelta(seconds=1))
    assert sweeper(store).sweep(LATER) == 0 and has_photo(store, cid)


def test_photos_from_before_the_rule_are_left_alone(store):
    before = stored(store, PHOTO_RULE_FROM - timedelta(seconds=1))
    after = stored(store, PHOTO_RULE_FROM)
    assert sweeper(store).sweep(PHOTO_RULE_FROM + 400 * DAY) == 1
    assert has_photo(store, before) and not has_photo(store, after)


def test_a_backlog_bigger_than_one_batch_is_cleared_in_one_sweep(store):
    ids = [stored(store, LATER - 20 * DAY) for _ in range(450)]
    assert sweeper(store).sweep(LATER) == 450
    assert not any(has_photo(store, i) for i in ids) and not store.images


def test_a_sweep_that_failed_halfway_finishes_next_time(store, monkeypatch):
    cid = stored(store, LATER - 20 * DAY)
    real = store.clear_image_paths

    def flaky(ids):
        monkeypatch.setattr(store, "clear_image_paths", real)
        raise StoreError("db down")
    monkeypatch.setattr(store, "clear_image_paths", flaky)
    with pytest.raises(StoreError):
        sweeper(store).sweep(LATER)
    assert store.captures[cid].image_path is not None  # the file went first, so the row still points at it
    assert sweeper(store).sweep(LATER) == 1
    assert store.captures[cid].image_path is None


def test_the_sweep_runs_at_most_once_an_hour(store):
    s = sweeper(store)
    stored(store, LATER - 20 * DAY)
    assert s.maybe(LATER) == 1
    stored(store, LATER - 20 * DAY)
    assert s.maybe(LATER + timedelta(minutes=59)) == 0
    assert s.maybe(LATER + timedelta(minutes=61)) == 1


def test_a_failed_sweep_never_breaks_the_caller(store):
    stored(store, LATER - 20 * DAY)
    store.fail = True
    assert sweeper(store).maybe(LATER) == 0  # logged, not raised


# ───────────────────────── what sets it off ─────────────────────────

def test_the_rover_uploading_sets_off_the_sweep(client, store, clock):
    clock.now = LATER
    old = stored(store, LATER - 16 * DAY)
    assert post(client, str(uuid.uuid4()), jpeg()).status_code == 201
    assert not has_photo(store, old)


def test_the_rover_polling_sets_off_the_sweep(client, store, clock):
    clock.now = LATER
    old = stored(store, LATER - 16 * DAY)
    assert client.get("/v1/device/state", headers={"X-Device-Token": TOKEN}).status_code == 200
    assert not has_photo(store, old)


def test_the_daily_job_can_set_it_off_without_a_device(client, store, clock):
    clock.now = LATER
    stored(store, LATER - 16 * DAY)
    assert client.post("/v1/photos/sweep").json() == {"deleted": 1}
    stored(store, LATER - 16 * DAY)
    assert client.post("/v1/photos/sweep").json() == {"deleted": 0}  # once an hour, however often it's called


# ───────────────────────── settings ─────────────────────────

def test_keep_days_and_the_start_come_from_the_environment(monkeypatch):
    assert Settings().photo_keep_days == 15 and Settings().photo_expiry_from == PHOTO_RULE_FROM
    monkeypatch.setenv("PHOTO_KEEP_DAYS", "30")
    monkeypatch.setenv("PHOTO_EXPIRY_FROM", "2026-01-01T00:00:00Z")
    s = Settings.from_env()
    assert s.photo_keep_days == 30 and s.photo_expiry_from == datetime(2026, 1, 1, tzinfo=timezone.utc)


def test_keep_days_below_one_is_refused(monkeypatch):
    monkeypatch.setenv("PHOTO_KEEP_DAYS", "0")
    with pytest.raises(ValueError):
        Settings.from_env()


# ───────────────────────── Supabase requests ─────────────────────────

def supabase(handler):
    seen: list[httpx.Request] = []

    def record(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return handler(request)

    return SupabaseStore("https://x.supabase.co", "service", transport=httpx.MockTransport(record)), seen


def test_supabase_uploads_the_photo_to_the_private_captures_bucket():
    store, seen = supabase(lambda r: httpx.Response(200, json={"Key": "captures/a/b/c.jpg"}))
    store.put_image("a/b/c.jpg", b"jpeg")
    (r,) = seen
    assert r.method == "POST" and r.url.path == "/storage/v1/object/captures/a/b/c.jpg"
    assert r.headers["content-type"] == "image/jpeg" and r.headers["x-upsert"] == "true" and r.content == b"jpeg"


def test_supabase_finds_expired_photos_oldest_first_and_only_since_the_rule():
    store, seen = supabase(lambda r: httpx.Response(200, json=[{"id": "c1", "image_path": "a/c1.jpg"}]))
    before = datetime(2026, 12, 20, tzinfo=timezone.utc)
    assert store.expired_photos(before, PHOTO_RULE_FROM, 200) == [("c1", "a/c1.jpg")]
    (r,) = seen
    assert r.url.path == "/rest/v1/captures"
    assert r.url.params["image_path"] == "not.is.null" and r.url.params["order"] == "created_at.asc"
    assert sorted(r.url.params.get_list("created_at")) == sorted(
        [f"lt.{before.isoformat()}", f"gte.{PHOTO_RULE_FROM.isoformat()}"])
    assert r.url.params["limit"] == "200"


def test_supabase_deletes_the_files_then_clears_the_rows():
    store, seen = supabase(lambda r: httpx.Response(200, json=[]))
    store.remove_images(["a/c1.jpg", "a/c2.jpg"])
    store.clear_image_paths(["c1", "c2"])
    delete, patch = seen
    assert delete.method == "DELETE" and delete.url.path == "/storage/v1/object/captures"
    assert json.loads(delete.content) == {"prefixes": ["a/c1.jpg", "a/c2.jpg"]}
    assert patch.method == "PATCH" and patch.url.params["id"] == "in.(c1,c2)"
    assert json.loads(patch.content) == {"image_path": None}
