"""Gemini on demand: the Field Log's "Ask Gemini" on an old capture, and a no-save check for the demo's photos."""
from __future__ import annotations

import uuid
from datetime import datetime, timezone

import httpx
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.store import CaptureRow
from app.supabase_store import SupabaseStore
from conftest import OWNER, TOKEN, jpeg
from test_capture_ai import RESULT, FakeDiagnosis

ME = {"Authorization": "Bearer me"}
THEM = {"Authorization": "Bearer them"}
TAKEN = datetime(2026, 10, 27, 16, 30, tzinfo=timezone.utc)


class FakeUserAuth:
    def user_id(self, token):
        return {"me": OWNER, "them": "22222222-2222-2222-2222-222222222222"}.get(token)


def app_with(store, classifier, clock, diagnosis) -> TestClient:
    return TestClient(create_app(store, classifier, Settings(gemini_model="gemini-x"), clock,
                                 user_auth=FakeUserAuth(), diagnosis=diagnosis))


def old_capture(store, ai_status="skipped", photo: bytes | None = None, path=True) -> str:
    """A capture from before Gemini was on: the tomato model answered, Gemini never did."""
    cid = str(uuid.uuid4())
    device = store.device_id(TOKEN)
    image_path = f"{OWNER}/{device}/{cid}.jpg" if path else None
    store.captures[cid] = CaptureRow(id=cid, device_id=device, owner=OWNER, image_path=image_path,
                                     label="early_blight", confidence=0.72, verdict="confident", leaf_fraction=0.3,
                                     top3=[], model_version="tomato-tm-v1", plant_tag=None, ai_status=ai_status)
    store.created[cid] = TAKEN
    if image_path and photo is not None:
        store.images[image_path] = photo
    return cid


# ───────────── POST /v1/captures/{id}/gemini: the Field Log's "Ask Gemini" ─────────────

def test_asks_gemini_about_the_stored_photo_and_saves_its_answer(store, classifier, clock):
    fake = FakeDiagnosis()
    store.places[OWNER] = "Hanamkonda, Telangana, India"
    photo = jpeg()
    cid = old_capture(store, photo=photo)
    r = app_with(store, classifier, clock, fake).post(f"/v1/captures/{cid}/gemini", headers=ME)
    assert r.status_code == 200
    assert r.json() == {"id": cid, "ai_status": "done", "ai": RESULT, "ai_model": "gemini-x"}
    assert store.diagnoses[cid] == ("done", RESULT, "gemini-x")
    assert fake.calls == [(len(photo), "Hanamkonda, Telangana, India", 10)]  # October: when the photo was taken


def test_a_failed_diagnosis_can_be_asked_again(store, classifier, clock):
    cid = old_capture(store, ai_status="failed", photo=jpeg())
    r = app_with(store, classifier, clock, FakeDiagnosis()).post(f"/v1/captures/{cid}/gemini", headers=ME)
    assert r.status_code == 200 and store.diagnoses[cid][0] == "done"


def test_without_a_saved_place_gemini_is_told_india(store, classifier, clock):
    fake = FakeDiagnosis()
    cid = old_capture(store, photo=jpeg())
    app_with(store, classifier, clock, fake).post(f"/v1/captures/{cid}/gemini", headers=ME)
    assert fake.calls[0][1] == "India"


def test_asking_needs_sign_in(store, classifier, clock):
    cid = old_capture(store, photo=jpeg())
    assert app_with(store, classifier, clock, FakeDiagnosis()).post(f"/v1/captures/{cid}/gemini").status_code == 401


def test_only_the_owner_can_ask_about_a_capture(store, classifier, clock):
    fake = FakeDiagnosis()
    client = app_with(store, classifier, clock, fake)
    cid = old_capture(store, photo=jpeg())
    assert client.post(f"/v1/captures/{cid}/gemini", headers=THEM).status_code == 404
    assert client.post(f"/v1/captures/{uuid.uuid4()}/gemini", headers=ME).status_code == 404
    assert client.post("/v1/captures/not-an-id/gemini", headers=ME).status_code == 404
    assert fake.calls == [] and store.diagnoses == {}


def test_a_capture_gemini_already_answered_is_not_asked_again(store, classifier, clock):
    fake = FakeDiagnosis()
    cid = old_capture(store, ai_status="done", photo=jpeg())
    assert app_with(store, classifier, clock, fake).post(f"/v1/captures/{cid}/gemini", headers=ME).status_code == 409
    assert fake.calls == []


def test_a_deleted_photo_cannot_be_asked_about(store, classifier, clock):
    fake = FakeDiagnosis()
    client = app_with(store, classifier, clock, fake)
    gone = old_capture(store, path=False)  # the 15-day rule already deleted it
    missing = old_capture(store, photo=None)  # the row points at a file that isn't there
    for cid in (gone, missing):
        r = client.post(f"/v1/captures/{cid}/gemini", headers=ME)
        assert r.status_code == 410 and "photo" in r.json()["detail"]
    assert fake.calls == []


def test_when_gemini_fails_the_backup_answer_stays(store, classifier, clock):
    cid = old_capture(store, photo=jpeg())
    fake = FakeDiagnosis(error="Gemini quota or rate limit hit (HTTP 429).")
    r = app_with(store, classifier, clock, fake).post(f"/v1/captures/{cid}/gemini", headers=ME)
    assert r.status_code == 502 and r.json()["detail"] == "Gemini quota or rate limit hit (HTTP 429)."
    assert store.diagnoses == {} and store.captures[cid].ai_status == "skipped"


def test_asking_keeps_to_geminis_pace(store, classifier, clock):
    client = app_with(store, classifier, clock, FakeDiagnosis())
    ids = [old_capture(store, photo=jpeg()) for _ in range(7)]
    codes = [client.post(f"/v1/captures/{cid}/gemini", headers=ME).status_code for cid in ids]
    assert codes == [200] * 6 + [429]
    clock.advance(10)  # 6 a minute
    assert client.post(f"/v1/captures/{ids[6]}/gemini", headers=ME).status_code == 200


def test_without_gemini_on_the_server_asking_says_so(store, classifier, clock):
    cid = old_capture(store, photo=jpeg())
    assert app_with(store, classifier, clock, None).post(f"/v1/captures/{cid}/gemini", headers=ME).status_code == 503


def test_store_down_is_a_503_not_a_crash(store, classifier, clock):
    cid = old_capture(store, photo=jpeg())
    client = app_with(store, classifier, clock, FakeDiagnosis())
    store.fail = True
    assert client.post(f"/v1/captures/{cid}/gemini", headers=ME).status_code == 503


# ───────────── POST /v1/diagnose: Gemini's answer about a photo, saved nowhere ─────────────

def diagnose(client, body=None, headers=ME, content_type="image/jpeg", **params):
    return client.post("/v1/diagnose", content=jpeg() if body is None else body, params=params,
                       headers={**headers, "Content-Type": content_type})


def test_diagnose_returns_geminis_answer_and_saves_nothing(store, classifier, clock):
    fake = FakeDiagnosis()
    photo = jpeg()
    r = diagnose(app_with(store, classifier, clock, fake), body=photo, place="Telangana, India", month=12)
    assert r.status_code == 200 and r.json() == {"ai": RESULT, "ai_model": "gemini-x"}
    assert fake.calls == [(len(photo), "Telangana, India", 12)]
    assert store.captures == {} and store.images == {} and store.diagnoses == {}


def test_diagnose_defaults_to_your_place_and_this_month(store, classifier, clock):
    fake = FakeDiagnosis()
    store.places[OWNER] = "Kazipet, Telangana, India"
    diagnose(app_with(store, classifier, clock, fake))
    assert fake.calls[0][1:] == ("Kazipet, Telangana, India", 11)  # the test clock is 1 Nov


def test_diagnose_needs_sign_in_and_a_real_jpeg(store, classifier, clock):
    client = app_with(store, classifier, clock, FakeDiagnosis())
    assert diagnose(client, headers={}).status_code == 401
    assert diagnose(client, content_type="image/png").status_code == 415
    assert diagnose(client, body=b"x" * (Settings().max_upload_bytes + 1)).status_code == 413
    assert diagnose(client, body=b"not a jpeg").status_code == 422


def test_diagnose_checks_place_and_month(store, classifier, clock):
    client = app_with(store, classifier, clock, FakeDiagnosis())
    assert diagnose(client, month=13).status_code == 422
    assert diagnose(client, month=0).status_code == 422
    assert diagnose(client, place="x" * 81).status_code == 422


def test_diagnose_failure_and_pace(store, classifier, clock):
    failing = app_with(store, classifier, clock, FakeDiagnosis(error="Gemini didn't answer within 30 s."))
    r = diagnose(failing)
    assert r.status_code == 502 and r.json()["detail"] == "Gemini didn't answer within 30 s."
    client = app_with(store, classifier, clock, FakeDiagnosis())
    assert [diagnose(client).status_code for _ in range(7)] == [200] * 6 + [429]
    assert app_with(store, classifier, clock, None).post(
        "/v1/diagnose", content=jpeg(), headers={**ME, "Content-Type": "image/jpeg"}).status_code == 503


# ───────────── the store: reading a photo back, and when it was taken ─────────────

def supabase(handler):
    seen: list[httpx.Request] = []

    def record(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return handler(request)

    return SupabaseStore("https://x.supabase.co", "service", transport=httpx.MockTransport(record)), seen


def test_supabase_reads_a_photo_back_from_the_private_bucket():
    store, seen = supabase(lambda r: httpx.Response(200, content=b"jpeg-bytes"))
    assert store.get_image("a/b/c.jpg") == b"jpeg-bytes"
    assert seen[0].method == "GET" and seen[0].url.path == "/storage/v1/object/captures/a/b/c.jpg"


def test_supabase_says_none_for_a_photo_that_is_gone():
    for status in (400, 404):  # Supabase Storage answers 400 "not_found" as well as 404
        store, _ = supabase(lambda r, s=status: httpx.Response(s, json={"error": "not_found"}))
        assert store.get_image("a/b/c.jpg") is None


def test_supabase_reads_when_a_capture_was_taken():
    store, seen = supabase(lambda r: httpx.Response(200, json=[{"created_at": "2026-10-27T16:30:00+00:00"}]))
    assert store.capture_taken_at("abc") == TAKEN
    assert dict(seen[0].url.params) == {"select": "created_at", "id": "eq.abc", "limit": "1"}
    empty, _ = supabase(lambda r: httpx.Response(200, json=[]))
    assert empty.capture_taken_at("abc") is None
