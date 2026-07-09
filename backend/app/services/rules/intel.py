# -*- coding: utf-8 -*-
"""intel：情报双轨（data-model §6 / scenario-mvp §7）。

- 从 engine 真值生成 player_view 情报：真值 → 施加误差/误译 → 只把失真结果写入
  INTEL_RECEIVED（PLAYER）。真值与失真参数只出现在 INTEL_MISTRANSLATED（SERVER）
  与 engine.mistranslation_ledger（reducer 落账）。
- 旅/团误译（回合 3，source=RADIO_INTERCEPT，event=tucheng_enemy_strength）：
  概率 0.35；enemy_scale 显示为 real × 0.55~0.65；confidence 虚高 +15。
- 情报复核：INTEL_VERIFY_REQUESTED 入队（engine.pending_verifications），
  下一回合按成功率产生 INTEL_VERIFIED（揭示修正估计）。

所有随机只取自调用方注入的 rng；报告 ID 由 rng 生成确定性 UUID。
"""
from __future__ import annotations

import uuid

from app.services.events import event_types as et

MISTRANSLATION_TURN = 3  # scenario-mvp §7：土城敌情误译发生在回合 3（判断川军追兵）


def deterministic_uuid(rng) -> str:
    """从确定性 rng 生成 UUIDv4 形字符串（同 rng 序列必得同 ID）。"""
    return str(uuid.UUID(int=rng.getrandbits(128), version=4))


def _units_by_key(state: dict) -> dict[str, dict]:
    return {u["unit_key"]: u for u in state["engine"]["units"]}


def _noisy_range(real: int, error_pct: float, rng) -> tuple[int, int]:
    """一般情报噪声：real ± error_pct 区间化（低-高，取整到百位）。"""
    center = real * rng.uniform(1.0 - error_pct, 1.0 + error_pct)
    low = int(round(center * 0.9, -2))
    high = int(round(center * 1.15, -2))
    return max(low, 100), max(high, low + 100)


def _intel_received(rng, turn: int, source: str, headline: str, estimate: dict,
                    confidence: int, subject_unit_key: str | None = None,
                    location_key: str | None = None) -> tuple[str, dict]:
    """→ (intel_report_id, INTEL_RECEIVED 事件)。payload 只含显示值（玩家轨）。"""
    report_id = deterministic_uuid(rng)
    payload: dict = {
        "intel_report_id": report_id,
        "source": source,
        "headline": headline,
        "estimate": estimate,
        "confidence": int(max(0, min(100, confidence))),
    }
    if subject_unit_key is not None:
        payload["subject_unit_key"] = subject_unit_key
    if location_key is not None:
        payload["location_key"] = location_key
    return report_id, {
        "event_type": et.INTEL_RECEIVED,
        "visibility": "PLAYER",
        "turn": turn,
        "payload": payload,
    }


def generate_pursuer_intel(state: dict, config: dict, rng, turn: int) -> list[dict]:
    """回合 3 核心机制：川军追兵敌情（含 35% 旅/团误译）。

    真值 = 郭勋祺部 + 潘佐部 engine 兵力合计（追击集团口径）。
    误译：显示 real × uniform(0.55, 0.65) 区间、置信度虚高 +15、"约4个团"；
    双轨落地：PLAYER 事件只有显示值；SERVER 事件带真值与失真参数。
    """
    mt_cfg = (config.get("intel") or {}).get("mistranslation") or {}
    units = _units_by_key(state)
    guo = units.get("guo_xunqi_group")
    pan = units.get("pan_zuo_group")
    if guo is None:
        return []
    real_troop = int(guo.get("troop_current", 0)) + int(pan.get("troop_current", 0) if pan else 0)
    base_confidence = 67
    events: list[dict] = []

    roll = rng.random()
    mistranslated = roll < float(mt_cfg.get("probability", 0.35))
    if mistranslated:
        multiplier = rng.uniform(float(mt_cfg.get("scale_low", 0.55)),
                                 float(mt_cfg.get("scale_high", 0.65)))
        shown_center = real_troop * multiplier
        displayed_low = int(round(shown_center * 0.92, -2))
        displayed_high = int(round(shown_center * 1.08, -2))
        inflation = int(mt_cfg.get("confidence_inflation", 15))
        confidence = min(100, base_confidence + inflation)
        estimate = {
            "scale_text": "约4个团",
            "troop_low": displayed_low,
            "troop_high": displayed_high,
            "direction": "西向土城",
            "eta_hours": 20,
            "composition_note": "旅、团番号混杂，译电按团制折算",
        }
        report_id, received = _intel_received(
            rng, turn, mt_cfg.get("trigger_source", "RADIO_INTERCEPT"),
            "军委二局截获：川军追兵约四个团，向土城方向推进",
            estimate, confidence,
            subject_unit_key="guo_xunqi_group", location_key="xishui_donghuang",
        )
        events.append(received)
        events.append({
            "event_type": et.INTEL_MISTRANSLATED,
            "visibility": "SERVER",
            "turn": turn,
            "payload": {
                "intel_report_id": report_id,
                "real_troop": real_troop,
                "displayed_low": displayed_low,
                "displayed_high": displayed_high,
                "multiplier": round(multiplier, 4),
                "confidence_inflation": inflation,
                "rule_ref": "scenario-mvp#7 tucheng_enemy_strength",
            },
        })
    else:
        error_pct = float(((config.get("intel") or {}).get("generic_noise") or {})
                          .get("troop_error_pct", 0.15))
        low, high = _noisy_range(real_troop, error_pct, rng)
        estimate = {
            "scale_text": "旅级以上建制，恐逾万人",
            "troop_low": low,
            "troop_high": high,
            "direction": "西向土城",
            "eta_hours": 20,
        }
        _report_id, received = _intel_received(
            rng, turn, "RADIO_INTERCEPT",
            "军委二局截获：川军追兵建制较大，向土城方向推进",
            estimate, base_confidence,
            subject_unit_key="guo_xunqi_group", location_key="xishui_donghuang",
        )
        events.append(received)
    return events


def generate_turn_intel(state: dict, config: dict, rng) -> list[dict]:
    """回合脚本情报：每个战略回合产出 1-2 条 PLAYER 情报（真值永不出现在 PLAYER 轨）。"""
    turn = state["turn"]
    units = _units_by_key(state)
    error_pct = float(((config.get("intel") or {}).get("generic_noise") or {})
                      .get("troop_error_pct", 0.15))
    events: list[dict] = []

    if turn == 1:
        qian = units.get("qianjun_remnant")
        real = int(qian.get("troop_current", 2000)) if qian else 2000
        low, high = _noisy_range(real, error_pct, rng)
        _rid, ev = _intel_received(
            rng, turn, "LOCAL_REPORT",
            "地方报告：黔军残部溃散东窜，无再战之力",
            {"scale_text": "残部千余", "troop_low": low, "troop_high": high, "direction": "东窜"},
            55, subject_unit_key="qianjun_remnant", location_key="xishui_donghuang",
        )
        events.append(ev)
    elif turn == 2:
        garrison = units.get("chishui_garrison")
        real = int(garrison.get("troop_current", 3000)) if garrison else 3000
        low, high = _noisy_range(real, error_pct, rng)
        _rid, ev = _intel_received(
            rng, turn, "FRONTLINE_CONTACT",
            "前线急电：川军先敌布防黄陂洞、复兴场一线，我北进受阻",
            {"scale_text": "约一旅", "troop_low": low, "troop_high": high, "direction": "据险阻击"},
            75, subject_unit_key="chishui_garrison", location_key="huangpidong",
        )
        events.append(ev)
    elif turn == MISTRANSLATION_TURN:
        events.extend(generate_pursuer_intel(state, config, rng, turn))
    elif turn == 4:
        guo = units.get("guo_xunqi_group")
        real = int(guo.get("troop_current", 8000)) if guo else 8000
        center = real * rng.uniform(0.7, 0.8)
        low = int(round(center * 0.9, -2))
        high = int(round(center * 1.1, -2))
        _rid, ev = _intel_received(
            rng, turn, "SCOUT",
            "侦察分队报告：追敌先头已抵漏风垭以东，攻势甚锐",
            {"scale_text": "先头两团以上", "troop_low": low, "troop_high": high,
             "direction": "向青杠坡推进", "eta_hours": 10},
            60, subject_unit_key="guo_xunqi_group", location_key="loufengya",
        )
        events.append(ev)
    elif turn in (5, 6, 7):
        headlines = {
            5: "前线接敌报告：敌火力、兵力均超先前估计，后续梯队仍在增援",
            6: "前线接敌报告：敌整旅建制轮番冲击，恐系模范师主力",
            7: "前线接敌报告：敌攻势见疲，然我久战不利，续战徒增消耗",
        }
        guo = units.get("guo_xunqi_group")
        pan = units.get("pan_zuo_group")
        real = int((guo.get("troop_current", 0) if guo else 0)
                   + (pan.get("troop_current", 0) if pan else 0))
        low, high = _noisy_range(real, error_pct * 0.7, rng)
        _rid, ev = _intel_received(
            rng, turn, "FRONTLINE_CONTACT", headlines[turn],
            {"scale_text": "旅级以上，逾先前所报", "troop_low": low, "troop_high": high,
             "direction": "青杠坡正面"},
            78, subject_unit_key="guo_xunqi_group", location_key="qinggangpo",
        )
        events.append(ev)
    elif turn == 8:
        _rid, ev = _intel_received(
            rng, turn, "SCOUT",
            "侦察报告：赤水河西岸暂无敌封锁迹象，晨雾利于渡河",
            {"scale_text": "渡口方向无敌情", "direction": "河西"},
            60, location_key="hunxikou",
        )
        events.append(ev)
    return events


def resolve_pending_verifications(state: dict, config: dict, rng) -> list[dict]:
    """到期复核出队：result_turn == 当前回合 → INTEL_VERIFIED（PLAYER）。

    成功：confidence 修正 + corrected_estimate（据 engine 真值 ±10% 区间化，仍是估计）；
    失败：confidence 下调、无修正估计。容量在请求入队时已扣（BLOCKER-5），此处不扣。
    """
    turn = state["turn"]
    pending = [p for p in state["engine"].get("pending_verifications", [])
               if p.get("result_turn") == turn]
    if not pending:
        return []
    success_rates = (((config.get("intel") or {}).get("verification") or {})
                     .get("success_rate") or {})
    ledger = {item["intel_report_id"]: item
              for item in state["engine"].get("mistranslation_ledger", [])}
    reports = {r["intel_report_id"]: r
               for r in state["player_view"].get("intel_reports", [])}
    events: list[dict] = []
    for p in pending:
        report_id = p["intel_report_id"]
        method = p.get("method", "SCOUT")
        old_confidence = int(reports.get(report_id, {}).get("confidence", 60))
        success = rng.random() < float(success_rates.get(method, 0.5))
        payload: dict = {
            "intel_report_id": report_id,
            "method": method,
            "capacity_cost": int(p.get("capacity_cost", 2)),
            "old_confidence": old_confidence,
        }
        if success:
            ledger_item = ledger.get(report_id)
            if ledger_item is not None:
                real = int(ledger_item.get("real_troop", 0))
                low = int(round(real * rng.uniform(0.85, 0.95), -2))
                high = int(round(real * rng.uniform(1.05, 1.2), -2))
                payload["new_confidence"] = 55  # 揭穿误译：旧报作废，可信度重建
                payload["corrected_estimate"] = {
                    "scale_text": "恐不止四团，或有旅级建制",
                    "troop_low": low, "troop_high": high,
                }
                payload["superseding_report_id"] = deterministic_uuid(rng)
            else:
                payload["new_confidence"] = min(100, old_confidence + 15)
        else:
            payload["new_confidence"] = max(0, old_confidence - 10)
        events.append({
            "event_type": et.INTEL_VERIFIED,
            "visibility": "PLAYER",
            "turn": turn,
            "payload": payload,
        })
    return events
