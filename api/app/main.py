"""AgriBot inference API.

Run on the Space:   uvicorn app.main:build_app --factory --host 0.0.0.0 --port 7860
Run locally (no Supabase):  set AGRIBOT_STORE=memory and AGRIBOT_DEV_TOKEN=agb_<43 chars>
"""
from __future__ import annotations

import dataclasses
import ipaddress
import logging
import os
import time
import uuid
from concurrent.futures import Future, ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from typing import Callable, Literal

from fastapi import BackgroundTasks, Depends, FastAPI, Header, HTTPException, Query, Request, Response
from fastapi.concurrency import run_in_threadpool
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from .auth import DeviceAuth
from .config import Settings
from .fieldmap import plantvillage as pv
from .fieldmap import repo
from .fieldmap.build import build_session_map, gemini_names_another_crop, observe, publish
from .fieldmap.repo import FieldStore, ResolutionRow, RowEnd, ScanSession, Season
from .fieldmap.storage import MapStorage
from .inference import Classifier, CropRouter, OnnxClassifier
from .photos import PhotoSweeper, photo_path
from .preprocess import InvalidImage, decode, decode_small, leaf_fraction, to_tensor
from .ratelimit import RateLimiter
from .climate import ClimateError, ClimateSource, OpenMeteoClimate
from .diagnosis import DiagnosisError, DiagnosisWriter, GeminiDiagnosis, as_guess
from .guides import GeminiGuides, GuideError, GuideWriter, check_place, normalize_plant
from .fieldmap.unsure import UnsureRules
from .safety import capture_verdict, gemini_only_guesses
from .shops import GeminiShops, ShopFinder, ShopsError, disease_of
from .store import CaptureRow, Device, MemoryStore, Store, StoreError
from .user_auth import SupabaseUserAuth, UserAuth

SHOP_CACHE_TTL = timedelta(hours=24)


class ShopRequest(BaseModel):
    label: str
    lat: float = Field(ge=-90, le=90)
    lon: float = Field(ge=-180, le=180)


class GuideRequest(BaseModel):
    plant: str
    place: str
    lat: float = Field(ge=-90, le=90)
    lon: float = Field(ge=-180, le=180)


GUIDE_CACHE_TTL = timedelta(days=30)


class FieldRequest(BaseModel):
    id: str | None = None  # set to change an existing field
    name: str = Field(min_length=1, max_length=40)
    length_m: float  # along the crop rows
    width_m: float  # across them
    cell_m: float = 2.0
    rotation_deg: float = Field(0.0, ge=0, lt=360)  # compass bearing of the rows
    origin_lat: float | None = Field(None, ge=-90, le=90)  # the corner where the first row starts
    origin_lng: float | None = Field(None, ge=-180, le=180)
    row_spacing_m: float = Field(1.0, gt=0, le=20)


class SeasonRequest(BaseModel):
    crop: str  # PlantVillage crop key, e.g. "Tomato"


class SessionStartRequest(BaseModel):
    season_id: str
    device_id: str


class RowEndRequest(BaseModel):
    row_end: int | None = Field(None, ge=0)  # which row end (0 = end of the first row); empty = the next one


class ResolveRequest(BaseModel):
    session_id: str
    row: int = Field(ge=0)
    col: int = Field(ge=0)
    status: Literal["healthy", "diseased"]
    label: str | None = None  # the PlantVillage disease, when diseased


def valid_id(value: str) -> str | None:
    try:
        return str(uuid.UUID(value))
    except (ValueError, TypeError, AttributeError):
        return None

log = logging.getLogger("agribot")


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


_HOTSPOT_NETS = tuple(ipaddress.ip_network(n) for n in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16"))


def hotspot_address(value: str | None) -> str | None:
    """The camera's address on the phone hotspot, if it's a plain private IPv4 (anything else is dropped)."""
    try:
        ip = ipaddress.IPv4Address((value or "").strip())
    except ValueError:
        return None
    return str(ip) if any(ip in net for net in _HOTSPOT_NETS) else None


MAX_CAPTURE_AGE = timedelta(hours=24)


def capture_age(header: str | None) -> timedelta:
    """X-Capture-Age-Ms: milliseconds between taking the photo and sending it. The rover has no clock of its own,
    so a backlog it queued while offline says how old each frame is, and the map places it where it was taken."""
    if header is None:
        return timedelta(0)
    # ASCII digits only: str.isdigit() also accepts "²", which int() then refuses with a 500.
    if not (header.isascii() and header.isdigit()) or int(header) > MAX_CAPTURE_AGE.total_seconds() * 1000:
        raise HTTPException(422, "X-Capture-Age-Ms must be 0 to 86400000")
    return timedelta(milliseconds=int(header))


def iso(ts: datetime | None) -> str | None:
    return ts.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ") if ts else None


def capture_view(row: CaptureRow) -> dict:
    return {"id": row.id, "label": row.label, "confidence": row.confidence, "verdict": row.verdict,
            "leaf_fraction": row.leaf_fraction, "top3": row.top3, "ai_status": row.ai_status}


def map_rules(settings: Settings) -> UnsureRules:
    """The field map follows the same gates as single captures: which diseases it may name, where it may say healthy."""
    return dataclasses.replace(settings.unsure_rules, named_crops=settings.disease_naming_crops,
                               no_healthy_crops=settings.no_healthy_crops)


def build_classifier(settings: Settings) -> Classifier:
    """The general model, plus one specialist per crop_models entry (loaded once even if it serves several crops)."""
    general = OnnxClassifier(settings.model_path)
    if not settings.crop_models:
        return general
    specialists: dict[str, tuple[Classifier, str]] = {}
    for path, version, crops in settings.crop_models:
        model = OnnxClassifier(path)
        specialists.update({crop: (model, version) for crop in crops})
    return CropRouter(general, settings.model_version, specialists)


def create_app(store: Store, classifier: Classifier, settings: Settings,
               clock: Callable[[], datetime] = utcnow, shops: ShopFinder | None = None,
               user_auth: UserAuth | None = None, guides: GuideWriter | None = None,
               climate: ClimateSource | None = None, diagnosis: DiagnosisWriter | None = None,
               fields: FieldStore | None = None, maps: MapStorage | None = None) -> FastAPI:
    app = FastAPI(title="AgriBot API", docs_url=None, redoc_url=None, openapi_url=None)
    rules = map_rules(settings)

    @app.exception_handler(StoreError)
    async def store_down(request: Request, exc: StoreError) -> JSONResponse:
        log.warning("%s %s: %s", request.method, request.url.path, exc)
        return JSONResponse({"detail": "store unavailable, try again"}, status_code=503)
    # Browsers calling from the dashboard (Wake API, shops) need CORS; the camera doesn't care.
    app.add_middleware(CORSMiddleware, allow_origins=list(settings.allowed_origins),
                       allow_methods=["GET", "POST"], allow_headers=["Authorization", "Content-Type"])
    auth = DeviceAuth(store, clock)
    limiter = RateLimiter()
    shop_limiter = RateLimiter(per_second=10 / 60, burst=10, daily=500)
    shop_cache: dict[tuple[str, float, float], tuple[datetime, str, list[dict]]] = {}
    guide_limiter = RateLimiter(per_second=10 / 60, burst=10, daily=300)
    guide_cache: dict[tuple[str, float, float], tuple[datetime, dict]] = {}
    ai_limiter = RateLimiter(per_second=6 / 60, burst=6, daily=settings.ai_daily_limit)
    # Each store call is a ~300 ms round trip (Render Oregon -> Supabase Mumbai): run independent ones together.
    io_pool = ThreadPoolExecutor(max_workers=4, thread_name_prefix="store")
    # Gemini calls take seconds: their own pool keeps them from queueing behind (or blocking) the store calls.
    ai_pool = ThreadPoolExecutor(max_workers=3, thread_name_prefix="gemini")
    # Rover photos are deleted PHOTO_KEEP_DAYS after they're taken; the diagnosis on the row stays.
    photos = PhotoSweeper(store, settings.photo_keep_days, settings.photo_expiry_from)

    def sweep_soon(background: BackgroundTasks, now: datetime) -> None:
        """After the reply, at most once an hour: the rover's requests are what keep the clean-up going."""
        if photos.due(now):
            background.add_task(photos.maybe, now)

    def signed_in_user(authorization: str | None) -> str:
        token = authorization[7:].strip() if authorization and authorization.startswith("Bearer ") else ""
        user = user_auth.user_id(token) if (user_auth and token) else None
        if user is None:
            raise HTTPException(401, "sign in first")
        return user

    def current_user(authorization: str | None = Header(default=None)) -> str:
        """As a dependency, so a missing sign-in is a 401 before the body is even checked."""
        return signed_in_user(authorization)
    last_touch: dict[str, datetime] = {}

    @app.middleware("http")
    async def access_log(request: Request, call_next):
        started = time.perf_counter()
        response = await call_next(request)
        device = getattr(request.state, "device_id", "-")
        log.info("%s %s %s device=%s %.0fms", request.method, request.url.path, response.status_code,
                 device, (time.perf_counter() - started) * 1000)
        return response

    def require_device(request: Request, x_device_token: str | None = Header(default=None)) -> Device:
        device = auth.resolve(x_device_token)
        if device is None:
            raise HTTPException(401, "unknown device token")
        request.state.device_id = device.id
        if device.revoked:
            raise HTTPException(403, "device revoked")
        return device

    @app.get("/healthz")
    def healthz() -> dict:
        return {"ok": True, "model_version": settings.model_version}

    @app.post("/v1/photos/sweep")
    def sweep_photos() -> dict:
        """For the daily job, so photos still go on time when the rover is off. No sign-in: it only ever deletes
        what has already expired, and at most once an hour however often it's called."""
        return {"deleted": photos.maybe(clock())}

    def touch(device_id: str, now: datetime, local_ip: str | None) -> None:
        try:
            store.touch_last_seen(device_id, now, local_ip)
        except StoreError as exc:  # presence is best-effort; never fail the poll for it
            log.warning("last_seen write failed: %s", exc)

    @app.get("/v1/device/state")
    def device_state(background: BackgroundTasks, device: Device = Depends(require_device),
                     x_local_ip: str | None = Header(default=None)) -> dict:
        now = clock()
        try:
            state = store.get_state(device.id)
        except StoreError as exc:
            log.warning("state read failed: %s", exc)
            raise HTTPException(503, "store unavailable") from exc
        previous = last_touch.get(device.id)
        if previous is None or (now - previous).total_seconds() >= 5:
            last_touch[device.id] = now
            # After the reply: the poll doesn't wait for it. The hotspot address lets the dashboard link the live video.
            background.add_task(touch, device.id, now, hotspot_address(x_local_ip))
        sweep_soon(background, now)
        return {"capture_requested_at": iso(state.capture_requested_at), "patrol_on": state.patrol_on,
                "patrol_interval_s": state.patrol_interval_s, "cam_exposure": state.cam_exposure,
                "cam_hmirror": state.cam_hmirror, "cam_vflip": state.cam_vflip, "server_time": iso(now)}

    def ask_gemini(owner: str, body: bytes) -> tuple[str, dict, float]:
        """The diagnosis itself. Runs in ai_pool from the moment the photo decodes, alongside the upload and insert."""
        started = time.perf_counter()
        try:
            place = store.get_place(owner) or "India"
        except StoreError:
            place = "India"
        try:
            ai, status = diagnosis.diagnose(body, place, clock().month), "done"
        except DiagnosisError as exc:
            ai, status = {"reason": str(exc)}, "failed"
        return status, ai, (time.perf_counter() - started) * 1000

    def read_session(session_read):
        try:
            return session_read.result()
        except StoreError as exc:  # the map is best-effort; the capture itself still counts
            log.warning("scan session read failed: %s", exc)
            return None

    def analyse(device: Device, capture_id: str, trigger: str, body: bytes,
                age: timedelta = timedelta(0)) -> tuple[CaptureRow, Future | None, str | None]:
        """The photo is kept for PHOTO_KEEP_DAYS (the Field Log shows it), then deleted; what was learned stays.
        `age`: how long before the upload the rover took it (a backlog sent after losing signal)."""
        started = time.perf_counter()
        # Reject a bad image before anything is written. The JPEG decodes at reduced scale (VGA -> 320 x 240):
        # everything below works at 224-320 px, and decoding every pixel was most of the request's CPU.
        img = decode_small(body, settings.min_side)
        # Gemini makes the diagnosis, so it starts first: it doesn't wait for the upload, the insert and the reply.
        # The tomato model below still runs (~200 ms) as the instant backup for when Gemini is busy, down or limited.
        ai_job = (ai_pool.submit(ask_gemini, device.owner, body)
                  if diagnosis is not None and ai_limiter.allow(device.id, clock()) else None)
        path = photo_path(device.owner, device.id, capture_id)
        # The upload (upsert) and the state and scan-session reads don't depend on the model, so they run while it does.
        upload = io_pool.submit(store.put_image, path, body)
        state_read = io_pool.submit(store.get_state, device.id)
        session_read = io_pool.submit(fields.open_session, device.id) if fields is not None else None
        route = getattr(classifier, "route", None)
        active = None
        if session_read is not None and route is not None:
            # With several models the season's crop picks one, so the session must be known before the model runs.
            active = read_session(session_read)
        if route is not None:
            ranked, model_version = route(to_tensor(img), active.season.crop if active is not None else None)
        else:
            ranked, model_version = classifier.predict(to_tensor(img)), settings.model_version
        label, confidence = ranked[0]
        leaf = leaf_fraction(img)
        model_ms = (time.perf_counter() - started) * 1000
        state = state_read.result()
        if session_read is not None and route is None:
            active = read_session(session_read)
        # What the farmer may be told (app/safety.py): unsure unless the crop, the margin and the crop's proven
        # record all allow a name. In a scan the season's crop decides which diseases count.
        judged = capture_verdict(ranked, leaf, settings, active.season.crop if active is not None else None)
        label, confidence, verdict = judged.label, judged.confidence, judged.verdict
        observation = (observe(active, capture_id, clock() - age, img, ranked, rules, no_leaf=verdict == "no_leaf")
                       if active is not None else None)
        upload.result()  # the row must not point at a photo that isn't there yet
        ai_status = "pending" if ai_job is not None else "skipped"
        row = CaptureRow(id=capture_id, device_id=device.id, owner=device.owner, image_path=path,
                         label=label, confidence=round(confidence, 4), verdict=verdict,
                         leaf_fraction=round(leaf, 4),
                         top3=[{"label": k, "confidence": round(p, 4)} for k, p in ranked[:3]],
                         model_version=model_version, plant_tag=state.plant_tag, ai_status=ai_status)
        writes = [io_pool.submit(store.insert_capture, row)]
        if trigger == "manual":
            writes.append(io_pool.submit(store.clear_capture_request, device.id))
        obs_write = io_pool.submit(fields.insert_observation, observation) if observation is not None else None
        for write in writes:
            write.result()
        if obs_write is not None:
            try:
                obs_write.result()
            except StoreError as exc:
                log.warning("observation for %s not saved: %s", capture_id, exc)
        log.info("capture %s model %.0fms total %.0fms", capture_id, model_ms, (time.perf_counter() - started) * 1000)
        # Gemini may turn a frame into "wrong crop", but not one already flagged for a person as a possible disease:
        # that flag counts towards a pin, and a guess must never take a pin away.
        gemini_may_mark = observation is not None and observation.reason != "crop_not_validated"
        return row, ai_job, (active.season.crop if gemini_may_mark else None)

    def run_diagnosis(row: CaptureRow, ai_job: Future, crop: str | None = None) -> None:
        """After the reply (so after the insert): save Gemini's answer on the row; the dashboard hears the UPDATE.
        In a scan, a Gemini that names another plant than the season's crop turns that frame unsure (wrong crop)."""
        status, ai, gemini_ms = ai_job.result()
        if status == "done" and gemini_only_guesses(row.label, row.verdict, settings):
            ai = as_guess(ai)
        try:
            store.set_diagnosis(row.id, status, ai, settings.gemini_model)
            log.info("diagnosis %s %s in %.0fms", row.id, status, gemini_ms)
        except StoreError as exc:
            log.warning("diagnosis %s not saved: %s", row.id, exc)
        if crop is None or fields is None or status != "done" or not gemini_names_another_crop(ai, crop):
            return
        try:
            session_id = fields.mark_wrong_crop(row.id)
            session = fields.get_session(session_id) if session_id else None
            if session is not None and session.finished_at is not None and maps is not None:
                publish(fields, maps, session, rules, clock())  # the scan already ended: redo its map
        except StoreError as exc:
            log.warning("wrong-crop mark for %s not saved: %s", row.id, exc)

    async def jpeg_body(request: Request) -> bytes:
        """An uploaded photo: image/jpeg, at most max_upload_bytes."""
        content_type = request.headers.get("content-type", "").split(";")[0].strip().lower()
        if content_type != "image/jpeg":
            raise HTTPException(415, "send image/jpeg")
        declared = request.headers.get("content-length")
        if declared and declared.isdigit() and int(declared) > settings.max_upload_bytes:
            raise HTTPException(413, "image larger than 2 MB")
        body = await request.body()
        if len(body) > settings.max_upload_bytes:
            raise HTTPException(413, "image larger than 2 MB")
        return body

    def gemini() -> DiagnosisWriter:
        if diagnosis is None:
            raise HTTPException(503, "Gemini isn't set up on this server (GEMINI_API_KEY missing)")
        return diagnosis

    def gemini_pace(user: str) -> None:
        """A person's asks share Gemini's pace with the rover's: 6 a minute, AI_DAILY_LIMIT a day."""
        if not ai_limiter.allow(user, clock()):
            raise HTTPException(429, "Gemini's pace is 6 a minute: try again in a few seconds", headers={"Retry-After": "10"})

    @app.post("/v1/captures/{capture_id}/gemini")
    def ask_gemini_again(capture_id: str, user: str = Depends(current_user)) -> dict:
        """The Field Log's "Ask Gemini": Gemini reads a stored photo it never answered (taken before it was on, or
        when it was busy, down or limited) and its answer goes on the row. The tomato model's result stays too."""
        writer = gemini()
        cid = valid_id(capture_id)
        try:
            row = store.get_capture(cid) if cid else None
            if row is None or row.owner != user:
                raise HTTPException(404, "no such capture")
            if row.ai_status == "done":
                raise HTTPException(409, "Gemini already answered this one")
            photo = store.get_image(row.image_path) if row.image_path else None
            if photo is None:
                raise HTTPException(410, f"the photo is gone: photos are deleted {settings.photo_keep_days} days "
                                         "after they're taken")
            gemini_pace(user)
            place = store.get_place(user) or "India"
            taken = store.capture_taken_at(row.id) or clock()
        except StoreError as exc:
            log.warning("ask gemini %s: %s", capture_id, exc)
            raise HTTPException(503, "store unavailable, try again") from exc
        try:
            ai = writer.diagnose(photo, place, taken.month)
        except DiagnosisError as exc:
            raise HTTPException(502, str(exc)) from exc
        if gemini_only_guesses(row.label, row.verdict, settings):
            ai = as_guess(ai)
        try:
            store.set_diagnosis(row.id, "done", ai, settings.gemini_model)
        except StoreError as exc:
            log.warning("ask gemini %s: answer not saved: %s", row.id, exc)
            raise HTTPException(503, "Gemini answered but it couldn't be saved: try again") from exc
        log.info("ask gemini %s done", row.id)
        return {"id": row.id, "ai_status": "done", "ai": ai, "ai_model": settings.gemini_model}

    @app.post("/v1/diagnose")
    async def diagnose_photo(request: Request, user: str = Depends(current_user),
                             place: str | None = Query(default=None, min_length=1, max_length=80),
                             month: int | None = Query(default=None, ge=1, le=12)) -> dict:
        """Gemini's answer about one photo, saved nowhere: how the demo's recorded photos get Gemini's real answers
        (api/scripts/demo_gemini.py). Same prompt, model and pace as a rover photo."""
        writer = gemini()
        body = await jpeg_body(request)
        try:
            await run_in_threadpool(decode, body, settings.min_side)
        except InvalidImage as exc:
            raise HTTPException(422, str(exc)) from exc
        gemini_pace(user)
        where = place.strip() if place else None
        if not where:
            try:
                where = await run_in_threadpool(store.get_place, user) or "India"
            except StoreError:
                where = "India"
        try:
            ai = await run_in_threadpool(writer.diagnose, body, where, month or clock().month)
        except DiagnosisError as exc:
            raise HTTPException(502, str(exc)) from exc
        return {"ai": ai, "ai_model": settings.gemini_model}

    @app.post("/v1/captures", status_code=201)
    async def create_capture(request: Request, response: Response, background: BackgroundTasks,
                             device: Device = Depends(require_device),
                             x_capture_id: str | None = Header(default=None),
                             x_trigger: str = Header(default="manual"),
                             x_capture_age_ms: str | None = Header(default=None)) -> dict:
        body = await jpeg_body(request)
        try:
            capture_id = str(uuid.UUID(x_capture_id or ""))
        except ValueError as exc:
            raise HTTPException(422, "X-Capture-Id must be a UUID") from exc
        trigger = x_trigger.lower()
        if trigger not in ("manual", "patrol"):
            raise HTTPException(422, "X-Trigger must be manual or patrol")
        age = capture_age(x_capture_age_ms)
        if not limiter.allow(device.id, clock()):
            raise HTTPException(429, "slow down")
        try:
            existing = await run_in_threadpool(store.get_capture, capture_id)
            if existing is not None:
                if existing.device_id != device.id:
                    raise HTTPException(409, "capture id belongs to another device")
                response.status_code = 200
                return capture_view(existing)
            row, ai_job, crop = await run_in_threadpool(analyse, device, capture_id, trigger, body, age)
        except InvalidImage as exc:
            raise HTTPException(422, str(exc)) from exc
        except StoreError as exc:
            log.warning("capture %s failed: %s", capture_id, exc)
            raise HTTPException(503, "store unavailable, retry with the same X-Capture-Id") from exc
        if ai_job is not None:
            background.add_task(run_diagnosis, row, ai_job, crop)
        sweep_soon(background, clock())
        return capture_view(row)

    # ───────────────────────── field map: fields, crop seasons, scan sessions, pins ─────────────────────────

    def field_maps() -> tuple[FieldStore, MapStorage]:
        if fields is None or maps is None:
            raise HTTPException(503, "field maps aren't set up on this server")
        return fields, maps

    def own_field(user: str, field_id: str) -> repo.Field:
        fid = valid_id(field_id)
        f = field_maps()[0].get_field(fid) if fid else None
        if f is None or f.owner != user:
            raise HTTPException(404, "no such field")
        return f

    def own_season(user: str, season_id: str) -> Season:
        sid = valid_id(season_id)
        s = field_maps()[0].get_season(sid) if sid else None
        if s is None or s.owner != user:
            raise HTTPException(404, "no such season")
        return s

    def own_session(user: str, session_id: str) -> ScanSession:
        sid = valid_id(session_id)
        s = field_maps()[0].get_session(sid) if sid else None
        if s is None or s.owner != user:
            raise HTTPException(404, "no such scan session")
        return s

    def session_view(s: ScanSession) -> dict:
        return {"id": s.id, "seq": s.seq, "finished_at": iso(s.finished_at), "map_path": s.map_path,
                "map_version": s.map_version, "bytes": s.map_bytes, "cells_scanned": s.cells_scanned,
                "unsure": s.unsure_count}

    @app.post("/v1/fields", status_code=201)
    def save_field(req: FieldRequest, user: str = Depends(current_user)) -> dict:
        """Create a field, or change one: size, rotation, anchor corner, cell size (default 2 m x 2 m)."""
        store_, _ = field_maps()
        field_id = own_field(user, req.id).id if req.id else str(uuid.uuid4())
        f = repo.Field(id=field_id, owner=user, name=req.name.strip() or "Field", length_m=req.length_m,
                       width_m=req.width_m, cell_m=req.cell_m, rotation_deg=req.rotation_deg,
                       origin_lat=req.origin_lat, origin_lng=req.origin_lng, row_spacing_m=req.row_spacing_m)
        try:
            g = f.geometry()
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        store_.upsert_field(f)
        return {"id": f.id, "rows": g.rows, "cols": g.cols}

    @app.post("/v1/fields/{field_id}/seasons", status_code=201)
    def start_season(field_id: str, req: SeasonRequest, user: str = Depends(current_user)) -> dict:
        """A new crop on this field. The current season ends and becomes a read-only archive."""
        store_, _ = field_maps()
        f = own_field(user, field_id)
        if req.crop not in pv.CROPS:
            raise HTTPException(422, f"crop must be one of the PlantVillage crops: {', '.join(pv.CROPS)}")
        now = clock()
        archived = []
        for old in store_.active_seasons(f.id):
            store_.end_season(old.id, now)
            archived.append(old.id)
        season = Season(id=str(uuid.uuid4()), owner=user, field_id=f.id, crop=req.crop, started_at=now)
        store_.insert_season(season)
        return {"id": season.id, "crop": season.crop, "archived": archived}

    @app.post("/v1/sessions/start", status_code=201)
    def start_session(req: SessionStartRequest, user: str = Depends(current_user)) -> dict:
        """The rover starts covering the field. Its open scan (if any) is finished and mapped first."""
        store_, maps_ = field_maps()
        season = own_season(user, req.season_id)
        did = valid_id(req.device_id)
        device = store.get_device(did) if did else None
        if device is None or device.owner != user:
            raise HTTPException(404, "no such device")
        if device.revoked:
            raise HTTPException(409, "that device is revoked")
        if season.archived:
            raise HTTPException(409, "that season is over: past crops are read-only")
        now = clock()
        still_open = store_.open_session(device.id)
        if still_open is not None:
            publish(store_, maps_, still_open.session, rules, now)
        seq = len(store_.sessions_of_season(season.id))
        s = ScanSession(id=str(uuid.uuid4()), owner=user, field_id=season.field_id, season_id=season.id,
                        device_id=device.id, seq=seq, started_at=now, speed_mps=settings.rover_speed_mps)
        store_.insert_session(s)
        return {"id": s.id, "seq": seq, "speed_mps": s.speed_mps}

    @app.post("/v1/sessions/{session_id}/row-end")
    def row_end(session_id: str, req: RowEndRequest, user: str = Depends(current_user)) -> dict:
        """The rover is at a row end now: snaps the position estimate to that row end."""
        store_, _ = field_maps()
        s = own_session(user, session_id)
        if s.finished_at is not None:
            raise HTTPException(409, "that scan is finished")
        ends = (*s.row_ends, RowEnd(clock().timestamp(), req.row_end))
        store_.update_session(s.id, row_ends=ends)
        return {"row_ends": len(ends)}

    @app.post("/v1/sessions/{session_id}/finish")
    def finish_session(session_id: str, user: str = Depends(current_user)) -> dict:
        """Build this scan's map file and upload it."""
        store_, maps_ = field_maps()
        s = own_session(user, session_id)
        if s.finished_at is not None:
            raise HTTPException(409, "that scan is already finished")
        return session_view(publish(store_, maps_, s, rules, clock()))

    @app.post("/v1/pins/resolve")
    def resolve_pin(req: ResolveRequest, user: str = Depends(current_user)) -> dict:
        """A person looked at an unsure cell: healthy, or diseased with which disease. The cell and map follow."""
        store_, maps_ = field_maps()
        s = own_session(user, req.session_id)
        if s.finished_at is None:
            raise HTTPException(409, "finish the scan first: pins come from its map")
        season = store_.get_season(s.season_id)
        if season is None or season.archived:
            raise HTTPException(409, "that season is over: past crops are read-only")
        label = req.label if req.status == "diseased" else None
        if req.status == "diseased" and label not in pv.diseases_of(season.crop):
            raise HTTPException(422, f"name one of the {pv.crop_display(season.crop).lower()} diseases")
        now = clock()
        current = build_session_map(store_, s, rules, now)
        if not any((p.row, p.col) == (req.row, req.col) for p in current.pins):
            raise HTTPException(404, "no unsure pin in that cell")
        store_.insert_resolution(ResolutionRow(s.id, user, req.row, req.col, req.status, label, now.timestamp()))
        return session_view(publish(store_, maps_, s, rules, now))

    @app.post("/v1/shops")
    def find_shops(req: ShopRequest, authorization: str | None = Header(default=None)) -> dict:
        token = authorization[7:].strip() if authorization and authorization.startswith("Bearer ") else ""
        user = user_auth.user_id(token) if (user_auth and token) else None
        if user is None:
            raise HTTPException(401, "sign in to search for shops")
        try:
            disease_of(req.label)
        except ValueError:
            raise HTTPException(422, "label must be a disease") from None
        if shops is None:
            raise HTTPException(503, "in-app shop search isn't switched on (needs a billed Gemini key)")
        now = clock()
        key = (req.label, round(req.lat, 2), round(req.lon, 2))

        def view(summary: str, found: list[dict], cached: bool) -> dict:
            return {"shops": found, "summary": summary,
                    "area": f"{key[1]},{key[2]}", "cached": cached}

        hit = shop_cache.get(key)
        if hit and now - hit[0] < SHOP_CACHE_TTL:
            return view(hit[1], hit[2], True)
        if not shop_limiter.allow(user, now):
            raise HTTPException(429, "too many shop searches, try again in a minute")
        try:
            summary, found = shops.find(req.label, req.lat, req.lon)
        except ShopsError as exc:
            log.warning("shop search failed: %s", exc)
            raise HTTPException(502, "shop search failed, use the Google Maps link instead") from exc
        shop_cache[key] = (now, summary, found)
        return view(summary, found, False)

    @app.post("/v1/guide")
    def grow_guide(req: GuideRequest, authorization: str | None = Header(default=None)) -> dict:
        user = signed_in_user(authorization)
        try:
            plant = normalize_plant(req.plant)
            place = check_place(req.place)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        if guides is None or climate is None:
            raise HTTPException(503, "grow guides aren't set up (GEMINI_API_KEY missing)")
        now = clock()
        key = (plant, round(req.lat, 1), round(req.lon, 1))
        try:
            normals = climate.normals(req.lat, req.lon)
            hit = guide_cache.get(key)
            if hit and now - hit[0] < GUIDE_CACHE_TTL:
                return {"guide": hit[1], "climate": normals, "cached": True}
            if not guide_limiter.allow(user, now):
                raise HTTPException(429, "too many guide requests, try again in a minute")
            guide = guides.find(plant, place, normals)
        except (GuideError, ClimateError) as exc:
            log.warning("guide failed: %s", exc)
            # Both errors carry user-safe messages (status and reason, never keys), so say why.
            raise HTTPException(502, f"couldn't write a guide: {exc}") from exc
        guide_cache[key] = (now, guide)
        return {"guide": guide, "climate": normals, "cached": False}

    return app


def build_app() -> FastAPI:
    """Uvicorn factory: real model, Supabase store (or memory when AGRIBOT_STORE=memory)."""
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    settings = Settings.from_env()
    fields: FieldStore
    maps: MapStorage
    if os.environ.get("AGRIBOT_STORE") == "memory":
        from .fieldmap.repo import MemoryFieldStore
        from .fieldmap.storage import LocalMapStorage
        store: Store = MemoryStore()
        dev_token = os.environ.get("AGRIBOT_DEV_TOKEN")
        if dev_token:
            store.add_device(dev_token, owner="00000000-0000-0000-0000-000000000000", name="dev")
        fields, maps = MemoryFieldStore(), LocalMapStorage(settings.fieldmap_dir)
    else:
        from .fieldmap.storage import SupabaseMapStorage
        from .fieldmap.supabase_repo import SupabaseFieldStore
        from .supabase_store import SupabaseStore
        store = SupabaseStore(settings.supabase_url, settings.supabase_service_role_key)
        fields = SupabaseFieldStore(settings.supabase_url, settings.supabase_service_role_key)
        maps = SupabaseMapStorage(settings.supabase_url, settings.supabase_service_role_key)
    shops = GeminiShops(settings.gemini_api_key, settings.gemini_model) if settings.gemini_api_key and settings.maps_grounding else None
    user_auth = (SupabaseUserAuth(settings.supabase_url, settings.supabase_service_role_key)
                 if settings.supabase_url and settings.supabase_service_role_key else None)
    guides = GeminiGuides(settings.gemini_api_key, settings.gemini_model) if settings.gemini_api_key else None
    diagnosis = GeminiDiagnosis(settings.gemini_api_key, settings.gemini_model) if settings.gemini_api_key else None
    return create_app(store, build_classifier(settings), settings, shops=shops, user_auth=user_auth,
                      guides=guides, climate=OpenMeteoClimate(), diagnosis=diagnosis, fields=fields, maps=maps)
