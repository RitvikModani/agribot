"""Where the .agbm map files go: one interface, a local folder for dev, Supabase Storage in production.

Paths are `{owner}/{field}/{season}/{session}.agbm.gz`. The owner comes first so the bucket's row-level policy can
let each user read only their own folder.
"""
from __future__ import annotations

import pathlib
from typing import Protocol

import httpx

from ..store import StoreError

BUCKET = "fieldmaps"
CONTENT_TYPE = "application/gzip"


class MapStorage(Protocol):
    def put(self, path: str, data: bytes) -> None: ...
    def get(self, path: str) -> bytes | None: ...


def map_path(owner: str, field_id: str, season_id: str, session_id: str) -> str:
    return f"{owner}/{field_id}/{season_id}/{session_id}.agbm.gz"


class MemoryMapStorage:
    """For tests."""

    def __init__(self) -> None:
        self.files: dict[str, bytes] = {}

    def put(self, path: str, data: bytes) -> None:
        self.files[path] = data

    def get(self, path: str) -> bytes | None:
        return self.files.get(path)


class LocalMapStorage:
    """For running the API on a laptop: files under one folder."""

    def __init__(self, root: str | pathlib.Path) -> None:
        self.root = pathlib.Path(root).resolve()

    def _file(self, path: str) -> pathlib.Path:
        file = (self.root / path).resolve()
        if self.root not in file.parents:
            raise ValueError(f"map path escapes the map folder: {path}")
        return file

    def put(self, path: str, data: bytes) -> None:
        file = self._file(path)
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(data)

    def get(self, path: str) -> bytes | None:
        file = self._file(path)
        return file.read_bytes() if file.exists() else None


class SupabaseMapStorage:
    """Supabase Storage with the service-role key (the API's own; the dashboard reads with the user's session)."""

    def __init__(self, url: str, service_role_key: str, timeout: float = 10.0) -> None:
        if not url or not service_role_key:
            raise ValueError("SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY are required")
        self._http = httpx.Client(base_url=url.rstrip("/"), timeout=timeout,
                                  headers={"apikey": service_role_key, "Authorization": f"Bearer {service_role_key}"})

    def put(self, path: str, data: bytes) -> None:
        try:
            r = self._http.post(f"/storage/v1/object/{BUCKET}/{path}", content=data,
                                headers={"Content-Type": CONTENT_TYPE, "x-upsert": "true", "Cache-Control": "no-cache"})
        except httpx.HTTPError as exc:
            raise StoreError(f"map upload: {exc}") from exc
        if r.status_code >= 400:
            raise StoreError(f"map upload: HTTP {r.status_code} {r.text[:200]}")

    def get(self, path: str) -> bytes | None:
        try:
            r = self._http.get(f"/storage/v1/object/{BUCKET}/{path}")
        except httpx.HTTPError as exc:
            raise StoreError(f"map download: {exc}") from exc
        if r.status_code in (400, 404):
            return None
        if r.status_code >= 400:
            raise StoreError(f"map download: HTTP {r.status_code} {r.text[:200]}")
        return r.content
