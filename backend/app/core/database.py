"""async engine / AsyncSessionLocal / get_db 依赖。

纪律（CLAUDE.md / mvp-build-spec §5-e）：Celery task 的 async 入口第一行
`await engine.dispose()`（只在 task 入口，不在这里、不在模块顶层重复）。
"""
from __future__ import annotations

from collections.abc import AsyncIterator

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.config import get_settings

engine = create_async_engine(get_settings().database_url, pool_pre_ping=True)

AsyncSessionLocal = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)


async def get_db() -> AsyncIterator[AsyncSession]:
    """FastAPI 依赖：每请求一个 AsyncSession；测试用 dependency_overrides 替换。"""
    async with AsyncSessionLocal() as session:
        yield session
