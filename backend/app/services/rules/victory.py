# -*- coding: utf-8 -*-
"""victory：失败六条件 + 胜利四层（technical-design §12 / scenario-mvp §10 / config.failure|endings）。

check_ending(state, config) -> dict|None
  返回 {"ending_type", "counterfactual_zone", "reason", "failure_condition"?}；
  未到终局返回 None。RELIEVED 结局由调用方特殊处理（解权局不发 SESSION_FINISHED）。
"""
from __future__ import annotations

TERMINAL_STATUSES = frozenset({"FINISHED_VICTORY", "FINISHED_FAILURE"})


def red_units(state: dict) -> list[dict]:
    return [u for u in state["engine"]["units"]
            if u.get("side") == "RED" and not u.get("is_offmap")]


def red_troop_totals(state: dict) -> tuple[int, int]:
    """→ (troop_initial_total, troop_current_total)（红军非场外）。"""
    units = red_units(state)
    return (sum(int(u.get("troop_initial", 0)) for u in units),
            sum(int(u.get("troop_current", 0)) for u in units))


def red_troop_ratio(state: dict) -> float:
    initial, current = red_troop_totals(state)
    return round(current / initial, 4) if initial > 0 else 0.0


def red_casualties_total(state: dict) -> int:
    initial, current = red_troop_totals(state)
    return max(0, initial - current)


def avg_red_morale(state: dict) -> float:
    units = red_units(state)
    if not units:
        return 0.0
    return round(sum(int(u.get("morale", 0)) for u in units) / len(units), 2)


def crossed_ratio(state: dict) -> float:
    """已渡河兵力占现存红军兵力比例（战略脱离完成度）。"""
    units = red_units(state)
    current = sum(int(u.get("troop_current", 0)) for u in units)
    crossed = sum(int(u.get("troop_current", 0)) for u in units if u.get("crossed_river"))
    return round(crossed / current, 4) if current > 0 else 0.0


def all_ferries_blocked(state: dict) -> bool:
    sites = state["engine"].get("crossing_assets", {}).get("sites") or []
    return bool(sites) and all(s.get("blocked_by_enemy") for s in sites)


def had_qinggangpo_engagement(state: dict) -> bool:
    return any(e.get("location_key") == "qinggangpo"
               for e in state["engine"].get("engagements", []))


def _failure(reason: str, condition: str) -> dict:
    return {
        "ending_type": "DEFEAT",
        "counterfactual_zone": "GREEN",
        "reason": reason,
        "failure_condition": condition,
    }


def check_ending(state: dict, config: dict) -> dict | None:
    """终局判定：失败六条件优先，其后胜利四层；未终局返回 None。

    约定：本函数在回合结算末（TURN_RESOLVED 已 apply，session_status=WAITING_PLAYER）
    调用；"未能战略脱离" 只在最终回合结算完才判。
    """
    status = state.get("session_status")
    if status in TERMINAL_STATUSES:
        return None  # 已终局，不重复判定

    fail_cfg = config.get("failure") or {}
    end_cfg = config.get("endings") or {}
    hq_cfg = config.get("hq_threat") or {}

    # 失败 ① 恶意越界 → 解除指挥权（安全层置 PLAYER_RELIEVED，此处只做映射）
    if status == "PLAYER_RELIEVED":
        return {"ending_type": "RELIEVED", "counterfactual_zone": "GREEN",
                "reason": "严重越界，解除指挥权", "failure_condition": "relieved"}

    # 失败 ② 军委指挥所被突破
    if int(state["engine"].get("hq_threat", 0)) >= int(hq_cfg.get("breach_threshold", 100)):
        return _failure("统帅部被突破，全军指挥中枢瓦解", "hq_breached")

    # 失败 ③ 红军主力有效兵力低于 60%
    ratio = red_troop_ratio(state)
    if ratio < float(fail_cfg.get("troop_ratio_floor", 0.60)):
        return _failure(f"红军主力有效兵力仅余 {ratio:.0%}，低于底线", "troop_ratio")

    # 失败 ④ 核心军团士气崩溃（morale_floor_units 全体低于 floor；
    #   morale_floor_turns 的跨回合连续性由调用方逐回合调用本函数自然承载——
    #   本层判"当前全体核心军团同时崩溃"，M1 口径）
    floor = int(fail_cfg.get("morale_floor", 25))
    core_keys = fail_cfg.get("morale_floor_units") or []
    units_by_key = {u["unit_key"]: u for u in state["engine"]["units"]}
    core_units = [units_by_key[k] for k in core_keys if k in units_by_key]
    alive_core = [u for u in core_units if int(u.get("troop_current", 0)) > 0]
    if alive_core and all(int(u.get("morale", 0)) < floor for u in alive_core):
        return _failure("核心军团士气崩溃，部队失去战斗意志", "morale_collapse")

    # 失败 ⑤ 关键渡口全被封锁且无替代路线
    if fail_cfg.get("ferry_blocked_defeat", True) and all_ferries_blocked(state):
        return _failure("三处渡口均被敌封锁，战略脱离通道断绝", "ferries_blocked")

    # 胜利判定：主力完成西渡（战略脱离）
    cr = crossed_ratio(state)
    deadline = int(fail_cfg.get("escape_deadline_turn", 8))
    if cr >= 0.85:
        casualties = red_casualties_total(state)
        morale_avg = avg_red_morale(state)
        excellent_max = int(end_cfg.get("excellent_casualty_max", 3000))
        pyrrhic_min = int(end_cfg.get("pyrrhic_casualty_min", 5000))
        pyrrhic_morale = int(end_cfg.get("pyrrhic_morale_avg_max", 40))
        ms_req = end_cfg.get("masterstroke_requires") or {}

        # 奇谋达成：合理反事实路线（未经青杠坡血战即完成脱离）
        non_historical_route = not had_qinggangpo_engagement(state)
        if (ms_req.get("non_historical_route", True) and non_historical_route
                and casualties < pyrrhic_min and morale_avg > pyrrhic_morale):
            return {"ending_type": "MASTERSTROKE", "counterfactual_zone": "YELLOW",
                    "reason": "以非史实路线完成战略脱离（推演线，非史实）",
                    "failure_condition": None}
        # 惨胜：伤亡/士气代价过高
        if casualties >= pyrrhic_min or morale_avg <= pyrrhic_morale:
            return {"ending_type": "PYRRHIC", "counterfactual_zone": "GREEN",
                    "reason": "渡河成功，但伤亡与士气代价过高", "failure_condition": None}
        # 优秀达成：伤亡低于史实
        if casualties < excellent_max:
            return {"ending_type": "EXCELLENT", "counterfactual_zone": "GREEN",
                    "reason": "成功一渡赤水，且伤亡低于史实基线", "failure_condition": None}
        # 历史达成
        return {"ending_type": "HISTORICAL", "counterfactual_zone": "GREEN",
                "reason": "成功一渡赤水，完成战略转移", "failure_condition": None}

    # 失败 ⑥ 未能完成战略脱离（最终回合已结算仍未渡河）
    if (int(state.get("turn", 1)) >= deadline
            and state.get("session_status") == "WAITING_PLAYER"):
        return _failure("未能在敌合围前完成战略脱离", "escape_deadline")

    return None
