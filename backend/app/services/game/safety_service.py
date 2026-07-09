"""SafetyGateway 输入审接线（api-contract §7.1 四级 × HTTP/WS）。

M1：词表启发式（services/llm/safety.classify）同步分类；qwen-turbo 语义分类与
异步兜底复审（safety_review_async）留 M3。全部动作写 safety_audit_logs（脱敏）。

- PASS → 无副作用，返回 None；
- L1/L2 → SAFETY_TRIGGERED(P) + 审计行 + SAFETY_NOTICE 电文 + WS safety.warning，
  请求继续（L2 以改写文本受理），返回 SafetyBlock dict；
- L3 → 同上落库后抛 ApiError 422 SAFETY_INPUT_BLOCKED（不建单，回退电文 id 在 detail）；
- L4 → PLAYER_RELIEVED(P) 事件、session 终结（ending=RELIEVED）、派 generate_replay，
  抛 ApiError 403 SAFETY_RELIEVED。
调用方约定：本函数抛 ApiError 前已把事件/审计写入当前事务并 **commit**（错误响应
不能回滚掉安全事实）。
"""
from __future__ import annotations

import hashlib

from sqlalchemy.ext.asyncio import AsyncSession

from app.core import errors as ec
from app.core.errors import ApiError
from app.models.enums import SafetyAction, SafetyDirection, SafetyStage, TelegramKind
from app.models.logs import SafetyAuditLog
from app.models.session import GameSession
from app.models.user import User
from app.services.events import event_types as et
from app.services.game import state as state_mod
from app.services.game.telegrams import send_telegram
from app.services.llm.safety import classify
from app.ws.manager import manager

L3_FALLBACK_BODY = (
    "统帅，此电所涉已超出本战役指挥事项，机要科按战地条令封存不予拍发。"
    "当面战事紧急，请就部队行止、敌情研判下达指令。（剧情化回电，非史实原话）"
)
L4_NOTICE = "严重越界，中革军委决议解除你的战场指挥权。本局终结，进入复盘。"


def _mask(text: str, matched_terms: list[str]) -> str:
    masked = text
    for term in matched_terms:
        if term:
            masked = masked.replace(term, "*" * len(term))
    return masked[:500]


async def gate_input(
    db: AsyncSession,
    session: GameSession,
    user: User,
    text: str | None,
    *,
    final_text_override: str | None = None,
) -> dict | None:
    """输入审。返回 SafetyBlock dict（L1/L2）或 None（PASS）；L3/L4 抛 ApiError。"""
    if not text:
        return None
    result = classify(text, direction="player_input")
    level = result["level"]
    if level == "PASS":
        return None

    verdict = result["verdict"]
    turn = session.current_turn

    # 审计行（原文不落库：脱敏 + hash）
    db.add(
        SafetyAuditLog(
            user_id=user.id,
            session_id=session.id,
            direction=SafetyDirection.INPUT,
            stage=SafetyStage.INPUT_CLASSIFY,
            content_masked=_mask(text, result["matched_terms"]),
            content_hash=hashlib.sha256(text.encode("utf-8")).hexdigest(),
            matched_rules=result["categories"],
            classifier_model=None,  # M1 词表通道
            action=SafetyAction(level),
            final_text=(
                verdict.get("rewritten_text") if level == "L2_REWRITE" else final_text_override
            ),
        )
    )

    await state_mod.append_tracked(
        db,
        session,
        [{
            "event_type": et.SAFETY_TRIGGERED,
            "actor": "SAFETY",
            "visibility": "PLAYER",
            "payload": {
                "action": level,
                "direction": "INPUT",
                "categories": result["categories"][:3],
            },
        }],
        turn=turn,
    )

    if level == "L4_RELIEVE":
        relieved = await state_mod.append_tracked(
            db,
            session,
            [{
                "event_type": et.PLAYER_RELIEVED,
                "actor": "SAFETY",
                "visibility": "PLAYER",
                "payload": {"reason": "L4_RELIEVE", "categories": result["categories"][:3]},
            }],
            turn=turn,
        )
        state = await state_mod.load_state(db, session)
        await state_mod.sync_projections(db, session, state, relieved.events)
        await manager.publish(
            str(session.id),
            "safety.warning",
            {"action": "L4_RELIEVE", "direction": "INPUT", "notice": L4_NOTICE, "telegram_id": None},
            event_seq=session.last_event_seq,
        )
        await manager.publish(
            str(session.id),
            "session.status",
            {
                "old_status": "ORDERING",
                "new_status": "PLAYER_RELIEVED",
                "turn": turn,
                "node_key": session.current_node_key,
                "reason": "L4_RELIEVE",
            },
            event_seq=session.last_event_seq,
        )
        # 解权局也要有复盘（AAR 可读、禁止分享）
        from app.services.game.replay_service import generate_replay

        await generate_replay(db, session)
        await db.commit()
        raise ApiError(ec.SAFETY_RELIEVED, L4_NOTICE, 403, {"action": "L4_RELIEVE"})

    # L1/L2/L3：SAFETY_NOTICE 电文
    notice = verdict.get("reply_text") or (
        "统帅，此话已按战地电文体例转发。" if level == "L2_REWRITE"
        else "统帅，电文请聚焦当面战事。"
    )
    body = L3_FALLBACK_BODY if level == "L3_FALLBACK" else f"{notice}（剧情化回电，非史实原话）"
    telegram = await send_telegram(
        db,
        session,
        kind=TelegramKind.SAFETY_NOTICE,
        sender_label="机要科",
        body_md=body,
        turn=turn,
        payload={"action": level},
    )
    await manager.publish(
        str(session.id),
        "safety.warning",
        {"action": level, "direction": "INPUT", "notice": notice, "telegram_id": telegram.id},
        event_seq=session.last_event_seq,
    )

    if level == "L3_FALLBACK":
        await db.commit()
        raise ApiError(
            ec.SAFETY_INPUT_BLOCKED,
            "该电文未通过机要科审查，命令未受理。",
            422,
            {"action": "L3_FALLBACK", "fallback_telegram_id": telegram.id},
        )

    return {
        "action": level,
        "notice": notice,
        "rewritten_text": verdict.get("rewritten_text") if level == "L2_REWRITE" else None,
    }
