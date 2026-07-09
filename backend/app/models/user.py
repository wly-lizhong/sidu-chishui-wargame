"""用户域 4 表：users / guest_identities / user_settings / user_quotas（data-model §2.1-§2.4）。"""
from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal

import sqlalchemy as sa
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import JSONB, Base, PgEnum
from app.models.enums import UserKind, UserStatus


class User(Base):
    __tablename__ = "users"

    id: Mapped[uuid.UUID] = mapped_column(sa.Uuid(), primary_key=True, default=uuid.uuid4)
    kind: Mapped[UserKind] = mapped_column(
        PgEnum(UserKind, "user_kind_enum"), nullable=False, default=UserKind.GUEST
    )
    email: Mapped[str | None] = mapped_column(sa.Text(), nullable=True)
    password_hash: Mapped[str | None] = mapped_column(sa.Text(), nullable=True)
    display_name: Mapped[str] = mapped_column(sa.String(32), nullable=False, default="无名统帅")
    status: Mapped[UserStatus] = mapped_column(
        PgEnum(UserStatus, "user_status_enum"), nullable=False, default=UserStatus.ACTIVE
    )
    upgraded_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True), nullable=True)
    last_login_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now(), onupdate=sa.func.now()
    )

    __table_args__ = (
        sa.Index(
            "uq_users_email",
            sa.text("lower(email)"),
            unique=True,
            postgresql_where=sa.text("email IS NOT NULL"),
            sqlite_where=sa.text("email IS NOT NULL"),
        ),
        sa.CheckConstraint("kind <> 'REGISTERED' OR email IS NOT NULL", name="registered_has_email"),
    )


class GuestIdentity(Base):
    __tablename__ = "guest_identities"

    id: Mapped[uuid.UUID] = mapped_column(sa.Uuid(), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, unique=True
    )
    device_hash: Mapped[str] = mapped_column(sa.String(64), nullable=False, index=True)
    guest_token_hash: Mapped[str] = mapped_column(sa.String(64), nullable=False, unique=True)
    user_agent_summary: Mapped[str | None] = mapped_column(sa.String(200), nullable=True)
    last_seen_at: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
    )
    expires_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
    )


class UserSettings(Base):
    __tablename__ = "user_settings"

    id: Mapped[uuid.UUID] = mapped_column(sa.Uuid(), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, unique=True
    )
    research_mode_enabled: Mapped[bool] = mapped_column(sa.Boolean(), nullable=False, default=False)
    research_mode_confirmed_at: Mapped[datetime | None] = mapped_column(
        sa.DateTime(timezone=True), nullable=True
    )
    research_confirm_text_version: Mapped[str | None] = mapped_column(sa.String(32), nullable=True)
    memory_enabled: Mapped[bool] = mapped_column(sa.Boolean(), nullable=False, default=False)
    safety_level: Mapped[int] = mapped_column(sa.SmallInteger(), nullable=False, default=1)
    ui_prefs: Mapped[dict] = mapped_column(JSONB(), nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now(), onupdate=sa.func.now()
    )

    __table_args__ = (
        sa.CheckConstraint(
            "NOT research_mode_enabled OR research_mode_confirmed_at IS NOT NULL",
            name="research_confirmed",
        ),
    )


class UserQuota(Base):
    __tablename__ = "user_quotas"

    id: Mapped[uuid.UUID] = mapped_column(sa.Uuid(), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, unique=True
    )
    daily_sessions_limit: Mapped[int | None] = mapped_column(sa.Integer(), nullable=True, default=3)
    daily_sessions_used: Mapped[int] = mapped_column(sa.Integer(), nullable=False, default=0)
    daily_llm_tokens_limit: Mapped[int | None] = mapped_column(sa.BigInteger(), nullable=True)
    daily_llm_tokens_used: Mapped[int] = mapped_column(sa.BigInteger(), nullable=False, default=0)
    daily_llm_cost_limit_yuan: Mapped[Decimal | None] = mapped_column(sa.Numeric(12, 6), nullable=True)
    daily_llm_cost_used_yuan: Mapped[Decimal] = mapped_column(
        sa.Numeric(12, 6), nullable=False, default=Decimal("0")
    )
    resets_at: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now(), onupdate=sa.func.now()
    )
