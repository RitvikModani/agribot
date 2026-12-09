"""The demo field: the simulator runs the real pipeline and its output is what the Field Map tab reads."""
from __future__ import annotations

import json
import sys
from collections import Counter

import pytest

from conftest import API_DIR

sys.path.insert(0, str(API_DIR / "scripts"))
import simulate_field as sim  # noqa: E402

from app.fieldmap import plantvillage as pv  # noqa: E402
from app.fieldmap.codec import decode  # noqa: E402


@pytest.fixture(scope="module")
def demo(tmp_path_factory):
    out = tmp_path_factory.mktemp("fieldmaps")
    index = sim.simulate(out)
    maps = {s["id"]: decode((out / s["mapPath"]).read_bytes()) for s in index["sessions"]}
    return out, index, maps


def current_scans(index):
    return [s for s in index["sessions"] if s["seasonId"] == index["seasons"][-1]["id"]]


def test_it_is_labelled_demo_and_writes_only_map_files(demo):
    out, index, _ = demo
    assert index["demo"] is True and "not readings from the rover" in index["note"]
    files = sorted(p.name for p in out.iterdir())
    assert files == sorted(["index.json", *(s["mapPath"] for s in index["sessions"])])  # no images, nothing else
    assert json.loads((out / "index.json").read_text()) == index


def test_it_is_the_same_every_run(demo, tmp_path):
    out, index, _ = demo
    again = sim.simulate(tmp_path)
    assert again == index
    for s in index["sessions"]:
        assert (tmp_path / s["mapPath"]).read_bytes() == (out / s["mapPath"]).read_bytes()


def test_three_seasons_one_current_and_each_map_matches_its_season(demo):
    out, index, maps = demo
    seasons = {s["id"]: s for s in index["seasons"]}
    assert [s["crop"] for s in index["seasons"]] == ["Potato", "Tomato", "Tomato"]
    assert [s["endedAt"] is None for s in index["seasons"]] == [False, False, True]
    for s in index["sessions"]:
        m = maps[s["id"]]
        season = seasons[s["seasonId"]]
        assert (m.crop, m.season_id, m.session_id) == (season["crop"], season["id"], s["id"])
        assert m.diseases == pv.diseases_of(season["crop"])
        assert s["mapBytes"] == len((out / s["mapPath"]).read_bytes()) < 4096
        # a trend never mixes crops: one point per scan of this season so far
        assert len(m.trend) == s["seq"] + 1
        for c in m.cells:
            assert c.dominant is None or pv.crop_of(c.dominant) == season["crop"]


def test_disease_spreads_through_the_current_season(demo):
    _, index, maps = demo
    scans = current_scans(index)
    diseased = [sum(c.status == "diseased" for c in maps[s["id"]].cells) for s in scans]
    assert diseased[0] < diseased[2] < diseased[-1]
    last = maps[scans[-1]["id"]]
    share = Counter(c.dominant for c in last.cells if c.status == "diseased")
    assert share.most_common(1)[0][0] == "Tomato___Late_blight"


def test_short_scans_leave_cells_unscanned(demo):
    _, index, maps = demo
    first = maps[current_scans(index)[0]["id"]]
    assert sum(c.status == "unscanned" for c in first.cells) > 50  # the battery ran out 60% of the way


def test_every_unsure_reason_shows_up_and_each_unsure_cell_has_a_pin(demo):
    _, _, maps = demo
    reasons = Counter(p.reason for m in maps.values() for p in m.pins)
    assert {"dark", "blurry", "wrong_crop", "low_confidence", "close_call"} <= set(reasons)
    assert "split_votes" not in reasons  # patch edges are mild cells, not pins
    for m in maps.values():
        assert len(m.pins) == sum(c.status == "unsure" or c.resolved for c in m.cells)
        # A pin is a walk to a plant: a handful per scan, not one in seven grids.
        assert len(m.pins) <= 0.05 * sum(c.status != "unscanned" for c in m.cells)


def test_two_pins_are_resolved_on_the_latest_scan_and_update_their_cells(demo):
    _, index, maps = demo
    last = maps[index["sessions"][-1]["id"]]
    done = [p for p in last.pins if p.resolution]
    assert sorted((p.reason, p.resolution) for p in done) == [("dark", "diseased"), ("wrong_crop", "healthy")]
    for p in done:
        cell = last.cells[p.row * last.cols + p.col]
        assert cell.resolved and cell.status == p.resolution
        if p.resolution == "diseased":
            assert cell.dominant == p.resolved_label == "Tomato___Early_blight"
    assert all(p.resolution is None for s in index["sessions"][:-1] for p in maps[s["id"]].pins)


def test_pins_are_geotagged(demo):
    _, _, maps = demo
    for m in maps.values():
        for p in m.pins:
            assert 17.97 < p.lat < 18.0 and 79.52 < p.lng < 79.55
            assert 0 <= p.x <= 40 and 0 <= p.y <= 24 and p.at > 0
