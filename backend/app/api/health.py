"""GET /api/health（兼容别名 /healthz，mvp-build-spec 拍板 3）：db/redis 探活。"""
from __future__ import annotations

import sqlalchemy as sa
from fastapi import APIRouter

from app.core.database import engine
from app.core.redis import redis_ping
from app.schemas.common import HealthOut

router = APIRouter(tags=["health"])


async def _db_ping() -> bool:
    try:
        async with engine.connect() as conn:
            await conn.execute(sa.text("SELECT 1"))
        return True
    except Exception:
        return False


@router.get("/api/health", response_model=HealthOut)
@router.get("/healthz", response_model=HealthOut, include_in_schema=False)
async def health() -> HealthOut:
    db_ok = await _db_ping()
    redis_ok = await redis_ping()
    return HealthOut(status="ok" if (db_ok and redis_ok) else "degraded", db=db_ok, redis=redis_ok)
