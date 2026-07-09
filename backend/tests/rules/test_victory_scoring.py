# -*- coding: utf-8 -*-
"""victory/check_ending：失败六条件 + 胜利四层；scoring/compute_score 权重契约。"""
from __future__ import annotations

import pytest

from app.services.rules import scoring, victory
from tests.rules.helpers import make_state


def _finish_turn8(state: dict) -> dict:
    state["turn"] = 8
    state["session_status"] = "WAITING_PLAYER"
    return state


def _cross_all(state: dict) -> None:
    for unit in state["engine"]["units"]:
        if unit["side"] == "RED" and not unit["is_offmap"]:
            unit["crossed_river"] = True
            unit["location_key"] = "gulin_exit"


def _mark_qgp_battle(state: dict) -> None:
    state["engine"]["engagements"].append(
        {"engagement_id": "qgp-5", "location_key": "qinggangpo",
         "status": "RESOLVED", "tick_no": 20})


def _inflict(state: dict, total: int) -> None:
    remaining = total
    for unit in state["engine"]["units"]:
        if unit["side"] == "RED" and not unit["is_offmap"] and remaining > 0:
            hit = min(remaining, unit["troop_current"] // 2)
            unit["troop_current"] -= hit
            remaining -= hit


def test_no_ending_midgame(config):
    assert victory.check_ending(make_state(turn=3), config) is None


def test_failure_hq_breach(config):
    state = make_state(turn=6)
    state["engine"]["hq_threat"] = 100
    ending = victory.check_ending(state, config)
    assert ending["ending_type"] == "DEFEAT"
    assert ending["failure_condition"] == "hq_breached"


def test_failure_troop_ratio(config):
    state = make_state(turn=6)
    _inflict(state, 20000)  # 37500 → 17500 < 60%
    ending = victory.check_ending(state, config)
    assert ending["ending_type"] == "DEFEAT"
    assert ending["failure_condition"] == "troop_ratio"


def test_failure_morale_collapse(config):
    state = make_state(turn=6)
    for unit in state["engine"]["units"]:
        if unit["unit_key"] in ("red_1_corps", "red_3_corps", "red_5_corps"):
            unit["morale"] = 20
    ending = victory.check_ending(state, config)
    assert ending["failure_condition"] == "morale_collapse"


def test_failure_ferries_blocked(config):
    state = make_state(turn=6)
    for site in state["engine"]["crossing_assets"]["sites"]:
        site["blocked_by_enemy"] = True
    ending = victory.check_ending(state, config)
    assert ending["failure_condition"] == "ferries_blocked"


def test_failure_escape_deadline(config):
    state = _finish_turn8(make_state())
    ending = victory.check_ending(state, config)
    assert ending["ending_type"] == "DEFEAT"
    assert ending["failure_condition"] == "escape_deadline"


def test_relieved_mapping(config):
    state = make_state(turn=5)
    state["session_status"] = "PLAYER_RELIEVED"
    ending = victory.check_ending(state, config)
    assert ending["ending_type"] == "RELIEVED"


def test_victory_historical(config):
    state = _finish_turn8(make_state())
    _mark_qgp_battle(state)
    _inflict(state, 3500)  # 史实带 3000-4000
    _cross_all(state)
    ending = victory.check_ending(state, config)
    assert ending["ending_type"] == "HISTORICAL"
    assert ending["counterfactual_zone"] == "GREEN"


def test_victory_excellent(config):
    state = _finish_turn8(make_state())
    _mark_qgp_battle(state)
    _inflict(state, 1000)  # < 3000
    _cross_all(state)
    assert victory.check_ending(state, config)["ending_type"] == "EXCELLENT"


def test_victory_pyrrhic_by_casualties(config):
    state = _finish_turn8(make_state())
    _mark_qgp_battle(state)
    _inflict(state, 6000)  # ≥ 5000
    _cross_all(state)
    assert victory.check_ending(state, config)["ending_type"] == "PYRRHIC"


def test_victory_pyrrhic_by_morale(config):
    state = _finish_turn8(make_state())
    _mark_qgp_battle(state)
    _inflict(state, 3500)
    _cross_all(state)
    for unit in state["engine"]["units"]:
        if unit["side"] == "RED":
            unit["morale"] = 35  # 均值 ≤ 40
    assert victory.check_ending(state, config)["ending_type"] == "PYRRHIC"


def test_victory_masterstroke_yellow_zone(config):
    # 未经青杠坡血战即完成脱离 → 奇谋（YELLOW 反事实标注）
    state = _finish_turn8(make_state())
    _inflict(state, 500)
    _cross_all(state)
    ending = victory.check_ending(state, config)
    assert ending["ending_type"] == "MASTERSTROKE"
    assert ending["counterfactual_zone"] == "YELLOW"


def test_terminal_state_no_reending(config):
    state = _finish_turn8(make_state())
    _cross_all(state)
    state["session_status"] = "FINISHED_VICTORY"
    assert victory.check_ending(state, config) is None


# ---------------------------------------------------------------- scoring

def test_compute_score_weight_contract(config):
    state = _finish_turn8(make_state())
    _mark_qgp_battle(state)
    state["engine"]["engagements"][0]["status"] = "RESOLVED"
    _inflict(state, 3500)
    _cross_all(state)
    score = scoring.compute_score(state, {}, config)
    weights = config["scoring"]["weights"]
    assert set(score) == {"total", "survival", "casualty", "timing",
                          "intel_handling", "command_quality", "historical_insight"}
    for key, weight in weights.items():
        assert 0.0 <= score[key] <= weight * 100 + 1e-6
    assert score["total"] == pytest.approx(
        sum(v for k, v in score.items() if k != "total"), abs=0.5)


def test_compute_score_rewards_low_casualties(config):
    low = _finish_turn8(make_state())
    _mark_qgp_battle(low)
    _inflict(low, 1000)
    _cross_all(low)
    high = _finish_turn8(make_state())
    _mark_qgp_battle(high)
    _inflict(high, 6000)
    _cross_all(high)
    assert scoring.compute_score(low, {}, config)["total"] > \
        scoring.compute_score(high, {}, config)["total"]


def test_compute_score_events_summary_anchors(config):
    state = _finish_turn8(make_state())
    _mark_qgp_battle(state)
    _inflict(state, 3500)
    _cross_all(state)
    base = scoring.compute_score(state, {}, config)
    exposed = scoring.compute_score(
        state, {"mistranslation_exposed_by_player": True, "anchors": {"underestimated_guo": True}},
        config)
    assert exposed["historical_insight"] > base["historical_insight"]
