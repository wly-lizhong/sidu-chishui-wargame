# -*- coding: utf-8 -*-
"""确定性：同种子两跑事件列表逐字节一致（工程铁律 j / scenario-mvp §11）。"""
from __future__ import annotations

import copy
import json

from app.services.events.rng import turn_rng
from app.services.events.state_hash import state_hash
from app.services.rules.api import plan_turn, run_battle, run_historical_baseline
from tests.rules.helpers import make_state, move_unit


def _dump(events: list[dict]) -> str:
    return json.dumps(events, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def test_baseline_two_runs_byte_identical():
    r1 = run_historical_baseline(20260706)
    r2 = run_historical_baseline(20260706)
    assert _dump(r1["events"]) == _dump(r2["events"])
    assert state_hash(r1["final_state"]) == state_hash(r2["final_state"])


def test_baseline_different_seeds_diverge():
    # 选一对情报误译分叉的种子（roll<0.35 与否），事件流必然不同
    dumps = {seed: _dump(run_historical_baseline(seed)["events"]) for seed in (1, 3)}
    mistranslated = {
        seed: any(e["event_type"] == "INTEL_MISTRANSLATED"
                  for e in run_historical_baseline(seed)["events"])
        for seed in (1, 3)
    }
    if mistranslated[1] != mistranslated[3]:
        assert dumps[1] != dumps[3]
    else:  # 兜底：至少数值细节（伤亡浮动）不同
        assert dumps[1] != dumps[3]


def test_plan_turn_deterministic_and_pure(config):
    state = make_state(turn=3, node_key="assess_pursuers")
    snapshot_before = copy.deepcopy(state)
    e1 = plan_turn(state, [], config, turn_rng(9, 3))
    e2 = plan_turn(state, [], config, turn_rng(9, 3))
    assert _dump(e1) == _dump(e2)
    assert state == snapshot_before, "plan_turn 不得修改入参 state"


def test_run_battle_deterministic_and_pure(config):
    state = make_state(turn=5, node_key="tucheng_bloody_morning")
    move_unit(state, "guo_xunqi_group", "qinggangpo")
    move_unit(state, "pan_zuo_group", "qinggangpo")
    for unit in state["engine"]["units"]:
        if unit["unit_key"] in ("red_3_corps", "red_5_corps"):
            unit["posture"] = "DEFEND"
    snapshot_before = copy.deepcopy(state)
    interventions = ["COMMIT_CADRE_REGIMENT", "ZHU_DE_FRONTLINE"]
    e1 = run_battle(state, config, turn_rng(5, 5), interventions)
    e2 = run_battle(state, config, turn_rng(5, 5), interventions)
    assert _dump(e1) == _dump(e2)
    assert state == snapshot_before, "run_battle 不得修改入参 state"
    types = {e["event_type"] for e in e1}
    assert {"UNIT_ENGAGED", "BATTLE_TICK", "CASUALTIES_APPLIED",
            "INTERVENTION_PLAYED", "BATTLE_RESOLVED"} <= types


def test_run_battle_rejects_unknown_intervention(config):
    import pytest

    state = make_state(turn=5)
    move_unit(state, "guo_xunqi_group", "qinggangpo")
    with pytest.raises(ValueError):
        run_battle(state, config, turn_rng(5, 5), ["NUKE_FROM_ORBIT"])
