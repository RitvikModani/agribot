"""Grid math, the coverage path and the localizers (field map, phase 1)."""
from __future__ import annotations

import math

import pytest

from app.fieldmap.coverage import CoveragePath
from app.fieldmap.grid import FieldGeometry, cell_code
from app.fieldmap.localizer import DeadReckoningLocalizer, GpsLocalizer, Localizer


def field(**kw) -> FieldGeometry:
    base = dict(length_m=9.0, width_m=5.0, cell_m=2.0)
    base.update(kw)
    return FieldGeometry(**base)


# --- grid -------------------------------------------------------------------------------------------------------

def test_default_cell_is_two_metres():
    assert FieldGeometry(length_m=10, width_m=10).cell_m == 2.0


def test_rows_and_cols_round_up_so_the_whole_field_is_covered():
    g = field()
    assert (g.rows, g.cols) == (3, 5)  # 5 m across -> 3 rows, 9 m along -> 5 cols


def test_point_to_cell():
    g = field()
    assert g.cell_of(0.1, 0.1) == (0, 0)
    assert g.cell_of(3.9, 2.1) == (1, 1)
    assert g.cell_of(8.9, 4.9) == (2, 4)


def test_the_far_edges_belong_to_the_last_cells():
    g = field()
    assert g.cell_of(9.0, 5.0) == (2, 4)


def test_points_off_the_field_have_no_cell():
    g = field()
    for x, y in ((-0.01, 1), (1, -0.01), (9.01, 1), (1, 5.01), (math.nan, 1)):
        assert g.cell_of(x, y) is None


def test_cell_centre():
    assert field().cell_centre(1, 2) == (5.0, 3.0)


def test_cell_codes_are_bed_letter_then_stretch_number():
    assert cell_code(0, 0) == "A1"
    assert cell_code(1, 2) == "B3"
    assert cell_code(25, 9) == "Z10"
    assert cell_code(26, 0) == "AA1"


def test_bad_geometry_is_rejected():
    for kw in ({"length_m": 0}, {"width_m": -1}, {"cell_m": 0}, {"length_m": 2000}):
        with pytest.raises(ValueError):
            field(**kw)


def test_no_anchor_means_no_lat_lng():
    assert field().to_latlng(1, 1) is None


def test_rotation_zero_points_the_rows_north():
    g = field(origin_lat=17.98, origin_lng=79.53, rotation_deg=0)
    lat, lng = g.to_latlng(10.0, 0.0)
    assert lat > 17.98 and lng == pytest.approx(79.53, abs=1e-9)
    assert (lat - 17.98) * 111_195 == pytest.approx(10.0, rel=1e-3)


def test_rotation_ninety_points_the_rows_east():
    g = field(origin_lat=17.98, origin_lng=79.53, rotation_deg=90)
    lat, lng = g.to_latlng(10.0, 0.0)
    assert lat == pytest.approx(17.98, abs=1e-9) and lng > 79.53


@pytest.mark.parametrize("rotation", [0, 37.5, 90, 200, 359])
def test_lat_lng_round_trip_within_a_centimetre(rotation):
    g = field(origin_lat=17.98, origin_lng=79.53, rotation_deg=rotation)
    for x, y in ((0, 0), (4.5, 2.5), (9, 5), (1.234, 4.321)):
        lat, lng = g.to_latlng(x, y)
        bx, by = g.from_latlng(lat, lng)
        assert math.hypot(bx - x, by - y) < 0.01


# --- coverage path ----------------------------------------------------------------------------------------------

def test_lanes_run_along_the_crop_rows_and_alternate_direction():
    path = CoveragePath(field(), row_spacing_m=1.0)
    assert [lane.y for lane in path.lanes] == [0.5, 1.5, 2.5, 3.5, 4.5]
    assert [(lane.x_start, lane.x_end) for lane in path.lanes[:2]] == [(0.0, 9.0), (9.0, 0.0)]


def test_path_length_is_lanes_plus_turns():
    path = CoveragePath(field(), row_spacing_m=1.0)
    assert path.length == pytest.approx(5 * 9.0 + 4 * 1.0)


def test_point_along_the_path():
    path = CoveragePath(field(), row_spacing_m=1.0)
    assert path.point_at(0)[:2] == (0.0, 0.5)
    assert path.point_at(4.0)[:2] == (4.0, 0.5)
    assert path.point_at(9.5)[:2] == pytest.approx((9.0, 1.0))  # halfway through the first turn
    x, y, heading = path.point_at(12.0)  # 2 m back down lane 1
    assert (x, y) == pytest.approx((7.0, 1.5))
    assert heading == pytest.approx(180.0)


def test_row_ends_are_where_each_lane_finishes():
    path = CoveragePath(field(), row_spacing_m=1.0)
    assert path.row_end_distances[:3] == pytest.approx([9.0, 19.0, 29.0])


def test_a_field_narrower_than_one_row_gets_one_centre_lane():
    path = CoveragePath(field(width_m=0.6), row_spacing_m=1.0)
    assert [lane.y for lane in path.lanes] == [0.3]


# --- localizers -------------------------------------------------------------------------------------------------

T0 = 1_700_000_000.0


def reckoner(speed=0.5) -> DeadReckoningLocalizer:
    return DeadReckoningLocalizer(CoveragePath(field(), row_spacing_m=1.0), speed_mps=speed, start_t=T0)


def test_localizers_share_one_interface():
    assert isinstance(reckoner(), Localizer)
    assert isinstance(GpsLocalizer(field(origin_lat=17.98, origin_lng=79.53)), Localizer)


def test_dead_reckoning_moves_along_the_path_at_the_set_speed():
    pose = reckoner().pose_at(T0 + 4)
    assert (pose.x, pose.y) == pytest.approx((2.0, 0.5))
    assert pose.source == "dead_reckoning"


def test_no_pose_before_the_session_starts_and_none_past_the_end_of_the_path():
    loc = reckoner()
    assert loc.pose_at(T0 - 1) is None
    end = loc.pose_at(T0 + 10_000)
    assert (end.x, end.y) == pytest.approx((9.0, 4.5))  # parked at the last row end


def test_row_end_reanchor_removes_the_drift():
    loc = reckoner(speed=0.5)
    # The rover really took 22 s for lane 0 (9 m), not the 18 s the speed predicts: it is behind.
    ahead = loc.pose_at(T0 + 22)  # 11 m along: the estimate thinks it is already 1 m down lane 1
    assert (ahead.x, ahead.y) == pytest.approx((8.0, 1.5))
    loc.reanchor(T0 + 22)  # the first row end
    pose = loc.pose_at(T0 + 23)  # 0.5 m after the row end: halfway through the turn
    assert (pose.x, pose.y) == pytest.approx((9.0, 1.0))


def test_each_reanchor_snaps_to_the_next_row_end_in_order():
    loc = reckoner(speed=0.5)
    loc.reanchor(T0 + 20)
    loc.reanchor(T0 + 45)
    pose = loc.pose_at(T0 + 45)
    assert (pose.x, pose.y) == pytest.approx((0.0, 1.5))  # end of lane 1


def test_reanchor_can_name_the_row_end():
    loc = reckoner(speed=0.5)
    loc.reanchor(T0 + 70, row_end=2)
    pose = loc.pose_at(T0 + 70)
    assert (pose.x, pose.y) == pytest.approx((9.0, 2.5))


def test_gps_fixes_become_field_positions():
    g = field(origin_lat=17.98, origin_lng=79.53, rotation_deg=30)
    loc = GpsLocalizer(g)
    lat, lng = g.to_latlng(3.0, 2.0)
    loc.add_fix(T0, lat, lng)
    lat2, lng2 = g.to_latlng(5.0, 2.0)
    loc.add_fix(T0 + 10, lat2, lng2)
    pose = loc.pose_at(T0 + 5)  # halfway between fixes
    assert (pose.x, pose.y) == pytest.approx((4.0, 2.0), abs=0.01)
    assert pose.source == "gps"
    assert loc.pose_at(T0 - 100) is None
