"""game_events —— 事件溯源主表（BIGSERIAL，append-only，data-model §2.18/§4）。

- 只 INSERT；PG 侧由迁移内建 BEFORE UPDATE/DELETE 触发器拒绝改删。
- 业务序号 = (session_id, seq)；id 仅物理序。
- idempotency_key 宽 300：api 组合键 `api:{tag}:{session_id}:{≤200 key}` 最长约 255（MAJOR-9）。
"""
from __future__ import annotations

import uuid
from datetime import datetime

import sqlalchemy as sa
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import JSONB, Base, BigSerial, PgEnum
from app.models.enums import EventActor, EventVisibility


class GameEvent(Base):
    __tablename__ = "game_events"

    id: Mapped[int] = mapped_column(BigSerial(), primary_key=True, autoincrement=True)
    session_id: Mapped[uuid.UUID] = mapped_column(
        sa.Uuid(), sa.ForeignKey("game_sessions.id", ondelete="RESTRICT"), nullable=False
    )
    seq: Mapped[int] = mapped_column(sa.BigInteger(), nullable=False)
    turn: Mapped[int] = mapped_column(sa.SmallInteger(), nullable=False)
    event_type: Mapped[str] = mapped_column(sa.String(64), nullable=False)
    actor: Mapped[EventActor] = mapped_column(PgEnum(EventActor, "event_actor_enum"), nullable=False)
    visibility: Mapped[EventVisibility] = mapped_column(
        PgEnum(EventVisibility, "event_visibility_enum"),
        nullable=False,
        default=EventVisibility.PLAYER,
    )
    payload: Mapped[dict] = mapped_column(JSONB(), nullable=False, default=dict)
    idempotency_key: Mapped[str | None] = mapped_column(sa.String(300), nullable=True)
    caused_by_seq: Mapped[int | None] = mapped_column(sa.BigInteger(), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
    )

    __table_args__ = (
        sa.UniqueConstraint("session_id", "seq", name="uq_events_session_seq"),
        sa.Index(
            "uq_events_idem",
            "idempotency_key",
            unique=True,
            postgresql_where=sa.text("idempotency_key IS NOT NULL"),
            sqlite_where=sa.text("idempotency_key IS NOT NULL"),
        ),
        sa.Index("ix_events_session_turn", "session_id", "turn"),
        sa.Index("ix_events_session_type", "session_id", "event_type"),
    )
