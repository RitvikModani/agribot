"""The coverage path: the rover drives along each crop row, turns at the row end, and comes back down the next one
(a back-and-forth "lawnmower" path), so every part of the field gets seen."""
from __future__ import annotations

import math
from dataclasses import dataclass

from .grid import FieldGeometry


@dataclass(frozen=True)
class Lane:
    index: int
    y: float  # across the field
    x_start: float
    x_end: float


@dataclass(frozen=True)
class _Segment:
    x0: float
    y0: float
    x1: float
    y1: float
    start: float  # distance along the path where it begins

    @property
    def length(self) -> float:
        return math.hypot(self.x1 - self.x0, self.y1 - self.y0)


class CoveragePath:
    def __init__(self, geometry: FieldGeometry, row_spacing_m: float = 1.0) -> None:
        if not (math.isfinite(row_spacing_m) and row_spacing_m > 0):
            raise ValueError("row spacing must be a positive number of metres")
        self.geometry = geometry
        self.row_spacing_m = row_spacing_m
        ys: list[float] = []
        if geometry.width_m < row_spacing_m:
            ys.append(round(geometry.width_m / 2, 9))
        else:
            y = row_spacing_m / 2
            while y < geometry.width_m:
                ys.append(round(y, 9))
                y += row_spacing_m
        length = float(geometry.length_m)
        self.lanes = [Lane(i, y, *((0.0, length) if i % 2 == 0 else (length, 0.0))) for i, y in enumerate(ys)]
        self._segments: list[_Segment] = []
        self.row_end_distances: list[float] = []
        at = 0.0
        for i, lane in enumerate(self.lanes):
            if i:  # the turn from the last row end to this lane's start
                prev = self.lanes[i - 1]
                turn = _Segment(prev.x_end, prev.y, lane.x_start, lane.y, at)
                self._segments.append(turn)
                at += turn.length
            seg = _Segment(lane.x_start, lane.y, lane.x_end, lane.y, at)
            self._segments.append(seg)
            at += seg.length
            self.row_end_distances.append(at)
        self.length = at

    def point_at(self, distance: float) -> tuple[float, float, float]:
        """(x, y, heading) at a distance along the path, clamped to its ends. Heading: 0 = +x, 90 = +y, 180 = -x."""
        d = min(max(distance, 0.0), self.length)
        seg = self._segments[-1]
        for s in self._segments:
            if d <= s.start + s.length:
                seg = s
                break
        f = 0.0 if seg.length == 0 else (d - seg.start) / seg.length
        x = seg.x0 + (seg.x1 - seg.x0) * f
        y = seg.y0 + (seg.y1 - seg.y0) * f
        heading = math.degrees(math.atan2(seg.y1 - seg.y0, seg.x1 - seg.x0)) % 360
        return x, y, heading
