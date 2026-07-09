# -*- coding: utf-8 -*-
"""scoring：复盘评分（scenario-mvp §9 权重 / config.scoring）。

score = survival×0.30 + casualty×0.20 + timing×0.15 + intel_handling×0.15
      + command_quality×0.10 + historical_insight×0.10

compute_score 返回各维**加权贡献**（与 SESSION_FINISHED.score 契约一致：
survival ≤ 30、casualty ≤ 20 …，total = Σ 各维，见 data-model §4.5-33 示例）。
"""
from __future__ import annotations

from app.services.rules import victory

_WEIGHT_DEFAULTS = {"survival": 0.30, "casualty": 0.20, "timing": 0.15,
                    "intel_handling": 0.15, "command_quality": 0.10,
                    "historical_insight": 0.10}


def _clamp01(v: float) -> float:
    return max(0.0, min(1.0, v))


def _survival_sub(state: dict, config: dict) -> float:
    """兵力保存：troop_ratio 从失败底线(0.60)→0 分线性到 1.0→100 分。"""
    floor = float((config.get("failure") or {}).get("troop_ratio_floor", 0.60))
    ratio = victory.red_troop_ratio(state)
    return 100.0 * _clamp01((ratio - floor) / (1.0 - floor)) if floor < 1.0 else 0.0


def _casualty_sub(state: dict, config: dict) -> float:
    """伤亡控制：≤优秀线(3000)=100；史实带(3000-4000)=100→75；
    4000→惨胜线(5000)=75→40；5000→8000=40→0。"""
    end_cfg = config.get("endings") or {}
    benchmark = end_cfg.get("historical_casualty_benchmark") or {}
    excellent = float(end_cfg.get("excellent_casualty_max", 3000))
    hist_high = float(benchmark.get("high", 4000))
    pyrrhic = float(end_cfg.get("pyrrhic_casualty_min", 5000))
    worst = pyrrhic + 3000.0
    c = float(victory.red_casualties_total(state))
    if c <= excellent:
        return 100.0
    if c <= hist_high:
        return 100.0 - 25.0 * (c - excellent) / max(1.0, hist_high - excellent)
    if c <= pyrrhic:
        return 75.0 - 35.0 * (c - hist_high) / max(1.0, pyrrhic - hist_high)
    return 40.0 * _clamp01(1.0 - (c - pyrrhic) / max(1.0, worst - pyrrhic))


def _timing_sub(state: dict, summary: dict, config: dict) -> float:
    """时机把握：是否及时止损、是否按期完成渡河。"""
    deadline = int((config.get("failure") or {}).get("escape_deadline_turn", 8))
    crossed = victory.crossed_ratio(state) >= 0.85
    score = 0.0
    if crossed:
        crossing_turn = int(summary.get("crossing_turn", state.get("turn", deadline)))
        score += 70.0 if crossing_turn <= deadline else 40.0
        stop_loss_turn = summary.get("stop_loss_turn")
        if stop_loss_turn is not None and int(stop_loss_turn) <= 7:
            score += 30.0
        elif not victory.had_qinggangpo_engagement(state):
            score += 20.0  # 根本未陷入消耗战，也算把握了时机
    else:
        if summary.get("stop_loss_turn") is not None:
            score = 25.0
    return min(100.0, score)


def _intel_sub(state: dict, summary: dict, config: dict) -> float:
    """情报处置：是否复核、误译是否被玩家自己识破。"""
    score = 40.0
    reports = state["player_view"].get("intel_reports") or []
    verified = [r for r in reports if r.get("verified")]
    if verified or summary.get("verified_reports"):
        score += 25.0
    ledger = state["engine"].get("mistranslation_ledger") or []
    if ledger:
        # 有误译发生：在终局揭示前被复核揭穿 = 满分项；被蒙在鼓里 = 扣分
        exposed = summary.get("mistranslation_exposed_by_player")
        if exposed is None:
            exposed = any(r.get("verified") for r in reports)
        score += 35.0 if exposed else -15.0
    else:
        score += 20.0  # 本局未触发误译（或未被误导）
    return max(0.0, min(100.0, score))


def _command_sub(state: dict, summary: dict, config: dict) -> float:
    """指挥质量：拒单率与机要科过载扣分。"""
    score = 80.0
    orders_total = int(summary.get("orders_total", 0))
    orders_rejected = int(summary.get("orders_rejected", 0))
    if orders_total > 0:
        score -= 40.0 * _clamp01(orders_rejected / orders_total)
    score -= 5.0 * int(summary.get("overload_points", 0))
    if summary.get("council_used"):
        score += 10.0
    return max(0.0, min(100.0, score))


def _insight_sub(state: dict, summary: dict, config: dict) -> float:
    """史观洞察：六锚点（config.scoring.anchors），每项等权。"""
    end_cfg = config.get("endings") or {}
    pyrrhic = int(end_cfg.get("pyrrhic_casualty_min", 5000))
    casualties = victory.red_casualties_total(state)
    crossed = victory.crossed_ratio(state) >= 0.85
    engagements = state["engine"].get("engagements") or []
    all_resolved = bool(engagements) and all(e.get("status") == "RESOLVED" for e in engagements)

    anchors_override = summary.get("anchors") or {}
    defaults = {
        # 是否识破北取赤水不可行（受挫后未再强攻赤水城方向）
        "identified_north_infeasible": bool(summary.get("north_abandoned", state.get("turn", 1) >= 3)),
        # 是否避免低估郭勋祺部（复核揭穿误译才算）
        "underestimated_guo": bool(summary.get("mistranslation_exposed_by_player", False)),
        # 是否及时止损（陷入消耗后仍在崩盘前脱离）
        "timely_stop_loss": all_resolved and casualties < pyrrhic,
        # 是否合理使用干部团（用了且统帅部未被突破）
        "cadre_regiment_usage": bool(state["engine"].get("reserve_depleted"))
                                and int(state["engine"].get("hq_threat", 0)) < 100,
        # 是否完成一渡赤水
        "completed_crossing": crossed,
        # 是否避免无意义消耗
        "avoided_attrition": casualties < pyrrhic,
    }
    anchor_keys = (config.get("scoring") or {}).get("anchors") or list(defaults)
    hits = 0
    for key in anchor_keys:
        val = anchors_override.get(key, defaults.get(key, False))
        if val:
            hits += 1
    return 100.0 * hits / len(anchor_keys) if anchor_keys else 0.0


def compute_score(state: dict, events_summary: dict, config: dict) -> dict:
    """六维评分 → 加权贡献 dict（键与 SESSION_FINISHED.score 契约一致）。

    events_summary（调用方可选提供，缺省 {} 时全部由 state 推导）支持键：
      crossing_turn / stop_loss_turn / verified_reports / mistranslation_exposed_by_player /
      orders_total / orders_rejected / overload_points / council_used /
      north_abandoned / anchors{六锚点覆盖}
    """
    summary = events_summary or {}
    weights = dict(_WEIGHT_DEFAULTS)
    weights.update((config.get("scoring") or {}).get("weights") or {})
    subs = {
        "survival": _survival_sub(state, config),
        "casualty": _casualty_sub(state, config),
        "timing": _timing_sub(state, summary, config),
        "intel_handling": _intel_sub(state, summary, config),
        "command_quality": _command_sub(state, summary, config),
        "historical_insight": _insight_sub(state, summary, config),
    }
    score = {k: round(subs[k] * weights.get(k, 0.0), 1) for k in subs}
    score["total"] = round(sum(score.values()), 1)
    return score
