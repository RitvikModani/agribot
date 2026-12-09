"""Rover photos are kept for a while (15 days by default), then deleted. The diagnosis on the row stays.

A sweep deletes the file first and clears the row's pointer second, so a sweep cut short by an error is finished by
the next one (deleting a file that's already gone is fine). Sweeps run at most once an hour, set off by the rover's
polls and uploads and by a daily job, so nothing depends on a server that never sleeps.
"""
from __future__ import annotations

import logging
import threading
from datetime import datetime, timedelta
from typing import Protocol

from .store import StoreError

log = logging.getLogger("agribot.photos")

BATCH = 200
MAX_BATCHES = 50  # 10,000 photos in one sweep; the next sweep takes whatever is left
EVERY = timedelta(hours=1)


class PhotoStore(Protocol):
    def expired_photos(self, before: datetime, since: datetime, limit: int) -> list[tuple[str, str]]: ...
    def remove_images(self, paths: list[str]) -> None: ...
    def clear_image_paths(self, capture_ids: list[str]) -> None: ...


def photo_path(owner: str, device_id: str, capture_id: str) -> str:
    """Where a capture's photo lives in the private captures bucket (the owner's folder, as the bucket's RLS wants)."""
    return f"{owner}/{device_id}/{capture_id}.jpg"


class PhotoSweeper:
    def __init__(self, store: PhotoStore, keep_days: int, since: datetime, every: timedelta = EVERY) -> None:
        self.store, self.keep, self.since, self.every = store, timedelta(days=keep_days), since, every
        self._last: datetime | None = None
        self._lock = threading.Lock()

    def due(self, now: datetime) -> bool:
        return self._last is None or now - self._last >= self.every

    def sweep(self, now: datetime) -> int:
        """Delete every photo taken since the rule started and more than `keep_days` ago. Returns how many."""
        before, deleted = now - self.keep, 0
        for _ in range(MAX_BATCHES):
            batch = self.store.expired_photos(before, self.since, BATCH)
            if not batch:
                break
            self.store.remove_images([path for _, path in batch])
            self.store.clear_image_paths([cid for cid, _ in batch])
            deleted += len(batch)
            if len(batch) < BATCH:
                break
        if deleted:
            log.info("deleted %d photos taken before %s", deleted, before.isoformat())
        return deleted

    def maybe(self, now: datetime) -> int:
        """Sweep if the last one was over an hour ago. Never raises: it runs after replies, off the rover's requests."""
        if not self._lock.acquire(blocking=False):
            return 0  # another sweep is running
        try:
            if not self.due(now):
                return 0
            self._last = now
            try:
                return self.sweep(now)
            except StoreError as exc:
                log.warning("photo sweep stopped, next one retries: %s", exc)
                return 0
        finally:
            self._lock.release()
