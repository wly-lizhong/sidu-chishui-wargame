"""电文落库 + TELEGRAM_SENT 事件 + WS telegram.new（同一事务；conventions §8.1）。

historical_note 三 const 之一强制；tone 缺省 CALM。
"""
from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.models.enums import TelegramKind
from app.models.session import GameSession, Telegram
from app.schemas.common import TelegramOut
from app.services.events import event_types as et
from app.services.game.state import append_tracked
from app.services.llm.runtime import COUNCIL_NOTE, REVIEW_NOTE, TELEGRAM_NOTE
from app.ws.manager import manager

_ALLOWED_NOTES = {TELEGRAM_NOTE, COUNCIL_NOTE, REVIEW_NOTE, "史实电文（有来源）"}
_TONES = {"CALM", "GRAVE", "INTENSE"}


def telegram_out(t: Telegram) -> TelegramOut:
    payload = t.payload or {}
    tone = payload.get("tone")
    return TelegramOut(
        id=t.id,
        turn=t.turn,
        kind=t.kind.value,
        sender_commander_key=t.sender_commander_key,
        sender_label=t.sender_label,
        body_md=t.body_md,
        payload=payload,
        tone=tone if tone in _TONES else "CALM",
        historical_note=t.historical_note,
        claim_refs=t.claim_refs or [],
        order_id=t.order_id,
        intel_report_id=t.intel_report_id,
        council_meeting_id=t.council_meeting_id,
        is_read=t.is_read,
        created_at=t.created_at,
    )


async def send_telegram(
    db: AsyncSession,
    session: GameSession,
    *,
    kind: TelegramKind,
    sender_label: str,
    body_md: str,
    turn: int | None = None,
    sender_commander_key: str | None = None,
    payload: dict[str, Any] | None = None,
    historical_note: str = TELEGRAM_NOTE,
    claim_refs: list[str] | None = None,
    order_id: uuid.UUID | None = None,
    intel_report_id: uuid.UUID | None = None,
    council_meeting_id: uuid.UUID | None = None,
    emit_event: bool = True,
    push_ws: bool = True,
) -> Telegram:
    """电文落库（flush 取 id）→ TELEGRAM_SENT(P) 事件 → WS telegram.new。"""
    if historical_note not in _ALLOWED_NOTES:
        raise ValueError(f"historical_note 必须为 conventions §8.1 三 const 之一: {historical_note!r}")
    if historical_note == "史实电文（有来源）" and not claim_refs:
        raise ValueError("史实电文必须携带非空 claim_refs（compliance 应用层校验）")

    turn_val = int(turn if turn is not None else session.current_turn)
    telegram = Telegram(
        session_id=session.id,
        turn=turn_val,
        kind=kind,
        sender_commander_key=sender_commander_key,
        sender_label=sender_label,
        body_md=body_md,
        payload=payload or {},
        historical_note=historical_note,
        claim_refs=claim_refs or [],
        order_id=order_id,
        intel_report_id=intel_report_id,
        council_meeting_id=council_meeting_id,
    )
    db.add(telegram)
    await db.flush()  # 取 BIGSERIAL id
    await db.refresh(telegram)  # 载入 server_default 列（created_at），防异步惰性加载炸裂

    if emit_event:
        await append_tracked(
            db,
            session,
            [{
                "event_type": et.TELEGRAM_SENT,
                "actor": "AGENT" if sender_commander_key else "SYSTEM",
                "visibility": "PLAYER",
                "payload": {
                    "telegram_id": telegram.id,
                    "kind": kind.value,
                    "sender_commander_key": sender_commander_key,
                },
            }],
            turn=turn_val,
        )
    if push_ws:
        await manager.publish(
            str(session.id),
            "telegram.new",
            telegram_out(telegram).model_dump(mode="json"),
            event_seq=session.last_event_seq,
        )
    return telegram
