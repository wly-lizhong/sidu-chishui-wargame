"""任务分发口：eager（dev/test 默认）内联执行；生产模式派 Celery。

eager 分支复用**当前请求的 DB 事务**（同一 AsyncSession），保证测试环境
（sqlite 内存库 + dependency_overrides）与请求原子性；Celery 分支只传 id，
worker 自开会话（见 tasks.py 的 engine.dispose 纪律）。
"""
from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.models.session import CouncilMeeting, GameSession, Order


def _eager() -> bool:
    return get_settings().celery_task_always_eager


async def dispatch_resolve_turn(db: AsyncSession, session: GameSession) -> None:
    if _eager():
        from app.services.game.turn_service import resolve_turn

        await resolve_turn(db, session)
        return
    from app.workers.tasks import resolve_turn_task

    resolve_turn_task.delay(str(session.id))


async def dispatch_run_council_meeting(
    db: AsyncSession, session: GameSession, council: CouncilMeeting
) -> None:
    if _eager():
        from app.services.game.council_service import run_council_meeting

        await run_council_meeting(db, session, council)
        return
    from app.workers.tasks import run_council_meeting_task

    run_council_meeting_task.delay(str(session.id), str(council.id))


async def dispatch_generate_replay(db: AsyncSession, session: GameSession) -> None:
    if _eager():
        from app.services.game.replay_service import generate_replay

        await generate_replay(db, session)
        return
    from app.workers.tasks import generate_replay_task

    generate_replay_task.delay(str(session.id))


async def dispatch_run_commander_agents(
    db: AsyncSession, session: GameSession, order: Order, state: dict
) -> None:
    if _eager():
        from app.services.game.orders_service import run_commander_agents

        await run_commander_agents(db, session, order, state)
        return
    from app.workers.tasks import run_commander_agents_task

    run_commander_agents_task.delay(str(session.id), str(order.id))
