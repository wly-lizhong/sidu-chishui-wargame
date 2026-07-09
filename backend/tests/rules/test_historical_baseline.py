# -*- coding: utf-8 -*-
"""史实基线（R3 验收）：不接 LLM 自动跑完 8 回合 → HISTORICAL 可达；
事件流可被 reducer 重放出同一 snapshot；BATTLE_TICK v2 契约字段齐全。"""
from __future__ import annotations

from collections import defaultdict

import pytest

from app.services.events import event_types as et
from app.services.events.reducer import reduce_stream
from app.services.events.state_hash import state_hash
from app.services.rules.api import run_historical_baseline
from app.services.rules.defaults import DEFAULT_CONFIG, default_scenario_ctx
from tests.rules.helpers import events_of

SEED = 42
RED_UNITS = {"red_1_corps", "red_2_division", "red_3_corps", "red_5_corps",
             "red_9_corps", "junwei_column", "cadre_regiment"}
THEATER_NODES = {"qinggangpo", "yingpengding", "yongansi", "loufengya",
                 "red5_line", "hq_position", "ferry_road"}
TICK_REQUIRED = {"engagement_id", "tick_no", "game_time", "phase", "front_progress",
                 "hq_threat", "nodes", "units", "is_final"}


@pytest.fixture(scope="module")
def baseline():
    return run_historical_baseline(SEED)


def test_reaches_historical_ending(baseline):
    ending = baseline["ending"]
    assert ending is not None, "8 回合后必须产生 SESSION_FINISHED"
    assert ending["ending_type"] == "HISTORICAL"
    assert ending["counterfactual_zone"] == "GREEN"
    assert ending["turns_played"] == 8
    assert baseline["final_state"]["session_status"] == "FINISHED_VICTORY"


def test_casualties_in_historical_band(baseline):
    benchmark = DEFAULT_CONFIG["endings"]["historical_casualty_benchmark"]
    casualties = baseline["ending"]["casualties_total"]
    assert benchmark["low"] <= casualties <= benchmark["high"], \
        f"史实基线伤亡 {casualties} 应落在 {benchmark['low']}-{benchmark['high']} 带内"


def test_all_red_units_crossed(baseline):
    state = baseline["final_state"]
    crossed = {u["unit_key"] for u in state["engine"]["units"]
               if u["side"] == "RED" and not u["is_offmap"] and u.get("crossed_river")}
    assert crossed == RED_UNITS
    completed = events_of(baseline["events"], et.CROSSING_COMPLETED)
    assert {e["payload"]["unit_key"] for e in completed} == RED_UNITS


def test_score_contract(baseline):
    score = baseline["ending"]["score"]
    assert set(score) == {"total", "survival", "casualty", "timing",
                          "intel_handling", "command_quality", "historical_insight"}
    assert score["total"] == pytest.approx(
        sum(v for k, v in score.items() if k != "total"), abs=0.5)
    assert score["survival"] <= 30.01 and score["casualty"] <= 20.01


def test_battle_tick_v2_contract(baseline):
    ticks = events_of(baseline["events"], et.BATTLE_TICK)
    assert ticks, "青杠坡必须产生 BATTLE_TICK 流"
    per_engagement = defaultdict(int)
    finals = defaultdict(bool)
    for ev in ticks:
        assert ev["visibility"] == "PLAYER"
        p = ev["payload"]
        assert TICK_REQUIRED <= set(p), f"缺字段: {TICK_REQUIRED - set(p)}"
        assert p["phase"] in {"PROBE", "ASSAULT", "CRISIS", "TURNING"}
        assert 0.0 <= p["front_progress"] <= 1.0
        assert 0 <= p["hq_threat"] <= 100
        assert p["game_time"].startswith("1935-01-2")
        for node in p["nodes"]:
            assert node["node_key"] in THEATER_NODES
            assert node["holder"] in {"RED", "CHUAN", "CONTESTED"}
            assert 0.0 <= node["control"] <= 1.0
        for piece in p["units"]:
            assert 0 <= piece["x"] <= 1000 and 0 <= piece["y"] <= 1000
            assert 0 <= piece["strength_pct"] <= 100
        per_engagement[p["engagement_id"]] = max(per_engagement[p["engagement_id"]],
                                                 p["tick_no"])
        if p["is_final"]:
            finals[p["engagement_id"]] = True
    for engagement_id, max_tick in per_engagement.items():
        assert max_tick <= 60, f"{engagement_id} 超过 60 tick 上限"


def test_hq_threat_thresholds_and_interventions(baseline):
    crossed = [e["payload"].get("threshold_crossed")
               for e in events_of(baseline["events"], et.HQ_THREAT_CHANGED)]
    assert "CAUTION_50" in crossed, "史实基线应至少跨越 CAUTION_50"
    max_hq = max(e["payload"]["hq_threat"] for e in events_of(baseline["events"], et.BATTLE_TICK))
    assert max_hq < 100, "史实基线不得触发统帅部突破"
    played = {e["payload"]["intervention_key"]
              for e in events_of(baseline["events"], et.INTERVENTION_PLAYED)}
    assert {"COMMIT_CADRE_REGIMENT", "ZHU_DE_FRONTLINE", "RECALL_RED_2_DIVISION",
            "PARTIAL_WITHDRAW", "PREPARE_WEST_CROSSING"} <= played
    assert played <= set(et.INTERVENTION_KEYS)


def test_event_stream_wellformed(baseline):
    for ev in baseline["events"]:
        assert ev["event_type"] in et.ALL_EVENT_TYPES
        assert ev["visibility"] in {"PLAYER", "REVIEW", "SERVER"}
        assert isinstance(ev["payload"], dict)


def test_enemy_truth_stays_server_side(baseline):
    """敌军移动/伤亡真值走 SERVER；红军走 PLAYER（铁律 h）。"""
    for ev in baseline["events"]:
        if ev["event_type"] in (et.UNIT_MOVED, et.CASUALTIES_APPLIED, et.MORALE_CHANGED):
            unit_key = ev["payload"]["unit_key"]
            expected = "PLAYER" if unit_key in RED_UNITS else "SERVER"
            assert ev["visibility"] == expected, f"{ev['event_type']}:{unit_key}"


def test_replay_reduces_to_same_snapshot(baseline):
    """同一事件流重放必得同一 snapshot（工程铁律 j / M1-4）。"""
    replayed = reduce_stream(baseline["events"], default_scenario_ctx())
    assert state_hash(replayed) == state_hash(baseline["final_state"])


def test_turn_resolved_every_turn(baseline):
    resolved = events_of(baseline["events"], et.TURN_RESOLVED)
    assert [e["payload"]["turn"] for e in resolved] == list(range(1, 9))
    for ev in resolved:
        stats = ev["payload"]["summary_stats"]
        assert set(stats) == {"red_troop_total", "red_troop_ratio", "casualties_this_turn",
                              "morale_avg", "hq_threat"}
    assert "next_turn" not in resolved[-1]["payload"], "终局回合无 next_turn"
