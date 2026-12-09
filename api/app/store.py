"""Storage boundary. The API talks only to `Store`; Supabase and memory implement it."""
from __future__ import annotations

import hashlib
import uuid
from dataclasses import dataclass, field, replace
from datetime import datetime, timezone
from typing import Protocol


class StoreError(Exception):
    """The backing store failed; the device should retry."""


@dataclass(frozen=True)
class Device:
    id: str
    owner: str
    name: str
    revoked: bool


@dataclass
class DeviceState:
    capture_requested_at: datetime | None = None
    patrol_on: bool = False
    patrol_interval_s: int = 10
    plant_tag: str | None = None
    cam_exposure: int = 0  # -2 (darker) .. +2 (brighter)
    cam_hmirror: bool = False
    cam_vflip: bool = False


@dataclass(frozen=True)
class CaptureRow:
    id: str
    device_id: str
    owner: str
    image_path: str | None  # None once the photo is deleted (PHOTO_KEEP_DAYS after it was taken)
    label: str
    confidence: float
    verdict: str
    leaf_fraction: float
    top3: list[dict]
    model_version: str
    plant_tag: str | None
    ai_status: str = "skipped"  # pending | done | failed | skipped (whole-plant diagnosis)


class Store(Protocol):
    def get_device_by_token_hash(self, token_hash: str) -> Device | None: ...
    def get_capture(self, capture_id: str) -> CaptureRow | None: ...
    def get_device(self, device_id: str) -> Device | None: ...
    def insert_capture(self, row: CaptureRow) -> None: ...
    def put_image(self, path: str, data: bytes) -> None: ...
    def get_image(self, path: str) -> bytes | None: ...  # None once the photo is gone
    def capture_taken_at(self, capture_id: str) -> datetime | None: ...
    def expired_photos(self, before: datetime, since: datetime, limit: int) -> list[tuple[str, str]]: ...
    def remove_images(self, paths: list[str]) -> None: ...
    def clear_image_paths(self, capture_ids: list[str]) -> None: ...
    def get_state(self, device_id: str) -> DeviceState: ...
    def clear_capture_request(self, device_id: str) -> None: ...
    def touch_last_seen(self, device_id: str, at: datetime, local_ip: str | None = None) -> None: ...
    def set_diagnosis(self, capture_id: str, status: str, ai: dict, model: str) -> None: ...
    def get_place(self, owner: str) -> str | None: ...


@dataclass
class MemoryStore:
    """For tests and local runs. Not durable."""

    devices: dict[str, Device] = field(default_factory=dict)  # token_hash -> Device
    states: dict[str, DeviceState] = field(default_factory=dict)  # device_id -> state
    captures: dict[str, CaptureRow] = field(default_factory=dict)
    created: dict[str, datetime] = field(default_factory=dict)  # capture_id -> when it was taken
    images: dict[str, bytes] = field(default_factory=dict)  # path -> photo
    diagnoses: dict[str, tuple[str, dict, str]] = field(default_factory=dict)  # capture_id -> (status, ai, model)
    places: dict[str, str] = field(default_factory=dict)  # owner -> "Place, State, Country"
    local_ips: dict[str, str] = field(default_factory=dict)  # device_id -> address on the hotspot
    insert_count: int = 0
    touches: int = 0
    fail: bool = False

    def add_device(self, token: str, owner: str, name: str) -> Device:
        device = Device(id=str(uuid.uuid4()), owner=owner, name=name, revoked=False)
        self.devices[hashlib.sha256(token.encode()).hexdigest()] = device
        self.states[device.id] = DeviceState()
        return device

    def _key(self, token: str) -> str:
        return hashlib.sha256(token.encode()).hexdigest()

    def device_id(self, token: str) -> str:
        return self.devices[self._key(token)].id

    def state(self, token: str) -> DeviceState:
        return self.states[self.device_id(token)]

    def revoke(self, token: str) -> None:
        d = self.devices[self._key(token)]
        self.devices[self._key(token)] = Device(d.id, d.owner, d.name, revoked=True)

    def _check(self) -> None:
        if self.fail:
            raise StoreError("memory store set to fail")

    def get_device_by_token_hash(self, token_hash: str) -> Device | None:
        return self.devices.get(token_hash)

    def get_capture(self, capture_id: str) -> CaptureRow | None:
        return self.captures.get(capture_id)

    def get_device(self, device_id: str) -> Device | None:
        return next((d for d in self.devices.values() if d.id == device_id), None)

    def insert_capture(self, row: CaptureRow) -> None:
        self._check()
        self.captures.setdefault(row.id, row)
        self.created.setdefault(row.id, datetime.now(timezone.utc))
        self.insert_count += 1

    def put_image(self, path: str, data: bytes) -> None:
        self._check()
        self.images[path] = data

    def get_image(self, path: str) -> bytes | None:
        self._check()
        return self.images.get(path)

    def capture_taken_at(self, capture_id: str) -> datetime | None:
        self._check()
        return self.created.get(capture_id)

    def expired_photos(self, before: datetime, since: datetime, limit: int) -> list[tuple[str, str]]:
        self._check()
        due = sorted((self.created[cid], cid) for cid, row in self.captures.items()
                     if row.image_path is not None and since <= self.created[cid] < before)
        return [(cid, self.captures[cid].image_path) for _, cid in due[:limit]]

    def remove_images(self, paths: list[str]) -> None:
        self._check()
        for path in paths:
            self.images.pop(path, None)

    def clear_image_paths(self, capture_ids: list[str]) -> None:
        self._check()
        for cid in capture_ids:
            self.captures[cid] = replace(self.captures[cid], image_path=None)

    def get_state(self, device_id: str) -> DeviceState:
        self._check()
        return self.states[device_id]

    def clear_capture_request(self, device_id: str) -> None:
        self._check()
        self.states[device_id].capture_requested_at = None

    def touch_last_seen(self, device_id: str, at: datetime, local_ip: str | None = None) -> None:
        self.touches += 1
        if local_ip:
            self.local_ips[device_id] = local_ip

    def set_diagnosis(self, capture_id: str, status: str, ai: dict, model: str) -> None:
        self._check()
        self.diagnoses[capture_id] = (status, ai, model)

    def get_place(self, owner: str) -> str | None:
        return self.places.get(owner)
