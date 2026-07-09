# -*- coding: utf-8 -*-
"""capacity：机要科容量（technical-design §11 / config.signal_capacity）。

每回合基础容量 10；给军团长命令 cost=2、师长 3、团长 4；紧急 +2；模糊自然语言 +1~3；
军委会议 cost=3。过载后果（按超出点数分档）：
  delay_chance  = 超出点数 × 0.08（ORDER_DELAYED，PLAYER——机要科知道电文迟发）
  garble_chance = 超出点数 × 0.03（ORDER_GARBLED，SERVER——玩家只见执行偏差）
  loss_chance   = 超出点数 × 0.01（ORDER_LOST，SERVER）
"""
from __future__ import annotations

# 层级 → config.signal_capacity 里的成本键；HQ 按军团级口径（军委直属令）
_ECHELON_COST_KEY = {
    "HQ": "cost_corps_order",
    "CORPS": "cost_corps_order",
    "DIVISION": "cost_division_order",
    "REGIMENT": "cost_regiment_order",
}

_DEFAULT_COSTS = {"cost_corps_order": 2, "cost_division_order": 3, "cost_regiment_order": 4}


def item_cost(target_echelon: str, config: dict) -> int:
    sc = config.get("signal_capacity") or {}
    key = _ECHELON_COST_KEY.get(target_echelon, "cost_corps_order")
    return int(sc.get(key, _DEFAULT_COSTS[key]))


def order_cost(order: dict, units_by_key: dict[str, dict], config: dict) -> int:
    """一道命令的容量成本 = Σ按目标单位层级的条目成本 + 紧急附加 + 模糊附加。

    order 结构：{"priority", "items": [{"target_unit", ...}], "vague_level"?: 0-3}
    """
    sc = config.get("signal_capacity") or {}
    cost = 0
    for it in order.get("items") or []:
        unit = units_by_key.get(it.get("target_unit"))
        echelon = unit.get("echelon", "CORPS") if unit else "CORPS"
        cost += item_cost(echelon, config)
    if order.get("priority") == "URGENT":
        cost += int(sc.get("urgent_surcharge", 2))
    vague = int(order.get("vague_level") or 0)
    if vague > 0:
        lo, hi = sc.get("vague_surcharge_range", [1, 3])
        cost += max(int(lo), min(int(hi), vague))
    return cost


def council_cost(config: dict) -> int:
    return int((config.get("signal_capacity") or {}).get("council_cost", 3))


def verification_cost(method: str, config: dict) -> int:
    vc = (config.get("signal_capacity") or {}).get("verification_cost") or {}
    return int(vc.get(method, 2))


def turn_capacity(config: dict) -> int:
    return int((config.get("signal_capacity") or {}).get("per_turn_base", 10))


def overload_chances(points_over: int, config: dict) -> dict[str, float]:
    """超容量点数 → {delay, garble, loss} 概率（0 点全为 0）。"""
    sc = config.get("signal_capacity") or {}
    points = max(0, int(points_over))
    return {
        "delay": round(points * float(sc.get("overload_delay_chance_per_point", 0.08)), 4),
        "garble": round(points * float(sc.get("overload_garble_chance_per_point", 0.03)), 4),
        "loss": round(points * float(sc.get("overload_loss_chance_per_point", 0.01)), 4),
    }


def capacity_consumed_payload(order_id: str | None, cost: int, used_after: int,
                              capacity: int, config: dict) -> dict:
    """CAPACITY_CONSUMED payload（data-model §4.5-11；过载时 delay_chance 必填）。"""
    overloaded = used_after > capacity
    payload: dict = {
        "cost": int(cost),
        "used_after": int(used_after),
        "capacity": int(capacity),
        "overloaded": overloaded,
    }
    if order_id is not None:
        payload["order_id"] = order_id
    if overloaded:
        payload["delay_chance"] = overload_chances(used_after - capacity, config)["delay"]
    return payload
