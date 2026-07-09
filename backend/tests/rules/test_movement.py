# -*- coding: utf-8 -*-
"""movement：move_hours 公式 / 分段系数 / 最短路 / 未知地点。"""
from __future__ import annotations

import pytest

from app.services.rules import movement
from app.services.rules.defaults import DEFAULT_LOCATIONS


def _locations():
    return movement.normalize_locations({})


def test_band_lookup_edges(config):
    bands = config["movement"]["fatigue_cost_bands"]
    assert movement.band_lookup(0, bands) == 1.0
    assert movement.band_lookup(49, bands) == 1.0
    assert movement.band_lookup(50, bands) == 1.15
    assert movement.band_lookup(74, bands) == 1.15
    assert movement.band_lookup(75, bands) == 1.35
    assert movement.band_lookup(90, bands) == 1.6
    assert movement.band_lookup(100, bands) == 1.6


def test_move_hours_base_formula(config):
    # 12km / 4.0km/h × road 1.0 × CLEAR 1.0 × fatigue<50 1.0 × NORMAL 1.0 = 3.0h
    assert movement.move_hours(12, "CORPS", "road", "CLEAR", 0, "NORMAL", config) == 3.0


def test_move_hours_all_factors(config):
    # 12/4 × mountain_path 1.5 × RAIN 1.35 × fatigue75 1.35 × URGENT 0.9 = 7.381125 → 7.38
    hours = movement.move_hours(12, "CORPS", "mountain_path", "RAIN", 75, "URGENT", config)
    assert hours == pytest.approx(7.38, abs=0.001)


def test_move_hours_night_and_forced(config):
    base = movement.move_hours(12, "CORPS", "road", "CLEAR", 0, "NORMAL", config)
    night = movement.move_hours(12, "CORPS", "road", "CLEAR", 0, "NORMAL", config, night=True)
    forced = movement.move_hours(12, "CORPS", "road", "CLEAR", 0, "NORMAL", config, forced=True)
    assert night == pytest.approx(base * 1.25, abs=0.01)
    assert forced == pytest.approx(base / 1.3, abs=0.01)


def test_move_hours_wounded_drag(config):
    base = movement.move_hours(12, "CORPS", "road", "CLEAR", 0, "NORMAL", config)
    dragged = movement.move_hours(12, "CORPS", "road", "CLEAR", 0, "NORMAL", config, wounded=1000)
    assert dragged == pytest.approx(base * 1.06, abs=0.01)


def test_normalize_locations_fallback_and_shapes(config):
    locs = movement.normalize_locations({})
    assert len(locs) == len(DEFAULT_LOCATIONS) == 14
    assert "qinggangpo" in locs
    # config 提供 list 形式
    locs2 = movement.normalize_locations({"locations": DEFAULT_LOCATIONS})
    assert set(locs2) == set(locs)
    # config 提供 seed 顶层 {"entries": [...]} 形式
    locs3 = movement.normalize_locations({"locations": {"entries": DEFAULT_LOCATIONS}})
    assert set(locs3) == set(locs)


def test_find_path_shortest_and_trivial():
    locs = _locations()
    assert movement.find_path(locs, "tucheng", "tucheng") == ["tucheng"]
    assert movement.find_path(locs, "tucheng", "qinggangpo") == ["tucheng", "qinggangpo"]
    # 土城→赤水城：经猿猴场-丙安 65km，短于经蔡家沱 67km
    assert movement.find_path(locs, "tucheng", "chishuicheng") == [
        "tucheng", "yuanhou", "bingan", "chishuicheng"]


def test_find_path_unknown_location_raises():
    locs = _locations()
    with pytest.raises(ValueError):
        movement.find_path(locs, "tucheng", "nowhere")
    with pytest.raises(ValueError):
        movement.find_path(locs, "nowhere", "tucheng")


def test_march_plan(config):
    locs = _locations()
    unit = {"unit_key": "red_9_corps", "echelon": "CORPS", "location_key": "tucheng",
            "fatigue": 0, "wounded": 0}
    plan = movement.march_plan(locs, unit, "hunxikou", "CLEAR", "NORMAL", config)
    assert plan["path"] == ["tucheng", "hunxikou"]
    assert plan["total_km"] == 2.0
    # 2km / 4.0 × riverbank 1.3 = 0.65h；疲劳增量 = hours × 1.5 四舍五入
    assert plan["total_hours"] == pytest.approx(0.65, abs=0.001)
    assert plan["fatigue_delta"] == 1


def test_march_plan_requires_station(config):
    locs = _locations()
    unit = {"unit_key": "x", "echelon": "CORPS", "location_key": None, "fatigue": 0}
    with pytest.raises(ValueError):
        movement.march_plan(locs, unit, "tucheng", "CLEAR", "NORMAL", config)
