# -*- coding: utf-8 -*-
"""combat：combat_power / casualty_rate 公式、terrain per-location 覆盖、接触战结算。"""
from __future__ import annotations

import random

import pytest

from app.services.rules import combat


def _unit(**over):
    unit = {"unit_key": "u1", "side": "RED", "troop_current": 1000, "training": 1.2,
            "equipment": 0.9, "ammo": 100, "morale": 80, "fatigue": 0,
            "posture": "DEFEND", "wounded": 0, "troop_initial": 1000}
    unit.update(over)
    return unit


def test_combat_power_exact(config):
    # 1000×1.2×0.9×ammo1.0×morale1.1×fatigue1.0×terrain1.3×commander1.0×DEFEND1.35
    power = combat.combat_power(_unit(), config, terrain_factor=1.3)
    assert power == pytest.approx(2084.94, abs=0.01)


def test_combat_power_bands(config):
    # ammo 29 → 0.5；morale 24 → 0.6；fatigue 90 → 0.6
    weak = _unit(ammo=29, morale=24, fatigue=90, posture="ATTACK")
    power = combat.combat_power(weak, config)
    assert power == pytest.approx(1000 * 1.2 * 0.9 * 0.5 * 0.6 * 0.6, abs=0.01)


def test_posture_override_beats_stored(config):
    resting = _unit(posture="REST")
    assert combat.combat_power(resting, config) == pytest.approx(
        combat.combat_power(_unit(posture="ATTACK"), config) * 0.3 / 1.0, abs=0.01)
    overridden = combat.combat_power(resting, config, posture_override="ATTACK")
    assert overridden == pytest.approx(combat.combat_power(_unit(posture="ATTACK"), config))


def test_terrain_per_location_overrides_config_default(config):
    locations = {
        "custom": {"location_type": "TOWN",
                   "terrain": {"combat_factor": 0.7, "lethality": 2.5}},
        "plain_town": {"location_type": "TOWN", "terrain": {"terrain_type": "road"}},
    }
    assert combat.terrain_combat_factors("custom", locations, config) == (0.7, 2.5)
    # 无 per-location 值 → 回落 config 按 location_type：TOWN → (1.1, 0.9)
    assert combat.terrain_combat_factors("plain_town", locations, config) == (1.1, 0.9)
    # 未知地点 → 中性 (1.0, 1.0)
    assert combat.terrain_combat_factors("nowhere", locations, config) == (1.0, 1.0)


def test_casualty_rate_formula():
    rate = combat.casualty_rate(0.008, enemy_power=2000, own_power=1000,
                                exposure=1.2, terrain_lethality=1.15)
    assert rate == pytest.approx(0.008 * 2.0 * 1.2 * 1.15, abs=1e-9)
    # own_power 归零 → 压制比封顶 4 倍
    capped = combat.casualty_rate(0.008, 999999, 0, 1.0, 1.0)
    assert capped == pytest.approx(0.008 * 4.0, abs=1e-9)


def test_split_casualties(config):
    killed, wounded = combat.split_casualties(100, config)
    assert wounded == 70 and killed == 30  # wounded_ratio_of_casualties=0.7


def test_casualties_event_visibility_by_side(config):
    red = _unit(unit_key="red_5_corps", side="RED", wounded=10)
    foe = _unit(unit_key="guo_xunqi_group", side="CHUAN", wounded=0)
    ev_red = combat.casualties_event(red, 100, "BATTLE", "e1", config, turn=5)
    ev_foe = combat.casualties_event(foe, 100, "BATTLE", "e1", config, turn=5)
    assert ev_red["visibility"] == "PLAYER"
    assert ev_foe["visibility"] == "SERVER"  # 敌军真值扣减不出网（铁律 h）
    assert ev_red["payload"]["troop_after"] == 900
    assert ev_red["payload"]["wounded_after"] == 80


def test_resolve_skirmish_event_shape(config):
    units = {
        "red_1_corps": _unit(unit_key="red_1_corps", troop_current=6000, troop_initial=6000,
                             posture="ATTACK", morale=80),
        "chishui_garrison": _unit(unit_key="chishui_garrison", side="CHUAN",
                                  troop_current=3000, troop_initial=3000, posture="DEFEND",
                                  morale=65, training=0.9, equipment=1.0),
    }
    locations = {"huangpidong": {"location_type": "PASS",
                                 "terrain": {"terrain_type": "mountain_path"}, "adjacency": []}}
    events = combat.resolve_skirmish(units, ["red_1_corps"], ["chishui_garrison"],
                                     "huangpidong", locations, config,
                                     random.Random("t:2"), turn=2)
    types = [e["event_type"] for e in events]
    assert types[0] == "UNIT_ENGAGED"
    assert types[-1] == "BATTLE_RESOLVED"
    assert "CASUALTIES_APPLIED" in types
    resolved = events[-1]["payload"]
    assert resolved["outcome"] == "DISENGAGED"
    assert resolved["location_key"] == "huangpidong"
    # 铁律 3：PLAYER 可见的 total_casualties 只含红军；敌军精确数只在 SERVER 事件
    assert set(resolved["total_casualties"]) == {"red_1_corps"}
    assert resolved["enemy_casualties_estimate"] % 50 == 0
    red_loss = sum(resolved["total_casualties"]["red_1_corps"].values())
    foe_events = [e for e in events if e["event_type"] == "CASUALTIES_APPLIED"
                  and e["payload"]["unit_key"] == "chishui_garrison"]
    assert foe_events and all(e["visibility"] == "SERVER" for e in foe_events)
    foe_loss = foe_events[0]["payload"]["killed"] + foe_events[0]["payload"]["wounded"]
    assert red_loss > 0 and foe_loss > 0
