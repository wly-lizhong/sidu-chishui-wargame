"""reducer：event → state 纯函数（data-model §5.2 全表）。

- `apply_event(state, event, ctx=None) -> state`：不修改入参，返回新 state。
- `reduce_stream(events, ctx=None, state=None) -> state`：seq 升序逐个 apply。
- 同一事件流 reduce 两次必须得到完全相同的 state（回放确定性，工程铁律 j）。

事件 dict 形状：{"event_type": str, "visibility": "PLAYER|REVIEW|SERVER", "payload": dict}
（可选 "turn" / "seq" / "actor"；seq/id 由 append 层分配。）

state 结构 = data-model §5.1：顶层 schema_version/turn/node_key/session_status/weather[/game_time]
+ engine（真值区，永不出网）+ player_view（玩家视图，API 唯一出口）。
"""
from __future__ import annotations

import copy
from collections.abc import Iterable
from typing import Any

from app.services.events import event_types as et

SCHEMA_VERSION = 1

# SESSION_FINISHED：ending_type → session_status 终态映射（BLOCKER-6 裁决）
ENDING_TO_STATUS: dict[str, str] = {
    "HISTORICAL": "FINISHED_VICTORY",
    "EXCELLENT": "FINISHED_VICTORY",
    "MASTERSTROKE": "FINISHED_VICTORY",
    "PYRRHIC": "FINISHED_VICTORY",
    "DEFEAT": "FINISHED_FAILURE",
    # RELIEVED：保持 PLAYER_RELIEVED 不覆盖（在 handler 内特判）
}

# player_view.units 的字段白名单（data-model §5.1 $defs.UnitState）
_PV_UNIT_FIELDS = (
    "unit_key", "name", "side", "echelon", "commander_key", "posture", "location_key",
    "march", "troop_initial", "troop_current", "ammo", "food", "fatigue", "morale",
    "wounded", "engaged", "destroyed", "crossed_river", "is_offmap",
)


def _pv_unit(unit: dict) -> dict:
    """engine unit → 玩家可见 UnitState 投影（仅白名单字段）。"""
    return {k: unit.get(k) for k in _PV_UNIT_FIELDS}


def _clamp(v: int | float, lo: int = 0, hi: int = 100) -> int:
    return int(max(lo, min(hi, v)))


def _find(items: list[dict], key: str, value: Any) -> dict | None:
    for it in items:
        if it.get(key) == value:
            return it
    return None


def _sync_pv_unit(state: dict, unit_key: str) -> None:
    """engine 单位变更后同步 pv（仅 RED 单位在 pv 中存在）。"""
    en_unit = _find(state["engine"]["units"], "unit_key", unit_key)
    if en_unit is None or en_unit.get("side") != "RED":
        return
    pv_units = state["player_view"]["units"]
    pv_unit = _find(pv_units, "unit_key", unit_key)
    projected = _pv_unit(en_unit)
    if pv_unit is None:
        pv_units.append(projected)
    else:
        pv_unit.clear()
        pv_unit.update(projected)


def build_initial_state(payload: dict, ctx: dict) -> dict:
    """SESSION_CREATED：从剧本上下文构建整棵 state。

    ctx = {"config": scenarios.config, "units": [scenario_units 行 dict],
           "nodes": [{turn, node_key, objectives?, interventions?}, ...]}
    同 payload + 同 ctx（剧本随 version 冻结）→ 同 state，回放确定。
    """
    config = ctx.get("config") or {}
    nodes = sorted(ctx.get("nodes") or [], key=lambda n: n.get("turn", 0))
    first_node = nodes[0] if nodes else {}
    node_key = first_node.get("node_key", "occupy_tucheng")

    weather_schedule = config.get("weather_schedule") or {}
    weather = weather_schedule.get("1", "CLEAR")

    sc_cfg = config.get("signal_capacity") or {}
    signal_capacity = {
        "turn_capacity": int(sc_cfg.get("per_turn_base", 10)),
        "used": 0,
        "overloaded": False,
        "delay_chance": 0.0,
    }

    crossing_cfg = (config.get("crossing") or {}).get("sites") or {}
    sites = []
    for loc_key in sorted(crossing_cfg):
        props = crossing_cfg[loc_key] or {}
        sites.append({
            "location_key": loc_key,
            "boats": int(props.get("initial_boats", 0)),
            "boat_capacity_per_hour": int(props.get("boat_capacity_per_hour", 0)),
            "bridge_status": "NONE",
            "bridge_progress_hours": 0.0,
            "blocked_by_enemy": False,
        })
    crossing_assets = {"sites": sites}

    en_units: list[dict] = []
    for su in ctx.get("units") or []:
        stats = su.get("initial_stats") or {}
        en_units.append({
            "unit_key": su["unit_key"],
            "name": su.get("name", su["unit_key"]),
            "side": su["side"],
            "echelon": su["echelon"],
            "commander_key": su.get("commander_key"),
            "parent_unit_key": su.get("parent_unit_key"),
            "posture": "REST",
            "location_key": su.get("initial_location_key"),
            "march": None,
            "troop_initial": int(stats.get("troop", 0)),
            "troop_current": int(stats.get("troop", 0)),
            "ammo": int(stats.get("ammo", 50)),
            "food": int(stats.get("food", 50)),
            "fatigue": int(stats.get("fatigue", 0)),
            "morale": int(stats.get("morale", 50)),
            "wounded": int(stats.get("wounded", 0)),
            "training": float(stats.get("training", 1.0)),
            "equipment": float(stats.get("equipment", 1.0)),
            "engaged": False,
            "destroyed": False,
            "crossed_river": False,
            "is_offmap": bool(su.get("is_offmap", False)),
        })

    objectives = [
        {"key": o.get("key"), "text": o.get("text"), "done": False}
        for o in (first_node.get("objectives") or [])
    ]

    rng_seed = payload.get("rng_seed", 0)

    return {
        "schema_version": SCHEMA_VERSION,
        "turn": 1,
        "node_key": node_key,
        "session_status": "CREATED",
        "weather": weather,
        "engine": {
            "units": en_units,
            "hq_threat": 0,
            "hq_threat_components": {
                "enemy_position_progress": 0,
                "red_line_break": 0,
                "morale_drop": 0,
                "reserve_depleted": 0,
            },
            "signal_capacity": copy.deepcopy(signal_capacity),
            "crossing_assets": copy.deepcopy(crossing_assets),
            "pressure_clock": {
                "xue_yue_pressure": 0,
                "jiang_escalation_level": 0,
                "warlord_friction": 0,
            },
            "mistranslation_ledger": [],
            "pending_verifications": [],
            "rng_state": f"{rng_seed}:0",
            "engagements": [],
            "enemy_ai_memo": {},
        },
        "player_view": {
            "units": [_pv_unit(u) for u in en_units if u["side"] == "RED"],
            "enemy_estimates": [],
            "intel_reports": [],
            "hq_threat": 0,
            "signal_capacity": copy.deepcopy(signal_capacity),
            "crossing_assets": copy.deepcopy(crossing_assets),
            "pending_orders": [],
            "council": {"active": False},
            "objectives": objectives,
            "available_interventions": [],
            "recent_telegram_ids": [],
        },
    }


# ---------------------------------------------------------------- handlers

def _h_session_created(state: dict | None, payload: dict, event: dict, ctx: dict | None) -> dict:
    if ctx is None:
        raise ValueError("SESSION_CREATED 需要剧本上下文 ctx（config/units/nodes）")
    return build_initial_state(payload, ctx)


def _h_turn_started(state: dict, payload: dict, event: dict, ctx: dict | None) -> dict:
    state["turn"] = payload["turn"]
    state["node_key"] = payload["node_key"]
    state["weather"] = payload.get("weather", state["weather"])
    state["session_status"] = "BRIEFING"
    for branch in ("engine", "player_view"):
        sc = state[branch]["signal_capacity"]
        sc["used"] = 0
        sc["overloaded"] = False
        sc["delay_chance"] = 0.0
    state["player_view"]["available_interventions"] = list(
        payload.get("available_interventions", [])
    )
    return state


def _h_briefing_shown(state: dict, payload: dict, event: dict, ctx: dict | None) -> dict:
    state["session_status"] = "ORDERING"
    return state


def _h_intel_received(state: dict, payload: dict, event: dict, ctx: dict | None) -> dict:
    pv = state["player_view"]
    report_id = payload["intel_report_id"]
    pv["intel_reports"].append({
        "intel_report_id": report_id,
        "turn": event.get("turn", state["turn"]),
        "source": payload["source"],
        "headline": payload["headline"],
        "confidence": payload["confidence"],
        "verified": False,
    })
    subject = payload.get("subject_unit_key")
    if subject:
        estimate = payload.get("estimate") or {}
        entry = {
            "subject_unit_key": subject,
            "scale_text": estimate.get("scale_text", ""),
            "troop_low": estimate.get("troop_low"),
            "troop_high": estimate.get("troop_high"),
            "last_known_location_key": payload.get("location_key"),
            "direction": estimate.get("direction"),
            "confidence": payload["confidence"],
            "based_on_report_ids": [report_id],
        }
        existing = _find(pv["enemy_estimates"], "subject_unit_key", subject)
        if existing is None:
            pv["enemy_estimates"].append(entry)
        else:
            entry["based_on_report_ids"] = existing["based_on_report_ids"] + [report_id]
            existing.clear()
            existing.update(entry)
    return state


def _h_intel_mistranslated(state: dict, payload: dict, event: dict, ctx: dict | None) -> dict:
    state["engine"]["mistranslation_ledger"].append({
        "intel_report_id": payload["intel_report_id"],
        "real_troop": payload["real_troop"],
        "multiplier": payload.get("multiplier"),
        "revealed": False,
    })
    # pv 不变（玩家不知）
    return state


def _h_intel_verified(state: dict, payload: dict, event: dict, ctx: dict | None) -> dict:
    pv = state["player_view"]
    report_id = payload["intel_report_id"]
    report = _find(pv["intel_reports"], "intel_report_id", report_id)
    if report is not None:
        report["verified"] = True
        report["confidence"] = payload["new_confidence"]
    corrected = payload.get("corrected_estimate")
    if corrected:
        for est in pv["enemy_estimates"]:
            if report_id in est.get("based_on_report_ids", []):
                est["scale_text"] = corrected.get("scale_text", est["scale_text"])
                if corrected.get("troop_low") is not None:
                    est["troop_low"] = corrected["troop_low"]
                if corrected.get("troop_high") is not None:
                    est["troop_high"] = corrected["troop_high"]
                est["confidence"] = payload["new_confidence"]
                sup = payload.get("superseding_report_id")
                if sup and sup not in est["based_on_report_ids"]:
                    est["based_on_report_ids"].append(sup)
    # 容量不在此扣（BLOCKER-5：只由 CAPACITY_CONSUMED 承载）
    state["engine"]["pending_verifications"] = [
        p for p in state["engine"]["pending_verifications"]
        if p.get("intel_report_id") != report_id
    ]
    return state


def _h_intel_verify_requested(state: dict, payload: dict, event: dict, ctx: dict | None) -> dict:
    state["engine"]["pending_verifications"].append({
        "intel_report_id": payload["intel_report_id"],
        "method": payload["method"],
        "capacity_cost": payload["capacity_cost"],
        "result_turn": payload["result_turn"],
    })
    # 容量扣减走同批 CAPACITY_CONSUMED，本事件不改容量
    return state


def _h_order_submitted(state: dict, payload: dict, event: dict, ctx: dict | None) -> dict:
    state["player_view"]["pending_orders"].append({
        "order_id": payload["order_id"],
        "status": "SUBMITTED",
        "items": [],
        "capacity_cost": None,
    })
    if payload.get("source") == "NATURAL_LANGUAGE":
        state["session_status"] = "AI_CONSULTING"
    return state


def _pending_order(state: dict, order_id: str) -> dict | None:
    return _find(state["player_view"]["pending_orders"], "order_id", order_id)


def _h_order_parsed(state: dict, payload: dict, event: dict, ctx: dict | None) -> dict:
    order = _pending_order(state, payload["order_id"])
    if order is not None:
        order["items"] = payload.get("items", [])
        order["status"] = "PARSED"
    return state


def _h_order_accepted(state: dict, payload: dict, event: dict, ctx: dict | None) -> dict:
    order = _pending_order(state, payload["order_id"])
    if order is None:
        return state
    order["status"] = "ACCEPTED"
    order["capacity_cost"] = payload.get("capacity_cost")
    if payload.get("effective_turn") is not None:
        order["effective_turn"] = payload["effective_turn"]
    item_ids = set(payload.get("item_ids", []))
    for item in order.get("items", []):
        if item_ids and item.get("item_id") not in item_ids:
            continue
        unit = _find(state["engine"]["units"], "unit_key", item.get("target_unit"))
        if unit is not None and item.get("action"):
            unit["posture"] = item["action"]  # order_action → unit_posture 同值域 1:1
            _sync_pv_unit(state, unit["unit_key"])
    return state


def _h_order_rejected(state: dict, payload: dict, event: dict, ctx: dict | None) -> dict:
    order = _pending_order(state, payload["order_id"])
    if order is not None:
        order["status"] = "REJECTED"  # 保留供玩家改单
    return state


def _h_capacity_consumed(state: dict, payload: dict, event: dict, ctx: dict | None) -> dict:
    for branch in ("engine", "player_view"):
        sc = state[branch]["signal_capacity"]
        sc["used"] = payload["used_after"]
        sc["overloaded"] = payload.get("overloaded", False)
        if payload.get("delay_chance") is not None:
            sc["delay_chance"] = payload["delay_chance"]
    return state


def _h_suborder_dispatched(state: dict, payload: dict, event: dict, ctx: dict | None) -> dict:
    order = _pending_order(state, payload["parent_order_id"])
    if order is not None:
        order.setdefault("suborders", []).extend(payload.get("suborders", []))
    return state


def _h_council_convened(state: dict, payload: dict, event: dict, ctx: dict | None) -> dict:
    state["player_view"]["council"] = {
        "active": True,
        "council_meeting_id": payload["council_meeting_id"],
        "topic": payload["topic"],
        "status": "CONVENED",
        "statements_count": 0,
        "options": [],
    }
    state["session_status"] = "AI_CONSULTING"
    cost = payload.get("capacity_cost", 0)
    for branch in ("engine", "player_view"):
        state[branch]["signal_capacity"]["used"] += cost
    return state


def _h_council_statement(state: dict, payload: dict, event: dict, ctx: dict | None) -> dict:
    council = state["player_view"]["council"]
    council["statements_count"] = council.get("statements_count", 0) + 1
    council["status"] = "IN_PROGRESS"
    return state


def _h_council_resolved(state: dict, payload: dict, event: dict, ctx: dict | None) -> dict:
    council = state["player_view"]["council"]
    state["player_view"]["council"] = {
        "active": False,
        "council_meeting_id": payload["council_meeting_id"],
        "topic": council.get("topic"),
        "status": "RESOLVED",
        "statements_count": council.get("statements_count", 0),
        "options": payload.get("options", []),
    }
    state["session_status"] = "ORDERING"  # 回到下令期（api-contract §2.3.12）
    return state


def _h_unit_moved(state: dict, payload: dict, event: dict, ctx: dict | None) -> dict:
    unit = _find(state["engine"]["units"], "unit_key", payload["unit_key"])
    if unit is None:
        return state
    kind = payload["movement_kind"]
    if kind == "DEPART":
        unit["location_key"] = None
        unit["march"] = payload.get("march")
    elif kind == "PROGRESS":
        if payload.get("march") is not None:
            unit["march"] = payload["march"]
    elif kind == "ARRIVE":
        unit["location_key"] = payload.get("to_location_key")
        unit["march"] = None
    if payload.get("fatigue_delta"):
        unit["fatigue"] = _clamp(unit.get("fatigue", 0) + payload["fatigue_delta"])
    _sync_pv_unit(state, unit["unit_key"])
    return state


def _h_unit_engaged(state: dict, payload: dict, event: dict, ctx: dict | None) -> dict:
    keys = list(payload.get("attacker_keys", [])) + list(payload.get("defender_keys", []))
    for key in keys:
        unit = _find(state["engine"]["units"], "unit_key", key)
        if unit is not None:
            unit["engaged"] = True
            _sync_pv_unit(state, key)
    state["engine"]["engagements"].append({
        "engagement_id": payload["engagement_id"],
        "location_key": payload["location_key"],
        "status": "ACTIVE",
        "tick_no": 0,
    })
    state["session_status"] = "BATTLE_THEATER"
    return state


def _h_battle_tick(state: dict, payload: dict, event: dict, ctx: dict | None) -> dict:
    eng = _find(state["engine"]["engagements"], "engagement_id", payload["engagement_id"])
    if eng is not None:
        eng["tick_no"] = payload["tick_no"]
        eng["phase"] = payload["phase"]
        eng["front_progress"] = payload["front_progress"]
        eng["nodes"] = payload.get("nodes", eng.get("nodes", []))
    for unit_key, delta in (payload.get("ammo_delta") or {}).items():
        unit = _find(state["engine"]["units"], "unit_key", unit_key)
        if unit is not None:
            unit["ammo"] = _clamp(unit.get("ammo", 0) + delta)
            _sync_pv_unit(state, unit_key)
    for unit_key, delta in (payload.get("morale_delta") or {}).items():
        unit = _find(state["engine"]["units"], "unit_key", unit_key)
        if unit is not None:
            unit["morale"] = _clamp(unit.get("morale", 0) + delta)
            _sync_pv_unit(state, unit_key)
    state["engine"]["hq_threat"] = payload["hq_threat"]
    state["player_view"]["hq_threat"] = payload["hq_threat"]
    # casualties 为累计估值仅供显示；units[]/events[] 纯演出，不改持久 state
    return state


def _set_postures(state: dict, unit_keys: Iterable[str], posture: str) -> None:
    for key in unit_keys:
        unit = _find(state["engine"]["units"], "unit_key", key)
        if unit is not None:
            unit["posture"] = posture
            _sync_pv_unit(state, key)


def _engaged_red_keys(state: dict) -> list[str]:
    return [
        u["unit_key"] for u in state["engine"]["units"]
        if u.get("side") == "RED" and u.get("engaged")
    ]


def _h_intervention_played(state: dict, payload: dict, event: dict, ctx: dict | None) -> dict:
    key = payload["intervention_key"]
    params = payload.get("params") or {}
    if key == "COMMIT_CADRE_REGIMENT":
        _set_postures(state, ["cadre_regiment"], "ATTACK")
        state["engine"]["reserve_depleted"] = True
    elif key == "ZHU_DE_FRONTLINE":
        state["engine"]["enemy_ai_memo"]["zhu_de_frontline"] = True
    elif key == "RECALL_RED_2_DIVISION":
        unit = _find(state["engine"]["units"], "unit_key", "red_2_division")
        if unit is not None:
            unit["posture"] = "MARCH"
            march = params.get("march")
            if march is None:
                origin = unit.get("location_key") or "huangpidong"
                march = {
                    "path": [origin, "qinggangpo"],
                    "leg_index": 0,
                    "leg_progress": 0.0,
                    "forced": True,
                }
            unit["location_key"] = None
            unit["march"] = march
            _sync_pv_unit(state, "red_2_division")
    elif key == "CONTINUE_ASSAULT":
        _set_postures(state, params.get("unit_keys") or _engaged_red_keys(state), "ATTACK")
    elif key == "PARTIAL_WITHDRAW":
        _set_postures(state, params.get("unit_keys") or _engaged_red_keys(state), "WITHDRAW")
    elif key == "PREPARE_WEST_CROSSING":
        _set_postures(state, params.get("unit_keys") or ["junwei_column"], "PREPARE_CROSSING")
    return state


def _h_hq_threat_changed(state: dict, payload: dict, event: dict, ctx: dict | None) -> dict:
    state["engine"]["hq_threat"] = payload["new"]
    state["player_view"]["hq_threat"] = payload["new"]
    state["engine"]["hq_threat_components"] = dict(payload.get("components", {}))
    return state


def _h_casualties_applied(state: dict, payload: dict, event: dict, ctx: dict | None) -> dict:
    unit = _find(state["engine"]["units"], "unit_key", payload["unit_key"])
    if unit is not None:
        unit["troop_current"] = payload["troop_after"]
        unit["wounded"] = payload["wounded_after"]
        _sync_pv_unit(state, unit["unit_key"])
    return state


def _h_resource_changed(state: dict, payload: dict, event: dict, ctx: dict | None) -> dict:
    scope = payload["scope"]
    resource = payload["resource"]
    after = payload["after"]
    if scope == "UNIT":
        unit = _find(state["engine"]["units"], "unit_key", payload.get("unit_key"))
        if unit is not None and resource in ("AMMO", "FOOD"):
            unit[resource.lower()] = _clamp(after)
            _sync_pv_unit(state, unit["unit_key"])
    else:  # SESSION
        if resource in ("BOATS", "BRIDGE_PROGRESS"):
            for branch in ("engine", "player_view"):
                site = _find(
                    state[branch]["crossing_assets"]["sites"],
                    "location_key",
                    payload.get("location_key"),
                )
                if site is not None:
                    if resource == "BOATS":
                        site["boats"] = int(after)
                    else:
                        site["bridge_progress_hours"] = float(after)
        elif resource == "SIGNAL_CAPACITY":
            for branch in ("engine", "player_view"):
                state[branch]["signal_capacity"]["turn_capacity"] = int(after)
    return state


def _h_morale_changed(state: dict, payload: dict, event: dict, ctx: dict | None) -> dict:
    unit = _find(state["engine"]["units"], "unit_key", payload["unit_key"])
    if unit is not None:
        unit["morale"] = _clamp(payload["after"])
        _sync_pv_unit(state, unit["unit_key"])
    return state


def _h_battle_resolved(state: dict, payload: dict, event: dict, ctx: dict | None) -> dict:
    eng = _find(state["engine"]["engagements"], "engagement_id", payload["engagement_id"])
    if eng is not None:
        eng["status"] = "RESOLVED"
    for unit in state["engine"]["units"]:
        if unit.get("engaged"):
            unit["engaged"] = False
            _sync_pv_unit(state, unit["unit_key"])
    # 离开 BATTLE_THEATER：交给回合结算流程收尾（TURN_RESOLVED → WAITING_PLAYER）
    state["session_status"] = "RESOLVING"
    return state


def _h_crossing_started(state: dict, payload: dict, event: dict, ctx: dict | None) -> dict:
    _set_postures(state, payload.get("unit_keys", []), "PREPARE_CROSSING")
    if payload.get("method") == "PONTOON":
        for branch in ("engine", "player_view"):
            site = _find(
                state[branch]["crossing_assets"]["sites"],
                "location_key",
                payload["site_location_key"],
            )
            if site is not None:
                site["bridge_status"] = "BUILDING"
    return state


def _h_crossing_completed(state: dict, payload: dict, event: dict, ctx: dict | None) -> dict:
    unit = _find(state["engine"]["units"], "unit_key", payload["unit_key"])
    if unit is not None:
        unit["crossed_river"] = True
        unit["location_key"] = "gulin_exit"
        unit["march"] = None
        _sync_pv_unit(state, unit["unit_key"])
    return state


def _h_turn_resolved(state: dict, payload: dict, event: dict, ctx: dict | None) -> dict:
    state["session_status"] = "WAITING_PLAYER"
    return state


def _h_player_relieved(state: dict, payload: dict, event: dict, ctx: dict | None) -> dict:
    state["session_status"] = "PLAYER_RELIEVED"
    return state


def _h_session_surrendered(state: dict, payload: dict, event: dict, ctx: dict | None) -> dict:
    state["session_status"] = "REVIEW"  # ending 待定为 DEFEAT（generate_replay 时定终）
    return state


def _h_session_finished(state: dict, payload: dict, event: dict, ctx: dict | None) -> dict:
    ending = payload["ending_type"]
    if ending == "RELIEVED":
        # 保持 PLAYER_RELIEVED 不覆盖（BLOCKER-6）
        pass
    else:
        state["session_status"] = ENDING_TO_STATUS[ending]
    for item in state["engine"]["mistranslation_ledger"]:
        item["revealed"] = True  # REVIEW 揭示副本由结算流程补发
    return state


def _h_order_delayed(state: dict, payload: dict, event: dict, ctx: dict | None) -> dict:
    order = _pending_order(state, payload["order_id"])
    if order is not None:
        order["status"] = "DELAYED"
        base = order.get("effective_turn", event.get("turn", state["turn"]))
        order["effective_turn"] = base + payload["delay_turns"]
    return state


def _h_order_garbled(state: dict, payload: dict, event: dict, ctx: dict | None) -> dict:
    overrides = state["engine"].setdefault("order_overrides", {})
    overrides[f"{payload['order_id']}:{payload['item_id']}"] = {"garbled": payload["garbled"]}
    # pv.pending_orders 仍显示原命令（玩家以为发对了）
    return state


def _h_order_lost(state: dict, payload: dict, event: dict, ctx: dict | None) -> dict:
    overrides = state["engine"].setdefault("order_overrides", {})
    overrides[f"{payload['order_id']}:{payload['item_id']}"] = {"lost": True}
    # pv 不变，status 停在 DISPATCHED
    return state


def _h_weather_changed(state: dict, payload: dict, event: dict, ctx: dict | None) -> dict:
    state["weather"] = payload["new"]
    return state


def _h_noop(state: dict, payload: dict, event: dict, ctx: dict | None) -> dict:
    return state


_HANDLERS: dict[str, Any] = {
    et.SESSION_CREATED: _h_session_created,
    et.TURN_STARTED: _h_turn_started,
    et.BRIEFING_SHOWN: _h_briefing_shown,
    et.INTEL_RECEIVED: _h_intel_received,
    et.INTEL_MISTRANSLATED: _h_intel_mistranslated,
    et.INTEL_VERIFIED: _h_intel_verified,
    et.INTEL_VERIFY_REQUESTED: _h_intel_verify_requested,
    et.ORDER_SUBMITTED: _h_order_submitted,
    et.ORDER_PARSED: _h_order_parsed,
    et.ORDER_ACCEPTED: _h_order_accepted,
    et.ORDER_REJECTED: _h_order_rejected,
    et.CAPACITY_CONSUMED: _h_capacity_consumed,
    et.COMMANDER_ADVICE: _h_noop,
    et.COMMANDER_OBJECTION: _h_noop,
    et.SUBORDER_DISPATCHED: _h_suborder_dispatched,
    et.COUNCIL_CONVENED: _h_council_convened,
    et.COUNCIL_STATEMENT: _h_council_statement,
    et.COUNCIL_RESOLVED: _h_council_resolved,
    et.TELEGRAM_SENT: _h_noop,
    et.UNIT_MOVED: _h_unit_moved,
    et.UNIT_ENGAGED: _h_unit_engaged,
    et.BATTLE_TICK: _h_battle_tick,
    et.INTERVENTION_PLAYED: _h_intervention_played,
    et.HQ_THREAT_CHANGED: _h_hq_threat_changed,
    et.CASUALTIES_APPLIED: _h_casualties_applied,
    et.RESOURCE_CHANGED: _h_resource_changed,
    et.MORALE_CHANGED: _h_morale_changed,
    et.BATTLE_RESOLVED: _h_battle_resolved,
    et.CROSSING_STARTED: _h_crossing_started,
    et.CROSSING_COMPLETED: _h_crossing_completed,
    et.TURN_RESOLVED: _h_turn_resolved,
    et.SAFETY_TRIGGERED: _h_noop,
    et.PLAYER_RELIEVED: _h_player_relieved,
    et.SESSION_SURRENDERED: _h_session_surrendered,
    et.SESSION_FINISHED: _h_session_finished,
    et.ORDER_DELAYED: _h_order_delayed,
    et.ORDER_GARBLED: _h_order_garbled,
    et.ORDER_LOST: _h_order_lost,
    et.WEATHER_CHANGED: _h_weather_changed,
    et.REPLAY_GENERATED: _h_noop,
    et.LLM_FALLBACK_APPLIED: _h_noop,
}


def apply_event(state: dict | None, event: dict, ctx: dict | None = None) -> dict:
    """纯函数：不修改入参 state，返回新 state。未知 event_type 不改 state。"""
    event_type = event["event_type"]
    payload = event.get("payload") or {}
    handler = _HANDLERS.get(event_type)
    if handler is None:
        return copy.deepcopy(state) if state is not None else state  # 未列 = 不改 state
    if event_type == et.SESSION_CREATED:
        return handler(state, payload, event, ctx)
    if state is None:
        raise ValueError(f"事件流必须以 SESSION_CREATED 开头（got {event_type}）")
    return handler(copy.deepcopy(state), payload, event, ctx)


def reduce_stream(
    events: Iterable[dict], ctx: dict | None = None, state: dict | None = None
) -> dict:
    """按 seq 升序 reduce 事件流。state=None 时流首事件必须是 SESSION_CREATED。"""
    for event in events:
        state = apply_event(state, event, ctx)
    if state is None:
        raise ValueError("空事件流且未提供初始 state")
    return state
