"""当前 state 装载 / 剧本上下文 / 投影同步（data-model §4-§5 接线）。

- load_state：最近快照 + 其后全部事件 reduce → 即时一致 state（api-contract §1.9）。
  reduce 在服务端内存进行，engine 分支不出本包。
- scenario_ctx：SESSION_CREATED reduce 需要的剧本上下文（同 version 冻结 → 回放确定）。
- sync_projections：事件批次落库后，把 state 物化回 game_sessions / units /
  intel_reports / orders 行（与事件同一事务，事件是因、行是果）。
"""
from __future__ import annotations

import copy
import uuid
from datetime import datetime, timezone
from typing import Any

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.enums import (
    CounterfactualZone,
    EndingType,
    IntelSource,
    OrderStatus,
    SessionStatus,
    UnitPosture,
)
from app.models.events import GameEvent
from app.models.scenario import Scenario, ScenarioNode, ScenarioUnit
from app.models.session import GameSession, GameStateSnapshot, IntelReport, Order, Unit
from app.services.events import event_types as et
from app.services.events.reducer import apply_event
from app.services.events.state_hash import state_hash
from app.services.rules.defaults import DEFAULT_CONFIG


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


async def get_scenario(db: AsyncSession, session: GameSession) -> Scenario:
    return await db.scalar(sa.select(Scenario).where(Scenario.id == session.scenario_id))


def scenario_config(scenario: Scenario) -> dict:
    """规则引擎参数：seed config 为准，缺省回落内置 DEFAULT_CONFIG。"""
    return scenario.config if scenario.config else DEFAULT_CONFIG


async def scenario_ctx(db: AsyncSession, scenario: Scenario) -> dict:
    """SESSION_CREATED reduce 上下文（与 api/sessions.py 建局逻辑同构）。"""
    scenario_units = (
        await db.scalars(
            sa.select(ScenarioUnit)
            .where(ScenarioUnit.scenario_id == scenario.id)
            .order_by(ScenarioUnit.unit_key)
        )
    ).all()
    nodes = (
        await db.scalars(
            sa.select(ScenarioNode)
            .where(ScenarioNode.scenario_id == scenario.id)
            .order_by(ScenarioNode.turn)
        )
    ).all()
    return {
        "config": scenario.config or {},
        "units": [
            {
                "unit_key": su.unit_key,
                "name": su.name,
                "side": su.side.value,
                "echelon": su.echelon.value,
                "commander_key": su.commander_key,
                "parent_unit_key": su.parent_unit_key,
                "initial_location_key": su.initial_location_key,
                "initial_stats": su.initial_stats or {},
                "is_offmap": su.is_offmap,
            }
            for su in scenario_units
        ],
        "nodes": [
            {
                "turn": n.turn,
                "node_key": n.node_key,
                "title": n.title,
                "game_date_label": n.battle_date_label,
                "objectives": n.objectives or [],
                "interventions": n.interventions or [],
            }
            for n in nodes
        ],
    }


async def append_tracked(
    db: AsyncSession,
    session: GameSession,
    events: list[dict],
    *,
    turn: int,
    idempotency_key: str | None = None,
):
    """append_events + 回写 ORM 对象的 last_event_seq（SQL RETURNING 不进 identity map）。"""
    from app.services.events.append import append_events

    result = await append_events(
        db, session.id, events, turn=turn, idempotency_key=idempotency_key
    )
    if not result.short_circuited and result.last_seq is not None:
        session.last_event_seq = result.last_seq
    return result


async def latest_snapshot(db: AsyncSession, session_id: uuid.UUID) -> GameStateSnapshot | None:
    return await db.scalar(
        sa.select(GameStateSnapshot)
        .where(GameStateSnapshot.session_id == session_id)
        .order_by(GameStateSnapshot.event_seq.desc())
        .limit(1)
    )


async def load_state(db: AsyncSession, session: GameSession) -> dict:
    """最近快照 + 其后事件（全 visibility，服务端 reduce）→ 即时一致 state。"""
    snap = await latest_snapshot(db, session.id)
    if snap is None:  # 建局即写 MANUAL 快照，理论不可达
        raise LookupError(f"session {session.id} 无任何快照")
    state: dict = snap.state
    rows = (
        await db.scalars(
            sa.select(GameEvent)
            .where(GameEvent.session_id == session.id, GameEvent.seq > snap.event_seq)
            .order_by(GameEvent.seq)
        )
    ).all()
    for r in rows:
        state = apply_event(
            state,
            {
                "event_type": r.event_type,
                "turn": r.turn,
                "visibility": r.visibility.value,
                "payload": r.payload,
            },
        )
    if not rows:
        # apply_event 未跑（无新事件）时不要把 ORM 持有的 dict 直接交给调用方改
        state = copy.deepcopy(state)
    return state


def write_snapshot(
    db: AsyncSession,
    session: GameSession,
    state: dict,
    kind,
    turn: int | None = None,
) -> GameStateSnapshot:
    snap = GameStateSnapshot(
        session_id=session.id,
        turn=int(turn if turn is not None else state.get("turn", 1)),
        kind=kind,
        event_seq=session.last_event_seq,
        state=state,
        state_hash=state_hash(state),
    )
    db.add(snap)
    return snap


# ------------------------------------------------------------------ 投影同步

def intel_row_id(session_id: uuid.UUID, payload_report_id: str) -> uuid.UUID:
    """intel_reports 行主键 = uuid5(session, 玩家可见 intel_report_id)。

    事件 payload 的 intel_report_id 由确定性 rng 生成——同 rng_seed 两局会产出
    相同 UUID，直接作全局 PK 会跨局撞键；uuid5 加 session 命名空间后仍确定、
    且天然按局隔离（玩家侧继续使用 payload id，端点内做映射）。
    """
    return uuid.uuid5(uuid.NAMESPACE_OID, f"intel:{session_id}:{payload_report_id}")


_UNIT_SYNC_FIELDS = (
    "location_key", "march", "troop_current", "ammo", "food", "fatigue",
    "morale", "wounded", "engaged", "destroyed", "crossed_river",
)


async def sync_projections(
    db: AsyncSession,
    session: GameSession,
    state: dict,
    appended_events: list[Any] | None = None,
) -> None:
    """state → 行投影（同一事务内调用；调用方 commit）。

    appended_events：本批次 AppendedEvent 列表（用于 intel/orders 行级维护）。
    """
    # 1) game_sessions
    session.status = SessionStatus(state["session_status"])
    session.current_turn = int(state["turn"])
    session.current_node_key = state["node_key"]

    for ev in appended_events or []:
        payload = ev.payload or {}
        if ev.event_type == et.TURN_STARTED and session.started_at is None:
            session.started_at = utcnow()
        elif ev.event_type == et.SESSION_FINISHED:
            session.ending_type = EndingType(payload["ending_type"])
            session.counterfactual_zone = CounterfactualZone(
                payload.get("counterfactual_zone", "GREEN")
            )
            if payload.get("score") is not None:
                session.score = payload["score"]
            session.finished_at = utcnow()
        elif ev.event_type == et.PLAYER_RELIEVED:
            session.ending_type = EndingType.RELIEVED
            session.counterfactual_zone = CounterfactualZone.GREEN
            session.finished_at = utcnow()
        elif ev.event_type == et.INTEL_RECEIVED:
            db.add(
                IntelReport(
                    id=intel_row_id(session.id, payload["intel_report_id"]),
                    session_id=session.id,
                    turn=ev.turn,
                    source=IntelSource(payload["source"]),
                    subject_unit_key=payload.get("subject_unit_key"),
                    location_key=payload.get("location_key"),
                    headline=payload["headline"],
                    body_md=payload.get("body_md") or payload["headline"],
                    estimate=payload.get("estimate") or {},
                    confidence=int(payload["confidence"]),
                    verifiable=bool(payload.get("verifiable", True)),
                )
            )
        elif ev.event_type == et.INTEL_VERIFIED:
            report = await db.scalar(
                sa.select(IntelReport).where(
                    IntelReport.id == intel_row_id(session.id, payload["intel_report_id"]),
                    IntelReport.session_id == session.id,
                )
            )
            if report is not None:
                report.verified = True
        elif ev.event_type in (
            et.ORDER_ACCEPTED, et.ORDER_REJECTED, et.ORDER_DELAYED, et.ORDER_PARSED,
        ):
            order_id = payload.get("order_id")
            row = None
            try:
                row = await db.scalar(
                    sa.select(Order).where(
                        Order.id == uuid.UUID(str(order_id)), Order.session_id == session.id
                    )
                )
            except (ValueError, TypeError):
                row = None  # 史实脚本命令的确定性 id 不在 orders 表（正常）
            if row is None:
                continue
            if ev.event_type == et.ORDER_PARSED:
                row.status = OrderStatus.PARSED
                row.items = payload.get("items", row.items)
                if payload.get("player_intent") is not None:
                    row.player_intent = payload["player_intent"]
            elif ev.event_type == et.ORDER_ACCEPTED:
                row.status = OrderStatus.ACCEPTED
                if payload.get("capacity_cost") is not None:
                    row.capacity_cost = payload["capacity_cost"]
            elif ev.event_type == et.ORDER_REJECTED:
                row.status = OrderStatus.REJECTED
                row.reject_reason = payload.get("reason_code")
            elif ev.event_type == et.ORDER_DELAYED:
                row.status = OrderStatus.DELAYED

    # 2) units（引擎真值表全量对齐；13 行量级，M1 直接全刷）
    rows = (await db.scalars(sa.select(Unit).where(Unit.session_id == session.id))).all()
    by_key = {r.unit_key: r for r in rows}
    for u in state["engine"]["units"]:
        row = by_key.get(u["unit_key"])
        if row is None:
            continue
        row.posture = UnitPosture(u.get("posture", "REST"))
        for field in _UNIT_SYNC_FIELDS:
            setattr(row, field, u.get(field))
