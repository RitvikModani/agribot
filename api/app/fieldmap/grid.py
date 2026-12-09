"""The field and its grid, in metres.

Field frame: the origin is the anchor corner, +x runs along the crop rows (the rover drives along x) and +y runs
across them, to the right when facing along the rows. The grid splits the field into square cells: row r covers
y in [r*cell, (r+1)*cell) and column c covers x in [c*cell, (c+1)*cell). A cell is named like a bed tag: row letter,
then column number (B3 = row 1, column 2).

Lat/lng is optional (only when the anchor was set from GPS or a map pin). The conversion is a local flat-earth one,
good to millimetres over a field.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

EARTH_RADIUS_M = 6_371_008.8
MAX_SIDE_M = 1000.0  # a single field; also keeps rows/cols inside the binary format's u16
MAX_CELLS = 65_535


def cell_code(row: int, col: int) -> str:
    """0-based (row, col) -> "A1", "B3", ..., "Z10", "AA1"."""
    letters = ""
    n = row + 1
    while n:
        n, rem = divmod(n - 1, 26)
        letters = chr(65 + rem) + letters
    return f"{letters}{col + 1}"


@dataclass(frozen=True)
class FieldGeometry:
    length_m: float  # along the crop rows (x)
    width_m: float  # across the crop rows (y)
    cell_m: float = 2.0
    rotation_deg: float = 0.0  # compass bearing of +x (the rows), clockwise from north
    origin_lat: float | None = None  # the anchor corner, when it is known
    origin_lng: float | None = None

    def __post_init__(self) -> None:
        for name in ("length_m", "width_m", "cell_m"):
            value = getattr(self, name)
            if not (isinstance(value, (int, float)) and math.isfinite(value) and value > 0):
                raise ValueError(f"{name} must be a positive number of metres")
        if max(self.length_m, self.width_m) > MAX_SIDE_M:
            raise ValueError(f"a field side can be at most {MAX_SIDE_M:.0f} m")
        if self.cell_m > max(self.length_m, self.width_m):
            raise ValueError("a cell can't be bigger than the field")
        if self.rows * self.cols > MAX_CELLS:
            raise ValueError("too many cells: use a bigger cell size")
        if (self.origin_lat is None) != (self.origin_lng is None):
            raise ValueError("set both anchor lat and lng, or neither")
        if self.origin_lat is not None and not (-90 <= self.origin_lat <= 90 and -180 <= self.origin_lng <= 180):
            raise ValueError("anchor lat/lng out of range")

    @property
    def rows(self) -> int:
        return max(1, math.ceil(self.width_m / self.cell_m - 1e-9))

    @property
    def cols(self) -> int:
        return max(1, math.ceil(self.length_m / self.cell_m - 1e-9))

    @property
    def has_anchor(self) -> bool:
        return self.origin_lat is not None

    def cell_of(self, x: float, y: float) -> tuple[int, int] | None:
        """The (row, col) holding a field point, or None when the point is off the field."""
        if not (math.isfinite(x) and math.isfinite(y)):
            return None
        if not (0 <= x <= self.length_m and 0 <= y <= self.width_m):
            return None
        return min(int(y // self.cell_m), self.rows - 1), min(int(x // self.cell_m), self.cols - 1)

    def cell_centre(self, row: int, col: int) -> tuple[float, float]:
        return (col + 0.5) * self.cell_m, (row + 0.5) * self.cell_m

    def _axes(self) -> tuple[tuple[float, float], tuple[float, float]]:
        """Unit vectors of +x and +y as (east, north)."""
        b = math.radians(self.rotation_deg)
        return (math.sin(b), math.cos(b)), (math.cos(b), -math.sin(b))

    def to_latlng(self, x: float, y: float) -> tuple[float, float] | None:
        if not self.has_anchor:
            return None
        (xe, xn), (ye, yn) = self._axes()
        east, north = x * xe + y * ye, x * xn + y * yn
        lat = self.origin_lat + math.degrees(north / EARTH_RADIUS_M)
        lng = self.origin_lng + math.degrees(east / (EARTH_RADIUS_M * math.cos(math.radians(self.origin_lat))))
        return lat, lng

    def from_latlng(self, lat: float, lng: float) -> tuple[float, float]:
        if not self.has_anchor:
            raise ValueError("this field has no anchor lat/lng")
        north = math.radians(lat - self.origin_lat) * EARTH_RADIUS_M
        east = math.radians(lng - self.origin_lng) * EARTH_RADIUS_M * math.cos(math.radians(self.origin_lat))
        (xe, xn), (ye, yn) = self._axes()
        return east * xe + north * xn, east * ye + north * yn
