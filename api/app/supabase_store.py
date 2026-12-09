"""`Store` over Supabase REST (PostgREST) and Storage, using the service-role key."""
from __future__ import annotations

from dataclasses import asdict
from datetime import datetime

import httpx

from .store import CaptureRow, Device, DeviceState, StoreError

BUCKET = "captures"  # private; photos live under {owner}/{device}/{capture}.jpg until they expire


def _parse_ts(value: str | None) -> datetime | None:
    return datetime.fromisoformat(value.replace("Z", "+00:00")) if value else None


class SupabaseStore:
    def __init__(self, url: str, service_role_key: str, timeout: float = 10.0,
                 transport: httpx.BaseTransport | None = None) -> None:
        if not url or not service_role_key:
            raise ValueError("SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY are required")
        self._http = httpx.Client(
            base_url=url.rstrip("/"),
            headers={"apikey": service_role_key, "Authorization": f"Bearer {service_role_key}"},
            timeout=timeout,
            transport=transport,
        )

    def _request(self, method: str, path: str, **kwargs) -> httpx.Response:
        try:
            response = self._http.request(method, path, **kwargs)
        except httpx.HTTPError as exc:
            raise StoreError(f"{method} {path}: {exc}") from exc
        if response.status_code >= 400:
            raise StoreError(f"{method} {path}: HTTP {response.status_code} {response.text[:200]}")
        return response

    def get_device_by_token_hash(self, token_hash: str) -> Device | None:
        rows = self._request("GET", "/rest/v1/devices", params={
            "select": "id,owner,name,revoked_at", "token_hash": f"eq.{token_hash}", "limit": "1"}).json()
        if not rows:
            return None
        r = rows[0]
        return Device(id=r["id"], owner=r["owner"], name=r["name"], revoked=r["revoked_at"] is not None)

    def get_capture(self, capture_id: str) -> CaptureRow | None:
        rows = self._request("GET", "/rest/v1/captures", params={
            "select": ",".join(CaptureRow.__dataclass_fields__), "id": f"eq.{capture_id}", "limit": "1"}).json()
        return CaptureRow(**rows[0]) if rows else None

    def get_device(self, device_id: str) -> Device | None:
        rows = self._request("GET", "/rest/v1/devices", params={
            "select": "id,owner,name,revoked_at", "id": f"eq.{device_id}", "limit": "1"}).json()
        if not rows:
            return None
        r = rows[0]
        return Device(id=r["id"], owner=r["owner"], name=r["name"], revoked=r["revoked_at"] is not None)

    def insert_capture(self, row: CaptureRow) -> None:
        self._request("POST", "/rest/v1/captures", json=asdict(row),
                      headers={"Prefer": "return=minimal,resolution=ignore-duplicates"})

    def put_image(self, path: str, data: bytes) -> None:
        self._request("POST", f"/storage/v1/object/{BUCKET}/{path}", content=data,
                      headers={"Content-Type": "image/jpeg", "x-upsert": "true"})

    def get_image(self, path: str) -> bytes | None:
        try:
            response = self._http.get(f"/storage/v1/object/{BUCKET}/{path}")
        except httpx.HTTPError as exc:
            raise StoreError(f"GET photo {path}: {exc}") from exc
        if response.status_code in (400, 404):  # Storage says "not_found" with either
            return None
        if response.status_code >= 400:
            raise StoreError(f"GET photo {path}: HTTP {response.status_code} {response.text[:200]}")
        return response.content

    def capture_taken_at(self, capture_id: str) -> datetime | None:
        rows = self._request("GET", "/rest/v1/captures", params={
            "select": "created_at", "id": f"eq.{capture_id}", "limit": "1"}).json()
        return datetime.fromisoformat(rows[0]["created_at"].replace("Z", "+00:00")) if rows else None

    def expired_photos(self, before: datetime, since: datetime, limit: int) -> list[tuple[str, str]]:
        rows = self._request("GET", "/rest/v1/captures", params=[
            ("select", "id,image_path"), ("image_path", "not.is.null"),
            ("created_at", f"lt.{before.isoformat()}"), ("created_at", f"gte.{since.isoformat()}"),
            ("order", "created_at.asc"), ("limit", str(limit))]).json()
        return [(r["id"], r["image_path"]) for r in rows]

    def remove_images(self, paths: list[str]) -> None:
        if paths:  # Storage answers 200 for files that are already gone, so a retried sweep is fine
            self._request("DELETE", f"/storage/v1/object/{BUCKET}", json={"prefixes": paths})

    def clear_image_paths(self, capture_ids: list[str]) -> None:
        if capture_ids:
            self._request("PATCH", "/rest/v1/captures", params={"id": f"in.({','.join(capture_ids)})"},
                          json={"image_path": None}, headers={"Prefer": "return=minimal"})

    def get_state(self, device_id: str) -> DeviceState:
        rows = self._request("GET", "/rest/v1/device_state", params={
            "select": "capture_requested_at,patrol_on,patrol_interval_s,plant_tag,cam_exposure,cam_hmirror,cam_vflip",
            "device_id": f"eq.{device_id}", "limit": "1"}).json()
        if not rows:
            return DeviceState()
        r = rows[0]
        return DeviceState(capture_requested_at=_parse_ts(r["capture_requested_at"]), patrol_on=r["patrol_on"],
                           patrol_interval_s=r["patrol_interval_s"], plant_tag=r["plant_tag"],
                           cam_exposure=r["cam_exposure"], cam_hmirror=r["cam_hmirror"], cam_vflip=r["cam_vflip"])

    def clear_capture_request(self, device_id: str) -> None:
        self._request("PATCH", "/rest/v1/device_state", params={"device_id": f"eq.{device_id}"},
                      json={"capture_requested_at": None}, headers={"Prefer": "return=minimal"})

    def touch_last_seen(self, device_id: str, at: datetime, local_ip: str | None = None) -> None:
        row = {"last_seen_at": at.isoformat()}
        if local_ip:  # an older camera sends none: keep the last known address
            row["local_ip"] = local_ip
        self._request("PATCH", "/rest/v1/devices", params={"id": f"eq.{device_id}"},
                      json=row, headers={"Prefer": "return=minimal"})

    def set_diagnosis(self, capture_id: str, status: str, ai: dict, model: str) -> None:
        self._request("PATCH", "/rest/v1/captures", params={"id": f"eq.{capture_id}"},
                      json={"ai_status": status, "ai": ai, "ai_model": model}, headers={"Prefer": "return=minimal"})

    def get_place(self, owner: str) -> str | None:
        rows = self._request("GET", "/rest/v1/profiles", params={
            "select": "place_name,admin1,country", "user_id": f"eq.{owner}", "limit": "1"}).json()
        if not rows:
            return None
        r = rows[0]
        return ", ".join(p for p in (r.get("place_name"), r.get("admin1"), r.get("country")) if p) or None
