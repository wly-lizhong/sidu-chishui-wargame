# -*- coding: utf-8 -*-
"""theater：青杠坡战术剧场（scenario-mvp §6 / data-model §4.5-21 BATTLE_TICK v2）。

run_battle(state, config, rng, interventions) -> list[dict]
  60 tick 内生成 BATTLE_TICK v2（PLAYER）事件流 + CASUALTIES_APPLIED
  + HQ_THREAT_CHANGED（CAUTION_50/WARNING_80/BREACH_100）+ BATTLE_RESOLVED。
  六项干预 key（conventions §6.2，全大写）各自改变战局参数。

不修改入参 state；内部用 events reducer 推演工作副本，产出事件可被同一 reducer 重放。
"""
from __future__ import annotations

import copy

from app.services.events import event_types as et
from app.services.events.reducer import apply_event
from app.services.rules import combat
from app.services.rules.defaults import TURN_DATES, _ALL_INTERVENTIONS
from app.services.rules.movement import normalize_locations

BATTLE_LOCATION = "qinggangpo"

# 七战术节点（conventions §6.3）在战术图 1000×1000 上的锚点
NODE_XY: dict[str, tuple[int, int]] = {
    "qinggangpo": (500, 520),
    "yingpengding": (660, 430),
    "yongansi": (430, 300),
    "loufengya": (740, 600),
    "red5_line": (400, 660),
    "hq_position": (230, 720),
    "ferry_road": (110, 780),
}

# 红军棋子锚点与敌军进攻向量（敌从漏风垭方向压向指挥所方向）
_RED_PIECE_XY = {
    "red_3_corps": (480, 470),
    "red_5_corps": (400, 660),
    "cadre_regiment": (330, 560),
    "red_2_division": (470, 380),
    "junwei_column": (230, 720),
}
_ENEMY_VECTORS = {
    "guo_xunqi_group": ((760, 560), (360, 600)),
    "pan_zuo_group": ((790, 660), (400, 700)),
    "qianjun_remnant": ((820, 500), (520, 480)),
}

_SEGMENT_TICKS = {5: 20, 6: 14, 7: 8}
_START_HOUR = {5: 6, 6: 13, 7: 19}
_PHASE_INTENSITY = {"PROBE": 0.55, "ASSAULT": 1.0, "CRISIS": 1.25, "TURNING": 0.7}
_PHASE_PUSH = {"PROBE": 0.55, "ASSAULT": 1.0, "CRISIS": 1.1, "TURNING": -0.5}
_RED_INTENSITY_SCALE = 0.82   # 红方受损烈度（校准史实伤亡带 3000-4000，可调参）
_ENEMY_INTENSITY_SCALE = 0.6  # 敌方受损烈度（攻坚方消耗大但不至提前崩溃）
_ENEMY_POWER_FACTOR = 1.4     # 川军郭部战力强于纸面（误判"四个团"的战场根源，艺术化）
_PUSH_SCALE = 0.029           # 敌每 tick 前线推进基准
_FLUSH_EVERY = 4
MAX_TICKS = 60


def normalize_interventions(interventions: list) -> list[dict]:
    """str | {"intervention_key","params"} → 统一 dict 列表；未知 key 抛 ValueError（唯一裁判）。

    `already_emitted=True` 标记：INTERVENTION_PLAYED 事件已由 API 层（玩家打卡时）
    写入事件流，规则引擎只施加战斗参数效果、不再重复发事件（集成线契约）。
    """
    normalized = []
    for item in interventions or []:
        if isinstance(item, str):
            entry = {"intervention_key": item, "params": None}
        else:
            entry = {"intervention_key": item.get("intervention_key"),
                     "params": item.get("params"),
                     "already_emitted": bool(item.get("already_emitted", False))}
        if entry["intervention_key"] not in et.INTERVENTION_KEYS:
            raise ValueError(f"未知干预 key: {entry['intervention_key']}（conventions §6.2 六键之外）")
        normalized.append(entry)
    return normalized


def _clamp(v: float, lo: float = 0.0, hi: float = 1.0) -> float:
    return max(lo, min(hi, v))


def _game_time(turn: int, tick_in_segment: int) -> str:
    date = TURN_DATES.get(turn, "1935-01-28")
    start_hour = _START_HOUR.get(turn, 8)
    minutes = start_hour * 60 + tick_in_segment * 30
    return f"{date}T{minutes // 60 % 24:02d}:{minutes % 60:02d}:00"


def _node_controls(front: float, morale_penalty: bool, ferry_secured: bool) -> dict[str, float]:
    controls = {
        "loufengya": _clamp(0.9 - front * 1.5),
        "yingpengding": _clamp(1.0 - front * 1.3),
        "yongansi": _clamp(1.0 - front * 0.9),
        "qinggangpo": _clamp(1.05 - front * 0.9),
        "red5_line": _clamp(1.0 - front * 0.85 - (0.1 if morale_penalty else 0.0)),
        "hq_position": _clamp(1.0 - max(0.0, front - 0.45) * 1.6),
        "ferry_road": 1.0 if ferry_secured else _clamp(1.0 - max(0.0, front - 0.7) * 2.0),
    }
    return {k: round(v, 3) for k, v in controls.items()}


def _holder(control: float) -> str:
    if control > 0.65:
        return "RED"
    if control < 0.35:
        return "CHUAN"
    return "CONTESTED"


def _nodes_payload(controls: dict[str, float]) -> list[dict]:
    return [{"node_key": k, "holder": _holder(v), "control": v}
            for k, v in controls.items()]


def _units_payload(red_units: list[dict], enemy_units: list[dict], front: float) -> list[dict]:
    """战术图棋子（红军精确、敌军强度取 10% 档估值——真值不出网）。"""
    pieces: list[dict] = []
    for u in red_units:
        x, y = _RED_PIECE_XY.get(u["unit_key"], (450, 550))
        initial = max(1, int(u.get("troop_initial", 1)))
        pct = int(round(100 * u.get("troop_current", 0) / initial))
        pieces.append({"unit_id": u["unit_key"], "x": x, "y": y,
                       "posture": u.get("posture", "DEFEND"),
                       "strength_pct": max(0, min(100, pct)), "visible": True})
    for u in enemy_units:
        (sx, sy), (tx, ty) = _ENEMY_VECTORS.get(u["unit_key"], ((780, 560), (400, 620)))
        x = int(round(sx + (tx - sx) * front))
        y = int(round(sy + (ty - sy) * front))
        initial = max(1, int(u.get("troop_initial", 1)))
        pct = int(round(100 * u.get("troop_current", 0) / initial / 10.0) * 10)
        pieces.append({"unit_id": u["unit_key"], "x": x, "y": y,
                       "posture": "ATTACK",
                       "strength_pct": max(0, min(100, pct)), "visible": True})
    return pieces


def _hq_components(front: float, red5_control: float, avg_red_morale: float,
                   reserve_depleted: bool) -> dict[str, int]:
    return {
        "enemy_position_progress": int(_clamp(front * 150, 0, 100)),
        "red_line_break": int(_clamp((1.0 - red5_control) * 140, 0, 100)),
        "morale_drop": int(_clamp((78.0 - avg_red_morale) * 5.0, 0, 100)),
        "reserve_depleted": 50 if reserve_depleted else 0,
    }


def _hq_value(components: dict[str, int], config: dict) -> int:
    weights = (config.get("hq_threat") or {}).get("weights") or {
        "enemy_position_progress": 0.40, "red_line_break": 0.25,
        "morale_drop": 0.20, "reserve_depleted": 0.15}
    total = sum(components.get(k, 0) * w for k, w in weights.items())
    return int(_clamp(total, 0, 100))


def _played_before(state: dict) -> set[str]:
    """从 state 推导本局已打出过的干预（跨回合不可重复项）。"""
    played: set[str] = set()
    engine = state["engine"]
    if engine.get("reserve_depleted"):
        played.add("COMMIT_CADRE_REGIMENT")
    if (engine.get("enemy_ai_memo") or {}).get("zhu_de_frontline"):
        played.add("ZHU_DE_FRONTLINE")
    red2 = next((u for u in engine["units"] if u["unit_key"] == "red_2_division"), None)
    if red2 is not None and (red2.get("march") or red2.get("location_key") == BATTLE_LOCATION):
        played.add("RECALL_RED_2_DIVISION")
    return played


def run_battle(state: dict, config: dict, rng, interventions: list) -> list[dict]:
    """青杠坡战术剧场一个战斗段：≤60 tick 事件流（详见模块 docstring）。"""
    interventions = normalize_interventions(interventions)
    combat_cfg = config.get("combat") or {}
    base_rate = combat_cfg.get("base_casualty_rate_per_tick", 0.008)
    exposure_cfg = combat_cfg.get("exposure") or {}
    breach = int((config.get("hq_threat") or {}).get("breach_threshold", 100))

    work = copy.deepcopy(state)
    events: list[dict] = []

    def emit(event: dict) -> None:
        nonlocal work
        events.append(event)
        work = apply_event(work, event)

    turn = work["turn"]

    def units_by_key() -> dict[str, dict]:
        return {u["unit_key"]: u for u in work["engine"]["units"]}

    def at_location(side_red: bool) -> list[str]:
        keys = []
        for u in work["engine"]["units"]:
            if u.get("is_offmap") or u.get("troop_current", 0) <= 0 or u.get("crossed_river"):
                continue
            if u.get("location_key") != BATTLE_LOCATION:
                continue
            if (u.get("side") == "RED") == side_red:
                keys.append(u["unit_key"])
        return keys

    red_keys = at_location(True)
    enemy_keys = at_location(False)
    if not red_keys or not enemy_keys:
        raise ValueError("青杠坡战场缺少交战一方（红军/敌军未在 qinggangpo 同格）")

    # 接敌：沿用 ACTIVE engagement 或新建
    active = next((e for e in work["engine"]["engagements"]
                   if e.get("status") == "ACTIVE" and e.get("location_key") == BATTLE_LOCATION), None)
    prev_fronts = [e.get("front_progress", 0.0) for e in work["engine"]["engagements"]
                   if e.get("location_key") == BATTLE_LOCATION and e.get("front_progress") is not None]
    if active is None:
        engagement_id = f"qgp-{turn}"
        emit({
            "event_type": et.UNIT_ENGAGED, "visibility": "PLAYER", "turn": turn,
            "payload": {"engagement_id": engagement_id,
                        "attacker_keys": enemy_keys, "defender_keys": red_keys,
                        "location_key": BATTLE_LOCATION},
        })
        front = _clamp(prev_fronts[-1] * 0.95 if prev_fronts else 0.12, 0.02, 0.9)
        start_tick = 0
    else:
        engagement_id = active["engagement_id"]
        front = _clamp(active.get("front_progress", 0.12), 0.02, 0.98)
        start_tick = int(active.get("tick_no", 0))

    locations = normalize_locations(config, work)
    _t_factor, lethality = combat.terrain_combat_factors(BATTLE_LOCATION, locations, config)
    lethality = lethality if lethality else 1.0

    segment = min(_SEGMENT_TICKS.get(turn, 14), MAX_TICKS - start_tick)
    if segment <= 0:
        segment = 1  # 已达 60 tick 上限：只出最终 tick 收束

    # 干预调度：第 i 项在段内第 3+3i tick 生效（危机先发酵再介入）
    schedule: dict[int, dict] = {}
    for i, item in enumerate(interventions):
        schedule[min(3 + 3 * i, max(2, segment - 1))] = item

    played_this_battle: list[str] = []
    played_global = _played_before(work)
    red_boost = 1.0
    intensity_mod = 1.0
    morale_drop_relief = 0
    ferry_secured = False
    disengage_countdown: int | None = None
    red2_arrive_tick: int | None = None
    assault_bias = 0.0  # CONTINUE_ASSAULT：红军反压，front 增速下修

    enemy_start_troop = sum(units_by_key()[k]["troop_current"] for k in enemy_keys)
    cum_red = 0.0
    cum_enemy = 0.0
    acc: dict[str, float] = {}
    hq_prev = int(work["engine"].get("hq_threat", 0))
    phase_prev: str | None = None
    outcome: str | None = None
    total_casualties: dict[str, dict[str, int]] = {}

    def flush_casualties(final: bool = False) -> None:
        nonlocal cum_red, cum_enemy
        ub = units_by_key()
        for key in sorted(acc):
            loss = int(acc[key])
            if loss <= 0 or (not final and loss < 20):
                continue
            acc[key] -= loss
            unit = ub[key]
            loss = min(loss, int(unit.get("troop_current", 0)))
            if loss <= 0:
                continue
            ev = combat.casualties_event(unit, loss, "BATTLE", engagement_id, config, turn)
            emit(ev)
            if unit.get("side") == "RED":
                # 铁律 3：敌军精确战损不入 PLAYER 可见的 total_casualties，
                # 敌方只以 enemy_casualties_estimate 约数出网（与 BATTLE_TICK 同口径）
                tc = total_casualties.setdefault(key, {"killed": 0, "wounded": 0})
                tc["killed"] += ev["payload"]["killed"]
                tc["wounded"] += ev["payload"]["wounded"]
                pct = loss / max(1, unit.get("troop_current", 1))
                delta = -min(5, max(1, int(round(pct * 50))))
                after = max(0, int(unit.get("morale", 50)) + delta)
                emit({"event_type": et.MORALE_CHANGED, "visibility": "PLAYER", "turn": turn,
                      "payload": {"unit_key": key, "delta": delta, "after": after,
                                  "reason_code": "CASUALTY_SHOCK"}})

    def morale_event(unit_key: str, delta: int, reason: str) -> None:
        unit = units_by_key().get(unit_key)
        if unit is None or unit.get("troop_current", 0) <= 0:
            return
        after = max(0, min(100, int(unit.get("morale", 50)) + delta))
        emit({"event_type": et.MORALE_CHANGED,
              "visibility": "PLAYER" if unit.get("side") == "RED" else "SERVER",
              "turn": turn,
              "payload": {"unit_key": unit_key, "delta": after - int(unit.get("morale", 50)),
                          "after": after, "reason_code": reason}})

    def apply_intervention(item: dict, tick_events: list[dict]) -> None:
        nonlocal red_boost, intensity_mod, morale_drop_relief, ferry_secured
        nonlocal disengage_countdown, red2_arrive_tick, front, assault_bias
        key = item["intervention_key"]
        if not item.get("already_emitted"):
            payload: dict = {"intervention_key": key, "turn": turn}
            if item.get("params"):
                payload["params"] = item["params"]
            emit({"event_type": et.INTERVENTION_PLAYED, "visibility": "PLAYER",
                  "turn": turn, "payload": payload})
        played_this_battle.append(key)
        if key == "COMMIT_CADRE_REGIMENT":
            cadre = units_by_key().get("cadre_regiment")
            if cadre is not None and cadre.get("location_key") not in (None, BATTLE_LOCATION):
                src = cadre["location_key"]
                emit({"event_type": et.UNIT_MOVED, "visibility": "PLAYER", "turn": turn,
                      "payload": {"unit_key": "cadre_regiment", "movement_kind": "DEPART",
                                  "from_location_key": src, "to_location_key": BATTLE_LOCATION,
                                  "march": {"path": [src, BATTLE_LOCATION],
                                            "leg_index": 0, "leg_progress": 0.0, "forced": True}}})
                emit({"event_type": et.UNIT_MOVED, "visibility": "PLAYER", "turn": turn,
                      "payload": {"unit_key": "cadre_regiment", "movement_kind": "ARRIVE",
                                  "from_location_key": src, "to_location_key": BATTLE_LOCATION,
                                  "hours": 1.0, "fatigue_delta": 4}})
            if "cadre_regiment" not in red_keys:
                red_keys.append("cadre_regiment")
            red_boost *= 1.12
            front = _clamp(front - 0.06, 0.02, 0.98)
            for k in ("red_3_corps", "red_5_corps"):
                if k in red_keys:
                    morale_event(k, 5, "RESERVE_COMMITTED")
            tick_events.append({"offset_ms": 400, "kind": "COUNTER_CHARGE",
                                "node_key": "yongansi", "text": "干部团上刺刀反冲击，夺回永安寺方向阵地"})
        elif key == "ZHU_DE_FRONTLINE":
            for k in list(red_keys):
                morale_event(k, 8, "COMMANDER_PRESENCE")
            red_boost *= 1.08
            morale_drop_relief = 20
            tick_events.append({"offset_ms": 400, "kind": "COMMANDER_PRESENCE",
                                "node_key": "red5_line", "text": "总司令亲临前沿，各阵地士气大振"})
        elif key == "RECALL_RED_2_DIVISION":
            red2_arrive_tick = tick_in_segment + 4
            tick_events.append({"offset_ms": 400, "kind": "REINFORCE_ORDERED",
                                "node_key": "ferry_road", "text": "急电红二师星夜回援土城方向"})
        elif key == "CONTINUE_ASSAULT":
            intensity_mod *= 1.2
            assault_bias += 0.012
            tick_events.append({"offset_ms": 400, "kind": "ASSAULT_ORDER",
                                "node_key": "yingpengding", "text": "各军团组织力量继续强攻营棚顶"})
        elif key == "PARTIAL_WITHDRAW":
            disengage_countdown = 4 if disengage_countdown is None else min(disengage_countdown, 4)
            intensity_mod *= 0.65
            tick_events.append({"offset_ms": 400, "kind": "WITHDRAW_ORDER",
                                "node_key": "qinggangpo", "text": "前沿各部交替掩护，逐次脱离接触"})
        elif key == "PREPARE_WEST_CROSSING":
            ferry_secured = True
            disengage_countdown = 5 if disengage_countdown is None else min(disengage_countdown, 5)
            tick_events.append({"offset_ms": 400, "kind": "CROSSING_PREP",
                                "node_key": "ferry_road", "text": "工兵先遣队向浑溪口渡口方向开进"})

    tick_in_segment = 0
    while tick_in_segment < segment:
        tick_in_segment += 1
        tick_no = start_tick + tick_in_segment
        tick_events: list[dict] = []

        if tick_in_segment in schedule:
            apply_intervention(schedule[tick_in_segment], tick_events)
        if red2_arrive_tick is not None and tick_in_segment == red2_arrive_tick:
            red2 = units_by_key().get("red_2_division")
            if red2 is not None and red2.get("location_key") != BATTLE_LOCATION:
                src = (red2.get("march") or {}).get("path", ["bingan"])[0]
                emit({"event_type": et.UNIT_MOVED, "visibility": "PLAYER", "turn": turn,
                      "payload": {"unit_key": "red_2_division", "movement_kind": "ARRIVE",
                                  "from_location_key": src, "to_location_key": BATTLE_LOCATION,
                                  "hours": 12.0, "fatigue_delta": 18}})
            if "red_2_division" not in red_keys:
                red_keys.append("red_2_division")
            red_boost *= 1.06
            front = _clamp(front - 0.04, 0.02, 0.98)
            tick_events.append({"offset_ms": 200, "kind": "REINFORCE_ARRIVED",
                                "node_key": "qinggangpo", "text": "红二师先头赶到，投入青杠坡方向"})

        ub = units_by_key()
        red_units = [ub[k] for k in red_keys if ub[k].get("troop_current", 0) > 0]
        enemy_units = [ub[k] for k in enemy_keys if ub[k].get("troop_current", 0) > 0]
        red_power = combat.side_power(red_units, config) * red_boost
        enemy_fade = 1.0 - 0.45 * (cum_enemy / enemy_start_troop) if enemy_start_troop else 1.0
        enemy_power = (combat.side_power(enemy_units, config, posture_override="ATTACK")
                       * max(0.4, enemy_fade) * _ENEMY_POWER_FACTOR)
        power_ratio = enemy_power / red_power if red_power > 0 else 4.0

        avg_red_morale = (sum(u.get("morale", 50) for u in red_units) / len(red_units)) if red_units else 50.0

        # 阶段判定（PROBE 只出现在战斗初起；干预见效或敌耗竭转入 TURNING）
        if disengage_countdown is not None:
            phase = "TURNING"
        elif tick_no <= 5 and front < 0.25:
            phase = "PROBE"
        elif (red_boost > 1.15 and front < 0.40) or cum_enemy > 0.30 * enemy_start_troop:
            phase = "TURNING"
        elif hq_prev >= 50 or front >= 0.55:
            phase = "CRISIS"
        else:
            phase = "ASSAULT"
        if phase != phase_prev:
            tick_events.insert(0, {"offset_ms": 0, "kind": "PHASE_CHANGE",
                                   "node_key": "qinggangpo", "text": f"战斗进入 {phase} 阶段"})
            phase_prev = phase

        # 前线推移
        noise = rng.uniform(0.9, 1.1)
        push = _PUSH_SCALE * min(power_ratio, 2.0) * _PHASE_PUSH[phase] * noise - assault_bias
        front = _clamp(front + push, 0.02, 0.98)

        # 伤亡累积
        intensity = _PHASE_INTENSITY[phase] * intensity_mod
        red_exposure = exposure_cfg.get("WITHDRAW", 1.1) if disengage_countdown is not None \
            else exposure_cfg.get("DEFEND", 0.8)
        red_rate = combat.casualty_rate(base_rate, enemy_power, red_power,
                                        red_exposure, lethality) * intensity * _RED_INTENSITY_SCALE
        enemy_rate = combat.casualty_rate(base_rate, red_power, enemy_power,
                                          exposure_cfg.get("ATTACK", 1.2), lethality) \
            * intensity * _ENEMY_INTENSITY_SCALE
        red_troops = sum(u.get("troop_current", 0) for u in red_units)
        for u in red_units:
            share = u.get("troop_current", 0) * red_rate * rng.uniform(0.95, 1.05)
            acc[u["unit_key"]] = acc.get(u["unit_key"], 0.0) + share
            cum_red += share
        for u in enemy_units:
            share = u.get("troop_current", 0) * enemy_rate * rng.uniform(0.95, 1.05)
            acc[u["unit_key"]] = acc.get(u["unit_key"], 0.0) + share
            cum_enemy += share

        # 弹药消耗（红军，每 3 tick -1，随 BATTLE_TICK 由 reducer 施加）
        ammo_delta = {u["unit_key"]: -1 for u in red_units} if tick_in_segment % 3 == 0 else {}

        # 危机值
        controls = _node_controls(front, avg_red_morale < 55, ferry_secured)
        components = _hq_components(front, controls["red5_line"],
                                    avg_red_morale - morale_drop_relief * 0.2,
                                    bool(work["engine"].get("reserve_depleted")))
        hq = _hq_value(components, config)

        # 结束条件（先判后出 tick，使最终 tick 带 is_final）
        if hq >= breach:
            outcome = "RED_BREAK"
        elif disengage_countdown is not None:
            disengage_countdown -= 1
            if disengage_countdown <= 0:
                outcome = "DISENGAGED"
        elif cum_enemy > 0.25 * enemy_start_troop and front <= 0.35:
            outcome = "ENEMY_REPULSED"
        elif tick_in_segment >= segment:
            outcome = "RED_HOLD" if front <= 0.6 else "STALEMATE"
        is_final = outcome is not None

        if phase in ("ASSAULT", "CRISIS") and tick_in_segment % 4 == 0:
            tick_events.append({"offset_ms": 1200, "kind": "CHARGE_WAVE",
                                "node_key": "loufengya", "text": "川军又一波冲锋压向漏风垭方向"})

        available = [k for k in _ALL_INTERVENTIONS
                     if k not in played_this_battle and k not in played_global]
        emit({
            "event_type": et.BATTLE_TICK, "visibility": "PLAYER", "turn": turn,
            "payload": {
                "engagement_id": engagement_id,
                "tick_no": tick_no,
                "game_time": _game_time(turn, tick_in_segment),
                "phase": phase,
                "front_progress": round(front, 4),
                "hq_threat": hq,
                "hq_threat_causes": [k for k, v in components.items() if v >= 30],
                "casualties": {"red": int(cum_red),
                               "enemy": int(round(cum_enemy * 0.9 / 50.0) * 50)},
                "ammo_delta": ammo_delta,
                "morale_delta": {},
                "nodes": _nodes_payload(controls),
                "units": _units_payload(red_units, enemy_units, front),
                "events": tick_events,
                "interventions_available": available,
                "is_final": is_final,
            },
        })

        # 阈值跨越（升越 50/80/100）
        for threshold, label in ((50, "CAUTION_50"), (80, "WARNING_80"), (100, "BREACH_100")):
            if hq_prev < threshold <= hq:
                emit({"event_type": et.HQ_THREAT_CHANGED, "visibility": "PLAYER", "turn": turn,
                      "payload": {"old": hq_prev, "new": hq, "components": components,
                                  "threshold_crossed": label}})
                break
        hq_prev = hq

        if tick_in_segment % _FLUSH_EVERY == 0 or is_final:
            flush_casualties(final=is_final)
        if is_final:
            break

    combat_minutes = combat_cfg.get("tick_minutes", 30)
    emit({
        "event_type": et.BATTLE_RESOLVED, "visibility": "PLAYER", "turn": turn,
        "payload": {
            "engagement_id": engagement_id,
            "outcome": outcome or "STALEMATE",
            "duration_hours": round(tick_in_segment * combat_minutes / 60.0, 1),
            "location_key": BATTLE_LOCATION,
            "total_casualties": total_casualties,
            "enemy_casualties_estimate": int(round(cum_enemy * 0.9 / 50.0) * 50),
        },
    })

    # 脱离/击退后威胁回落（RED_BREAK 保持高位，交由终局判定）
    if outcome in ("DISENGAGED", "ENEMY_REPULSED") and hq_prev > 20:
        relieved = max(15, hq_prev - 35)
        emit({"event_type": et.HQ_THREAT_CHANGED, "visibility": "PLAYER", "turn": turn,
              "payload": {"old": hq_prev, "new": relieved,
                          "components": {"enemy_position_progress": relieved,
                                         "red_line_break": relieved,
                                         "morale_drop": relieved,
                                         "reserve_depleted": relieved}}})
    return events
