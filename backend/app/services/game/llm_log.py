# -*- coding: utf-8 -*-
"""llm_call_logs 落库：router meta → LlmCallLog 行（data-model §2.20 / ai-agents §14）。

纪律：
- 本模块公开函数**永不抛出**——调用日志是可观测性旁路，落库失败只 log 不断业务；
- INSERT 走 SAVEPOINT（begin_nested）：即使约束/FK 失败，外层业务事务不被污染
  （PG 里失败的 INSERT 会 abort 整个事务，裸 try/except 兜不住）；
- commander_key 仅 commanders 表存在该 key 才写，否则置 None（最小测试夹具
  无将领档案，防 FK 炸）；
- 情报真值/敌军精确数不进本表：只落 meta 计量字段与已过 schema 的输出 JSON
  （输出本身就是 PLAYER 可见面产物）。
"""
from __future__ import annotations

import logging
import uuid
from decimal import Decimal

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.enums import LlmCallStatus
from app.models.logs import LlmCallLog
from app.models.scenario import Commander

logger = logging.getLogger(__name__)

__all__ = [
    "PRICE_PER_MTOKEN_YUAN",
    "cost_of",
    "format_yuan",
    "provider_of",
    "record_llm_call",
    "session_cost_totals",
]

#: 元 / 百万 token（输入价, 输出价）；mock / fallback 不入价表 → 0
PRICE_PER_MTOKEN_YUAN: dict[str, tuple[Decimal, Decimal]] = {
    "deepseek-chat": (Decimal("2.0"), Decimal("8.0")),
    "qwen-plus": (Decimal("0.8"), Decimal("2.0")),
    "qwen-turbo": (Decimal("0.3"), Decimal("0.6")),
}

_MILLION = Decimal("1000000")
_YUAN_Q = Decimal("0.000001")


def provider_of(model: str) -> str:
    """model 前缀 → provider。mock/fallback 原样透传（价表同键为 0）。"""
    model = model or ""
    if model in ("mock", "fallback"):
        return model
    if model.startswith("deepseek"):
        return "deepseek"
    if model.startswith("qwen"):
        return "qwen"
    return "unknown"


def cost_of(model: str, tokens_in: int, tokens_out: int) -> Decimal:
    """tokens × 价表 → 元（6 位小数）。未知/mock/fallback 模型 → 0。"""
    price = PRICE_PER_MTOKEN_YUAN.get(model)
    if price is None:
        # 容忍带版本后缀的模型名（如 qwen-plus-latest）
        price = next(
            (p for name, p in PRICE_PER_MTOKEN_YUAN.items() if model and model.startswith(name)),
            None,
        )
    if price is None:
        return Decimal("0")
    cost = (Decimal(int(tokens_in)) * price[0] + Decimal(int(tokens_out)) * price[1]) / _MILLION
    return cost.quantize(_YUAN_Q)


def _status_of(attempts: list[str]) -> LlmCallStatus:
    """attempts 末项后缀 → 状态枚举；attempts 为空 = 首击即中 OK。

    末项形如 "deepseek-chat#0:TimeoutError" / "deepseek-chat:SCHEMA_FAIL"；
    retry 后成功的调用会保留末次失败原因（结合 fallback_level/schema_valid 判终局）。
    """
    if not attempts:
        return LlmCallStatus.OK
    suffix = str(attempts[-1]).rsplit(":", 1)[-1]
    if suffix in ("SCHEMA_FAIL", "REPAIR_FAIL"):
        return LlmCallStatus.SCHEMA_FAIL
    if "Timeout" in suffix:
        return LlmCallStatus.TIMEOUT
    return LlmCallStatus.HTTP_ERROR


async def record_llm_call(
    db: AsyncSession,
    *,
    session=None,
    commander_key: str | None = None,
    task_name: str,
    result: dict,
) -> LlmCallLog | None:
    """把 runtime/router 返回的 result["meta"] 落成一行 llm_call_logs。

    永不抛出：任何异常记 log 返回 None（业务链路不因日志失败中断）。
    返回已 flush 的行（id 就绪），供上层聚合 cost.update / 关联 FK。
    """
    try:
        meta = dict(result.get("meta") or {})
        model = str(meta.get("model") or "unknown")
        tokens_in = int(meta.get("tokens_in") or 0)
        tokens_out = int(meta.get("tokens_out") or 0)
        attempts = [str(a) for a in (meta.get("attempts") or [])]
        fallback = bool(meta.get("fallback"))
        repair_used = bool(meta.get("repair_used"))

        if commander_key is not None:
            known = await db.scalar(
                sa.select(Commander.commander_key).where(
                    Commander.commander_key == commander_key
                )
            )
            if known is None:
                commander_key = None  # commanders 表无档案（最小夹具）→ 防 FK 炸

        row = LlmCallLog(
            user_id=getattr(session, "user_id", None),
            session_id=getattr(session, "id", None),
            commander_key=commander_key,
            task_name=str(task_name)[:64],
            provider=provider_of(model)[:16],
            model=model[:64],
            prompt_key=(meta.get("prompt_key") or None),
            prompt_hash=(str(meta.get("prompt_hash") or "") or "0" * 64)[:64],
            cache_hit=False,
            response_json=result.get("output"),
            schema_valid=not any(
                a.endswith((":SCHEMA_FAIL", ":REPAIR_FAIL")) for a in attempts
            ),
            retry_count=len(attempts),
            fallback_level=2 if fallback else (1 if repair_used else 0),
            status=_status_of(attempts),
            prompt_tokens=tokens_in,
            completion_tokens=tokens_out,
            cost_yuan=cost_of(model, tokens_in, tokens_out),
            latency_ms=meta.get("latency_ms"),
        )
        async with db.begin_nested():  # SAVEPOINT：失败不污染外层业务事务
            db.add(row)
        return row
    except Exception:  # noqa: BLE001 —— 日志旁路永不阻断业务
        logger.exception("llm_call_logs 落库失败（已忽略，不阻断业务）task=%s", task_name)
        return None


async def session_cost_totals(
    db: AsyncSession, session_id: uuid.UUID
) -> tuple[Decimal, int]:
    """(本 session 累计 cost_yuan, 调用行数)。失败返回 (0, 0) 不抛。"""
    try:
        values = (
            await db.scalars(
                sa.select(LlmCallLog.cost_yuan).where(LlmCallLog.session_id == session_id)
            )
        ).all()
        total = sum((Decimal(str(v or 0)) for v in values), Decimal("0"))
        return total.quantize(_YUAN_Q), len(values)
    except Exception:  # noqa: BLE001
        logger.exception("llm_call_logs 成本汇总失败（cost.update 回退 0）")
        return Decimal("0"), 0


def format_yuan(value) -> str:
    """Decimal/数值 → 六位小数字符串（cost.update 帧 "0.000000" 口径）。"""
    try:
        return str(Decimal(str(value)).quantize(_YUAN_Q))
    except Exception:  # noqa: BLE001
        return "0.000000"
