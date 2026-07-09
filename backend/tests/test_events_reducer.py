# -*- coding: utf-8 -*-
"""reducer 测试：回放确定性 / 顺序敏感 / SESSION_FINISHED 终态映射 / 情报双轨隔离。

纯函数层测试，不依赖 DB；ctx 用与 conftest 最小剧本同构的纯 dict（JSON 兼容）。
"""
from __future__ import annotations

import copy
import json

import pytest

from app.services.events import event_types as et
from app.services.events.reducer import ENDING_TO_STATUS, apply_event, reduce_stream
from app.services.events.state_hash import state_hash

# ---------------------------------------------------------------- 最小剧本 ctx（纯 dict）

CTX = {
    "config": {
        "config_version": 1,
        "signal_capacity": {"per_turn_base": 10},
        "crossing": {
            "sites": {
                "hunxikou": {
                    "initial_boats": 10,
                    "boat_capacity_per_hour": 40,
                    "pontoon_allowed": True,
                }
            }
        },
        "weather_schedule": {"1": "CLEAR", "2": "LIGHT_RAIN"},
    },
    "units": [
        {
            "unit_key": "red_3_corps", "name": "红三军团", "side": "RED", "echelon": "CORPS",
            "commander_key": "peng_dehuai", "parent_unit_key": None,
            "initial_location_key": "qinggangpo",
            "initial_stats": {"troop": 13000, "ammo": 55, "food": 60, "fatigue": 35,
                              "morale": 78, "wounded": 300, "training": 1.05, "equipment": 0.85},
            "is_offmap": False,
        },
        {
            "unit_key": "guo_xunqi_group", "name": "郭勋祺部", "side": "CHUAN", "echelon": "GROUP",
            "commander_key": "guo_xunqi", "parent_unit_key": None,
            "initial_location_key": "tucheng",
            "initial_stats": {"troop": 10000, "ammo": 75, "food": 70, "fatigue": 20,
                              "morale": 72, "wounded": 0, "training": 1.0, "equipment": 1.1},
            "is_offmap": False,
        },
    ],
    "nodes": [
        {"turn": 1, "node_key": "occupy_tucheng",
         "objectives": [{"key": "hold_tucheng", "text": "占领并控制土城", "weight": 1.0}],
         "interventions": []},
        {"turn": 2, "node_key": "north_setback", "objectives": [], "interventions": []},
    ],
}

ENEMY_REAL_TROOP = 10000  # 郭部真值：断言永不出现在 player_view


def _ev(event_type: str, payload: dict, *, visibility: str = "PLAYER", turn: int = 1) -> dict:
    return {"event_type": event_type, "visibility": visibility, "turn": turn, "payload": payload}


def base_stream() -> list[dict]:
    """一段有代表性的事件流（含 SERVER 误译真值事件）。"""
    return [
        _ev(et.SESSION_CREATED, {
            "user_id": "b1a2c3d4-0000-4000-8000-000000000001",
            "scenario_code": "yidu_chishui", "scenario_version": "1.0.0",
            "mode": "STANDARD", "rng_seed": 42,
        }),
        _ev(et.TURN_STARTED, {
            "turn": 1, "node_key": "occupy_tucheng", "game_date_label": "1935-01-24",
            "weather": "CLEAR", "available_interventions": [],
        }),
        _ev(et.BRIEFING_SHOWN, {
            "turn": 1, "node_key": "occupy_tucheng",
            "briefing_ref": "scenario_nodes/occupy_tucheng/briefing_md",
        }),
        _ev(et.INTEL_RECEIVED, {
            "intel_report_id": "r1", "source": "RADIO_INTERCEPT",
            "subject_unit_key": "guo_xunqi_group", "location_key": "tucheng",
            "headline": "川军追兵约四个团，向土城方向推进",
            "estimate": {"scale_text": "约4个团", "troop_low": 5000, "troop_high": 6500,
                         "direction": "西向土城"},
            "confidence": 82,
        }),
        _ev(et.INTEL_MISTRANSLATED, {
            "intel_report_id": "r1", "real_troop": ENEMY_REAL_TROOP,
            "displayed_low": 5000, "displayed_high": 6500, "multiplier": 0.6,
            "confidence_inflation": 15, "rule_ref": "scenario-mvp#7 tucheng_enemy_strength",
        }, visibility="SERVER"),
        _ev(et.ORDER_SUBMITTED, {
            "order_id": "o1", "source": "NATURAL_LANGUAGE", "priority": "HIGH",
        }),
        _ev(et.ORDER_PARSED, {
            "order_id": "o1",
            "player_intent": {"intent": "attack", "urgency": "HIGH"},
            "items": [{"item_id": "i1", "target_unit": "red_3_corps", "action": "ATTACK",
                       "location": "qinggangpo", "priority": "HIGH"}],
            "parse_confidence": 0.9, "fallback_level": 0,
        }),
        _ev(et.ORDER_ACCEPTED, {
            "order_id": "o1", "item_ids": ["i1"], "capacity_cost": 2, "effective_turn": 1,
        }),
        _ev(et.CAPACITY_CONSUMED, {
            "order_id": "o1", "cost": 2, "used_after": 2, "capacity": 10, "overloaded": False,
        }),
        _ev(et.HQ_THREAT_CHANGED, {
            "old": 0, "new": 35,
            "components": {"enemy_position_progress": 20, "red_line_break": 5,
                           "morale_drop": 5, "reserve_depleted": 5},
        }),
        _ev(et.CASUALTIES_APPLIED, {
            "unit_key": "red_3_corps", "killed": 100, "wounded": 200,
            "troop_after": 12700, "wounded_after": 500, "cause": "BATTLE",
        }),
        _ev(et.WEATHER_CHANGED, {"turn": 1, "old": "CLEAR", "new": "FOG"}),
    ]


# ---------------------------------------------------------------- 回放确定性

def test_reduce_twice_identical():
    """同一事件流 reduce 两次 → 深比较相等且 state_hash 逐字节一致（工程铁律 j）。"""
    events = base_stream()
    s1 = reduce_stream(copy.deepcopy(events), ctx=copy.deepcopy(CTX))
    s2 = reduce_stream(copy.deepcopy(events), ctx=copy.deepcopy(CTX))
    assert s1 == s2
    assert state_hash(s1) == state_hash(s2)
    # 结果可 JSON 序列化（快照落库前提）
    json.dumps(s1, ensure_ascii=False)


def test_apply_event_is_pure():
    """apply_event 不修改入参 state。"""
    events = base_stream()
    state = reduce_stream(events[:3], ctx=CTX)
    frozen = copy.deepcopy(state)
    _ = apply_event(state, events[3])
    assert state == frozen


def test_apply_order_sensitivity():
    """事件顺序不同 → 结果不同（seq 升序是唯一合法序）。"""
    prefix = base_stream()[:3]
    cap_a = _ev(et.CAPACITY_CONSUMED, {"cost": 2, "used_after": 2, "capacity": 10,
                                       "overloaded": False})
    cap_b = _ev(et.CAPACITY_CONSUMED, {"cost": 5, "used_after": 7, "capacity": 10,
                                       "overloaded": False})
    s_ab = reduce_stream(prefix + [cap_a, cap_b], ctx=CTX)
    s_ba = reduce_stream(prefix + [cap_b, cap_a], ctx=CTX)
    assert s_ab["player_view"]["signal_capacity"]["used"] == 7
    assert s_ba["player_view"]["signal_capacity"]["used"] == 2
    assert s_ab != s_ba
    assert state_hash(s_ab) != state_hash(s_ba)


def test_stream_must_start_with_session_created():
    with pytest.raises(ValueError):
        reduce_stream([_ev(et.TURN_STARTED, {"turn": 1, "node_key": "occupy_tucheng",
                                             "weather": "CLEAR",
                                             "available_interventions": []})])


# ---------------------------------------------------------------- 状态推进语义

def test_stream_semantics():
    state = reduce_stream(base_stream(), ctx=CTX)
    assert state["session_status"] == "AI_CONSULTING"  # 自然语言单已提交
    assert state["weather"] == "FOG"
    assert state["player_view"]["hq_threat"] == 35
    assert state["engine"]["hq_threat"] == 35

    # ORDER_ACCEPTED → 单位 posture 1:1 映射，engine 与 pv 同步
    en_unit = next(u for u in state["engine"]["units"] if u["unit_key"] == "red_3_corps")
    pv_unit = next(u for u in state["player_view"]["units"] if u["unit_key"] == "red_3_corps")
    assert en_unit["posture"] == "ATTACK"
    assert pv_unit["posture"] == "ATTACK"
    assert en_unit["troop_current"] == 12700 == pv_unit["troop_current"]

    order = state["player_view"]["pending_orders"][0]
    assert order["status"] == "ACCEPTED"
    assert order["capacity_cost"] == 2


def test_turn_started_resets_signal_capacity():
    events = base_stream() + [
        _ev(et.TURN_STARTED, {"turn": 2, "node_key": "north_setback",
                              "game_date_label": "1935-01-25", "weather": "LIGHT_RAIN",
                              "available_interventions": ["COMMIT_CADRE_REGIMENT"]}, turn=2),
    ]
    state = reduce_stream(events, ctx=CTX)
    assert state["turn"] == 2
    assert state["node_key"] == "north_setback"
    assert state["session_status"] == "BRIEFING"
    for branch in ("engine", "player_view"):
        assert state[branch]["signal_capacity"]["used"] == 0
    assert state["player_view"]["available_interventions"] == ["COMMIT_CADRE_REGIMENT"]


# ---------------------------------------------------------------- 情报双轨隔离

def test_mistranslation_stays_in_engine_only():
    """误译真值只进 engine.mistranslation_ledger；player_view 任何角落无 10000。"""
    state = reduce_stream(base_stream(), ctx=CTX)

    ledger = state["engine"]["mistranslation_ledger"]
    assert ledger == [{"intel_report_id": "r1", "real_troop": ENEMY_REAL_TROOP,
                       "multiplier": 0.6, "revealed": False}]

    pv = state["player_view"]
    # pv 只有 RED 单位（敌军条目结构性不存在）
    assert [u["unit_key"] for u in pv["units"]] == ["red_3_corps"]
    # 敌情只有显示值
    est = pv["enemy_estimates"][0]
    assert est["subject_unit_key"] == "guo_xunqi_group"
    assert est["troop_low"] == 5000 and est["troop_high"] == 6500
    # 真值数字不出现在 pv 序列化的任何角落
    assert str(ENEMY_REAL_TROOP) not in json.dumps(pv, ensure_ascii=False)


def test_intel_verified_updates_pv_without_capacity_change():
    """INTEL_VERIFIED 修正显示值与置信度；容量只由 CAPACITY_CONSUMED 承载（BLOCKER-5）。"""
    events = base_stream() + [
        _ev(et.INTEL_VERIFY_REQUESTED, {"intel_report_id": "r1", "method": "PRISONER",
                                        "capacity_cost": 2, "result_turn": 2}),
        _ev(et.INTEL_VERIFIED, {"intel_report_id": "r1", "method": "PRISONER",
                                "capacity_cost": 2, "old_confidence": 82,
                                "new_confidence": 55,
                                "corrected_estimate": {"scale_text": "恐不止四团",
                                                       "troop_low": 8000,
                                                       "troop_high": 12000}}),
    ]
    state = reduce_stream(events, ctx=CTX)
    report = state["player_view"]["intel_reports"][0]
    assert report["verified"] is True
    assert report["confidence"] == 55
    est = state["player_view"]["enemy_estimates"][0]
    assert (est["troop_low"], est["troop_high"]) == (8000, 12000)
    # 复核请求出队
    assert state["engine"]["pending_verifications"] == []
    # 容量仍是 base_stream 里 CAPACITY_CONSUMED 的 used_after=2（本事件不扣）
    assert state["player_view"]["signal_capacity"]["used"] == 2


# ---------------------------------------------------------------- SESSION_FINISHED 终态映射

@pytest.mark.parametrize(
    ("ending", "expected_status"),
    [
        ("HISTORICAL", "FINISHED_VICTORY"),
        ("EXCELLENT", "FINISHED_VICTORY"),
        ("MASTERSTROKE", "FINISHED_VICTORY"),
        ("PYRRHIC", "FINISHED_VICTORY"),
        ("DEFEAT", "FINISHED_FAILURE"),
    ],
)
def test_session_finished_maps_ending_to_status(ending, expected_status):
    finish = _ev(et.SESSION_FINISHED, {
        "ending_type": ending, "counterfactual_zone": "GREEN",
        "score": {"total": 70, "survival": 25, "casualty": 12, "timing": 11,
                  "intel_handling": 8, "command_quality": 7, "historical_insight": 7},
        "turns_played": 8, "red_troop_ratio": 0.84, "casualties_total": 4100,
    }, turn=8)
    state = reduce_stream(base_stream() + [finish], ctx=CTX)
    assert state["session_status"] == expected_status
    # 终局揭示：误译台账全部 revealed=true
    assert all(item["revealed"] for item in state["engine"]["mistranslation_ledger"])


def test_session_finished_relieved_keeps_player_relieved():
    """ending_type=RELIEVED 保持 PLAYER_RELIEVED 不覆盖（BLOCKER-6）。"""
    events = base_stream() + [
        _ev(et.PLAYER_RELIEVED, {"reason": "多次恶意越界输入，触发解除指挥权",
                                 "final_action": "L4_RELIEVE"}),
        _ev(et.SESSION_FINISHED, {
            "ending_type": "RELIEVED", "counterfactual_zone": "YELLOW",
            "score": {"total": 0, "survival": 0, "casualty": 0, "timing": 0,
                      "intel_handling": 0, "command_quality": 0, "historical_insight": 0},
            "turns_played": 3, "red_troop_ratio": 0.9, "casualties_total": 500,
        }),
    ]
    state = reduce_stream(events, ctx=CTX)
    assert state["session_status"] == "PLAYER_RELIEVED"


def test_session_surrendered_goes_review_then_defeat():
    events = base_stream() + [
        _ev(et.SESSION_SURRENDERED, {"turn": 1, "reason": "损失过大，主动收束本局。"}),
    ]
    state = reduce_stream(events, ctx=CTX)
    assert state["session_status"] == "REVIEW"
    finish = _ev(et.SESSION_FINISHED, {
        "ending_type": "DEFEAT", "counterfactual_zone": "GREEN",
        "score": {"total": 30, "survival": 10, "casualty": 5, "timing": 5,
                  "intel_handling": 4, "command_quality": 3, "historical_insight": 3},
        "turns_played": 1, "red_troop_ratio": 0.95, "casualties_total": 300,
    })
    state = reduce_stream([finish], state=state)
    assert state["session_status"] == "FINISHED_FAILURE"


def test_ending_map_covers_all_non_relieved_endings():
    """映射表与 ending_type_enum 对齐：除 RELIEVED（handler 特判）外全覆盖。"""
    from app.models.enums import EndingType

    non_relieved = {e.value for e in EndingType} - {"RELIEVED"}
    assert set(ENDING_TO_STATUS) == non_relieved
