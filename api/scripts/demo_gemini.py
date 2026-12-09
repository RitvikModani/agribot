"""Record Gemini's real answers for the website's demo photos, once.

The demo (the site's replay mode) plays recorded leaf photos listed in web/public/replay/replay.json and
season/season.json. This asks the live API's POST /v1/diagnose about each one (the same Gemini, prompt and model as a
rover photo, and the server saves nothing) and writes the answer beside the photo: "ai", "ai_model", "ai_at",
"ai_place". The tomato model's answer stays too. Resumable: photos already answered are skipped, and every answer is
saved as it arrives, so a stop or Ctrl+C loses nothing.

Run from api/ with the API's venv. It takes about 25 minutes (the server's pace is 6 a minute):
    python scripts/demo_gemini.py
It asks for your AgriBot email and password in this window, signs in once, and keeps neither.
The Supabase address, the anon key (public by design) and the API address come from web/.env.local.
"""
from __future__ import annotations

import argparse
import getpass
import json
import os
import pathlib
import sys
import time
from datetime import datetime, timezone
from typing import Callable, Mapping

import httpx

API_DIR = pathlib.Path(__file__).resolve().parents[1]
REPO = API_DIR.parent
REPLAY_DIR = REPO / "web" / "public" / "replay"
ENV_FILE = REPO / "web" / ".env.local"
FILES = ("replay.json", "season/season.json")
PLACE = "Telangana, India"  # where the demo field is meant to be
GIVE_UP_AFTER = 3  # misses in a row: Gemini or the API is down
CONFIG = {"supabase_url": "VITE_SUPABASE_URL", "anon_key": "VITE_SUPABASE_ANON_KEY", "api_url": "VITE_API_URL"}

Ask = Callable[[bytes, str, int], "tuple[dict, str]"]


class Stop(Exception):
    """The whole run stops (signed out, the day's limit, the API refusing). Run it again to carry on."""


class Failed(Exception):
    """This photo got no answer; the next run asks again."""


# ───────────── the demo files ─────────────

def load(replay_dir: pathlib.Path) -> dict[str, list[dict]]:
    return {name: json.loads((replay_dir / name).read_text(encoding="utf-8")) for name in FILES}


def save(replay_dir: pathlib.Path, docs: dict[str, list[dict]], name: str) -> None:
    """Same layout as the files were written with (indent 1, ASCII escapes), via a temp file so a stop can't truncate."""
    target = replay_dir / name
    tmp = target.with_name(target.name + ".tmp")
    tmp.write_text(json.dumps(docs[name], indent=1), encoding="utf-8")
    tmp.replace(target)


def todo(docs: dict[str, list[dict]]) -> list[tuple[str, dict]]:
    return [(name, item) for name in FILES for item in docs[name] if not item.get("ai")]


def describe(ai: dict) -> str:
    if not ai.get("plant_present"):
        return "no plant"
    worst = (ai.get("findings") or [{}])[0].get("problem")
    return f"{ai.get('common_name') or 'plant'}, {ai.get('health')}" + (f": {worst}" if worst else "")


def fill(docs: dict[str, list[dict]], replay_dir: pathlib.Path, ask: Ask, place: str, today: datetime,
         save_doc: Callable[[str], None], log: Callable[[str], None] = print) -> tuple[int, int, str | None]:
    """Asks about every photo without an answer. Returns (answered, missed, why it stopped early or None)."""
    pending = todo(docs)
    answered = missed = streak = 0
    for i, (name, item) in enumerate(pending, 1):
        jpeg = (replay_dir / item["file"]).read_bytes()
        try:
            ai, model = ask(jpeg, place, today.month)
        except Stop as exc:
            return answered, missed, str(exc)
        except Failed as exc:
            missed += 1
            streak += 1
            log(f"[{i}/{len(pending)}] {item['file']}: no answer ({exc})")
            if streak >= GIVE_UP_AFTER:
                return answered, missed, str(exc)
            continue
        streak = 0
        item.update(ai=ai, ai_model=model, ai_at=today.date().isoformat(), ai_place=place)
        save_doc(name)
        answered += 1
        log(f"[{i}/{len(pending)}] {item['file']}: {describe(ai)}")
    return answered, missed, None


# ───────────── the API and sign-in ─────────────

def _detail(r: httpx.Response) -> str:
    try:
        body = r.json()
    except ValueError:
        return r.text[:200] or f"HTTP {r.status_code}"
    if isinstance(body, dict):
        for key in ("detail", "error_description", "msg", "message", "error"):
            if body.get(key):
                return str(body[key])[:200]
    return f"HTTP {r.status_code}"


class ApiDiagnoser:
    """POST /v1/diagnose as the signed-in user: Gemini's answer about one photo, saved nowhere on the server."""

    def __init__(self, api_url: str, token: str, transport: httpx.BaseTransport | None = None,
                 sleep: Callable[[float], None] = time.sleep, max_waits: int = 6, timeout: float = 90.0) -> None:
        # 90 s: the free Render instance can take most of a minute to wake up for the first photo.
        self._http = httpx.Client(base_url=api_url.rstrip("/"), transport=transport, timeout=timeout,
                                  headers={"Authorization": f"Bearer {token}"})
        self._sleep = sleep
        self._max_waits = max_waits

    def __call__(self, jpeg: bytes, place: str, month: int) -> tuple[dict, str]:
        for waits in range(self._max_waits + 1):
            try:
                r = self._http.post("/v1/diagnose", content=jpeg, params={"place": place, "month": str(month)},
                                    headers={"Content-Type": "image/jpeg"})
            except httpx.HTTPError as exc:
                raise Failed(f"couldn't reach the API ({type(exc).__name__})") from exc
            if r.status_code == 429:
                if waits < self._max_waits:
                    self._sleep(float(r.headers.get("Retry-After", "10")))
                    continue
                raise Stop("Gemini's limit is used up for now (it resets each day): run this again later to carry on")
            if r.status_code == 401:
                raise Stop("signed out (a sign-in lasts an hour): run this again to carry on")
            if r.status_code == 502:
                raise Failed(_detail(r))
            if r.status_code >= 400:
                raise Stop(f"the API refused (HTTP {r.status_code}): {_detail(r)}")
            body = r.json()
            return body["ai"], body["ai_model"]
        raise Stop("Gemini's limit is used up for now")  # not reached: the loop returns or raises


def sign_in(supabase_url: str, anon_key: str, email: str, password: str,
            transport: httpx.BaseTransport | None = None) -> str:
    """Supabase's password sign-in, as the website does it. Returns the access token (it lasts an hour)."""
    with httpx.Client(base_url=supabase_url.rstrip("/"), transport=transport, timeout=30.0) as http:
        try:
            r = http.post("/auth/v1/token", params={"grant_type": "password"}, headers={"apikey": anon_key},
                          json={"email": email, "password": password})
        except httpx.HTTPError as exc:
            raise Stop(f"couldn't reach Supabase to sign in ({type(exc).__name__})") from exc
    if r.status_code >= 400:
        raise Stop(f"sign-in refused: {_detail(r)}")
    return r.json()["access_token"]


def read_config(env: Mapping[str, str], env_file: pathlib.Path) -> dict[str, str] | None:
    """The three public settings the website itself is built with: the environment first, then web/.env.local."""
    from_file: dict[str, str] = {}
    if env_file.is_file():
        for line in env_file.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                key, value = line.split("=", 1)
                from_file[key.strip()] = value.strip().strip("'\"")
    config = {}
    for key, name in CONFIG.items():
        value = (env.get(name) or from_file.get(name) or "").strip()
        if not value:
            return None
        config[key] = value if key == "anon_key" else value.rstrip("/")
    return config


def minutes_for(n: int) -> int:
    """6 straight away, then one every 10 s, each a few seconds of Gemini."""
    return max(1, round((max(0, n - 6) * 10 + n * 3) / 60))


def main(argv: list[str] | None = None, env: Mapping[str, str] | None = None,
         ask_email: Callable[[str], str] = input, ask_password: Callable[[str], str] = getpass.getpass,
         transport: httpx.BaseTransport | None = None, sleep: Callable[[float], None] = time.sleep,
         now: Callable[[], datetime] = lambda: datetime.now(timezone.utc)) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--replay-dir", type=pathlib.Path, default=REPLAY_DIR)
    parser.add_argument("--env-file", type=pathlib.Path, default=ENV_FILE)
    parser.add_argument("--place", default=PLACE, help=f"where Gemini is told the photos were taken ({PLACE})")
    args = parser.parse_args(argv)

    config = read_config(os.environ if env is None else env, args.env_file)
    if config is None:
        print("Missing settings: VITE_SUPABASE_URL, VITE_SUPABASE_ANON_KEY and VITE_API_URL "
              "go in web/.env.local (or the environment).", file=sys.stderr)
        return 2
    docs = load(args.replay_dir)
    n = len(todo(docs))
    if not n:
        print("Every demo photo already has Gemini's answer.")
        return 0
    print(f"{n} demo photos to ask Gemini about: about {minutes_for(n)} min at the server's pace (6 a minute).")
    email = ask_email("AgriBot email: ").strip()
    try:
        token = sign_in(config["supabase_url"], config["anon_key"], email, ask_password("Password (not shown, not saved): "),
                        transport=transport)
    except Stop as exc:
        print(f"Stopped: {exc}", file=sys.stderr)
        return 1
    print("Signed in. Asking Gemini...")
    ask = ApiDiagnoser(config["api_url"], token, transport=transport, sleep=sleep)
    answered, missed, stopped = fill(docs, args.replay_dir, ask, args.place, now(),
                                     lambda name: save(args.replay_dir, docs, name))
    left = len(todo(docs))
    print(f"Done: {answered} answered, {missed} missed, {left} still without Gemini's answer.")
    if stopped:
        print(f"Stopped early: {stopped}", file=sys.stderr)
    return 0 if left == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
