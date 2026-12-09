"""Where the rover is, behind one interface.

`Localizer.pose_at(t)` answers "where was the rover at time t" in field metres. Today's rover has no GPS, wheel
encoders or IMU, so `DeadReckoningLocalizer` estimates it: speed x time along the planned coverage path. That drifts
(wheel slip, stops, a slower battery), so each time the rover reaches a row end the driver taps "row end" and the
estimate snaps to that row end's known position. GPS plugs in as `GpsLocalizer`; encoders or an IMU would be another
class with the same `pose_at`.
"""
from __future__ import annotations

import bisect
import math
from dataclasses import dataclass
from typing import Protocol, runtime_checkable

from .coverage import CoveragePath
from .grid import FieldGeometry


@dataclass(frozen=True)
class Pose:
    x: float
    y: float
    heading_deg: float
    t: float
    source: str  # dead_reckoning | gps | ...


@runtime_checkable
class Localizer(Protocol):
    def pose_at(self, t: float) -> Pose | None:
        """Field position at Unix time t, or None when it can't be known."""


class DeadReckoningLocalizer:
    def __init__(self, path: CoveragePath, speed_mps: float, start_t: float) -> None:
        if not (math.isfinite(speed_mps) and speed_mps > 0):
            raise ValueError("speed must be a positive number of metres per second")
        self.path = path
        self.speed_mps = speed_mps
        self.start_t = start_t
        self._anchors: list[tuple[float, float]] = [(start_t, 0.0)]  # (time, distance along the path), by time
        self._next_row_end = 0

    def reanchor(self, t: float, row_end: int | None = None) -> None:
        """The rover is at a row end now: the next one in order, or the one named (0 = the end of the first row)."""
        index = self._next_row_end if row_end is None else row_end
        if not 0 <= index < len(self.path.row_end_distances) or t < self.start_t:
            return  # past the last row, or before the session: nothing to snap to
        bisect.insort(self._anchors, (t, self.path.row_end_distances[index]))
        self._next_row_end = index + 1

    def pose_at(self, t: float) -> Pose | None:
        if t < self.start_t:
            return None
        at, distance = self._anchors[bisect.bisect_right(self._anchors, (t, math.inf)) - 1]
        x, y, heading = self.path.point_at(distance + self.speed_mps * (t - at))
        return Pose(x, y, heading, t, "dead_reckoning")


class GpsLocalizer:
    """GPS fixes turned into field positions, interpolated between fixes. Trusts a fix for `max_age_s` after it."""

    def __init__(self, geometry: FieldGeometry, max_age_s: float = 10.0) -> None:
        if not geometry.has_anchor:
            raise ValueError("GPS needs the field's anchor lat/lng")
        self.geometry = geometry
        self.max_age_s = max_age_s
        self._fixes: list[tuple[float, float, float]] = []  # (t, x, y), by time

    def add_fix(self, t: float, lat: float, lng: float) -> None:
        x, y = self.geometry.from_latlng(lat, lng)
        bisect.insort(self._fixes, (t, x, y))

    def pose_at(self, t: float) -> Pose | None:
        if not self._fixes or t < self._fixes[0][0]:
            return None
        i = bisect.bisect_right(self._fixes, (t, math.inf, math.inf))
        t0, x0, y0 = self._fixes[i - 1]
        if i == len(self._fixes):
            return Pose(x0, y0, 0.0, t, "gps") if t - t0 <= self.max_age_s else None
        t1, x1, y1 = self._fixes[i]
        f = 0.0 if t1 == t0 else (t - t0) / (t1 - t0)
        heading = math.degrees(math.atan2(y1 - y0, x1 - x0)) % 360
        return Pose(x0 + (x1 - x0) * f, y0 + (y1 - y0) * f, heading, t, "gps")
