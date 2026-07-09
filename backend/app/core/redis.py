"""Redis 连接（懒初始化）：健康探活 / 战局锁 / 限流 / 幂等缓存的落点。

M1 阶段只用到探活；锁与限流由后续里程碑接入。
"""
from __future__ import annotations

from redis import asyncio as aioredis

from app.core.config import get_settings

_client: aioredis.Redis | None = None


def get_redis() -> aioredis.Redis:
    global _client
    if _client is None:
        _client = aioredis.from_url(
            get_settings().redis_url,
            socket_connect_timeout=0.5,
            socket_timeout=0.5,
            decode_responses=True,
        )
    return _client


async def redis_ping() -> bool:
    try:
        return bool(await get_redis().ping())
    except Exception:
        return False
