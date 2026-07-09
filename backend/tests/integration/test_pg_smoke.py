# -*- coding: utf-8 -*-
"""需要本机 PG(5433) 的基础设施冒烟（`pytest -m integration`；无 PG 自动 skip）。

非破坏性：只探活 + 校验迁移产物（22 表核心子集 / append-only 触发器存在）。
迁移未跑（表缺失）时 skip 并给出修复命令，而不是红。
"""
from __future__ import annotations

import pytest
import sqlalchemy as sa

pytestmark = pytest.mark.integration

CORE_TABLES = (
    "users", "guest_identities", "scenarios", "scenario_nodes", "scenario_units",
    "game_sessions", "game_state_snapshots", "units", "intel_reports", "orders",
    "telegrams", "council_meetings", "game_events", "replays",
    "llm_call_logs", "safety_audit_logs",
)


@pytest.fixture
async def pg_engine():
    from sqlalchemy.ext.asyncio import create_async_engine

    from app.core.config import get_settings

    engine = create_async_engine(get_settings().database_url, pool_pre_ping=True)
    try:
        async with engine.connect() as conn:
            await conn.execute(sa.text("SELECT 1"))
    except Exception as exc:  # noqa: BLE001
        await engine.dispose()
        pytest.skip(f"PG(5433) 无法连接：{exc}")
    yield engine
    await engine.dispose()


async def test_pg_migrated_and_append_only(pg_engine):
    async with pg_engine.connect() as conn:
        rows = await conn.execute(
            sa.text("SELECT tablename FROM pg_tables WHERE schemaname='public'")
        )
        tables = {r[0] for r in rows}
        missing = [t for t in CORE_TABLES if t not in tables]
        if missing:
            pytest.skip(
                "PG 可连但迁移未跑（缺表 %s）；先执行 alembic upgrade head" % missing[:5]
            )
        # append-only 触发器（data-model §4.1）
        trig = await conn.execute(
            sa.text(
                "SELECT tgname FROM pg_trigger t JOIN pg_class c ON c.oid=t.tgrelid "
                "WHERE c.relname='game_events' AND NOT t.tgisinternal"
            )
        )
        names = {r[0] for r in trig}
        assert names, "game_events 缺 append-only 触发器（迁移 0001 内建）"
