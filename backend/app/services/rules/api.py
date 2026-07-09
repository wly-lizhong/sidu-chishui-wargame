# -*- coding: utf-8 -*-
"""规则引擎顶层接口（唯一裁判，集成层按固定签名调用）：

- plan_turn(state, orders, config, rng) -> list[dict]
    一个战略回合的全部结算事件：在途行军/情报（含 35% 旅团误译）/容量结算
    （过载 delay_chance=(used-capacity)×8% 触发 ORDER_DELAYED/GARBLED/LOST）/
    敌方行动/移动/接敌（青杠坡剧场或一般接触战）/干预/渡河/资源消耗/士气疲劳/
    胜负检查/TURN_RESOLVED[/SESSION_FINISHED]。
- run_battle(state, config, rng, interventions) -> list[dict]（theater.run_battle）
- check_ending(state, config) -> dict|None（victory.check_ending）
- compute_score(state, events_summary, config) -> dict（scoring.compute_score）

事件 dict 形状：{"event_type", "visibility", "turn", "payload"}（seq/id 由 append 层分配）。
一切随机只来自调用方注入的 rng（random.Random(f"{rng_seed}:{turn}")）；
内部用 app.services.events.reducer 推演工作副本，保证产出事件可被同一 reducer 消费。
"""
from __future__ import annotations

import copy

from app.services.events import event_types as et
from app.services.events.reducer import apply_event
from app.services.events.rng import turn_rng
from app.services.rules import capacity as capacity_mod
from app.services.rules import combat, intel, movement, scoring, theater, victory
from app.services.rules.defaults import (
    DEFAULT_CONFIG,
    DEFAULT_HISTORICAL_SCRIPT,
    NODE_BY_TURN,
    default_scenario_ctx,
)

check_ending = victory.check_ending
compute_score = scoring.compute_score
run_battle = theater.run_battle

TERMINAL_STATUSES = frozenset({"FINISHED_VICTORY", "FINISHED_FAILURE", "PLAYER_RELIEVED"})
FERRY_SITES = ("hunxikou", "caijiatuo", "yuanhou")
NIGHT_TURNS = frozenset({7})
_DAY_CROSSING_HOURS = 14.0
_NIGHT_CROSSING_HOURS = 3.0


class _Emitter:
    """事件累积器：emit 即 append + reducer 推演（工作副本），不修改入参 state。"""

    def __init__(self, state: dict):
        self.state = copy.deepcopy(state)
        self.events: list[dict] = []

    def emit(self, event: dict) -> None:
        self.events.append(event)
        self.state = apply_event(self.state, event)

    def emit_all(self, events: list[dict]) -> None:
        for ev in events:
            self.emit(ev)


def _units_by_key(state: dict) -> dict[str, dict]:
    return {u["unit_key"]: u for u in state["engine"]["units"]}


def _on_map(unit: dict) -> bool:
    return (not unit.get("is_offmap") and int(unit.get("troop_current", 0)) > 0
            and not unit.get("crossed_river") and not unit.get("destroyed"))


def _move_events(em: _Emitter, unit_key: str, dst: str, locations: dict, config: dict,
                 turn: int, priority: str = "NORMAL", forced: bool = False) -> bool:
    """行军事件对（DEPART+ARRIVE，M1 回合内到达）；visibility 按阵营。"""
    unit = _units_by_key(em.state).get(unit_key)
    if unit is None or unit.get("location_key") in (None, dst) or not _on_map(unit):
        return False
    plan = movement.march_plan(locations, unit, dst, em.state.get("weather", "CLEAR"),
                               priority, config, night=turn in NIGHT_TURNS, forced=forced)
    visibility = "PLAYER" if unit.get("side") == "RED" else "SERVER"
    src = unit["location_key"]
    em.emit({"event_type": et.UNIT_MOVED, "visibility": visibility, "turn": turn,
             "payload": {"unit_key": unit_key, "movement_kind": "DEPART",
                         "from_location_key": src, "to_location_key": dst,
                         "march": {"path": plan["path"], "leg_index": 0, "leg_progress": 0.0,
                                   "eta_hours": plan["total_hours"],
                                   "night": turn in NIGHT_TURNS, "forced": forced}}})
    em.emit({"event_type": et.UNIT_MOVED, "visibility": visibility, "turn": turn,
             "payload": {"unit_key": unit_key, "movement_kind": "ARRIVE",
                         "from_location_key": src, "to_location_key": dst,
                         "hours": plan["total_hours"], "fatigue_delta": plan["fatigue_delta"]}})
    return True


def _resolve_marches(em: _Emitter, turn: int) -> None:
    """在途行军到位（上一回合发起、march 挂在单位上的，如红二师回援）。"""
    for unit in list(em.state["engine"]["units"]):
        march = unit.get("march")
        if not march or not _on_map(unit):
            continue
        path = march.get("path") or []
        if not path:
            continue
        dst = path[-1]
        visibility = "PLAYER" if unit.get("side") == "RED" else "SERVER"
        em.emit({"event_type": et.UNIT_MOVED, "visibility": visibility, "turn": turn,
                 "payload": {"unit_key": unit["unit_key"], "movement_kind": "ARRIVE",
                             "from_location_key": path[0], "to_location_key": dst,
                             "hours": 12.0, "fatigue_delta": 15}})


def _garble_item(item: dict, locations: dict, rng) -> dict:
    """误传变形：地点换成邻接点（确定性 rng 选取）；无地点则动作翻转。"""
    original_location = item.get("location")
    if original_location and original_location in locations:
        neighbors = sorted(
            e["to_location_key"] for e in locations[original_location].get("adjacency") or []
        )
        if neighbors:
            return {"action": item.get("action"), "location": rng.choice(neighbors)}
    flipped = {"ATTACK": "DEFEND", "DEFEND": "ATTACK", "MARCH": "DEFEND"}
    return {"action": flipped.get(item.get("action"), "DEFEND"),
            "location": original_location}


def _settle_orders(em: _Emitter, orders: list[dict], config: dict, rng, turn: int,
                   locations: dict, stats: dict) -> list[dict]:
    """容量结算 + 接受/拒绝 + 过载后果。返回可执行 order 列表
    [{"order_id","priority","items"(已应用误传替换)}]。"""
    units = _units_by_key(em.state)
    cap = capacity_mod.turn_capacity(config)
    used = int(em.state["engine"]["signal_capacity"].get("used", 0))
    pending_by_id = {o.get("order_id"): o for o in em.state["player_view"]["pending_orders"]}
    pending_ids = set(pending_by_id)
    executable: list[dict] = []

    for order in orders:
        order_id = order.get("order_id") or intel.deterministic_uuid(rng)
        priority = order.get("priority", "NORMAL")
        items = copy.deepcopy(order.get("items") or [])
        stats["orders_total"] += 1

        # API 层同步路径已裁决并扣容量的命令（pv 中 status=ACCEPTED）：
        # 直接进入可执行集，不再二次 SUBMITTED/PARSED/CAPACITY_CONSUMED（集成线契约）。
        pending = pending_by_id.get(order_id)
        if pending is not None and pending.get("status") == "ACCEPTED":
            executable.append({"order_id": order_id, "priority": priority, "items": items})
            continue

        if order_id not in pending_ids:
            em.emit({"event_type": et.ORDER_SUBMITTED, "visibility": "PLAYER", "turn": turn,
                     "payload": {"order_id": order_id,
                                 "source": order.get("source", "BUTTON"),
                                 "priority": priority}})
            em.emit({"event_type": et.ORDER_PARSED, "visibility": "PLAYER", "turn": turn,
                     "payload": {"order_id": order_id,
                                 "player_intent": {"intent": order.get("intent", "direct_order"),
                                                   "urgency": priority},
                                 "items": items, "parse_confidence": 1.0,
                                 "fallback_level": 0}})

        # 校验：未知单位/地点、越权（非红军）
        reject: tuple[str, str] | None = None
        for it in items:
            target = units.get(it.get("target_unit"))
            if target is None:
                reject = ("UNKNOWN_UNIT", f"未知单位: {it.get('target_unit')}")
                break
            if target.get("side") != "RED":
                reject = ("OUT_OF_SCOPE", f"无法向非我方单位下令: {it.get('target_unit')}")
                break
            loc = it.get("location")
            if loc is not None and loc not in locations:
                reject = ("UNKNOWN_LOCATION", f"未知地点: {loc}")
                break
        if reject is not None:
            stats["orders_rejected"] += 1
            em.emit({"event_type": et.ORDER_REJECTED, "visibility": "PLAYER", "turn": turn,
                     "payload": {"order_id": order_id, "reason_code": reject[0],
                                 "detail": reject[1]}})
            continue

        cost = capacity_mod.order_cost(order, units, config)
        used += cost
        em.emit({"event_type": et.CAPACITY_CONSUMED, "visibility": "PLAYER", "turn": turn,
                 "payload": capacity_mod.capacity_consumed_payload(order_id, cost, used, cap, config)})

        points_over = max(0, used - cap)
        stats["overload_points"] = max(stats["overload_points"], points_over)
        if points_over > 0:
            chances = capacity_mod.overload_chances(points_over, config)
            roll_loss = rng.random()
            if roll_loss < chances["loss"]:
                for it in items:
                    em.emit({"event_type": et.ORDER_LOST, "visibility": "SERVER", "turn": turn,
                             "payload": {"order_id": order_id, "item_id": it.get("item_id", "i1"),
                                         "roll": round(roll_loss, 4)}})
                continue  # 电文丢失：不接受、不执行（容量已消耗）
            roll_delay = rng.random()
            if roll_delay < chances["delay"]:
                em.emit({"event_type": et.ORDER_DELAYED, "visibility": "PLAYER", "turn": turn,
                         "payload": {"order_id": order_id, "delay_turns": 1,
                                     "roll": round(roll_delay, 4),
                                     "delay_chance": chances["delay"]}})
                continue  # 迟发：本回合不生效（跨回合重发由集成层 orders 表承载）
            roll_garble = rng.random()
            if roll_garble < chances["garble"]:
                idx = rng.randrange(len(items)) if items else 0
                original = {"action": items[idx].get("action"),
                            "location": items[idx].get("location")}
                garbled = _garble_item(items[idx], locations, rng)
                em.emit({"event_type": et.ORDER_GARBLED, "visibility": "SERVER", "turn": turn,
                         "payload": {"order_id": order_id,
                                     "item_id": items[idx].get("item_id", "i1"),
                                     "original": original, "garbled": garbled,
                                     "roll": round(roll_garble, 4)}})
                # 引擎按误传后的内容执行；pv.pending_orders 仍显示原命令（reducer 保证）
                items[idx]["action"] = garbled.get("action") or items[idx].get("action")
                if garbled.get("location"):
                    items[idx]["location"] = garbled["location"]

        em.emit({"event_type": et.ORDER_ACCEPTED, "visibility": "PLAYER", "turn": turn,
                 "payload": {"order_id": order_id,
                             "item_ids": [it.get("item_id", "i1") for it in items],
                             "capacity_cost": cost, "effective_turn": turn}})
        executable.append({"order_id": order_id, "priority": priority, "items": items})
    return executable


def _enemy_moves(em: _Emitter, config: dict, rng, turn: int, locations: dict) -> None:
    """敌方脚本行动（确定性规则，真实敌情走 SERVER 事件——铁律 h）。"""
    units = _units_by_key(em.state)
    if turn == 2:
        # 川军先敌布防：赤水城守备前出黄陂洞隘口
        _move_events(em, "chishui_garrison", "huangpidong", locations, config, turn)
    elif turn == 3:
        for key in ("guo_xunqi_group", "pan_zuo_group"):
            _move_events(em, key, "loufengya", locations, config, turn, forced=True)
    elif turn >= 5:
        # 已经打过（存在青杠坡交战记录）则就地整顿，不再追击
        if any(e.get("location_key") == theater.BATTLE_LOCATION
               for e in em.state["engine"]["engagements"]):
            return
        red_mass: dict[str, int] = {}
        for u in em.state["engine"]["units"]:
            if u.get("side") == "RED" and _on_map(u) and u.get("location_key"):
                red_mass[u["location_key"]] = (red_mass.get(u["location_key"], 0)
                                               + int(u.get("troop_current", 0)))
        if not red_mass:
            return
        target = sorted(red_mass.items(), key=lambda kv: (-kv[1], kv[0]))[0][0]
        for key in ("guo_xunqi_group", "pan_zuo_group"):
            unit = units.get(key)
            if unit is not None and _on_map(unit) and unit.get("location_key") != target:
                _move_events(em, key, target, locations, config, turn, forced=True)


def _execute_movement_items(em: _Emitter, executable: list[dict], config: dict,
                            turn: int, locations: dict) -> dict[str, str]:
    """执行带地点的命令条目（PREPARE_CROSSING 交渡河阶段）。返回 unit→渡口目标映射。"""
    crossing_targets: dict[str, str] = {}
    for order in executable:
        for it in order["items"]:
            unit_key = it.get("target_unit")
            action = it.get("action")
            loc = it.get("location")
            if action == "PREPARE_CROSSING":
                if loc in FERRY_SITES:
                    crossing_targets[unit_key] = loc
                continue
            if loc is None:
                continue
            _move_events(em, unit_key, loc, locations, config, turn,
                         priority=it.get("priority", order["priority"]))
    return crossing_targets


def _contested_locations(state: dict) -> list[tuple[str, list[str], list[str]]]:
    """→ [(location_key, red_keys, enemy_keys)]，按地点字典序（确定性）。"""
    groups: dict[str, dict[str, list[str]]] = {}
    for u in state["engine"]["units"]:
        if not _on_map(u) or not u.get("location_key"):
            continue
        side = "red" if u.get("side") == "RED" else "enemy"
        groups.setdefault(u["location_key"], {"red": [], "enemy": []})[side].append(u["unit_key"])
    out = []
    for loc in sorted(groups):
        g = groups[loc]
        if g["red"] and g["enemy"]:
            out.append((loc, g["red"], g["enemy"]))
    return out


def _retreat_target(state: dict, unit: dict, locations: dict) -> str | None:
    """撤离目标：优先 tucheng（若邻接且无敌），否则字典序第一个无敌邻接点。"""
    src = unit.get("location_key")
    if src is None or src not in locations:
        return None
    enemy_locs = {u.get("location_key") for u in state["engine"]["units"]
                  if u.get("side") != "RED" and _on_map(u)}
    neighbors = sorted(e["to_location_key"] for e in locations[src].get("adjacency") or [])
    if "tucheng" in neighbors and "tucheng" not in enemy_locs:
        return "tucheng"
    for nb in neighbors:
        if nb not in enemy_locs:
            return nb
    return None


def _resolve_engagements(em: _Emitter, config: dict, rng, turn: int, locations: dict,
                         interventions: list) -> bool:
    """接敌判定：青杠坡→战术剧场（消费 interventions）；其余→一般接触战。"""
    battle_happened = False
    for loc, red_keys, enemy_keys in _contested_locations(em.state):
        if loc == theater.BATTLE_LOCATION:
            em.emit_all(theater.run_battle(em.state, config, rng, interventions))
            battle_happened = True
        else:
            units = _units_by_key(em.state)
            attackers_red = any(units[k].get("posture") == "ATTACK" for k in red_keys)
            attacker_keys, defender_keys = ((red_keys, enemy_keys) if attackers_red
                                            else (enemy_keys, red_keys))
            em.emit_all(combat.resolve_skirmish(
                units, attacker_keys, defender_keys, loc, locations, config, rng, turn))
            # 攻方红军受挫后撤（M1：接触战一律 DISENGAGED 收束）
            if attackers_red:
                for key in red_keys:
                    unit = _units_by_key(em.state).get(key)
                    target = _retreat_target(em.state, unit, locations) if unit else None
                    if target:
                        _move_events(em, key, target, locations, config, turn)
                        after = max(0, int(unit.get("morale", 50)) - 3)
                        em.emit({"event_type": et.MORALE_CHANGED, "visibility": "PLAYER",
                                 "turn": turn,
                                 "payload": {"unit_key": key, "delta": after - int(unit.get("morale", 50)),
                                             "after": after, "reason_code": "RETREAT"}})
    return battle_happened


def _apply_strategic_interventions(em: _Emitter, interventions: list, turn: int) -> None:
    """战场外打出的干预（如回合 7 的止损西渡）：INTERVENTION_PLAYED 交 reducer 施加。

    already_emitted=True 的条目（API 层已发事件并已由 reducer 施加）此处跳过，
    避免同一干预在事件流里出现两次。
    """
    for item in theater.normalize_interventions(interventions):
        if item.get("already_emitted"):
            continue
        payload: dict = {"intervention_key": item["intervention_key"], "turn": turn}
        if item.get("params"):
            payload["params"] = item["params"]
        em.emit({"event_type": et.INTERVENTION_PLAYED, "visibility": "PLAYER",
                 "turn": turn, "payload": payload})


def _withdraw_phase(em: _Emitter, config: dict, turn: int, locations: dict) -> None:
    """posture=WITHDRAW 且与敌同格的红军 → 撤往安全邻接点。"""
    for unit in list(em.state["engine"]["units"]):
        if unit.get("side") != "RED" or not _on_map(unit):
            continue
        if unit.get("posture") != "WITHDRAW" or unit.get("location_key") is None:
            continue
        enemy_here = any(u.get("side") != "RED" and _on_map(u)
                         and u.get("location_key") == unit["location_key"]
                         for u in em.state["engine"]["units"])
        if not enemy_here:
            continue
        target = _retreat_target(em.state, unit, locations)
        if target:
            _move_events(em, unit["unit_key"], target, locations, config, turn)


def _site_state(state: dict, site: str) -> dict | None:
    for s in state["engine"]["crossing_assets"]["sites"]:
        if s.get("location_key") == site:
            return s
    return None


def _crossing_phase(em: _Emitter, config: dict, turn: int, locations: dict,
                    crossing_targets: dict[str, str], stats: dict) -> None:
    """渡河阶段：PREPARE_CROSSING 红军移动至渡口→架桥/渡船→CROSSING_COMPLETED。

    浮桥连夜架设（pontoon_build_hours），当回合只 CROSSING_STARTED，次回合起可通行；
    渡船按 boats×capacity_per_hour 吞吐，工时不足则等待（夜间时窗更短）。
    """
    crossing_cfg = config.get("crossing") or {}
    sites_cfg = crossing_cfg.get("sites") or {}
    build_hours = float(crossing_cfg.get("pontoon_build_hours", 6))
    pontoon_rate = float(crossing_cfg.get("pontoon_capacity_per_hour", 2000))
    night_factor = float(crossing_cfg.get("night_crossing_factor", 0.8))
    wounded_slow = float(crossing_cfg.get("wounded_slowdown_factor", 1.3))
    hours_available = _NIGHT_CROSSING_HOURS if turn in NIGHT_TURNS else _DAY_CROSSING_HOURS

    # 阶段开始时的桥梁进度快照（当晚新架的桥当回合不可通行）
    progress_at_start = {
        s["location_key"]: float(s.get("bridge_progress_hours") or 0.0)
        for s in em.state["engine"]["crossing_assets"]["sites"]
    }

    # 收集渡河单位（保持 engine.units 顺序，确定性）
    site_units: dict[str, list[str]] = {}
    for unit in em.state["engine"]["units"]:
        if unit.get("side") != "RED" or not _on_map(unit):
            continue
        if unit.get("posture") != "PREPARE_CROSSING":
            continue
        key = unit["unit_key"]
        site = crossing_targets.get(key)
        if site is None:
            site = unit.get("location_key") if unit.get("location_key") in FERRY_SITES else "hunxikou"
        site_units.setdefault(site, []).append(key)

    for site in sorted(site_units):
        unit_keys = site_units[site]
        # 移动到渡口
        for key in unit_keys:
            _move_events(em, key, site, locations, config, turn)
        site_row = _site_state(em.state, site)
        if site_row is None:
            continue
        props = sites_cfg.get(site) or {}
        pontoon_allowed = bool(props.get("pontoon_allowed", False))
        # 开渡/架桥（本回合该渡口首次启用）
        if site_row.get("bridge_status") == "NONE" and progress_at_start.get(site, 0.0) <= 0.0:
            method = "PONTOON" if pontoon_allowed else "BOAT"
            em.emit({"event_type": et.CROSSING_STARTED, "visibility": "PLAYER", "turn": turn,
                     "payload": {"site_location_key": site, "unit_keys": list(unit_keys),
                                 "method": method, "boats": int(site_row.get("boats", 0))}})
            if method == "PONTOON":
                em.emit({"event_type": et.RESOURCE_CHANGED, "visibility": "PLAYER", "turn": turn,
                         "payload": {"scope": "SESSION", "resource": "BRIDGE_PROGRESS",
                                     "location_key": site, "delta": build_hours,
                                     "after": build_hours, "reason": "工兵连夜架设浮桥"}})
        pontoon_ready = progress_at_start.get(site, 0.0) >= build_hours
        boat_rate = int(site_row.get("boats", 0)) * float(site_row.get("boat_capacity_per_hour", 40))
        if turn in NIGHT_TURNS:
            boat_rate *= night_factor
        hours_used = 0.0
        for key in unit_keys:
            unit = _units_by_key(em.state).get(key)
            if unit is None or unit.get("location_key") != site or unit.get("crossed_river"):
                continue
            troop = int(unit.get("troop_current", 0))
            wounded = int(unit.get("wounded", 0))
            slow = wounded_slow if wounded > 300 else 1.0
            if pontoon_ready:
                hours = troop / pontoon_rate * slow
            elif boat_rate > 0:
                hours = troop / boat_rate * slow
            else:
                continue  # 无渡河手段，等待
            if hours_used + hours > hours_available:
                continue  # 工时不足，本回合等待
            hours_used += hours
            em.emit({"event_type": et.CROSSING_COMPLETED, "visibility": "PLAYER", "turn": turn,
                     "payload": {"site_location_key": site, "unit_key": key,
                                 "troops_crossed": troop, "wounded_carried": wounded,
                                 "hours": round(hours, 2)}})
            stats["crossing_turn"] = turn


def _supply_phase(em: _Emitter, config: dict, turn: int, locations: dict) -> None:
    """粮耗与镇内补弹（config.supply）。"""
    supply = config.get("supply") or {}
    food_cost = int(supply.get("food_consumption_per_turn", 8))
    ammo_gain = int(supply.get("ammo_resupply_in_town", 5))
    for unit in list(em.state["engine"]["units"]):
        if unit.get("side") != "RED" or not _on_map(unit):
            continue
        key = unit["unit_key"]
        food_after = max(0, int(unit.get("food", 0)) - food_cost)
        em.emit({"event_type": et.RESOURCE_CHANGED, "visibility": "PLAYER", "turn": turn,
                 "payload": {"scope": "UNIT", "unit_key": key, "resource": "FOOD",
                             "delta": food_after - int(unit.get("food", 0)),
                             "after": food_after, "reason": "行军作战日常消耗"}})
        loc = locations.get(unit.get("location_key") or "")
        if loc and loc.get("location_type") in ("TOWN", "CITY") and int(unit.get("ammo", 0)) < 100:
            ammo_after = min(100, int(unit.get("ammo", 0)) + ammo_gain)
            em.emit({"event_type": et.RESOURCE_CHANGED, "visibility": "PLAYER", "turn": turn,
                     "payload": {"scope": "UNIT", "unit_key": key, "resource": "AMMO",
                                 "delta": ammo_after - int(unit.get("ammo", 0)),
                                 "after": ammo_after, "reason": "镇内筹措补充弹药"}})


def _decay_hq_threat(em: _Emitter, config: dict, turn: int) -> None:
    hq = int(em.state["engine"].get("hq_threat", 0))
    if hq <= 0:
        return
    new = max(0, hq - 30)
    em.emit({"event_type": et.HQ_THREAT_CHANGED, "visibility": "PLAYER", "turn": turn,
             "payload": {"old": hq, "new": new,
                         "components": {"enemy_position_progress": new, "red_line_break": new,
                                        "morale_drop": new, "reserve_depleted": new}}})


def plan_turn(state: dict, orders: list[dict], config: dict, rng) -> list[dict]:
    """一个战略回合的全部结算事件（不修改入参 state）。

    orders 为空时自动采用 config.historical_script[str(turn)]（缺失则内置
    DEFAULT_HISTORICAL_SCRIPT）的史实命令集；orders 里可混入
    {"intervention_key": ..., "params"?} 条目作为本回合干预。
    """
    if state.get("session_status") in TERMINAL_STATUSES:
        return []
    em = _Emitter(state)
    turn = int(em.state["turn"])
    locations = movement.normalize_locations(config, em.state)
    stats = {"orders_total": 0, "orders_rejected": 0, "overload_points": 0,
             "crossing_turn": None}

    # 0) 命令来源
    orders = copy.deepcopy(list(orders or []))
    interventions: list = []
    if not orders:
        script_all = config.get("historical_script") or DEFAULT_HISTORICAL_SCRIPT
        entry = script_all.get(str(turn)) or {}
        orders = copy.deepcopy(entry.get("orders") or [])
        interventions = copy.deepcopy(entry.get("interventions") or [])
    plain_orders: list[dict] = []
    for o in orders:
        if "intervention_key" in o:
            interventions.append({"intervention_key": o["intervention_key"],
                                  "params": o.get("params")})
        else:
            plain_orders.append(o)
    interventions = theater.normalize_interventions(interventions)

    troop_at_start = victory.red_troop_totals(em.state)[1]

    # 1) 在途行军到位
    _resolve_marches(em, turn)
    # 2) 情报：到期复核 → 本回合情报（含 35% 旅团误译）
    em.emit_all(intel.resolve_pending_verifications(em.state, config, rng))
    em.emit_all(intel.generate_turn_intel(em.state, config, rng))
    # 3) 容量结算 + 命令接受
    executable = _settle_orders(em, plain_orders, config, rng, turn, locations, stats)
    # 4) 敌方行动（SERVER）
    _enemy_moves(em, config, rng, turn, locations)
    # 5) 红军行军执行
    crossing_targets = _execute_movement_items(em, executable, config, turn, locations)
    # 6) 接敌 → 战斗（青杠坡剧场消费 interventions）
    battle_happened = _resolve_engagements(em, config, rng, turn, locations, interventions)
    # 7) 战略层干预（未被战斗消费时）
    if interventions and not battle_happened:
        _apply_strategic_interventions(em, interventions, turn)
    # 8) 撤离 + 渡河
    _withdraw_phase(em, config, turn, locations)
    _crossing_phase(em, config, turn, locations, crossing_targets, stats)
    # 9) 补给消耗
    _supply_phase(em, config, turn, locations)
    # 10) 无战斗回合威胁消退
    if not battle_happened:
        _decay_hq_threat(em, config, turn)

    # 11) TURN_RESOLVED（先窥探终局以决定 next_turn 有无）
    red_initial, red_current = victory.red_troop_totals(em.state)
    summary_stats = {
        "red_troop_total": red_current,
        "red_troop_ratio": victory.red_troop_ratio(em.state),
        "casualties_this_turn": max(0, troop_at_start - red_current),
        "morale_avg": victory.avg_red_morale(em.state),
        "hq_threat": int(em.state["engine"].get("hq_threat", 0)),
    }
    turn_resolved = {
        "event_type": et.TURN_RESOLVED, "visibility": "PLAYER", "turn": turn,
        "payload": {"turn": turn, "node_key": em.state["node_key"],
                    "summary_stats": summary_stats,
                    "snapshot_id": intel.deterministic_uuid(rng)},
    }
    peek_state = apply_event(em.state, turn_resolved)
    ending = victory.check_ending(peek_state, config)
    if ending is None and turn < 8:
        turn_resolved["payload"]["next_turn"] = turn + 1
    em.emit(turn_resolved)

    # 12) 终局（解权局不发 SESSION_FINISHED——data-model §5.2）
    if ending is not None and ending["ending_type"] != "RELIEVED":
        events_summary = {
            "orders_total": stats["orders_total"],
            "orders_rejected": stats["orders_rejected"],
            "overload_points": stats["overload_points"],
            "crossing_turn": stats["crossing_turn"] or turn,
            "mistranslation_exposed_by_player": any(
                r.get("verified") for r in em.state["player_view"].get("intel_reports", [])
                if any(m.get("intel_report_id") == r.get("intel_report_id")
                       for m in em.state["engine"].get("mistranslation_ledger", []))
            ),
        }
        score = scoring.compute_score(em.state, events_summary, config)
        em.emit({"event_type": et.SESSION_FINISHED, "visibility": "PLAYER", "turn": turn,
                 "payload": {"ending_type": ending["ending_type"],
                             "counterfactual_zone": ending["counterfactual_zone"],
                             "score": score,
                             "turns_played": turn,
                             "red_troop_ratio": victory.red_troop_ratio(em.state),
                             "casualties_total": victory.red_casualties_total(em.state)}})
    return em.events


# ---------------------------------------------------------------- 史实基线 runner（M1-5 / R3）

BASELINE_USER_ID = "00000000-0000-4000-8000-000000000001"


def run_historical_baseline(rng_seed: int, config: dict | None = None,
                            ctx: dict | None = None) -> dict:
    """不接 LLM 自动跑完 8 回合史实基线（scenario-mvp §11 / mvp-build-spec M1-5）。

    返回 {"events": 全事件流, "final_state": 最终 state, "ending": SESSION_FINISHED payload|None}。
    同 seed 双跑事件流逐字节一致（确定性验收）。
    """
    config = copy.deepcopy(config if config is not None else DEFAULT_CONFIG)
    ctx = ctx or default_scenario_ctx(config)
    events_all: list[dict] = []

    created = {
        "event_type": et.SESSION_CREATED, "visibility": "PLAYER", "turn": 1,
        "payload": {"user_id": BASELINE_USER_ID, "scenario_code": "yidu_chishui",
                    "scenario_version": "1.0.0", "mode": "HISTORICAL",
                    "rng_seed": int(rng_seed)},
    }
    state = apply_event(None, created, ctx)
    events_all.append(created)

    nodes_by_turn = {n["turn"]: n for n in ctx.get("nodes") or []} or NODE_BY_TURN
    weather_schedule = config.get("weather_schedule") or {}

    for turn in range(1, 9):
        if state.get("session_status") in TERMINAL_STATUSES:
            break
        node = nodes_by_turn.get(turn, {})
        started = {
            "event_type": et.TURN_STARTED, "visibility": "PLAYER", "turn": turn,
            "payload": {"turn": turn, "node_key": node.get("node_key", state["node_key"]),
                        "game_date_label": node.get("game_date_label", ""),
                        "weather": weather_schedule.get(str(turn), "CLEAR"),
                        "available_interventions": list(node.get("interventions") or [])},
        }
        briefing = {
            "event_type": et.BRIEFING_SHOWN, "visibility": "PLAYER", "turn": turn,
            "payload": {"turn": turn, "node_key": node.get("node_key", state["node_key"]),
                        "briefing_ref": f"scenario_nodes/{node.get('node_key')}/briefing_md"},
        }
        for ev in (started, briefing):
            state = apply_event(state, ev)
            events_all.append(ev)

        turn_events = plan_turn(state, [], config, turn_rng(int(rng_seed), turn))
        for ev in turn_events:
            state = apply_event(state, ev)
        events_all.extend(turn_events)

    ending_payload = next((ev["payload"] for ev in reversed(events_all)
                           if ev["event_type"] == et.SESSION_FINISHED), None)
    return {"events": events_all, "final_state": state, "ending": ending_payload}
