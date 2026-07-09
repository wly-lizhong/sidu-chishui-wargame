# -*- coding: utf-8 -*-
"""rules 层测试公共工具（纯函数，无 DB）。"""
from __future__ import annotations

import copy

from app.services.events import event_types as et
from app.services.events.reducer import apply_event
from app.services.rules.defaults import default_scenario_ctx

SESSION_CREATED_EVENT = {
    "event_type": et.SESSION_CREATED,
    "visibility": "PLAYER",
    "turn": 1,
    "payload": {
        "user_id": "00000000-0000-4000-8000-0000000000aa",
        "scenario_code": "yidu_chishui",
        "scenario_version": "1.0.0",
        "mode": "STANDARD",
        "rng_seed": 42,
    },
}


def make_state(turn: int = 1, node_key: str | None = None) -> dict:
    """内置缺省剧本的初始 state；可直接拨到指定回合（测试专用捷径）。"""
    state = apply_event(None, copy.deepcopy(SESSION_CREATED_EVENT), default_scenario_ctx())
    state["turn"] = turn
    if node_key is not None:
        state["node_key"] = node_key
    state["session_status"] = "ORDERING"
    return state


def move_unit(state: dict, unit_key: str, location_key: str | None) -> None:
    """测试捷径：直接改 engine 单位驻点（并同步 pv 红军条目）。"""
    for unit in state["engine"]["units"]:
        if unit["unit_key"] == unit_key:
            unit["location_key"] = location_key
            unit["march"] = None
    for unit in state["player_view"]["units"]:
        if unit["unit_key"] == unit_key:
            unit["location_key"] = location_key
            unit["march"] = None


def events_of(events: list[dict], event_type: str) -> list[dict]:
    return [e for e in events if e["event_type"] == event_type]
