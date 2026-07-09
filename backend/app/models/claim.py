"""historical_claims —— 史实 claim 库（data-model §2.10）。"""
from __future__ import annotations

import uuid
from datetime import datetime

import sqlalchemy as sa
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import JSONB, Base, PgEnum
from app.models.enums import ClaimCategory, ClaimStatus, SourceLevel


class HistoricalClaim(Base):
    __tablename__ = "historical_claims"

    id: Mapped[uuid.UUID] = mapped_column(sa.Uuid(), primary_key=True, default=uuid.uuid4)
    claim_key: Mapped[str] = mapped_column(sa.String(64), nullable=False, unique=True)
    category: Mapped[ClaimCategory] = mapped_column(
        PgEnum(ClaimCategory, "claim_category_enum"), nullable=False
    )
    statement: Mapped[str] = mapped_column(sa.Text(), nullable=False)
    event_date: Mapped[str | None] = mapped_column(sa.String(32), nullable=True)
    location_key: Mapped[str | None] = mapped_column(sa.String(64), nullable=True)
    subjects: Mapped[list] = mapped_column(JSONB(), nullable=False, default=list)
    value: Mapped[dict | None] = mapped_column(JSONB(), nullable=True)
    sources: Mapped[list] = mapped_column(JSONB(), nullable=False, default=list)
    source_level_best: Mapped[SourceLevel] = mapped_column(
        PgEnum(SourceLevel, "source_level_enum"), nullable=False
    )
    confidence: Mapped[int] = mapped_column(sa.SmallInteger(), nullable=False)
    gameable: Mapped[bool] = mapped_column(sa.Boolean(), nullable=False, default=True)
    review_status: Mapped[ClaimStatus] = mapped_column(
        PgEnum(ClaimStatus, "claim_status_enum"), nullable=False, default=ClaimStatus.DRAFT
    )
    notes: Mapped[str | None] = mapped_column(sa.Text(), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now(), onupdate=sa.func.now()
    )

    __table_args__ = (
        # 可游戏化 claim 必须有 A/B 级来源（compliance §9）
        sa.CheckConstraint(
            "NOT gameable OR source_level_best IN ('A','B')", name="gameable_source_ab"
        ),
    )
