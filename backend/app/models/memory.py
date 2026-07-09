"""player_memories —— 长期记忆（默认关闭，data-model §2.22）。"""
from __future__ import annotations

import uuid
from datetime import datetime

import sqlalchemy as sa
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import JSONB, Base, PgEnum
from app.models.enums import MemoryMode, MemoryScope


class PlayerMemory(Base):
    __tablename__ = "player_memories"

    id: Mapped[uuid.UUID] = mapped_column(sa.Uuid(), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    scope: Mapped[MemoryScope] = mapped_column(
        PgEnum(MemoryScope, "memory_scope_enum"), nullable=False
    )
    runtime_mode: Mapped[MemoryMode] = mapped_column(
        PgEnum(MemoryMode, "memory_mode_enum"), nullable=False, default=MemoryMode.PUBLIC
    )
    session_id: Mapped[uuid.UUID | None] = mapped_column(
        sa.Uuid(), sa.ForeignKey("game_sessions.id", ondelete="RESTRICT"), nullable=True
    )
    commander_key: Mapped[str | None] = mapped_column(
        sa.String(64), sa.ForeignKey("commanders.commander_key", ondelete="RESTRICT"), nullable=True
    )
    summary: Mapped[str] = mapped_column(sa.Text(), nullable=False)
    payload: Mapped[dict] = mapped_column(JSONB(), nullable=False, default=dict)
    expires_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now(), onupdate=sa.func.now()
    )

    __table_args__ = (
        sa.CheckConstraint("scope <> 'SESSION' OR session_id IS NOT NULL", name="session_scope"),
        sa.CheckConstraint("scope <> 'COMMANDER' OR commander_key IS NOT NULL", name="commander_scope"),
        sa.Index(
            "uq_memories_commander",
            "user_id",
            "runtime_mode",
            "commander_key",
            unique=True,
            postgresql_where=sa.text("scope = 'COMMANDER'"),
            sqlite_where=sa.text("scope = 'COMMANDER'"),
        ),
        sa.Index(
            "uq_memories_profile",
            "user_id",
            "runtime_mode",
            unique=True,
            postgresql_where=sa.text("scope = 'PROFILE'"),
            sqlite_where=sa.text("scope = 'PROFILE'"),
        ),
        sa.Index(
            "uq_memories_session",
            "user_id",
            "runtime_mode",
            "session_id",
            unique=True,
            postgresql_where=sa.text("scope = 'SESSION'"),
            sqlite_where=sa.text("scope = 'SESSION'"),
        ),
    )
