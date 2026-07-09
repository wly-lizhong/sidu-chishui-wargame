"""战术剧场干预（api-contract §2.3.13）：六大写 key、免机要科容量、一回合一次。

M1 回合制口径：干预在 ORDERING/AI_CONSULTING 打出 → INTERVENTION_PLAYED 事件
（reducer 即时施加姿态/标记变更）；本回合 resolve 时以 already_emitted 条目传入
plan_turn/run_battle 施加战斗参数效果（不重复发事件）。
"""
from __future__ import annotations

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import errors as ec
from app.core.errors import ApiError
from app.models.enums import SessionStatus, TelegramKind
from app.models.events import GameEvent
from app.models.session import GameSession
from app.services.events import event_types as et
from app.services.game import state as state_mod
from app.services.game.player_view import push_state_patch
from app.services.game.telegrams import send_telegram

ALLOWED_STATUSES = (
    SessionStatus.ORDERING, SessionStatus.AI_CONSULTING, SessionStatus.BATTLE_THEATER,
)

#: 确认电署名与效果描述（剧情化描述，非史实原话）
_EFFECTS = {
    "COMMIT_CADRE_REGIMENT": ("陈赓", "干部团出预备队位置，向永安寺方向反冲击。"),
    "ZHU_DE_FRONTLINE": ("朱德", "总司令亲赴前沿，各阵地士气可稳。"),
    "RECALL_RED_2_DIVISION": ("林彪", "红二师星夜回援土城方向。"),
    "CONTINUE_ASSAULT": ("彭德怀", "各军团组织力量继续压向当面之敌。"),
    "PARTIAL_WITHDRAW": ("刘伯承", "前沿各部交替掩护，逐次脱离接触。"),
    "PREPARE_WEST_CROSSING": ("刘伯承", "工兵先遣队向渡口方向开进，连夜筹渡。"),
}


async def play_intervention(
    db: AsyncSession,
    session: GameSession,
    intervention_key: str,
    params: dict | None,
    idempotency_key: str | None,
) -> dict:
    if session.status not in ALLOWED_STATUSES:
        raise ApiError(
            ec.SESSION_INVALID_STATE, "当前阶段不能打出干预。", 409,
            {"current_status": session.status.value,
             "allowed_statuses": [s.value for s in ALLOWED_STATUSES]},
        )
    if intervention_key not in et.INTERVENTION_KEYS:
        raise ApiError(
            ec.ORDER_INTERVENTION_UNAVAILABLE, "未知干预。", 422,
            {"intervention_key": intervention_key, "available": []},
        )

    idem_key = (
        f"api:interventions:{session.id}:{idempotency_key}" if idempotency_key else None
    )
    if idem_key:
        from app.services.events.append import find_by_idempotency_key

        head = await find_by_idempotency_key(db, idem_key)
        if head is not None:
            _, summary = _EFFECTS[intervention_key]
            return {
                "event_seq": head.seq,
                "intervention_key": intervention_key,
                "accepted": True,
                "effects_summary": f"{summary}（剧情化描述，非史实原话）",
                "replayed": True,
            }

    state = await state_mod.load_state(db, session)
    available = state["player_view"].get("available_interventions") or []
    if intervention_key not in available:
        raise ApiError(
            ec.ORDER_INTERVENTION_UNAVAILABLE, "该干预当前不可用。", 422,
            {"intervention_key": intervention_key, "available": available},
        )
    turn = int(state["turn"])
    dup = await db.scalar(
        sa.select(GameEvent).where(
            GameEvent.session_id == session.id,
            GameEvent.turn == turn,
            GameEvent.event_type == et.INTERVENTION_PLAYED,
        )
    )
    played_keys = set()
    if dup is not None:
        rows = (
            await db.scalars(
                sa.select(GameEvent).where(
                    GameEvent.session_id == session.id,
                    GameEvent.turn == turn,
                    GameEvent.event_type == et.INTERVENTION_PLAYED,
                )
            )
        ).all()
        played_keys = {(r.payload or {}).get("intervention_key") for r in rows}
    if intervention_key in played_keys:
        raise ApiError(
            ec.ORDER_INTERVENTION_UNAVAILABLE, "该干预本回合已打出。", 422,
            {"intervention_key": intervention_key, "reason": "already_played",
             "available": available},
        )

    payload: dict = {"intervention_key": intervention_key, "turn": turn}
    if params:
        payload["params"] = params
    result = await state_mod.append_tracked(
        db,
        session,
        [{
            "event_type": et.INTERVENTION_PLAYED,
            "actor": "PLAYER",
            "visibility": "PLAYER",
            "payload": payload,
        }],
        turn=turn,
        idempotency_key=idem_key,
    )
    new_state = await state_mod.load_state(db, session)
    await state_mod.sync_projections(db, session, new_state, result.events)

    sender, summary = _EFFECTS[intervention_key]
    await send_telegram(
        db, session,
        kind=TelegramKind.COMMANDER_REPLY,
        sender_label=sender,
        body_md=f"{summary}（剧情化回电，非史实原话）",
        turn=turn,
    )
    await push_state_patch(db, session)
    return {
        "event_seq": result.first_seq,
        "intervention_key": intervention_key,
        "accepted": True,
        "effects_summary": f"{summary}（剧情化描述，非史实原话）",
    }
