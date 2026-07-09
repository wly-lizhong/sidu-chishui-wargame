# -*- coding: utf-8 -*-
"""领袖公开版文案库测试（agent-prompts §5.1/§5.2，SCRIPTED_PUBLIC）。

覆盖：8 回合节点毛/周都有文案且全部带剧情化标注；触发 DSL（==/!=/>=/<=/>/<、
&&、||、bool、字符串枚举）求值正确；pick 的 priority 排序 / 排除 / 限量。
"""

from __future__ import annotations

import pytest

from app.services.llm import scripted

#: conventions §5 回合节点注册表（8 个 node_key，一字不差）
NODE_KEYS = [
    "occupy_tucheng", "north_setback", "assess_pursuers", "ambush_qinggangpo",
    "tucheng_bloody_morning", "crisis_intervention", "westward_decision", "cross_chishui",
]

LEADERS = ["mao_zedong", "zhou_enlai"]


# --------------------------------------------------------------------------- #
# 文案库完整性：8 节点 × 2 领袖全覆盖 + 全带标注
# --------------------------------------------------------------------------- #

@pytest.mark.parametrize("leader", LEADERS)
@pytest.mark.parametrize("node_key", NODE_KEYS)
def test_every_node_has_lines_for_each_leader(leader: str, node_key: str):
    entries = scripted.get_entries(leader, node_key)
    assert entries, leader + " 在节点 " + node_key + " 无文案条目"


def test_line_counts_match_spec():
    """§5.2 成品文案：毛泽东 18 条 + 周恩来 16 条 = 34 条。"""
    assert len(scripted.get_entries("mao_zedong")) == 18
    assert len(scripted.get_entries("zhou_enlai")) == 16
    assert len(scripted.load_scripted_lines()) == 34


def test_all_entries_carry_historical_note_and_valid_fields():
    seen_ids = set()
    for entry in scripted.load_scripted_lines():
        # 合规硬约束：每条必带剧情化标注（conventions §8.1）
        assert entry["historical_note"] == scripted.SCRIPTED_HISTORICAL_NOTE, entry["entry_id"]
        assert entry["commander_id"] in LEADERS, entry["entry_id"]
        assert entry["node_key"] in NODE_KEYS, entry["entry_id"]
        assert entry["text"].strip(), entry["entry_id"]
        assert entry["trigger"].get("all"), entry["entry_id"]
        assert isinstance(entry["priority"], int), entry["entry_id"]
        assert entry["entry_id"] not in seen_ids, "entry_id 重复: " + entry["entry_id"]
        seen_ids.add(entry["entry_id"])


# --------------------------------------------------------------------------- #
# 触发 DSL 求值（§5.1，无 eval 白名单实现）
# --------------------------------------------------------------------------- #

def test_dsl_numeric_comparisons():
    trig = {"all": ["hq_threat>=60"]}
    assert scripted.eval_trigger(trig, {"hq_threat": 60}) is True
    assert scripted.eval_trigger(trig, {"hq_threat": 75}) is True
    assert scripted.eval_trigger(trig, {"hq_threat": 59.9}) is False


def test_dsl_or_expression():
    """mao.t7.stoploss.2 触发式：casualty_ratio>=0.15 || hq_threat>=70。"""
    trig = {"all": ["casualty_ratio>=0.15 || hq_threat>=70"]}
    assert scripted.eval_trigger(trig, {"casualty_ratio": 0.2, "hq_threat": 0}) is True
    assert scripted.eval_trigger(trig, {"casualty_ratio": 0.0, "hq_threat": 75}) is True
    assert scripted.eval_trigger(trig, {"casualty_ratio": 0.1, "hq_threat": 10}) is False


def test_dsl_and_expression():
    trig = {"all": ["turn==1 && orders_submitted==0 && player_idle_seconds>=90"]}
    assert scripted.eval_trigger(trig, {"turn": 1, "orders_submitted": 0, "player_idle_seconds": 120}) is True
    assert scripted.eval_trigger(trig, {"turn": 1, "orders_submitted": 1, "player_idle_seconds": 120}) is False


def test_dsl_string_and_bool_atoms():
    assert scripted.eval_trigger(
        {"all": ["event==INTERVENTION_PLAYED && intervention==COMMIT_CADRE_REGIMENT"]},
        {"event": "INTERVENTION_PLAYED", "intervention": "COMMIT_CADRE_REGIMENT"},
    ) is True
    assert scripted.eval_trigger(
        {"all": ["reserve_committed==true && turn==4"]},
        {"reserve_committed": True, "turn": 4},
    ) is True
    assert scripted.eval_trigger(
        {"all": ["feint_ordered==false"]},
        {"feint_ordered": True},
    ) is False
    assert scripted.eval_trigger({"all": ["event!=BRIEFING_SHOWN"]}, {"event": "TURN_STARTED"}) is True


def test_dsl_missing_variable_is_safe_miss():
    """变量缺失视为不命中（安全缺省），不抛异常。"""
    assert scripted.eval_trigger({"all": ["hq_threat>=60"]}, {}) is False
    assert scripted.eval_trigger({"all": []}, {"hq_threat": 99}) is False  # 空触发不命中
    # 类型垃圾同样安全不命中
    assert scripted.eval_trigger({"all": ["hq_threat>=60"]}, {"hq_threat": "很高"}) is False


# --------------------------------------------------------------------------- #
# pick：priority 排序 / 排除 / 限量
# --------------------------------------------------------------------------- #

def test_pick_briefing_shown_returns_top_priority():
    picked = scripted.pick("mao_zedong", "occupy_tucheng", {"event": "BRIEFING_SHOWN"})
    assert len(picked) == 1
    assert picked[0]["entry_id"] == "mao.t1.frame.1"  # priority=10 最高
    assert picked[0]["historical_note"] == scripted.SCRIPTED_HISTORICAL_NOTE


def test_pick_respects_exclusion_set():
    """排除已播条目后取次优（冷却/复读账由规则引擎按 game_events 记）。"""
    state = {"event": "BRIEFING_SHOWN", "turn": 1, "orders_submitted": 0, "player_idle_seconds": 100}
    first = scripted.pick("mao_zedong", "occupy_tucheng", state)
    assert first[0]["entry_id"] == "mao.t1.frame.1"
    second = scripted.pick("mao_zedong", "occupy_tucheng", state, exclude_entry_ids={"mao.t1.frame.1"})
    assert second and second[0]["entry_id"] == "mao.t1.intel.2"


def test_pick_limit_two_per_turn():
    """同一时机命中多条按 priority 取 limit 条（每人每回合上限 2，§5.1）。"""
    state = {"event": "BRIEFING_SHOWN", "turn": 1, "orders_submitted": 0, "player_idle_seconds": 100}
    picked = scripted.pick("mao_zedong", "occupy_tucheng", state, limit=scripted.MAX_LINES_PER_TURN)
    assert len(picked) == 2
    priorities = [e["priority"] for e in picked]
    assert priorities == sorted(priorities, reverse=True)


def test_pick_no_hit_returns_empty():
    assert scripted.pick("zhou_enlai", "cross_chishui", {"event": "TURN_STARTED"}) == []


def test_pick_zhou_rear_guard_reminder():
    """周恩来 t8：渡河开始且未定后卫 → zhou.t8.rear.1（§5.2）。"""
    picked = scripted.pick(
        "zhou_enlai", "cross_chishui",
        {"event": "CROSSING_STARTED", "rear_guard_assigned": False},
    )
    assert picked[0]["entry_id"] == "zhou.t8.rear.1"
    assert "后卫" in picked[0]["text"]


def test_pick_rejects_entry_missing_note(monkeypatch):
    """出口断言：文案缺剧情化标注 → 直接抛错（合规硬闸）。"""
    fake = [{
        "entry_id": "mao.t1.bad.99", "commander_id": "mao_zedong",
        "node_key": "occupy_tucheng", "trigger": {"all": ["turn==1"]},
        "priority": 99, "cooldown_turns": 1, "max_plays_per_session": 1,
        "text": "缺标注的坏条目",
        # historical_note 缺失
    }]
    monkeypatch.setattr(scripted, "_lines_cache", fake)
    with pytest.raises(ValueError):
        scripted.pick("mao_zedong", "occupy_tucheng", {"turn": 1})


def test_scripted_module_has_no_llm_surface():
    """结构性不可达：scripted 模块公开接口不含任何 model/provider 参数。"""
    import inspect

    for func in (scripted.pick, scripted.get_entries, scripted.eval_trigger, scripted.load_scripted_lines):
        params = set(inspect.signature(func).parameters)
        assert not params & {"model", "provider", "router", "llm"}, func.__name__
