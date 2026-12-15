"""Field map over the API (phase 4): fields, crop seasons, scan sessions, observations, the map file, pins."""
from __future__ import annotations

import io
import uuid
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw

from app.config import Settings
from app.fieldmap.codec import decode
from app.fieldmap.repo import MemoryFieldStore
from app.fieldmap.storage import MemoryMapStorage
from app.main import create_app
from conftest import OWNER, TOKEN, jpeg

OTHER = "22222222-2222-2222-2222-222222222222"
ME = {"Authorization": "Bearer me"}
THEM = {"Authorization": "Bearer them"}
LB, EB = "Tomato___Late_blight", "Tomato___Early_blight"


class FakeUserAuth:
    def user_id(self, token):
        return {"me": OWNER, "them": OTHER}.get(token)


class FakeDiagnosis:
    def __init__(self, common_name="Tomato", scientific_name="Solanum lycopersicum"):
        self.result = {"plant_present": True, "common_name": common_name, "scientific_name": scientific_name,
                       "health": "diseased", "summary": "", "findings": []}

    def diagnose(self, image, place, month):
        return self.result


def leaf(dark=False) -> bytes:
    """A sharp, striped green leaf: passes the blur check (the plain test JPEG is too smooth to)."""
    img = Image.new("RGB", (320, 240), (128, 128, 128))
    d = ImageDraw.Draw(img)
    d.ellipse((40, 30, 280, 210), fill=(40, 170, 40))
    for x in range(40, 280, 4):
        d.line((x, 30, x, 210), fill=(20, 90, 20), width=2)
    if dark:
        img = img.point(lambda v: v // 12)
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=92)
    return buf.getvalue()


def make(store, classifier, clock, diagnosis=None, settings=None):
    fields, maps = MemoryFieldStore(), MemoryMapStorage()
    # These tests are about the map itself; test_safety.py covers which crops may be named.
    settings = settings or Settings(rover_speed_mps=0.5, disease_naming_crops=("Tomato",))
    app = create_app(store, classifier, settings, clock, user_auth=FakeUserAuth(), fields=fields, maps=maps,
                     diagnosis=diagnosis)
    return SimpleNamespace(client=TestClient(app), fields=fields, maps=maps, store=store, clock=clock,
                           classifier=classifier, device=store.device_id(TOKEN))


@pytest.fixture
def fm(store, classifier, clock):
    return make(store, classifier, clock)


def new_field(fm, headers=ME, **kw):
    body = {"name": "North plot", "length_m": 9, "width_m": 5, "cell_m": 2, "rotation_deg": 0,
            "origin_lat": 17.98, "origin_lng": 79.53, "row_spacing_m": 1, **kw}
    return fm.client.post("/v1/fields", json=body, headers=headers)


def new_season(fm, field_id, crop="Tomato", headers=ME):
    return fm.client.post(f"/v1/fields/{field_id}/seasons", json={"crop": crop}, headers=headers)


def start(fm, season_id, headers=ME):
    return fm.client.post("/v1/sessions/start", json={"season_id": season_id, "device_id": fm.device}, headers=headers)


def ready(fm, crop="Tomato", **field):
    field_id = new_field(fm, **field).json()["id"]
    season_id = new_season(fm, field_id, crop).json()["id"]
    session_id = start(fm, season_id).json()["id"]
    return field_id, season_id, session_id


def capture(fm, body=None):
    r = fm.client.post("/v1/captures", content=body or leaf(), headers={
        "X-Device-Token": TOKEN, "Content-Type": "image/jpeg", "X-Capture-Id": str(uuid.uuid4()), "X-Trigger": "patrol"})
    assert r.status_code == 201, r.text
    fm.clock.advance(2)  # also keeps the capture rate limiter happy
    return r.json()["id"]


def finish(fm, session_id):
    r = fm.client.post(f"/v1/sessions/{session_id}/finish", headers=ME)
    assert r.status_code == 200, r.text
    return r.json()


def the_map(fm, session_id):
    return decode(fm.maps.get(fm.fields.get_session(session_id).map_path))


# --- fields and seasons -----------------------------------------------------------------------------------------

def test_a_field_is_a_grid(fm):
    r = new_field(fm)
    assert r.status_code == 201 and (r.json()["rows"], r.json()["cols"]) == (3, 5)


@pytest.mark.parametrize("bad", [{"length_m": 0}, {"width_m": -3}, {"cell_m": 0}, {"length_m": 5000},
                                 {"origin_lat": 17.9, "origin_lng": None}, {"rotation_deg": 400}])
def test_bad_field_geometry_is_422(fm, bad):
    assert new_field(fm, **bad).status_code == 422


def test_a_field_can_be_resized_by_its_owner_only(fm):
    field_id = new_field(fm).json()["id"]
    assert new_field(fm, id=field_id, cell_m=1).json()["cols"] == 9
    assert new_field(fm, headers=THEM, id=field_id).status_code == 404


def test_endpoints_need_sign_in(fm):
    assert fm.client.post("/v1/fields", json={}).status_code == 401
    assert fm.client.post(f"/v1/sessions/{uuid.uuid4()}/finish").status_code == 401


def test_a_season_is_one_plantvillage_crop(fm):
    field_id = new_field(fm).json()["id"]
    assert new_season(fm, field_id, "Coconut").status_code == 422
    assert new_season(fm, field_id, "Tomato", headers=THEM).status_code == 404
    assert new_season(fm, field_id, "Tomato").json()["crop"] == "Tomato"


def test_a_new_season_archives_the_last_one(fm):
    field_id = new_field(fm).json()["id"]
    first = new_season(fm, field_id, "Tomato").json()["id"]
    r = new_season(fm, field_id, "Potato").json()
    assert r["archived"] == [first] and fm.fields.get_season(first).ended_at is not None
    assert start(fm, first).status_code == 409  # past crops are read-only


# --- sessions and observations ----------------------------------------------------------------------------------

def test_a_session_needs_your_own_device(fm):
    field_id = new_field(fm).json()["id"]
    season_id = new_season(fm, field_id).json()["id"]
    r = fm.client.post("/v1/sessions/start", json={"season_id": season_id, "device_id": str(uuid.uuid4())}, headers=ME)
    assert r.status_code == 404
    assert start(fm, season_id, headers=THEM).status_code == 404


def test_a_scan_capture_becomes_an_observation_at_its_place(fm):
    _, _, session_id = ready(fm)
    fm.clock.advance(4)  # 0.5 m/s x 4 s = 2 m down the first row (y = 0.5)
    capture_id = capture(fm)
    assert fm.store.captures[capture_id].image_path in fm.store.images  # kept 15 days for the Field Log; never in the map
    [o] = fm.fields.observations([session_id])
    assert (o.x, o.y) == pytest.approx((2.0, 0.5)) and o.capture_id == capture_id
    assert (o.outcome, o.label, o.reason) == ("diseased", EB, None)


def test_no_session_means_no_observation(fm):
    new_field(fm)
    capture(fm)
    assert fm.fields.observation_rows == []


def test_frames_with_no_leaf_are_not_observations(fm):
    _, _, session_id = ready(fm)
    capture(fm, jpeg(leafy=False))
    assert fm.fields.observations([session_id]) == []


def test_a_dark_frame_is_unsure(fm):
    _, _, session_id = ready(fm)
    fm.classifier.top = ("late_blight", 0.95)
    capture(fm, leaf(dark=True))
    [o] = fm.fields.observations([session_id])
    assert (o.outcome, o.reason) == ("unsure", "dark")


def test_the_tomato_model_in_a_potato_season_is_wrong_crop(fm):
    _, _, session_id = ready(fm, crop="Potato")
    capture(fm)
    [o] = fm.fields.observations([session_id])
    assert (o.outcome, o.reason, o.label) == ("unsure", "wrong_crop", EB)


def test_gemini_naming_another_plant_makes_the_frame_wrong_crop(store, classifier, clock):
    fm = make(store, classifier, clock, diagnosis=FakeDiagnosis("Chilli", "Capsicum annuum"))
    _, _, session_id = ready(fm)
    capture(fm)
    [o] = fm.fields.observations([session_id])
    assert (o.outcome, o.reason) == ("unsure", "wrong_crop")


def test_gemini_agreeing_on_the_crop_changes_nothing(store, classifier, clock):
    fm = make(store, classifier, clock, diagnosis=FakeDiagnosis())
    _, _, session_id = ready(fm)
    capture(fm)
    [o] = fm.fields.observations([session_id])
    assert o.outcome == "diseased"


def test_a_row_end_snaps_the_position(fm):
    _, _, session_id = ready(fm)
    fm.clock.advance(22)  # the first row took 22 s, not the 18 s the speed predicts
    assert fm.client.post(f"/v1/sessions/{session_id}/row-end", json={}, headers=ME).json()["row_ends"] == 1
    fm.clock.advance(2)  # 1 m on: through the 1 m turn to the start of row 2
    capture(fm)
    [o] = fm.fields.observations([session_id])
    assert (o.x, o.y) == pytest.approx((9.0, 1.5))


def test_one_open_session_per_device(fm):
    _, season_id, first = ready(fm)
    second = start(fm, season_id).json()["id"]
    assert fm.fields.get_session(first).finished_at is not None  # finished (and mapped) for you
    assert fm.fields.get_session(first).map_path
    assert fm.fields.get_session(second).seq == 1


# --- the map file -----------------------------------------------------------------------------------------------

def test_finishing_uploads_a_map_you_can_decode(fm):
    field_id, season_id, session_id = ready(fm)
    for _ in range(3):
        capture(fm)  # three frames, 2 s apart, along row A
    r = finish(fm, session_id)
    path = f"{OWNER}/{field_id}/{season_id}/{session_id}.agbm.gz"
    assert r["map_path"] == path and r["bytes"] == len(fm.maps.get(path)) and len(r["map_version"]) == 16
    m = the_map(fm, session_id)
    assert (m.crop, m.rows, m.cols, m.field_id, m.session_index) == ("Tomato", 3, 5, field_id, 0)
    scanned = [c for c in m.cells if c.status != "unscanned"]
    assert sum(c.scans for c in scanned) == 3 and m.cells[-1].status == "unscanned"
    assert all(c.status == "diseased" and c.dominant == EB for c in scanned if c.scans >= 2)
    capture(fm)  # after the finish: not part of any session
    assert len(fm.fields.observations([session_id])) == 3


def test_a_cell_seen_once_is_an_unsure_geotagged_pin(fm):
    _, _, session_id = ready(fm)
    capture(fm)  # one frame at x = 0, cell A1
    finish(fm, session_id)
    [pin] = the_map(fm, session_id).pins
    assert (pin.row, pin.col, pin.reason) == (0, 0, "too_few_frames")
    assert pin.lat == pytest.approx(17.98, abs=1e-4) and pin.lng == pytest.approx(79.53, abs=1e-4)


def test_without_an_anchor_pins_have_field_metres(fm):
    _, _, session_id = ready(fm, origin_lat=None, origin_lng=None)
    capture(fm)
    finish(fm, session_id)
    [pin] = the_map(fm, session_id).pins
    assert (pin.lat, pin.lng, pin.y) == (None, None, pytest.approx(0.5))


def test_the_trend_covers_the_seasons_sessions(fm):
    _, season_id, first = ready(fm)
    capture(fm)
    capture(fm)
    finish(fm, first)
    fm.classifier.top = ("late_blight", 0.9)
    second = start(fm, season_id).json()["id"]
    capture(fm)
    capture(fm)
    finish(fm, second)
    m = the_map(fm, second)
    assert m.session_index == 1 and len(m.trend) == 2
    assert m.trend[0].affected[m.diseases.index(EB)] == 1 and m.trend[1].affected[m.diseases.index(LB)] == 1


def test_finishing_twice_or_someone_elses_session_is_refused(fm):
    _, _, session_id = ready(fm)
    finish(fm, session_id)
    assert fm.client.post(f"/v1/sessions/{session_id}/finish", headers=ME).status_code == 409
    assert fm.client.post(f"/v1/sessions/{session_id}/finish", headers=THEM).status_code == 404


# --- resolving pins ---------------------------------------------------------------------------------------------

def resolve(fm, session_id, row=0, col=0, status="diseased", label=LB, headers=ME):
    return fm.client.post("/v1/pins/resolve", json={"session_id": session_id, "row": row, "col": col,
                                                     "status": status, "label": label}, headers=headers)


def test_resolving_a_pin_updates_the_cell_and_the_file(fm):
    _, _, session_id = ready(fm)
    capture(fm)
    before = finish(fm, session_id)["map_version"]
    r = resolve(fm, session_id)
    assert r.status_code == 200 and r.json()["map_version"] != before
    m = the_map(fm, session_id)
    assert (m.cells[0].status, m.cells[0].dominant, m.cells[0].resolved) == ("diseased", LB, True)
    assert (m.pins[0].resolution, m.pins[0].resolved_label) == ("diseased", LB)


def test_a_pin_can_be_resolved_healthy(fm):
    _, _, session_id = ready(fm)
    capture(fm)
    finish(fm, session_id)
    assert resolve(fm, session_id, status="healthy", label=None).status_code == 200
    assert the_map(fm, session_id).cells[0].status == "healthy"


@pytest.mark.parametrize("change, code", [
    ({"label": "Potato___Late_blight"}, 422),  # another crop's disease
    ({"label": None}, 422),  # diseased needs a disease
    ({"status": "sick"}, 422),
    ({"row": 2, "col": 4}, 404),  # no pin there
    ({"headers": THEM}, 404),
])
def test_bad_resolutions_are_refused(fm, change, code):
    _, _, session_id = ready(fm)
    capture(fm)
    finish(fm, session_id)
    assert resolve(fm, session_id, **change).status_code == code


def test_an_open_session_has_no_pins_to_resolve_yet(fm):
    _, _, session_id = ready(fm)
    capture(fm)
    assert resolve(fm, session_id).status_code == 409


def test_past_seasons_are_read_only(fm):
    field_id, _, session_id = ready(fm)
    capture(fm)
    finish(fm, session_id)
    new_season(fm, field_id, "Potato")
    assert resolve(fm, session_id).status_code == 409


# --- offline uploads (the rover lost signal and sends its backlog later) ------------------------------------------

def capture_aged(fm, age_ms, body=None):
    return fm.client.post("/v1/captures", content=body or leaf(), headers={
        "X-Device-Token": TOKEN, "Content-Type": "image/jpeg", "X-Capture-Id": str(uuid.uuid4()),
        "X-Trigger": "patrol", "X-Capture-Age-Ms": str(age_ms)})


def test_a_late_upload_is_placed_where_the_rover_was_when_it_took_the_photo(fm):
    _, _, session_id = ready(fm)
    fm.clock.advance(10)  # uploaded at 10 s (5 m), taken 6 s earlier at 4 s: 2 m down the first row
    r = capture_aged(fm, 6000)
    assert r.status_code == 201, r.text
    [o] = fm.fields.observations([session_id])
    assert (o.x, o.y) == pytest.approx((2.0, 0.5))


@pytest.mark.parametrize("age", ["-5", "abc", str(25 * 3600 * 1000)])
def test_a_bad_capture_age_is_refused(fm, age):
    ready(fm)
    fm.clock.advance(4)
    assert capture_aged(fm, age).status_code == 422


def test_capture_age_refuses_non_ascii_digits_with_422_not_500():
    from fastapi import HTTPException

    from app.main import capture_age
    with pytest.raises(HTTPException) as err:
        capture_age("²")  # str.isdigit() says yes, int() says no
    assert err.value.status_code == 422
    assert capture_age("1500").total_seconds() == 1.5
