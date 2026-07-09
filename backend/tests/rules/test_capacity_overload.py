# -*- coding: utf-8 -*-
"""capacity：成本表 / 过载 delay_chance=(used-capacity)×8% / DELAYED、GARBLED、LOST 可复现。"""
from __future__ import annotations

import copy

import pytest

from app.services.events.rng import turn_rng
from app.services.rules import capacity
from app.services.rules.api import plan_turn
from tests.rules.helpers import make_state


def _order(unit: str, action: str = "DEFEND", location: str | None = None,
           priority: str = "NORMAL", **extra) -> dict:
    item = {"item_id": "i1", "target_unit": unit, "action": action, "priority": priority}
    if location:
        item["location"] = location
    return {"source": "BUTTON", "priority": priority, "items": [item], **extra}


UNITS = {
    "red_3_corps": {"echelon": "CORPS"},
    "red_2_division": {"echelon": "DIVISION"},
    "cadre_regiment": {"echelon": "REGIMENT"},
    "junwei_column": {"echelon": "HQ"},
}


def test_cost_table(config):
    assert capacity.turn_capacity(config) == 10
    assert capacity.order_cost(_order("red_3_corps"), UNITS, config) == 2       # 军团 2
    assert capacity.order_cost(_order("red_2_division"), UNITS, config) == 3    # 师 3
    assert capacity.order_cost(_order("cadre_regiment"), UNITS, config) == 4    # 团 4
    assert capacity.order_cost(_order("junwei_column"), UNITS, config) == 2     # HQ 按军团口径
    assert capacity.order_cost(_order("red_3_corps", priority="URGENT"), UNITS, config) == 4  # 紧急 +2
    assert capacity.order_cost(_order("red_3_corps", vague_level=2), UNITS, config) == 4      # 模糊 +2
    assert capacity.order_cost(_order("red_3_corps", vague_level=9), UNITS, config) == 5      # 模糊封顶 +3
    assert capacity.council_cost(config) == 3


def test_overload_chances_formula(config):
    assert capacity.overload_chances(0, config) == {"delay": 0.0, "garble": 0.0, "loss": 0.0}
    chances = capacity.overload_chances(5, config)
    assert chances["delay"] == pytest.approx(0.40)   # 5 × 8%
    assert chances["garble"] == pytest.approx(0.15)  # 5 × 3%
    assert chances["loss"] == pytest.approx(0.05)    # 5 × 1%


def test_capacity_consumed_payload_overload(config):
    payload = capacity.capacity_consumed_payload("oid", cost=4, used_after=13,
                                                 capacity=10, config=config)
    assert payload["overloaded"] is True
    assert payload["delay_chance"] == pytest.approx(3 * 0.08)
    ok = capacity.capacity_consumed_payload("oid", cost=2, used_after=8,
                                            capacity=10, config=config)
    assert ok["overloaded"] is False and "delay_chance" not in ok


# ---------------------------------------------------------------- 过载后果（固定种子可复现）

# 8 道军团级命令 = 16 点，后 3 道处于过载区（超出 2/4/6 点）
_OVERLOAD_ORDERS = [
    _order(unit, "DEFEND")
    for unit in ("red_1_corps", "red_3_corps", "red_5_corps", "red_9_corps",
                 "junwei_column", "red_1_corps", "red_3_corps", "red_5_corps")
]


def _run_with_seed(config, seed: int) -> list[dict]:
    state = make_state(turn=1)
    return plan_turn(state, copy.deepcopy(_OVERLOAD_ORDERS), config, turn_rng(seed, 1))


def _find_seed(config, event_type: str, max_seed: int = 400) -> tuple[int, list[dict]]:
    for seed in range(max_seed):
        events = _run_with_seed(config, seed)
        if any(e["event_type"] == event_type for e in events):
            return seed, events
    pytest.fail(f"{max_seed} 个种子内未复现 {event_type}")


def test_capacity_consumed_progression(config):
    events = _run_with_seed(config, 0)
    consumed = [e for e in events if e["event_type"] == "CAPACITY_CONSUMED"]
    assert len(consumed) == 8
    assert [e["payload"]["used_after"] for e in consumed] == [2, 4, 6, 8, 10, 12, 14, 16]
    overloaded = [e for e in consumed if e["payload"]["overloaded"]]
    assert [e["payload"]["delay_chance"] for e in overloaded] == \
           [pytest.approx(0.16), pytest.approx(0.32), pytest.approx(0.48)]


def test_order_delayed_reproducible(config):
    seed, events = _find_seed(config, "ORDER_DELAYED")
    delayed = next(e for e in events if e["event_type"] == "ORDER_DELAYED")
    assert delayed["visibility"] == "PLAYER"  # 机要科知道电文迟发
    payload = delayed["payload"]
    assert payload["delay_turns"] == 1
    assert payload["roll"] < payload["delay_chance"]
    # 同种子重放逐字节可复现
    again = _run_with_seed(config, seed)
    assert [e for e in again if e["event_type"] == "ORDER_DELAYED"][0] == delayed


def test_order_garbled_reproducible(config):
    _seed, events = _find_seed(config, "ORDER_GARBLED")
    garbled = next(e for e in events if e["event_type"] == "ORDER_GARBLED")
    assert garbled["visibility"] == "SERVER"  # 玩家只能从执行偏差察觉
    payload = garbled["payload"]
    assert set(payload) >= {"order_id", "item_id", "original", "garbled", "roll"}
    assert payload["original"] != payload["garbled"]


def test_order_lost_reproducible(config):
    _seed, events = _find_seed(config, "ORDER_LOST")
    lost = next(e for e in events if e["event_type"] == "ORDER_LOST")
    assert lost["visibility"] == "SERVER"
    assert set(lost["payload"]) == {"order_id", "item_id", "roll"}
    # 丢失的命令不产生 ORDER_ACCEPTED
    accepted_ids = {e["payload"]["order_id"] for e in events
                    if e["event_type"] == "ORDER_ACCEPTED"}
    assert lost["payload"]["order_id"] not in accepted_ids


def test_unknown_unit_and_location_rejected(config):
    state = make_state(turn=1)
    orders = [_order("nobody_corps"), _order("red_3_corps", "MARCH", "atlantis")]
    events = plan_turn(state, orders, config, turn_rng(1, 1))
    rejected = [e for e in events if e["event_type"] == "ORDER_REJECTED"]
    assert {e["payload"]["reason_code"] for e in rejected} == {"UNKNOWN_UNIT", "UNKNOWN_LOCATION"}
    # 拒单不耗容量
    assert not [e for e in events if e["event_type"] == "CAPACITY_CONSUMED"]
