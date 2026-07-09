"""Celery 任务：包装 services/game 的同一批 service 函数（api-contract §5 映射表）。

铁律（mvp-build-spec §5-e / 全局 CLAUDE.md）：
- 每个 task 的 `async def _run()` 第一行 `await engine.dispose()`——asyncio.run
  每次新建 event loop，必须先释放旧 loop 绑定的连接池；
- 幂等键 {task_name}:{session_id}:{scope} 由 service 函数在批次头事件上落地
  （resolve_turn / generate_replay 内部已带），retry 复用同 celery_task_id 时
  ON CONFLICT DO NOTHING 短路，绝不二次写批次。
"""
from __future__ import annotations

import asyncio
import uuid

import sqlalchemy as sa

from app.workers.celery_app import celery_app


def _run_async(coro_factory) -> None:
    async def _wrapper():
        from app.core.database import engine

        await engine.dispose()  # 释放旧 loop 连接池（task 入口纪律）
        await coro_factory()

    asyncio.run(_wrapper())


async def _load_session(db, session_id: str):
    from app.models.session import GameSession

    session = await db.scalar(
        sa.select(GameSession).where(GameSession.id == uuid.UUID(session_id))
    )
    if session is None:
        raise LookupError(f"session 不存在: {session_id}")
    return session


@celery_app.task(name="resolve_turn", bind=True, max_retries=2, default_retry_delay=5)
def resolve_turn_task(self, session_id: str) -> None:
    async def _job():
        from app.core.database import AsyncSessionLocal
        from app.services.game.turn_service import resolve_turn

        async with AsyncSessionLocal() as db:
            session = await _load_session(db, session_id)
            await resolve_turn(db, session)
            await db.commit()

    try:
        _run_async(_job)
    except Exception as exc:  # noqa: BLE001 —— 规则引擎确定性代码，重试幂等短路
        raise self.retry(exc=exc)


@celery_app.task(name="resolve_battle", bind=True, max_retries=2, default_retry_delay=5)
def resolve_battle_task(self, session_id: str) -> None:
    """M1：青杠坡战斗在 resolve_turn(plan_turn) 内联结算，本任务为恢复入口——
    直接复用 resolve_turn 的幂等键短路语义（tick 级续跑留 M2 worker 模式）。"""
    resolve_turn_task.run(session_id)


@celery_app.task(name="run_commander_agents", bind=True, max_retries=1, default_retry_delay=3)
def run_commander_agents_task(self, session_id: str, order_id: str) -> None:
    async def _job():
        from app.core.database import AsyncSessionLocal
        from app.models.session import Order
        from app.services.game.orders_service import run_commander_agents
        from app.services.game.state import load_state

        async with AsyncSessionLocal() as db:
            session = await _load_session(db, session_id)
            order = await db.scalar(sa.select(Order).where(Order.id == uuid.UUID(order_id)))
            if order is None:
                return
            state = await load_state(db, session)
            await run_commander_agents(db, session, order, state)
            await db.commit()

    try:
        _run_async(_job)
    except Exception as exc:  # noqa: BLE001
        raise self.retry(exc=exc)


@celery_app.task(name="run_council_meeting", bind=True, max_retries=1, default_retry_delay=3)
def run_council_meeting_task(self, session_id: str, council_meeting_id: str) -> None:
    async def _job():
        from app.core.database import AsyncSessionLocal
        from app.models.session import CouncilMeeting
        from app.services.game.council_service import run_council_meeting

        async with AsyncSessionLocal() as db:
            session = await _load_session(db, session_id)
            council = await db.scalar(
                sa.select(CouncilMeeting).where(
                    CouncilMeeting.id == uuid.UUID(council_meeting_id)
                )
            )
            if council is None:
                return
            await run_council_meeting(db, session, council)
            await db.commit()

    try:
        _run_async(_job)
    except Exception as exc:  # noqa: BLE001
        raise self.retry(exc=exc)


@celery_app.task(name="generate_replay", bind=True, max_retries=2, default_retry_delay=5)
def generate_replay_task(self, session_id: str) -> None:
    async def _job():
        from app.core.database import AsyncSessionLocal
        from app.services.game.replay_service import generate_replay

        async with AsyncSessionLocal() as db:
            session = await _load_session(db, session_id)
            await generate_replay(db, session)
            await db.commit()

    try:
        _run_async(_job)
    except Exception as exc:  # noqa: BLE001
        raise self.retry(exc=exc)
