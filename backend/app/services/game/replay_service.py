"""复盘生成（api-contract §2.4 / §5 generate_replay）。

- 评分：SESSION_FINISHED.score（plan_turn 已算）优先；解权/无终局事件时
  rules.compute_score 兜底。
- 史实对照：llm.generate_review（mock）→ review_report.v1（divergences ≥3、
  player_line/historical_line）；失败降级为规则模板（router 内建 fallback）。
- REVIEW 揭示：误译真相（INTEL_MISTRANSLATED, visibility=REVIEW）与误传/丢失
  真相（ORDER_GARBLED/ORDER_LOST, visibility=REVIEW）补发——REVIEW 后玩家可见。
- 解权局（PLAYER_RELIEVED）：只发 REPLAY_GENERATED，不发 SESSION_FINISHED，
  状态停在 PLAYER_RELIEVED（BLOCKER-6）。
"""
from __future__ import annotations

import secrets

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.enums import (
    CounterfactualZone,
    EndingType,
    SessionStatus,
    SnapshotKind,
    TelegramKind,
)
from app.models.events import GameEvent
from app.models.session import GameSession, Replay
from app.services.events import event_types as et
from app.services.game import llm_log
from app.services.game import state as state_mod
from app.services.game.telegrams import send_telegram
from app.services.llm import runtime as llm
from app.services.llm.runtime import REVIEW_NOTE
from app.services.rules.api import compute_score
from app.ws.manager import manager

_CROCKFORD = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"

#: timeline 摘要词表（事件类型 → 简述模板）
_TIMELINE_LABELS = {
    et.SESSION_CREATED: "战局开始",
    et.TURN_STARTED: "回合开始",
    et.ORDER_ACCEPTED: "军令下达",
    et.ORDER_REJECTED: "军令被拒",
    et.INTEL_RECEIVED: "收到情报",
    et.INTEL_VERIFIED: "情报复核结果",
    et.COUNCIL_CONVENED: "召开军委会议",
    et.COUNCIL_RESOLVED: "军委会议拍板",
    et.UNIT_ENGAGED: "接敌交战",
    et.BATTLE_RESOLVED: "战斗收束",
    et.INTERVENTION_PLAYED: "统帅干预",
    et.CROSSING_STARTED: "渡河开始",
    et.CROSSING_COMPLETED: "部队渡河完成",
    et.TURN_RESOLVED: "回合结算",
    et.SESSION_SURRENDERED: "主动收束战局",
    et.PLAYER_RELIEVED: "解除指挥权",
    et.SESSION_FINISHED: "战局终局",
    et.INTEL_MISTRANSLATED: "【真相】情报误译揭示",
    et.ORDER_GARBLED: "【真相】电文误传揭示",
    et.ORDER_LOST: "【真相】电文丢失揭示",
}


def _share_code() -> str:
    return "".join(secrets.choice(_CROCKFORD) for _ in range(10))


async def _build_timeline(db: AsyncSession, session: GameSession) -> list[dict]:
    rows = (
        await db.scalars(
            sa.select(GameEvent)
            .where(
                GameEvent.session_id == session.id,
                GameEvent.visibility.in_(("PLAYER", "REVIEW")),
                GameEvent.event_type.in_(tuple(_TIMELINE_LABELS)),
            )
            .order_by(GameEvent.seq)
        )
    ).all()
    timeline = []
    for r in rows:
        entry = {
            "seq": r.seq,
            "turn": r.turn,
            "event_type": r.event_type,
            "summary": _TIMELINE_LABELS.get(r.event_type, r.event_type),
            "at": r.created_at.isoformat() if r.created_at else None,
        }
        if r.visibility.value == "REVIEW":
            entry["revealed"] = True
        timeline.append(entry)
    return timeline


async def generate_replay(db: AsyncSession, session: GameSession) -> Replay:
    """幂等：replays.session_id UNIQUE + 事件键 generate_replay:{session_id}。"""
    existing = await db.scalar(sa.select(Replay).where(Replay.session_id == session.id))
    if existing is not None:
        return existing

    state = await state_mod.load_state(db, session)
    relieved = state["session_status"] == "PLAYER_RELIEVED" or (
        session.ending_type == EndingType.RELIEVED
    )

    # 终局口径
    finished_ev = await db.scalar(
        sa.select(GameEvent)
        .where(
            GameEvent.session_id == session.id,
            GameEvent.event_type == et.SESSION_FINISHED,
        )
        .order_by(GameEvent.seq.desc())
        .limit(1)
    )
    if relieved:
        ending_type, zone = "RELIEVED", "GREEN"
        score = compute_score(state, {}, {})
    elif finished_ev is not None:
        payload = finished_ev.payload or {}
        ending_type = payload.get("ending_type", "DEFEAT")
        zone = payload.get("counterfactual_zone", "GREEN")
        score = payload.get("score") or compute_score(state, {}, {})
    else:
        # surrender 口径：ending=DEFEAT（api-contract 附录 A-10）
        ending_type, zone = "DEFEAT", "GREEN"
        score = compute_score(state, {}, {})

    turn = int(state["turn"])

    # REVIEW 揭示事件（误译/误传/丢失真相）
    reveal_events: list[dict] = []
    for item in state["engine"].get("mistranslation_ledger") or []:
        reveal_events.append({
            "event_type": et.INTEL_MISTRANSLATED,
            "actor": "SYSTEM",
            "visibility": "REVIEW",
            "payload": {
                "intel_report_id": item.get("intel_report_id"),
                "real_troop": item.get("real_troop"),
                "multiplier": item.get("multiplier"),
                "revealed": True,
            },
        })
    for key, override in (state["engine"].get("order_overrides") or {}).items():
        order_id, _, item_id = key.partition(":")
        if override.get("lost"):
            reveal_events.append({
                "event_type": et.ORDER_LOST,
                "actor": "SYSTEM",
                "visibility": "REVIEW",
                "payload": {"order_id": order_id, "item_id": item_id, "revealed": True},
            })
        elif override.get("garbled"):
            reveal_events.append({
                "event_type": et.ORDER_GARBLED,
                "actor": "SYSTEM",
                "visibility": "REVIEW",
                "payload": {"order_id": order_id, "item_id": item_id,
                            "garbled": override["garbled"], "revealed": True},
            })

    # 复盘叙事（mock LLM；失败自动降级规则模板）
    review = await llm.generate_review({
        "ending_type": ending_type,
        "battle_summary": f"回合 {turn} 终局，结局 {ending_type}。",
        "score_inputs": {f"{k}_score": v for k, v in score.items() if k != "total"},
        "total_score": score.get("total"),
    })
    try:  # 复盘生成调用日志（旁路，失败不断业务）
        await llm_log.record_llm_call(
            db, session=session, task_name="generate_replay", result=review
        )
    except Exception:  # noqa: BLE001
        pass
    report_out = review["output"]

    report = {
        "battle_title": report_out.get("battle_title", "一渡赤水"),
        "divergences": report_out.get("divergences", []),
        "player_line": report_out.get("player_line", []),
        "historical_line": report_out.get("historical_line", []),
        "insights": report_out.get("insights", []),
        "score_breakdown": report_out.get("score_breakdown", []),
        "casualty_presentation": "约数+区间+口径存差异",
        "historical_note": REVIEW_NOTE,
    }

    replay = Replay(
        session_id=session.id,
        share_code=_share_code(),
        title=report_out.get("battle_title", "一渡赤水"),
        summary_md=(
            f"《{report_out.get('battle_title', '一渡赤水')}》——结局 {ending_type}，"
            f"总评 {score.get('total')} 分。（复盘为推演性内容，非历史评价）"
        ),
        report=report,
        timeline=[],  # 揭示事件落库后再生成
        ending_type=EndingType(ending_type),
        counterfactual_zone=CounterfactualZone(zone),
    )
    db.add(replay)
    await db.flush()

    events = [{
        "event_type": et.REPLAY_GENERATED,
        "actor": "SYSTEM",
        "visibility": "PLAYER",
        "payload": {"replay_id": str(replay.id), "ending_type": ending_type},
    }]
    events.extend(reveal_events)
    result = await state_mod.append_tracked(
        db, session, events, turn=turn,
        idempotency_key=f"generate_replay:{session.id}",
    )

    # 终态与快照
    new_state = await state_mod.load_state(db, session)
    await state_mod.sync_projections(db, session, new_state, result.events)
    if relieved:
        session.status = SessionStatus.PLAYER_RELIEVED  # 不被 FINISHED_* 洗掉
        session.ending_type = EndingType.RELIEVED
    if session.score is None:
        session.score = score
    if session.ending_type is None:
        session.ending_type = EndingType(ending_type)
        session.counterfactual_zone = CounterfactualZone(zone)
    state_mod.write_snapshot(db, session, new_state, SnapshotKind.FINAL, turn=turn)

    replay.timeline = await _build_timeline(db, session)

    await send_telegram(
        db, session,
        kind=TelegramKind.NARRATOR,
        sender_label="旁白",
        body_md=(
            "赤水河上硝烟渐散。这一局的每一道命令、每一封电报都已存档，"
            "复盘室的灯亮了。（剧情化回电，非史实原话）"
        ),
        turn=turn,
    )
    await manager.publish(
        str(session.id),
        "session.status",
        {
            "old_status": "REVIEW",
            "new_status": session.status.value,
            "turn": turn,
            "node_key": session.current_node_key,
            "reason": "REPLAY_GENERATED",
        },
        event_seq=session.last_event_seq,
    )
    return replay
