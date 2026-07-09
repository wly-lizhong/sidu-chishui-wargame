"""战局端点（api-contract §2.3.1/§2.3.3/§2.3.4/§2.3.5/§2.3.6）。

- POST /api/sessions：同步建局（单事务）——INSERT game_sessions + 实例化 units
  + 写 SESSION_CREATED(seq=1) + kind=MANUAL 初始快照 + 配额 +1。
- GET snapshot：只出 player_view——SQL 逐路径抽取（engine 分支不进内存），
  白名单 pydantic 模型 extra="forbid" 双保险（data-model §6.2）。
- GET events：visibility 强制过滤（进行中只 PLAYER；REVIEW 后 PLAYER+REVIEW），
  SERVER 行不存在返回路径；caused_by_seq 指向不可见事件时置 null（防侧信道）。
"""
from __future__ import annotations

import secrets
import uuid
from datetime import datetime, timedelta

import sqlalchemy as sa
from fastapi import APIRouter, Header, Response

from app.api.deps import CurrentUser, Db, OwnedSession
from app.core import errors as ec
from app.core.errors import ApiError
from app.models.enums import (
    GameMode,
    ScenarioStatus,
    SnapshotKind,
    TelegramKind,
)
from app.models.events import GameEvent
from app.models.scenario import Scenario, ScenarioNode, ScenarioUnit
from app.models.session import GameSession, GameStateSnapshot, Telegram, Unit
from app.models.user import UserQuota, UserSettings
from app.schemas.common import (
    AdvanceIn,
    AdvanceOut,
    EventOut,
    EventPageOut,
    SessionCreateIn,
    SessionEnvelope,
    SessionOut,
    SessionScenarioRef,
    TelegramOut,
    TelegramPageOut,
    TelegramsReadIn,
    TelegramsReadOut,
)
from app.schemas.player import PlayerSnapshotOut
from app.services.events import event_types as et
from app.services.events.append import IdempotentReplay, append_events, find_by_idempotency_key
from app.services.events.reducer import reduce_stream
from app.services.events.state_hash import state_hash
from app.services.events.state_machine import REVIEW_VISIBLE_STATUSES

router = APIRouter(tags=["sessions"])

_TONES = {"CALM", "GRAVE", "INTENSE"}


def _new_rng_seed() -> int:
    """rng_seed 生成器（独立函数便于确定性测试注入固定 seed）。"""
    return secrets.randbits(62)


# ---------------------------------------------------------------- serializers

def _session_out(session: GameSession, scenario: Scenario) -> SessionOut:
    llm_budget = session.llm_budget or {}
    return SessionOut(
        id=session.id,
        scenario=SessionScenarioRef(
            id=scenario.id, code=scenario.code, version=scenario.version, title=scenario.title
        ),
        mode=session.mode.value,
        status=session.status.value,
        current_turn=session.current_turn,
        current_node_key=session.current_node_key,
        paused=False,  # 软暂停为 Redis 标志（§2.3.15），M1 恒 false
        ending_type=session.ending_type.value if session.ending_type else None,
        counterfactual_zone=(
            session.counterfactual_zone.value if session.counterfactual_zone else None
        ),
        score=session.score,
        latest_event_seq=session.last_event_seq,
        llm_degraded=bool(llm_budget.get("degraded", False)),
        started_at=session.started_at,
        finished_at=session.finished_at,
        created_at=session.created_at,
    )


async def _scenario_of(db, session: GameSession) -> Scenario:
    return await db.scalar(sa.select(Scenario).where(Scenario.id == session.scenario_id))


# ---------------------------------------------------------------- create

async def _check_quota(db, user_id: uuid.UUID) -> UserQuota | None:
    quota = await db.scalar(sa.select(UserQuota).where(UserQuota.user_id == user_id))
    if quota is None:
        return None
    now = datetime.now(quota.resets_at.tzinfo) if quota.resets_at.tzinfo else datetime.utcnow()
    if quota.resets_at <= now:  # 跨日重置
        quota.daily_sessions_used = 0
        while quota.resets_at <= now:
            quota.resets_at = quota.resets_at + timedelta(days=1)
    if (
        quota.daily_sessions_limit is not None
        and quota.daily_sessions_used >= quota.daily_sessions_limit
    ):
        raise ApiError(
            ec.RATE_SESSION_QUOTA,
            "今日免费战局数已用尽。",
            429,
            {
                "limit": quota.daily_sessions_limit,
                "used": quota.daily_sessions_used,
                "resets_at": quota.resets_at.isoformat(),
            },
        )
    return quota


@router.post("/api/sessions", response_model=SessionEnvelope, status_code=201)
async def create_session(
    body: SessionCreateIn,
    user: CurrentUser,
    db: Db,
    response: Response,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key", max_length=200),
) -> SessionEnvelope:
    # 幂等重放（事件层兜底键：api:sessions:{user_id}:{key}）
    event_idem_key = f"api:sessions:{user.id}:{idempotency_key}" if idempotency_key else None
    if event_idem_key:
        head = await find_by_idempotency_key(db, event_idem_key)
        if head is not None:
            session = await db.scalar(
                sa.select(GameSession).where(GameSession.id == head.session_id)
            )
            scenario = await _scenario_of(db, session)
            response.headers["Idempotency-Replayed"] = "true"
            return SessionEnvelope(session=_session_out(session, scenario))

    # 剧本定位：给 version 取精确行；缺省取该 code 的 ACTIVE 行
    stmt = sa.select(Scenario).where(Scenario.code == body.scenario_code)
    if body.scenario_version:
        stmt = stmt.where(Scenario.version == body.scenario_version)
    else:
        stmt = stmt.where(Scenario.status == ScenarioStatus.ACTIVE)
    scenario = await db.scalar(stmt)
    if scenario is None:
        raise ApiError(
            ec.SESSION_SCENARIO_NOT_FOUND,
            "剧本不存在或未启用。",
            404,
            {"scenario_code": body.scenario_code},
        )

    # 研究模式门槛（compliance §6）
    if body.mode == "RESEARCH":
        settings = await db.scalar(
            sa.select(UserSettings).where(UserSettings.user_id == user.id)
        )
        if settings is None or not settings.research_mode_enabled:
            raise ApiError(
                ec.SAFETY_RESEARCH_CONFIRM_REQUIRED,
                "研究模式需先在设置中确认开启。",
                428,
            )

    quota = await _check_quota(db, user.id)

    # 剧本数据载入（scenario_units → units 实例化；nodes → 初始 state 上下文）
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
    first_node_key = nodes[0].node_key if nodes else "occupy_tucheng"

    rng_seed = _new_rng_seed()
    session = GameSession(
        user_id=user.id,
        scenario_id=scenario.id,
        mode=GameMode(body.mode),
        current_node_key=first_node_key,
        rng_seed=rng_seed,
        llm_budget={"per_turn_yuan": None, "used_this_turn_yuan": 0, "degraded": False},
    )
    db.add(session)
    await db.flush()

    for su in scenario_units:
        stats = su.initial_stats or {}
        db.add(
            Unit(
                session_id=session.id,
                unit_key=su.unit_key,
                name=su.name,
                side=su.side,
                echelon=su.echelon,
                commander_key=su.commander_key,
                parent_unit_key=su.parent_unit_key,
                location_key=su.initial_location_key,
                troop_initial=int(stats.get("troop", 0)),
                troop_current=int(stats.get("troop", 0)),
                ammo=int(stats.get("ammo", 50)),
                food=int(stats.get("food", 50)),
                fatigue=int(stats.get("fatigue", 0)),
                morale=int(stats.get("morale", 50)),
                wounded=int(stats.get("wounded", 0)),
                training=stats.get("training", 1.0),
                equipment=stats.get("equipment", 1.0),
                is_offmap=su.is_offmap,
            )
        )

    # SESSION_CREATED(seq=1, SYSTEM/PLAYER) —— 与建局同事务。
    # 注意：rng_seed 不进 PLAYER 事件 payload（R7 红队验收：rng_seed 键永不出网，
    # 玩家可据种子预演误译/误传掷骰 = 破雾）。掷骰真理源 = game_sessions.rng_seed；
    # reducer 的 engine.rng_state 仅为信息位，缺省 0 不影响回放一致性。
    created_event = {
        "event_type": et.SESSION_CREATED,
        "actor": "SYSTEM",
        "visibility": "PLAYER",
        "payload": {
            "user_id": str(user.id),
            "scenario_code": scenario.code,
            "scenario_version": scenario.version,
            "mode": body.mode,
        },
    }
    try:
        result = await append_events(
            db, session.id, [created_event], turn=1, idempotency_key=event_idem_key
        )
    except IdempotentReplay:
        # 并发竞态：另一请求已建局 → 回滚本次，复用既有结果
        await db.rollback()
        head = await find_by_idempotency_key(db, event_idem_key)
        session = await db.scalar(sa.select(GameSession).where(GameSession.id == head.session_id))
        scenario = await _scenario_of(db, session)
        response.headers["Idempotency-Replayed"] = "true"
        return SessionEnvelope(session=_session_out(session, scenario))

    # 初始快照（kind=MANUAL, event_seq=1）——保证 GET snapshot 从创建起恒有结果
    ctx = {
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
                "objectives": n.objectives or [],
                "interventions": n.interventions or [],
            }
            for n in nodes
        ],
    }
    state = reduce_stream(
        [{"event_type": et.SESSION_CREATED, "payload": created_event["payload"]}], ctx=ctx
    )
    db.add(
        GameStateSnapshot(
            session_id=session.id,
            turn=1,
            kind=SnapshotKind.MANUAL,
            event_seq=result.last_seq,
            state=state,
            state_hash=state_hash(state),
        )
    )

    if quota is not None:
        quota.daily_sessions_used += 1

    await db.commit()
    await db.refresh(session)
    return SessionEnvelope(session=_session_out(session, scenario))


# ---------------------------------------------------------------- read

@router.get("/api/sessions/{session_id}", response_model=SessionEnvelope)
async def get_session(session: OwnedSession, db: Db) -> SessionEnvelope:
    scenario = await _scenario_of(db, session)
    return SessionEnvelope(session=_session_out(session, scenario))


@router.get("/api/sessions/{session_id}/snapshot", response_model=PlayerSnapshotOut)
async def get_snapshot(session: OwnedSession, db: Db) -> PlayerSnapshotOut:
    """玩家视图快照：唯一出口 services/game/player_view.get_player_view()——
    最近快照 + 其后事件服务端 reduce（即时一致视图，api-contract §1.9）；
    白名单 pydantic 模型 extra="forbid"，engine 分支出不了网（data-model §6.2）。"""
    from app.services.game.player_view import get_player_view

    try:
        return await get_player_view(db, session)
    except LookupError:  # 建局即写 MANUAL 快照，理论不可达；防御性 404
        raise ApiError(ec.SESSION_NOT_FOUND, "战局不存在。", 404)


@router.get("/api/sessions/{session_id}/events", response_model=EventPageOut)
async def list_events(
    session: OwnedSession,
    db: Db,
    after_seq: int = 0,
    limit: int = 100,
    types: str | None = None,
    turn: int | None = None,
) -> EventPageOut:
    if after_seq < 0 or not (1 <= limit <= 500):
        raise ApiError(ec.VALIDATION_PAGINATION, "分页参数非法。", 422)

    # visibility 强制注入（data-model §4.4）：SERVER 行不存在返回路径
    if session.status in REVIEW_VISIBLE_STATUSES:
        allowed_vis = ("PLAYER", "REVIEW")
    else:
        allowed_vis = ("PLAYER",)

    stmt = (
        sa.select(GameEvent)
        .where(
            GameEvent.session_id == session.id,
            GameEvent.seq > after_seq,
            GameEvent.visibility.in_(allowed_vis),
        )
        .order_by(GameEvent.seq)
        .limit(limit + 1)
    )
    if types:
        stmt = stmt.where(GameEvent.event_type.in_([t.strip() for t in types.split(",") if t.strip()]))
    if turn is not None:
        stmt = stmt.where(GameEvent.turn == turn)

    rows = (await db.scalars(stmt)).all()
    has_more = len(rows) > limit
    rows = rows[:limit]

    # caused_by_seq 指向不可见事件 → 置 null（防侧信道）
    caused = {r.caused_by_seq for r in rows if r.caused_by_seq is not None}
    visible_caused: set[int] = set()
    if caused:
        visible_caused = set(
            (
                await db.scalars(
                    sa.select(GameEvent.seq).where(
                        GameEvent.session_id == session.id,
                        GameEvent.seq.in_(caused),
                        GameEvent.visibility.in_(allowed_vis),
                    )
                )
            ).all()
        )

    items = [
        EventOut(
            seq=r.seq,
            turn=r.turn,
            event_type=r.event_type,
            actor=r.actor.value,
            visibility=r.visibility.value,
            payload=r.payload,
            caused_by_seq=r.caused_by_seq if r.caused_by_seq in visible_caused else None,
            created_at=r.created_at,
        )
        for r in rows
    ]
    return EventPageOut(items=items, latest_seq=session.last_event_seq, has_more=has_more)


@router.get("/api/sessions/{session_id}/telegrams", response_model=TelegramPageOut)
async def list_telegrams(
    session: OwnedSession,
    db: Db,
    after_id: int | None = None,
    before_id: int | None = None,
    limit: int = 30,
    kind: str | None = None,
    turn: int | None = None,
    unread_only: bool | None = None,
) -> TelegramPageOut:
    if after_id is not None and before_id is not None:
        raise ApiError(ec.VALIDATION_PAGINATION, "after_id 与 before_id 互斥。", 422)
    if not (1 <= limit <= 100):
        raise ApiError(ec.VALIDATION_PAGINATION, "分页参数非法。", 422)
    if kind is not None and kind not in TelegramKind.__members__:
        raise ApiError(ec.VALIDATION_ERROR, "kind 取值非法。", 422, {"kind": kind})

    stmt = sa.select(Telegram).where(Telegram.session_id == session.id)
    if kind is not None:
        stmt = stmt.where(Telegram.kind == TelegramKind(kind))
    if turn is not None:
        stmt = stmt.where(Telegram.turn == turn)
    if unread_only:
        stmt = stmt.where(Telegram.is_read.is_(False))

    if after_id is not None:  # 增量补齐：升序
        stmt = stmt.where(Telegram.id > after_id).order_by(Telegram.id).limit(limit + 1)
    elif before_id is not None:  # 历史回翻：降序
        stmt = stmt.where(Telegram.id < before_id).order_by(Telegram.id.desc()).limit(limit + 1)
    else:  # 最新一页：降序
        stmt = stmt.order_by(Telegram.id.desc()).limit(limit + 1)

    rows = (await db.scalars(stmt)).all()
    has_more = len(rows) > limit
    rows = rows[:limit]

    latest_id = await db.scalar(
        sa.select(sa.func.coalesce(sa.func.max(Telegram.id), 0)).where(
            Telegram.session_id == session.id
        )
    )

    items = []
    for t in rows:
        payload = t.payload or {}
        tone = payload.get("tone")
        items.append(
            TelegramOut(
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
        )
    return TelegramPageOut(items=items, latest_id=int(latest_id or 0), has_more=has_more)


# ---------------------------------------------------------------- advance / read

@router.post("/api/sessions/{session_id}/advance", response_model=AdvanceOut)
async def advance_session(
    session: OwnedSession,
    db: Db,
    response: Response,
    body: AdvanceIn | None = None,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key", max_length=200),
) -> AdvanceOut:
    """三义推进键（api-contract §2.3.14）：CREATED/WAITING_PLAYER→开回合、
    BRIEFING→确认简报、ORDERING/AI_CONSULTING→锁单结算（eager 内联）。"""
    from app.services.game.turn_service import advance as advance_service

    status_code, result = await advance_service(
        db, session, body or AdvanceIn(), idempotency_key
    )
    await db.commit()
    if result.get("replayed"):
        response.headers["Idempotency-Replayed"] = "true"
    response.status_code = status_code
    return AdvanceOut(**result)


@router.post("/api/sessions/{session_id}/telegrams/read", response_model=TelegramsReadOut)
async def read_telegrams(
    body: TelegramsReadIn,
    session: OwnedSession,
    db: Db,
) -> TelegramsReadOut:
    if (body.telegram_ids is None) == (body.up_to_id is None):
        raise ApiError(ec.VALIDATION_ERROR, "telegram_ids 与 up_to_id 二选一。", 422)
    stmt = (
        sa.update(Telegram)
        .where(Telegram.session_id == session.id, Telegram.is_read.is_(False))
    )
    if body.telegram_ids is not None:
        stmt = stmt.where(Telegram.id.in_(body.telegram_ids))
    else:
        stmt = stmt.where(Telegram.id <= body.up_to_id)
    result = await db.execute(stmt.values(is_read=True))
    await db.commit()
    return TelegramsReadOut(updated=result.rowcount or 0)
