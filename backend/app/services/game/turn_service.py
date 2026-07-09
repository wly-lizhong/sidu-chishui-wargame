"""三义推进 + 回合结算（api-contract §2.3.14 / §5 resolve_turn）。

- start_turn：TURN_STARTED + TURN_START 快照 + 简报电文 → BRIEFING（同步）。
- show_briefing：BRIEFING_SHOWN → ORDERING（同步）。
- resolve_turn：rules.plan_turn（内部含青杠坡 run_battle 与终局判定）→ 事件批次
  入库 → reducer 投影 → TURN_END 快照 → 终局时链 generate_replay。
  幂等键 resolve_turn:{session_id}:turn={n}。
"""
from __future__ import annotations

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import errors as ec
from app.core.errors import ApiError
from app.models.enums import (
    CouncilStatus,
    OrderStatus,
    SessionStatus,
    SnapshotKind,
    TelegramKind,
)
from app.models.events import GameEvent
from app.models.session import CouncilMeeting, GameSession, Order
from app.services.events import event_types as et
from app.services.events.rng import turn_rng
from app.services.game import state as state_mod
from app.services.game.player_view import push_state_patch
from app.services.game.telegrams import send_telegram
from app.services.rules.api import plan_turn
from app.ws.manager import manager

ACTIVE_COUNCIL_STATUSES = (CouncilStatus.CONVENED, CouncilStatus.IN_PROGRESS)


async def _push_status(
    session: GameSession, old: str, new: str, reason: str | None = None
) -> None:
    await manager.publish(
        str(session.id),
        "session.status",
        {
            "old_status": old,
            "new_status": new,
            "turn": session.current_turn,
            "node_key": session.current_node_key,
            "reason": reason,
        },
        event_seq=session.last_event_seq,
    )


async def _node_for_turn(db: AsyncSession, session: GameSession, turn: int) -> dict:
    from app.models.scenario import ScenarioNode

    node = await db.scalar(
        sa.select(ScenarioNode).where(
            ScenarioNode.scenario_id == session.scenario_id, ScenarioNode.turn == turn
        )
    )
    if node is None:
        return {"node_key": session.current_node_key, "title": "", "battle_date_label": "",
                "briefing_md": "", "interventions": []}
    return {
        "node_key": node.node_key,
        "title": node.title,
        "battle_date_label": node.battle_date_label,
        "briefing_md": node.briefing_md,
        "interventions": node.interventions or [],
    }


async def start_turn(
    db: AsyncSession, session: GameSession, idem_key: str | None
) -> dict:
    old_status = session.status.value
    state = await state_mod.load_state(db, session)
    turn = int(state["turn"]) + (1 if session.status == SessionStatus.WAITING_PLAYER else 0)
    scenario = await state_mod.get_scenario(db, session)
    config = state_mod.scenario_config(scenario)
    node = await _node_for_turn(db, session, turn)
    weather = (config.get("weather_schedule") or {}).get(str(turn), state.get("weather", "CLEAR"))

    events = [{
        "event_type": et.TURN_STARTED,
        "actor": "RULE_ENGINE",
        "visibility": "PLAYER",
        "turn": turn,
        "payload": {
            "turn": turn,
            "node_key": node["node_key"],
            "game_date_label": node["battle_date_label"],
            "weather": weather,
            "available_interventions": list(node["interventions"]),
        },
    }]
    if weather != state.get("weather"):
        events.append({
            "event_type": et.WEATHER_CHANGED,
            "actor": "RULE_ENGINE",
            "visibility": "PLAYER",
            "turn": turn,
            "payload": {"old": state.get("weather"), "new": weather},
        })
    result = await state_mod.append_tracked(
        db, session, events, turn=turn, idempotency_key=idem_key
    )
    state = await state_mod.load_state(db, session)
    await state_mod.sync_projections(db, session, state, result.events)
    state_mod.write_snapshot(db, session, state, SnapshotKind.TURN_START, turn=turn)
    if node["briefing_md"]:
        await send_telegram(
            db, session,
            kind=TelegramKind.NARRATOR,
            sender_label="参谋部",
            body_md=node["briefing_md"],
            turn=turn,
        )
    await _push_status(session, old_status, session.status.value, "TURN_STARTED")
    await push_state_patch(db, session)
    return {"from_status": old_status, "to_status": session.status.value,
            "phase": "START_TURN", "turn": turn, "task_dispatched": False}


async def show_briefing(
    db: AsyncSession, session: GameSession, idem_key: str | None
) -> dict:
    old_status = session.status.value
    state = await state_mod.load_state(db, session)
    turn = int(state["turn"])
    result = await state_mod.append_tracked(
        db,
        session,
        [{
            "event_type": et.BRIEFING_SHOWN,
            "actor": "SYSTEM",
            "visibility": "PLAYER",
            "payload": {
                "turn": turn,
                "node_key": state["node_key"],
                "briefing_ref": f"scenario_nodes/{state['node_key']}/briefing_md",
            },
        }],
        turn=turn,
        idempotency_key=idem_key,
    )
    state = await state_mod.load_state(db, session)
    await state_mod.sync_projections(db, session, state, result.events)
    await _push_status(session, old_status, session.status.value, "BRIEFING_SHOWN")
    return {"from_status": old_status, "to_status": session.status.value,
            "phase": "SHOW_BRIEFING", "turn": turn, "task_dispatched": False}


async def _turn_interventions(db: AsyncSession, session: GameSession, turn: int) -> list[dict]:
    """本回合玩家已打出的干预（事件为真理源）→ already_emitted 条目。"""
    rows = (
        await db.scalars(
            sa.select(GameEvent)
            .where(
                GameEvent.session_id == session.id,
                GameEvent.turn == turn,
                GameEvent.event_type == et.INTERVENTION_PLAYED,
            )
            .order_by(GameEvent.seq)
        )
    ).all()
    out = []
    seen: set[str] = set()
    for r in rows:
        key = (r.payload or {}).get("intervention_key")
        if key and key not in seen:
            seen.add(key)
            out.append({
                "intervention_key": key,
                "params": (r.payload or {}).get("params"),
                "already_emitted": True,
            })
    return out


async def resolve_turn(db: AsyncSession, session: GameSession) -> None:
    """回合结算本体（Celery resolve_turn 任务包装同一函数）。"""
    state = await state_mod.load_state(db, session)
    turn = int(state["turn"])
    scenario = await state_mod.get_scenario(db, session)
    config = state_mod.scenario_config(scenario)

    order_rows = (
        await db.scalars(
            sa.select(Order)
            .where(
                Order.session_id == session.id,
                Order.turn == turn,
                Order.status == OrderStatus.ACCEPTED,
            )
            .order_by(Order.created_at)
        )
    ).all()
    orders: list[dict] = [
        {
            "order_id": str(r.id),
            "source": r.source.value,
            "priority": r.priority.value,
            "items": r.items or [],
        }
        for r in order_rows
    ]
    orders.extend(await _turn_interventions(db, session, turn))

    rng = turn_rng(int(session.rng_seed), turn)
    events = plan_turn(state, orders, config, rng)
    idem_key = f"resolve_turn:{session.id}:turn={turn}"
    result = await state_mod.append_tracked(
        db, session, events, turn=turn, idempotency_key=idem_key
    )
    if result.short_circuited:
        return  # 同回合已结算过（幂等短路）

    new_state = await state_mod.load_state(db, session)
    await state_mod.sync_projections(db, session, new_state, result.events)
    state_mod.write_snapshot(db, session, new_state, SnapshotKind.TURN_END, turn=turn)

    # WS 演出流：battle.tick（eager 模式不限速；worker 模式按 theater_speed 节流）
    battle_seen = False
    for ev in result.events:
        if ev.event_type == et.UNIT_ENGAGED and not battle_seen:
            battle_seen = True
            await _push_status(session, "RESOLVING", "BATTLE_THEATER", "UNIT_ENGAGED")
        elif ev.event_type == et.BATTLE_TICK:
            await manager.publish(str(session.id), "battle.tick", ev.payload, event_seq=ev.seq)

    # 回合战报电文
    resolved = next(
        (ev for ev in result.events if ev.event_type == et.TURN_RESOLVED), None
    )
    if resolved is not None:
        stats = resolved.payload.get("summary_stats", {})
        await send_telegram(
            db, session,
            kind=TelegramKind.NARRATOR,
            sender_label="参谋部",
            body_md=(
                f"回合 {turn} 战况汇总：我军现有兵力约 {stats.get('red_troop_total', '—')}，"
                f"本回合伤亡约 {stats.get('casualties_this_turn', '—')}，"
                f"平均士气 {stats.get('morale_avg', '—')}。数字为战地粗报，口径存差异。"
            ),
            turn=turn,
        )

    finished = next(
        (ev for ev in result.events if ev.event_type == et.SESSION_FINISHED), None
    )
    if finished is not None:
        from app.services.game.replay_service import generate_replay

        await generate_replay(db, session)

    await push_state_patch(db, session)
    await _push_status(session, "RESOLVING", session.status.value, "TURN_RESOLVED")


async def advance(
    db: AsyncSession,
    session: GameSession,
    body,
    idempotency_key: str | None,
) -> tuple[int, dict]:
    """三义推进分派。→ (http_status, AdvanceOut dict)。"""
    if body.expected_turn is not None and body.expected_turn != session.current_turn:
        raise ApiError(
            ec.SESSION_INVALID_STATE, "回合已推进，请刷新战局。", 409,
            {"current_turn": session.current_turn, "current_status": session.status.value},
        )
    if body.expected_status is not None and body.expected_status != session.status.value:
        raise ApiError(
            ec.SESSION_INVALID_STATE, "战局状态已变化，请刷新。", 409,
            {"current_turn": session.current_turn, "current_status": session.status.value},
        )

    idem_key = (
        f"api:advance:{session.id}:{idempotency_key}" if idempotency_key else None
    )
    if idem_key:
        from app.services.events.append import find_by_idempotency_key

        head = await find_by_idempotency_key(db, idem_key)
        if head is not None:
            phase = {
                et.TURN_STARTED: "START_TURN",
                et.BRIEFING_SHOWN: "SHOW_BRIEFING",
            }.get(head.event_type, "RESOLVE_TURN")
            return (200, {
                "from_status": session.status.value,
                "to_status": session.status.value,
                "phase": phase,
                "turn": session.current_turn,
                "task_dispatched": False,
                "replayed": True,
            })

    status = session.status
    if status in (SessionStatus.CREATED, SessionStatus.WAITING_PLAYER):
        return (200, await start_turn(db, session, idem_key))
    if status == SessionStatus.BRIEFING:
        return (200, await show_briefing(db, session, idem_key))
    if status in (SessionStatus.ORDERING, SessionStatus.AI_CONSULTING):
        active_council = await db.scalar(
            sa.select(CouncilMeeting).where(
                CouncilMeeting.session_id == session.id,
                CouncilMeeting.status.in_(ACTIVE_COUNCIL_STATUSES),
            )
        )
        if active_council is not None:
            raise ApiError(
                ec.SESSION_COUNCIL_ACTIVE, "军委会议未拍板，请先决议或搁置。", 409,
                {"council_meeting_id": str(active_council.id)},
            )
        old_status = status.value
        turn = session.current_turn
        session.status = SessionStatus.RESOLVING  # 行级过渡态（无事件，快照态由事件流承载）
        await _push_status(session, old_status, "RESOLVING", "RESOLVE_TURN")
        from app.workers.dispatch import dispatch_resolve_turn

        await dispatch_resolve_turn(db, session)
        return (202, {
            "from_status": old_status,
            "to_status": "RESOLVING",
            "phase": "RESOLVE_TURN",
            "turn": turn,
            "task_dispatched": True,
        })
    raise ApiError(
        ec.SESSION_INVALID_STATE, "当前状态不能推进。", 409,
        {"current_status": status.value,
         "allowed_statuses": ["CREATED", "BRIEFING", "ORDERING", "AI_CONSULTING", "WAITING_PLAYER"]},
    )
