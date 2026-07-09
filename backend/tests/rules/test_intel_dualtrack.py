# -*- coding: utf-8 -*-
"""情报双轨：误译真值只进 SERVER 事件与 engine 台账；PLAYER 事件无真值字段；
复核（INTEL_VERIFY_REQUESTED → 下一回合 INTEL_VERIFIED）可揭示。"""
from __future__ import annotations

import pytest

from app.services.events import event_types as et
from app.services.events.reducer import apply_event
from app.services.events.rng import turn_rng
from app.services.rules import intel
from app.services.rules.api import plan_turn
from tests.rules.helpers import events_of, make_state

REAL_PURSUER_TROOP = 8000 + 4000  # 郭勋祺部 + 潘佐部 engine 真值

FORBIDDEN_PLAYER_KEYS = {"real_troop", "multiplier", "mistranslation", "rule_ref",
                         "enemy_ai_memo", "rng_state"}


def _payload_keys(obj, out: set):
    if isinstance(obj, dict):
        for k, v in obj.items():
            out.add(k)
            _payload_keys(v, out)
    elif isinstance(obj, list):
        for v in obj:
            _payload_keys(v, out)


def _find_seed(config, mistranslated: bool, max_seed: int = 200) -> int:
    for seed in range(max_seed):
        state = make_state(turn=3, node_key="assess_pursuers")
        events = intel.generate_pursuer_intel(state, config, turn_rng(seed, 3), 3)
        has_server = any(e["event_type"] == et.INTEL_MISTRANSLATED for e in events)
        if has_server == mistranslated:
            return seed
    pytest.fail("未找到目标种子")


def test_mistranslation_dualtrack(config):
    seed = _find_seed(config, mistranslated=True)
    state = make_state(turn=3, node_key="assess_pursuers")
    events = intel.generate_pursuer_intel(state, config, turn_rng(seed, 3), 3)
    assert [e["event_type"] for e in events] == [et.INTEL_RECEIVED, et.INTEL_MISTRANSLATED]

    received, server = events
    # PLAYER 轨：只有显示值，无任何真值字段
    assert received["visibility"] == "PLAYER"
    keys: set = set()
    _payload_keys(received["payload"], keys)
    assert not keys & FORBIDDEN_PLAYER_KEYS
    estimate = received["payload"]["estimate"]
    assert estimate["troop_high"] < REAL_PURSUER_TROOP  # 显示区间显著低于真值
    assert estimate["scale_text"] == "约4个团"
    assert received["payload"]["confidence"] == 67 + 15  # 置信度虚高 +15

    # SERVER 轨：真值 + 失真参数
    assert server["visibility"] == "SERVER"
    sp = server["payload"]
    assert sp["real_troop"] == REAL_PURSUER_TROOP
    assert 0.55 <= sp["multiplier"] <= 0.65
    assert sp["confidence_inflation"] == 15
    assert sp["rule_ref"] == "scenario-mvp#7 tucheng_enemy_strength"
    assert sp["intel_report_id"] == received["payload"]["intel_report_id"]

    # reducer 消费：台账进 engine（revealed=False），pv 只有失真报告
    for ev in events:
        state = apply_event(state, ev)
    ledger = state["engine"]["mistranslation_ledger"]
    assert len(ledger) == 1 and ledger[0]["revealed"] is False
    assert ledger[0]["real_troop"] == REAL_PURSUER_TROOP
    report = state["player_view"]["intel_reports"][0]
    assert report["confidence"] == 82 and report["verified"] is False
    est = state["player_view"]["enemy_estimates"][0]
    assert est["troop_high"] < REAL_PURSUER_TROOP


def test_no_mistranslation_path(config):
    seed = _find_seed(config, mistranslated=False)
    state = make_state(turn=3, node_key="assess_pursuers")
    events = intel.generate_pursuer_intel(state, config, turn_rng(seed, 3), 3)
    assert [e["event_type"] for e in events] == [et.INTEL_RECEIVED]
    assert events[0]["payload"]["confidence"] == 67  # 无虚高


def test_plan_turn_intel_visibility_split(config):
    """整回合结算中：PLAYER 事件递归扫描不含真值键。"""
    seed = _find_seed(config, mistranslated=True)
    state = make_state(turn=3, node_key="assess_pursuers")
    events = plan_turn(state, [], config, turn_rng(seed, 3))
    assert events_of(events, et.INTEL_MISTRANSLATED), "误译种子应产生 SERVER 事件"
    for ev in events:
        if ev["visibility"] != "PLAYER":
            continue
        keys: set = set()
        _payload_keys(ev["payload"], keys)
        assert not keys & FORBIDDEN_PLAYER_KEYS, f"{ev['event_type']} 泄漏: {keys & FORBIDDEN_PLAYER_KEYS}"


def _verified_events(config, seed: int) -> tuple[dict, list[dict]]:
    """构造：回合 3 误译 → 请求复核（result_turn=4）→ 回合 4 出队。"""
    mt_seed = _find_seed(config, mistranslated=True)
    state = make_state(turn=3, node_key="assess_pursuers")
    for ev in intel.generate_pursuer_intel(state, config, turn_rng(mt_seed, 3), 3):
        state = apply_event(state, ev)
    report_id = state["player_view"]["intel_reports"][0]["intel_report_id"]
    request = {"event_type": et.INTEL_VERIFY_REQUESTED, "visibility": "PLAYER", "turn": 3,
               "payload": {"intel_report_id": report_id, "method": "PRISONER",
                           "capacity_cost": 2, "result_turn": 4}}
    state = apply_event(state, request)
    assert state["engine"]["pending_verifications"]
    state["turn"] = 4
    return state, intel.resolve_pending_verifications(state, config, turn_rng(seed, 4))


def test_verification_success_reveals(config):
    # PRISONER 成功率 0.7：找一个成功种子
    for seed in range(100):
        state, events = _verified_events(config, seed)
        if events and "corrected_estimate" in events[0]["payload"]:
            break
    else:
        pytest.fail("100 个种子内未复现复核成功")
    verified = events[0]
    assert verified["event_type"] == et.INTEL_VERIFIED
    assert verified["visibility"] == "PLAYER"
    payload = verified["payload"]
    assert payload["old_confidence"] == 82
    assert payload["new_confidence"] == 55  # 揭穿虚高
    assert "real_troop" not in payload  # 修正后仍是估计区间，不是真值
    corrected = payload["corrected_estimate"]
    assert corrected["troop_high"] > 8000  # 修正估计显著上调
    # reducer 消费：报告 verified、出队
    state = apply_event(state, verified)
    assert state["player_view"]["intel_reports"][0]["verified"] is True
    assert state["player_view"]["intel_reports"][0]["confidence"] == 55
    assert not state["engine"]["pending_verifications"]


def test_verification_failure_lowers_confidence(config):
    for seed in range(100):
        state, events = _verified_events(config, seed)
        if events and "corrected_estimate" not in events[0]["payload"]:
            break
    else:
        pytest.fail("100 个种子内未复现复核失败")
    payload = events[0]["payload"]
    assert payload["new_confidence"] == 82 - 10
