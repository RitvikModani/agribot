"""scripts/demo_gemini.py: the demo's photos get Gemini's real answers, recorded once, through POST /v1/diagnose."""
from __future__ import annotations

import json
import sys
from datetime import datetime, timezone

import httpx
import pytest

from conftest import API_DIR

sys.path.insert(0, str(API_DIR / "scripts"))
import demo_gemini as dg  # noqa: E402

TODAY = datetime(2026, 12, 9, 15, 0, tzinfo=timezone.utc)
LEAF = {"plant_present": True, "common_name": "Tomato", "scientific_name": "Solanum lycopersicum", "health": "diseased",
        "summary": "Late blight on the lower leaves.", "findings": []}
PLACE = "Telangana, India"


def demo(tmp_path, n_replay=2, n_season=1, done=()):
    (tmp_path / "season").mkdir()
    replay = [{"file": f"{i:02d}.jpg", "label": "healthy"} for i in range(n_replay)]
    season = [{"file": f"season/d{i}.jpg", "label": "healthy", "bed": "A1"} for i in range(n_season)]
    for item in replay + season:
        (tmp_path / item["file"]).write_bytes(f"jpeg:{item['file']}".encode())
        if item["file"] in done:
            item["ai"] = {"old": True}
    (tmp_path / "replay.json").write_text(json.dumps(replay))
    (tmp_path / "season" / "season.json").write_text(json.dumps(season))
    return tmp_path


class FakeAsk:
    def __init__(self, fail=(), stop_at=None):
        self.calls, self.fail, self.stop_at = [], set(fail), stop_at

    def __call__(self, jpeg, place, month):
        name = jpeg.decode().removeprefix("jpeg:")
        self.calls.append((name, place, month))
        if name == self.stop_at:
            raise dg.Stop("signed out: run it again to carry on")
        if name in self.fail:
            raise dg.Failed("Gemini didn't answer within 30 s.")
        return LEAF, "gemini-test"


def run(path, ask):
    docs = dg.load(path)
    saved = []

    def save(name):
        saved.append(name)
        dg.save(path, docs, name)

    return dg.fill(docs, path, ask, PLACE, TODAY, save, log=lambda m: None), saved


def on_disk(path):
    return json.loads((path / "replay.json").read_text()) + json.loads((path / "season" / "season.json").read_text())


# ───────────── the loop ─────────────

def test_every_demo_photo_gets_geminis_answer_recorded_with_where_and_when(tmp_path):
    path = demo(tmp_path)
    ask = FakeAsk()
    (answered, failed, stopped), _ = run(path, ask)
    assert (answered, failed, stopped) == (3, 0, None)
    assert ask.calls == [("00.jpg", PLACE, 12), ("01.jpg", PLACE, 12), ("season/d0.jpg", PLACE, 12)]
    for item in on_disk(path):
        assert item["ai"] == LEAF and item["ai_model"] == "gemini-test"
        assert item["ai_at"] == "2026-12-09" and item["ai_place"] == PLACE
        assert item["label"] == "healthy"  # the tomato model's answer stays beside Gemini's


def test_photos_already_answered_are_skipped(tmp_path):
    path = demo(tmp_path, done=("01.jpg",))
    ask = FakeAsk()
    run(path, ask)
    assert [c[0] for c in ask.calls] == ["00.jpg", "season/d0.jpg"]
    assert on_disk(path)[1]["ai"] == {"old": True}


def test_each_answer_is_saved_straight_away(tmp_path):
    _, saved = run(demo(tmp_path), FakeAsk())
    assert saved == ["replay.json", "replay.json", "season/season.json"]


def test_a_photo_gemini_missed_is_left_for_the_next_run(tmp_path):
    path = demo(tmp_path)
    (answered, failed, stopped), _ = run(path, FakeAsk(fail={"00.jpg"}))
    assert (answered, failed, stopped) == (2, 1, None)
    assert "ai" not in on_disk(path)[0]


def test_three_misses_in_a_row_stop_the_run(tmp_path):
    path = demo(tmp_path, n_replay=5, n_season=0)
    ask = FakeAsk(fail={"00.jpg", "01.jpg", "02.jpg"})
    (answered, failed, stopped), _ = run(path, ask)
    assert len(ask.calls) == 3 and (answered, failed) == (0, 3)
    assert stopped == "Gemini didn't answer within 30 s."


def test_a_stop_ends_the_run_and_keeps_what_was_saved(tmp_path):
    path = demo(tmp_path)
    (answered, failed, stopped), _ = run(path, FakeAsk(stop_at="01.jpg"))
    assert answered == 1 and stopped == "signed out: run it again to carry on"
    assert on_disk(path)[0]["ai"] == LEAF and "ai" not in on_disk(path)[1]


# ───────────── POST /v1/diagnose ─────────────

def api(handler, sleeps=None):
    seen = []

    def record(request):
        seen.append(request)
        return handler(request)

    sleep = (lambda s: sleeps.append(s)) if sleeps is not None else (lambda s: None)
    return dg.ApiDiagnoser("https://api.test", "tok", transport=httpx.MockTransport(record), sleep=sleep), seen


def test_asks_the_server_the_same_way_a_rover_photo_is_asked():
    ask, seen = api(lambda r: httpx.Response(200, json={"ai": LEAF, "ai_model": "gemini-3.5-flash-lite"}))
    assert ask(b"jpeg", PLACE, 12) == (LEAF, "gemini-3.5-flash-lite")
    (r,) = seen
    assert r.method == "POST" and r.url.path == "/v1/diagnose"
    assert dict(r.url.params) == {"place": PLACE, "month": "12"}
    assert r.headers["authorization"] == "Bearer tok" and r.headers["content-type"] == "image/jpeg"
    assert r.content == b"jpeg"


def test_waits_out_geminis_pace_then_asks_again():
    replies = iter([httpx.Response(429, headers={"Retry-After": "10"}, json={"detail": "6 a minute"}),
                    httpx.Response(200, json={"ai": LEAF, "ai_model": "m"})])
    sleeps = []
    ask, seen = api(lambda r: next(replies), sleeps)
    assert ask(b"jpeg", PLACE, 12) == (LEAF, "m")
    assert sleeps == [10.0] and len(seen) == 2


def test_a_limit_that_stays_shut_stops_the_run():
    ask, seen = api(lambda r: httpx.Response(429, json={"detail": "6 a minute"}))
    with pytest.raises(dg.Stop, match="limit"):
        ask(b"jpeg", PLACE, 12)
    assert len(seen) == 7  # the first try and 6 waits


def test_server_answers_map_to_skip_or_stop():
    failed, _ = api(lambda r: httpx.Response(502, json={"detail": "Gemini didn't answer within 30 s."}))
    with pytest.raises(dg.Failed, match="30 s"):
        failed(b"jpeg", PLACE, 12)
    for status in (401, 503):
        stopped, _ = api(lambda r, s=status: httpx.Response(s, json={"detail": "nope"}))
        with pytest.raises(dg.Stop):
            stopped(b"jpeg", PLACE, 12)


# ───────────── signing in ─────────────

def test_signs_in_with_supabase_and_never_repeats_the_password():
    seen = []

    def handler(r):
        seen.append(r)
        body = json.loads(r.content)
        if body["password"] == "right":
            return httpx.Response(200, json={"access_token": "tok-123"})
        return httpx.Response(400, json={"error": "invalid_grant", "error_description": "Invalid login credentials"})

    t = httpx.MockTransport(handler)
    assert dg.sign_in("https://x.supabase.co", "anon", "me@example.com", "right", transport=t) == "tok-123"
    r = seen[0]
    assert r.url.path == "/auth/v1/token" and r.url.params["grant_type"] == "password" and r.headers["apikey"] == "anon"
    with pytest.raises(dg.Stop) as err:
        dg.sign_in("https://x.supabase.co", "anon", "me@example.com", "wrong-pass", transport=t)
    assert "wrong-pass" not in str(err.value) and "Invalid login credentials" in str(err.value)


# ───────────── the whole run ─────────────

def test_config_comes_from_env_first_then_the_web_env_file(tmp_path):
    f = tmp_path / ".env.local"
    f.write_text("# comment\nVITE_SUPABASE_URL=https://file.supabase.co\nVITE_SUPABASE_ANON_KEY=file-anon\n"
                 "VITE_API_URL=https://file-api/\n")
    cfg = dg.read_config({"VITE_API_URL": "https://env-api"}, f)
    assert cfg == {"supabase_url": "https://file.supabase.co", "anon_key": "file-anon", "api_url": "https://env-api"}
    assert dg.read_config({}, tmp_path / "missing") is None


def test_main_signs_in_records_every_answer_and_prints_no_secret(tmp_path, capsys):
    path = demo(tmp_path)
    env_file = tmp_path / ".env.local"
    env_file.write_text("VITE_SUPABASE_URL=https://x.supabase.co\nVITE_SUPABASE_ANON_KEY=anon-key\nVITE_API_URL=https://api.test\n")

    def handler(r):
        if r.url.host == "x.supabase.co":
            return httpx.Response(200, json={"access_token": "secret-token"})
        return httpx.Response(200, json={"ai": LEAF, "ai_model": "gemini-3.5-flash-lite"})

    code = dg.main(["--replay-dir", str(path), "--env-file", str(env_file)], env={},
                   ask_email=lambda prompt: "me@example.com", ask_password=lambda prompt: "hunter2",
                   transport=httpx.MockTransport(handler), sleep=lambda s: None, now=lambda: TODAY)
    out = capsys.readouterr()
    assert code == 0
    assert all(item["ai_model"] == "gemini-3.5-flash-lite" for item in on_disk(path))
    for secret in ("hunter2", "secret-token", "anon-key"):
        assert secret not in out.out + out.err


def test_main_without_config_says_what_is_missing(tmp_path, capsys):
    code = dg.main(["--replay-dir", str(demo(tmp_path)), "--env-file", str(tmp_path / "missing")], env={},
                   ask_email=lambda p: pytest.fail("asked for an email"), ask_password=lambda p: pytest.fail("asked"))
    assert code == 2 and "VITE_SUPABASE_URL" in capsys.readouterr().err
