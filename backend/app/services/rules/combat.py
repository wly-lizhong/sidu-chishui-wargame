# -*- coding: utf-8 -*-
"""combat：战力/伤亡公式（technical-design §10）与小规模接触战（skirmish）结算。

combat_power = troop * training * equipment * ammo_factor * morale_factor
             * fatigue_factor * terrain_factor * commander_factor * posture_factor
casualty_rate = base_rate * enemy_power / own_power * exposure * terrain_lethality * duration

terrain 查找规则：scenario_locations.terrain 的 per-location 值（combat_factor/lethality）
优先，缺失时回落 config.combat 按 location_type 的默认值（data-model §7 说明）。
"""
from __future__ import annotations

from app.services.events import event_types as et
from app.services.rules.movement import band_lookup

WOUNDED_RATIO_DEFAULT = 0.7


def terrain_combat_factors(location_key: str | None, locations: dict[str, dict],
                           config: dict) -> tuple[float, float]:
    """→ (terrain_factor, terrain_lethality)。per-location 覆盖 config 默认。"""
    combat_cfg = config.get("combat") or {}
    factor_by_type = combat_cfg.get("terrain_factor") or {}
    lethality_by_type = combat_cfg.get("terrain_lethality") or {}
    entry = locations.get(location_key or "")
    if entry is None:
        return 1.0, 1.0
    terrain = entry.get("terrain") or {}
    location_type = entry.get("location_type", "BATTLEFIELD")
    factor = terrain.get("combat_factor")
    if factor is None:
        factor = factor_by_type.get(location_type, 1.0)
    lethality = terrain.get("lethality")
    if lethality is None:
        lethality = lethality_by_type.get(location_type, 1.0)
    return float(factor), float(lethality)


def combat_power(unit: dict, config: dict, terrain_factor: float = 1.0,
                 commander_factor: float = 1.0, posture_override: str | None = None) -> float:
    """单位战力。posture_override：战斗上下文强制姿态（如敌进攻方按 ATTACK 计）。"""
    combat_cfg = config.get("combat") or {}
    posture = posture_override or unit.get("posture", "REST")
    ammo_factor = band_lookup(unit.get("ammo", 50), combat_cfg.get("ammo_factor_bands") or [[0, 1.0]])
    morale_factor = band_lookup(unit.get("morale", 50), combat_cfg.get("morale_factor_bands") or [[0, 1.0]])
    fatigue_factor = band_lookup(unit.get("fatigue", 0), combat_cfg.get("fatigue_factor_bands") or [[0, 1.0]])
    posture_factor = (combat_cfg.get("posture_factor") or {}).get(posture, 1.0)
    power = (
        unit.get("troop_current", 0)
        * unit.get("training", 1.0)
        * unit.get("equipment", 1.0)
        * ammo_factor
        * morale_factor
        * fatigue_factor
        * terrain_factor
        * commander_factor
        * posture_factor
    )
    return round(power, 3)


def side_power(units: list[dict], config: dict, terrain_factor: float = 1.0,
               posture_override: str | None = None) -> float:
    return round(sum(
        combat_power(u, config, terrain_factor=terrain_factor, posture_override=posture_override)
        for u in units
    ), 3)


def casualty_rate(base_rate: float, enemy_power: float, own_power: float,
                  exposure: float, terrain_lethality: float, duration_ticks: float = 1.0) -> float:
    """己方每 tick 伤亡比例（占 troop_current）。own_power 归零时按 4 倍压制封顶。"""
    ratio = enemy_power / own_power if own_power > 0 else 4.0
    ratio = min(ratio, 4.0)
    return base_rate * ratio * exposure * terrain_lethality * duration_ticks


def split_casualties(total: int, config: dict) -> tuple[int, int]:
    """总减员 → (killed, wounded)。wounded_ratio_of_casualties=0.7。"""
    wounded_ratio = (config.get("combat") or {}).get("wounded_ratio_of_casualties", WOUNDED_RATIO_DEFAULT)
    wounded = int(round(total * wounded_ratio))
    killed = total - wounded
    return killed, wounded


def casualties_event(unit: dict, total: int, cause: str, engagement_id: str | None,
                     config: dict, turn: int) -> dict:
    """CASUALTIES_APPLIED 事件（visibility 按阵营：RED=PLAYER、敌=SERVER——铁律 h）。"""
    total = max(0, min(int(total), int(unit.get("troop_current", 0))))
    killed, wounded = split_casualties(total, config)
    payload = {
        "unit_key": unit["unit_key"],
        "killed": killed,
        "wounded": wounded,
        "troop_after": int(unit.get("troop_current", 0)) - total,
        "wounded_after": int(unit.get("wounded", 0)) + wounded,
        "cause": cause,
    }
    if engagement_id is not None:
        payload["engagement_id"] = engagement_id
    return {
        "event_type": et.CASUALTIES_APPLIED,
        "visibility": "PLAYER" if unit.get("side") == "RED" else "SERVER",
        "turn": turn,
        "payload": payload,
    }


def resolve_skirmish(
    units_by_key: dict[str, dict],
    attacker_keys: list[str],
    defender_keys: list[str],
    location_key: str,
    locations: dict[str, dict],
    config: dict,
    rng,
    turn: int,
    *,
    ticks: int = 6,
    engagement_id: str | None = None,
) -> list[dict]:
    """小规模接触战（非青杠坡剧场）：UNIT_ENGAGED → 伤亡/士气 → BATTLE_RESOLVED(DISENGAGED)。

    返回事件列表；调用方逐个 apply 到工作 state。攻方按 ATTACK、守方按 DEFEND 口径计算。
    """
    combat_cfg = config.get("combat") or {}
    base_rate = combat_cfg.get("base_casualty_rate_per_tick", 0.008)
    exposure_cfg = combat_cfg.get("exposure") or {}
    engagement_id = engagement_id or f"eng-{location_key}-{turn}"
    terrain_factor, lethality = terrain_combat_factors(location_key, locations, config)

    attackers = [units_by_key[k] for k in attacker_keys]
    defenders = [units_by_key[k] for k in defender_keys]
    atk_power = side_power(attackers, config, terrain_factor=1.0, posture_override="ATTACK")
    def_power = side_power(defenders, config, terrain_factor=terrain_factor, posture_override="DEFEND")

    events: list[dict] = [{
        "event_type": et.UNIT_ENGAGED,
        "visibility": "PLAYER",
        "turn": turn,
        "payload": {
            "engagement_id": engagement_id,
            "attacker_keys": list(attacker_keys),
            "defender_keys": list(defender_keys),
            "location_key": location_key,
        },
    }]

    total_casualties: dict[str, dict] = {}
    enemy_loss_total = 0.0
    noise = rng.uniform(0.95, 1.05)
    for side_units, own_power, enemy_power, exposure_key in (
        (attackers, atk_power, def_power, "ATTACK"),
        (defenders, def_power, atk_power, "DEFEND"),
    ):
        exposure = exposure_cfg.get(exposure_key, 1.0)
        rate = casualty_rate(base_rate, enemy_power, own_power, exposure, lethality, ticks)
        for unit in side_units:
            loss = int(round(unit.get("troop_current", 0) * rate * noise))
            ev = casualties_event(unit, loss, "BATTLE", engagement_id, config, turn)
            events.append(ev)
            if unit.get("side") == "RED":
                # 铁律 3：PLAYER 可见的 total_casualties 只含红军精确数
                total_casualties[unit["unit_key"]] = {
                    "killed": ev["payload"]["killed"], "wounded": ev["payload"]["wounded"],
                }
            else:
                enemy_loss_total += ev["payload"]["killed"] + ev["payload"]["wounded"]
            if unit.get("side") == "RED" and loss > 0:
                morale_after = max(0, int(unit.get("morale", 50)) - 5)
                events.append({
                    "event_type": et.MORALE_CHANGED,
                    "visibility": "PLAYER",
                    "turn": turn,
                    "payload": {"unit_key": unit["unit_key"], "delta": morale_after - int(unit.get("morale", 50)),
                                "after": morale_after, "reason_code": "CASUALTY_SHOCK"},
                })

    events.append({
        "event_type": et.BATTLE_RESOLVED,
        "visibility": "PLAYER",
        "turn": turn,
        "payload": {
            "engagement_id": engagement_id,
            "outcome": "DISENGAGED",
            "duration_hours": round(ticks * combat_cfg.get("tick_minutes", 30) / 60.0, 1),
            "location_key": location_key,
            "total_casualties": total_casualties,
            "enemy_casualties_estimate": int(round(enemy_loss_total * 0.9 / 50.0) * 50),
        },
    })
    return events
