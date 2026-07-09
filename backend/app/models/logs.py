"""平台域日志：llm_call_logs / safety_audit_logs（BIGSERIAL，data-model §2.20/§2.21）。"""
from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal

import sqlalchemy as sa
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import JSONB, Base, BigSerial, PgEnum
from app.models.enums import LlmCallStatus, SafetyAction, SafetyDirection, SafetyStage


class LlmCallLog(Base):
    __tablename__ = "llm_call_logs"

    id: Mapped[int] = mapped_column(BigSerial(), primary_key=True, autoincrement=True)
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        sa.Uuid(), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=True
    )
    session_id: Mapped[uuid.UUID | None] = mapped_column(
        sa.Uuid(), sa.ForeignKey("game_sessions.id", ondelete="RESTRICT"), nullable=True
    )
    commander_key: Mapped[str | None] = mapped_column(
        sa.String(64), sa.ForeignKey("commanders.commander_key", ondelete="RESTRICT"), nullable=True
    )
    task_name: Mapped[str] = mapped_column(sa.String(64), nullable=False)
    provider: Mapped[str] = mapped_column(sa.String(16), nullable=False)
    model: Mapped[str] = mapped_column(sa.String(64), nullable=False)
    prompt_key: Mapped[str | None] = mapped_column(sa.String(64), nullable=True)
    prompt_version: Mapped[str | None] = mapped_column(sa.String(32), nullable=True)
    prompt_hash: Mapped[str] = mapped_column(sa.String(64), nullable=False)
    state_hash: Mapped[str | None] = mapped_column(sa.String(64), nullable=True)
    cache_hit: Mapped[bool] = mapped_column(sa.Boolean(), nullable=False, default=False)
    request_summary: Mapped[str | None] = mapped_column(sa.Text(), nullable=True)
    response_json: Mapped[dict | None] = mapped_column(JSONB(), nullable=True)
    schema_valid: Mapped[bool | None] = mapped_column(sa.Boolean(), nullable=True)
    schema_error: Mapped[str | None] = mapped_column(sa.Text(), nullable=True)
    retry_count: Mapped[int] = mapped_column(sa.SmallInteger(), nullable=False, default=0)
    fallback_level: Mapped[int] = mapped_column(sa.SmallInteger(), nullable=False, default=0)
    status: Mapped[LlmCallStatus] = mapped_column(
        PgEnum(LlmCallStatus, "llm_call_status_enum"), nullable=False
    )
    prompt_tokens: Mapped[int] = mapped_column(sa.Integer(), nullable=False, default=0)
    completion_tokens: Mapped[int] = mapped_column(sa.Integer(), nullable=False, default=0)
    cost_yuan: Mapped[Decimal] = mapped_column(sa.Numeric(12, 6), nullable=False, default=Decimal("0"))
    latency_ms: Mapped[int | None] = mapped_column(sa.Integer(), nullable=True)
    safety_action: Mapped[SafetyAction | None] = mapped_column(
        PgEnum(SafetyAction, "safety_action_enum"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
    )

    __table_args__ = (
        sa.Index("ix_llm_logs_session", "session_id"),
        sa.Index("ix_llm_logs_user_created", "user_id", "created_at"),
        sa.Index("ix_llm_logs_created", "created_at"),
        sa.Index("ix_llm_logs_cache", "state_hash", "prompt_hash"),
    )


class SafetyAuditLog(Base):
    __tablename__ = "safety_audit_logs"

    id: Mapped[int] = mapped_column(BigSerial(), primary_key=True, autoincrement=True)
    user_id: Mapped[uuid.UUID] = mapped_column(
        sa.Uuid(), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    session_id: Mapped[uuid.UUID | None] = mapped_column(
        sa.Uuid(), sa.ForeignKey("game_sessions.id", ondelete="RESTRICT"), nullable=True
    )
    direction: Mapped[SafetyDirection] = mapped_column(
        PgEnum(SafetyDirection, "safety_direction_enum"), nullable=False
    )
    stage: Mapped[SafetyStage] = mapped_column(
        PgEnum(SafetyStage, "safety_stage_enum"), nullable=False
    )
    content_masked: Mapped[str] = mapped_column(sa.Text(), nullable=False)
    content_hash: Mapped[str] = mapped_column(sa.String(64), nullable=False)
    matched_rules: Mapped[list] = mapped_column(JSONB(), nullable=False, default=list)
    classifier_model: Mapped[str | None] = mapped_column(sa.String(64), nullable=True)
    action: Mapped[SafetyAction] = mapped_column(
        PgEnum(SafetyAction, "safety_action_enum"), nullable=False
    )
    final_text: Mapped[str | None] = mapped_column(sa.Text(), nullable=True)
    llm_call_log_id: Mapped[int | None] = mapped_column(
        sa.BigInteger(), sa.ForeignKey("llm_call_logs.id", ondelete="RESTRICT"), nullable=True
    )
    telegram_id: Mapped[int | None] = mapped_column(
        sa.BigInteger(), sa.ForeignKey("telegrams.id", ondelete="RESTRICT"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
    )

    __table_args__ = (
        sa.Index("ix_safety_logs_session", "session_id"),
        sa.Index("ix_safety_logs_user_created", "user_id", "created_at"),
        sa.Index("ix_safety_logs_action", "action"),
    )
