"""`FieldStore` over Supabase REST (PostgREST), with the service-role key. Tables: supabase/migrations/0006."""
from __future__ import annotations

from dataclasses import asdict
from datetime import datetime, timezone

import httpx

from ..store import StoreError
from .repo import ActiveSession, Field, ObservationRow, ResolutionRow, RowEnd, ScanSession, Season

PAGE = 1000  # PostgREST's default row cap: longer lists are read page by page

_FIELD_COLS = ("id", "owner", "name", "length_m", "width_m", "cell_m", "rotation_deg", "origin_lat", "origin_lng",
               "row_spacing_m")


def _ts(value: str | None) -> datetime | None:
    return datetime.fromisoformat(value.replace("Z", "+00:00")) if value else None


def _iso(value: datetime | None) -> str | None:
    return value.astimezone(timezone.utc).isoformat() if value else None


def _unix_iso(t: float) -> str:
    return datetime.fromtimestamp(t, timezone.utc).isoformat()


def _field(r: dict) -> Field:
    return Field(**{k: r[k] for k in _FIELD_COLS})


def _season(r: dict) -> Season:
    return Season(id=r["id"], owner=r["owner"], field_id=r["field_id"], crop=r["crop"],
                  started_at=_ts(r["started_at"]), ended_at=_ts(r.get("ended_at")))


def _session(r: dict) -> ScanSession:
    return ScanSession(
        id=r["id"], owner=r["owner"], field_id=r["field_id"], season_id=r["season_id"], device_id=r["device_id"],
        seq=r["seq"], started_at=_ts(r["started_at"]), speed_mps=r["speed_mps"], finished_at=_ts(r.get("finished_at")),
        row_ends=tuple(RowEnd(e["t"], e.get("i")) for e in r.get("row_ends") or []), map_path=r.get("map_path"),
        map_version=r.get("map_version"), map_bytes=r.get("map_bytes"), cells_scanned=r.get("cells_scanned"),
        unsure_count=r.get("unsure_count"))


def _session_json(changes: dict) -> dict:
    out = {}
    for k, v in changes.items():
        if isinstance(v, datetime):
            v = _iso(v)
        elif k == "row_ends":
            v = [{"t": e.t, "i": e.index} for e in v]
        out[k] = v
    return out


def _observation(r: dict) -> ObservationRow:
    return ObservationRow(session_id=r["session_id"], owner=r["owner"], capture_id=r.get("capture_id"),
                          at=_ts(r["at"]).timestamp(), x=r["x"], y=r["y"], outcome=r["outcome"], label=r.get("label"),
                          confidence=r["confidence"], reason=r.get("reason"))


class SupabaseFieldStore:
    def __init__(self, url: str, service_role_key: str, timeout: float = 10.0,
                 transport: httpx.BaseTransport | None = None) -> None:
        if not url or not service_role_key:
            raise ValueError("SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY are required")
        self._http = httpx.Client(base_url=url.rstrip("/"), timeout=timeout, transport=transport,
                                  headers={"apikey": service_role_key, "Authorization": f"Bearer {service_role_key}"})

    def _request(self, method: str, path: str, **kwargs) -> httpx.Response:
        try:
            response = self._http.request(method, path, **kwargs)
        except httpx.HTTPError as exc:
            raise StoreError(f"{method} {path}: {exc}") from exc
        if response.status_code >= 400:
            raise StoreError(f"{method} {path}: HTTP {response.status_code} {response.text[:200]}")
        return response

    def _get(self, table: str, **params: str) -> list[dict]:
        return self._request("GET", f"/rest/v1/{table}", params={"select": "*", **params}).json()

    def _all(self, table: str, **params: str) -> list[dict]:
        rows: list[dict] = []
        while True:
            page = self._get(table, **params, limit=str(PAGE), offset=str(len(rows)))
            rows += page
            if len(page) < PAGE:
                return rows

    def _insert(self, table: str, row: dict, prefer: str = "return=minimal") -> None:
        self._request("POST", f"/rest/v1/{table}", json=row, headers={"Prefer": prefer})

    def _patch(self, table: str, row: dict, **match: str) -> httpx.Response:
        return self._request("PATCH", f"/rest/v1/{table}", params=match, json=row,
                             headers={"Prefer": "return=minimal"})

    # fields and seasons
    def upsert_field(self, f: Field) -> None:
        self._insert("fields", asdict(f), "return=minimal,resolution=merge-duplicates")

    def get_field(self, field_id: str) -> Field | None:
        rows = self._get("fields", id=f"eq.{field_id}", limit="1")
        return _field(rows[0]) if rows else None

    def get_season(self, season_id: str) -> Season | None:
        rows = self._get("seasons", id=f"eq.{season_id}", limit="1")
        return _season(rows[0]) if rows else None

    def active_seasons(self, field_id: str) -> list[Season]:
        return [_season(r) for r in self._get("seasons", field_id=f"eq.{field_id}", ended_at="is.null")]

    def end_season(self, season_id: str, at: datetime) -> None:
        self._patch("seasons", {"ended_at": _iso(at)}, id=f"eq.{season_id}")

    def insert_season(self, s: Season) -> None:
        self._insert("seasons", {"id": s.id, "owner": s.owner, "field_id": s.field_id, "crop": s.crop,
                                 "started_at": _iso(s.started_at), "ended_at": _iso(s.ended_at)})

    # scan sessions
    def get_session(self, session_id: str) -> ScanSession | None:
        rows = self._get("scan_sessions", id=f"eq.{session_id}", limit="1")
        return _session(rows[0]) if rows else None

    def open_session(self, device_id: str) -> ActiveSession | None:
        """The device's running scan with its field and season, in one round trip (it runs on every capture)."""
        rows = self._request("GET", "/rest/v1/scan_sessions", params={
            "select": "*,field:fields(*),season:seasons(*)", "device_id": f"eq.{device_id}",
            "finished_at": "is.null", "order": "started_at.desc", "limit": "1"}).json()
        if not rows:
            return None
        r = rows[0]
        return ActiveSession(_session(r), _field(r["field"]), _season(r["season"]))

    def sessions_of_season(self, season_id: str) -> list[ScanSession]:
        return [_session(r) for r in self._all("scan_sessions", season_id=f"eq.{season_id}", order="seq.asc")]

    def insert_session(self, s: ScanSession) -> None:
        row = _session_json(asdict(s) | {"row_ends": s.row_ends})
        self._insert("scan_sessions", row)

    def update_session(self, session_id: str, **changes) -> None:
        self._patch("scan_sessions", _session_json(changes), id=f"eq.{session_id}")

    # observations and resolutions
    def insert_observation(self, o: ObservationRow) -> None:
        row = asdict(o) | {"at": _unix_iso(o.at)}
        self._request("POST", "/rest/v1/observations", params={"on_conflict": "capture_id"}, json=row,
                      headers={"Prefer": "return=minimal,resolution=ignore-duplicates"})

    def observations(self, session_ids: list[str]) -> list[ObservationRow]:
        if not session_ids:
            return []
        rows = self._all("observations", session_id=f"in.({','.join(session_ids)})", order="at.asc,id.asc")
        return [_observation(r) for r in rows]

    def mark_wrong_crop(self, capture_id: str) -> str | None:
        rows = self._request("PATCH", "/rest/v1/observations", params={"capture_id": f"eq.{capture_id}",
                                                                      "select": "session_id"},
                             json={"outcome": "unsure", "reason": "wrong_crop"},
                             headers={"Prefer": "return=representation"}).json()
        return rows[0]["session_id"] if rows else None

    def insert_resolution(self, r: ResolutionRow) -> None:
        self._insert("pin_resolutions", {"session_id": r.session_id, "owner": r.owner, "cell_row": r.row,
                                         "cell_col": r.col, "status": r.status, "label": r.label,
                                         "resolved_at": _unix_iso(r.at)})

    def resolutions(self, session_id: str) -> list[ResolutionRow]:
        rows = self._all("pin_resolutions", session_id=f"eq.{session_id}", order="resolved_at.asc,id.asc")
        return [ResolutionRow(session_id=r["session_id"], owner=r["owner"], row=r["cell_row"], col=r["cell_col"],
                              status=r["status"], label=r.get("label"), at=_ts(r["resolved_at"]).timestamp())
                for r in rows]
