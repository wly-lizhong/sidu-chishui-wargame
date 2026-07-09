"""事件批次写入（data-model §4.2/§4.3）。

- seq 分配：`UPDATE game_sessions SET last_event_seq = last_event_seq + n
  WHERE id = :sid RETURNING last_event_seq`——行锁串行化，批内事件占用
  `[tail-n+1, tail]`，与事件 INSERT 同事务提交，UNIQUE(session_id, seq) 永不冲突。
- 幂等：批次头事件携带 idempotency_key；入口先 SELECT 探测（顺序重放快路径），
  头事件 INSERT 用 ON CONFLICT DO NOTHING 兜底（并发竞态）——插不进去说明
  本批次已成功执行过，抛 IdempotentReplay，调用方回滚本事务并复用既有结果，
  绝不二次写批次。
- 本函数只在调用方事务内工作，不 commit；投影更新（game_sessions/units/…）
  必须与事件写入同一事务（事件是因，行是果的物化）。
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from typing import Any

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.events import GameEvent
from app.models.session import GameSession
from app.services.events.event_types import ALL_EVENT_TYPES

_DEFAULT_ACTOR = "SYSTEM"
_DEFAULT_VISIBILITY = "PLAYER"


class IdempotentReplay(Exception):
    """同 idempotency_key 的批次已成功执行过：调用方应回滚事务并复用既有结果。"""

    def __init__(self, idempotency_key: str, existing_event_id: int | None = None) -> None:
        super().__init__(f"idempotent replay: {idempotency_key}")
        self.idempotency_key = idempotency_key
        self.existing_event_id = existing_event_id


@dataclass
class AppendedEvent:
    seq: int
    event_type: str
    turn: int
    actor: str
    visibility: str
    payload: dict
    caused_by_seq: int | None = None


@dataclass
class AppendResult:
    short_circuited: bool
    first_seq: int | None = None
    last_seq: int | None = None
    events: list[AppendedEvent] = field(default_factory=list)


async def find_by_idempotency_key(db: AsyncSession, idempotency_key: str) -> GameEvent | None:
    """按幂等键查既有批次头事件（幂等重放定位既有结果用）。"""
    return await db.scalar(
        sa.select(GameEvent).where(GameEvent.idempotency_key == idempotency_key).limit(1)
    )


def _normalize(events: list[dict[str, Any]], default_turn: int) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for ev in events:
        event_type = ev["event_type"]
        if event_type not in ALL_EVENT_TYPES:
            raise ValueError(f"未知 event_type: {event_type}（conventions §6 全集之外）")
        out.append(
            {
                "event_type": event_type,
                "turn": int(ev.get("turn", default_turn)),
                "actor": str(ev.get("actor", _DEFAULT_ACTOR)),
                "visibility": str(ev.get("visibility", _DEFAULT_VISIBILITY)),
                "payload": ev.get("payload") or {},
                "caused_by_seq": ev.get("caused_by_seq"),
            }
        )
    return out


def _insert_dedup_stmt(dialect_name: str, values: dict) -> sa.sql.Insert:
    """头事件插入语句：ON CONFLICT DO NOTHING（PG / sqlite 双方言）。"""
    if dialect_name == "postgresql":
        from sqlalchemy.dialects.postgresql import insert as pg_insert

        return pg_insert(GameEvent).values(**values).on_conflict_do_nothing()
    if dialect_name == "sqlite":
        from sqlalchemy.dialects.sqlite import insert as sqlite_insert

        return sqlite_insert(GameEvent).values(**values).on_conflict_do_nothing()
    return sa.insert(GameEvent).values(**values)  # 其他方言：无去重兜底（仅测试场景）


async def append_events(
    db: AsyncSession,
    session_id: uuid.UUID,
    events: list[dict[str, Any]],
    *,
    turn: int,
    idempotency_key: str | None = None,
) -> AppendResult:
    """批次写入事件，返回分配的 seq 区间。

    事件 dict 形状：{"event_type": str, "visibility": "PLAYER|REVIEW|SERVER",
    "payload": dict}（可选 "turn"/"actor"/"caused_by_seq"；seq/id 由本层分配）。
    """
    if not events:
        raise ValueError("空事件批次")
    rows = _normalize(events, default_turn=turn)

    # 1) 幂等快路径：已提交过同 key 批次 → 短路（不占 seq、不写行）
    if idempotency_key:
        existing = await find_by_idempotency_key(db, idempotency_key)
        if existing is not None:
            return AppendResult(short_circuited=True)

    # 2) 行锁分配 seq 区间
    n = len(rows)
    tail = await db.scalar(
        sa.update(GameSession)
        .where(GameSession.id == session_id)
        .values(last_event_seq=GameSession.last_event_seq + n)
        .returning(GameSession.last_event_seq)
    )
    if tail is None:
        raise LookupError(f"session 不存在: {session_id}")
    first_seq = int(tail) - n + 1

    # 3) 头事件带幂等键，ON CONFLICT DO NOTHING 兜底并发竞态
    dialect_name = db.get_bind().dialect.name
    appended: list[AppendedEvent] = []
    for i, row in enumerate(rows):
        seq = first_seq + i
        values = {
            "session_id": session_id,
            "seq": seq,
            "turn": row["turn"],
            "event_type": row["event_type"],
            "actor": row["actor"],
            "visibility": row["visibility"],
            "payload": row["payload"],
            "caused_by_seq": row["caused_by_seq"],
            "idempotency_key": idempotency_key if i == 0 else None,
        }
        if i == 0 and idempotency_key:
            result = await db.execute(_insert_dedup_stmt(dialect_name, values))
            if result.rowcount == 0:
                # 并发竞态：另一执行已写入同 key 批次 → 调用方回滚复用既有结果
                raise IdempotentReplay(idempotency_key)
        else:
            await db.execute(sa.insert(GameEvent).values(**values))
        appended.append(
            AppendedEvent(
                seq=seq,
                event_type=row["event_type"],
                turn=row["turn"],
                actor=row["actor"],
                visibility=row["visibility"],
                payload=row["payload"],
                caused_by_seq=row["caused_by_seq"],
            )
        )

    return AppendResult(
        short_circuited=False,
        first_seq=first_seq,
        last_seq=first_seq + n - 1,
        events=appended,
    )
