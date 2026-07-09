"""战局域：game_sessions / game_state_snapshots / units / intel_reports /
orders / telegrams / council_meetings / replays（data-model §2.11-§2.19）。
"""
from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal

import sqlalchemy as sa
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import JSONB, Base, BigSerial, PgEnum
from app.models.enums import (
    CounterfactualZone,
    CouncilStatus,
    CouncilTopic,
    Echelon,
    EndingType,
    GameMode,
    IntelSource,
    OrderPriority,
    OrderSource,
    OrderStatus,
    SessionStatus,
    Side,
    SnapshotKind,
    TelegramKind,
    UnitPosture,
)


class GameSession(Base):
    __tablename__ = "game_sessions"

    id: Mapped[uuid.UUID] = mapped_column(sa.Uuid(), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        sa.Uuid(), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    scenario_id: Mapped[uuid.UUID] = mapped_column(
        sa.Uuid(), sa.ForeignKey("scenarios.id", ondelete="RESTRICT"), nullable=False
    )
    mode: Mapped[GameMode] = mapped_column(
        PgEnum(GameMode, "game_mode_enum"), nullable=False, default=GameMode.STANDARD
    )
    status: Mapped[SessionStatus] = mapped_column(
        PgEnum(SessionStatus, "session_status_enum"), nullable=False, default=SessionStatus.CREATED
    )
    current_turn: Mapped[int] = mapped_column(sa.SmallInteger(), nullable=False, default=1)
    current_node_key: Mapped[str] = mapped_column(
        sa.String(64), nullable=False, default="occupy_tucheng"
    )
    rng_seed: Mapped[int] = mapped_column(sa.BigInteger(), nullable=False)
    last_event_seq: Mapped[int] = mapped_column(sa.BigInteger(), nullable=False, default=0)
    llm_budget: Mapped[dict] = mapped_column(JSONB(), nullable=False, default=dict)
    ending_type: Mapped[EndingType | None] = mapped_column(
        PgEnum(EndingType, "ending_type_enum"), nullable=True
    )
    counterfactual_zone: Mapped[CounterfactualZone | None] = mapped_column(
        PgEnum(CounterfactualZone, "counterfactual_zone_enum"), nullable=True
    )
    score: Mapped[dict | None] = mapped_column(JSONB(), nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now(), onupdate=sa.func.now()
    )

    __table_args__ = (
        sa.Index("ix_game_sessions_user_created", "user_id", sa.text("created_at DESC")),
        sa.Index("ix_game_sessions_status", "status"),
        sa.CheckConstraint("current_turn BETWEEN 1 AND 8", name="turn_range"),
    )


class GameStateSnapshot(Base):
    __tablename__ = "game_state_snapshots"

    id: Mapped[uuid.UUID] = mapped_column(sa.Uuid(), primary_key=True, default=uuid.uuid4)
    session_id: Mapped[uuid.UUID] = mapped_column(
        sa.Uuid(), sa.ForeignKey("game_sessions.id", ondelete="RESTRICT"), nullable=False
    )
    turn: Mapped[int] = mapped_column(sa.SmallInteger(), nullable=False)
    kind: Mapped[SnapshotKind] = mapped_column(
        PgEnum(SnapshotKind, "snapshot_kind_enum"), nullable=False
    )
    event_seq: Mapped[int] = mapped_column(sa.BigInteger(), nullable=False)
    state: Mapped[dict] = mapped_column(JSONB(), nullable=False)
    state_hash: Mapped[str] = mapped_column(sa.String(64), nullable=False)
    schema_version: Mapped[int] = mapped_column(sa.SmallInteger(), nullable=False, default=1)
    created_at: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
    )

    __table_args__ = (
        sa.UniqueConstraint("session_id", "event_seq", name="uq_snapshots_session_event_seq"),
        sa.Index("ix_snapshots_session_turn", "session_id", "turn"),
        # 回合边界快照唯一（BLOCKER-4 裁决：COUNCIL_LOCK / MANUAL 不受此约束）
        sa.Index(
            "uq_snapshots_boundary",
            "session_id",
            "turn",
            "kind",
            unique=True,
            postgresql_where=sa.text("kind IN ('TURN_START','TURN_END','FINAL')"),
            sqlite_where=sa.text("kind IN ('TURN_START','TURN_END','FINAL')"),
        ),
    )


class Unit(Base):
    """战局内实例化部队 —— 引擎真值表，含敌军，**无玩家序列化路径**（data-model §2.13）。

    写纪律：只有规则引擎（resolve_turn/resolve_battle worker）可写本表；
    写入必须与对应 game_events 同事务。本表不存在任何玩家侧响应 schema。
    """

    __tablename__ = "units"

    id: Mapped[uuid.UUID] = mapped_column(sa.Uuid(), primary_key=True, default=uuid.uuid4)
    session_id: Mapped[uuid.UUID] = mapped_column(
        sa.Uuid(), sa.ForeignKey("game_sessions.id", ondelete="RESTRICT"), nullable=False
    )
    unit_key: Mapped[str] = mapped_column(sa.String(64), nullable=False)
    name: Mapped[str] = mapped_column(sa.String(32), nullable=False)
    side: Mapped[Side] = mapped_column(PgEnum(Side, "side_enum"), nullable=False)
    echelon: Mapped[Echelon] = mapped_column(PgEnum(Echelon, "echelon_enum"), nullable=False)
    commander_key: Mapped[str | None] = mapped_column(
        sa.String(64), sa.ForeignKey("commanders.commander_key", ondelete="RESTRICT"), nullable=True
    )
    parent_unit_key: Mapped[str | None] = mapped_column(sa.String(64), nullable=True)
    posture: Mapped[UnitPosture] = mapped_column(
        PgEnum(UnitPosture, "unit_posture_enum"), nullable=False, default=UnitPosture.REST
    )
    location_key: Mapped[str | None] = mapped_column(sa.String(64), nullable=True)
    march: Mapped[dict | None] = mapped_column(JSONB(), nullable=True)
    troop_initial: Mapped[int] = mapped_column(sa.Integer(), nullable=False)
    troop_current: Mapped[int] = mapped_column(sa.Integer(), nullable=False)
    ammo: Mapped[int] = mapped_column(sa.SmallInteger(), nullable=False)
    food: Mapped[int] = mapped_column(sa.SmallInteger(), nullable=False)
    fatigue: Mapped[int] = mapped_column(sa.SmallInteger(), nullable=False, default=0)
    morale: Mapped[int] = mapped_column(sa.SmallInteger(), nullable=False)
    wounded: Mapped[int] = mapped_column(sa.Integer(), nullable=False, default=0)
    training: Mapped[Decimal] = mapped_column(sa.Numeric(4, 2), nullable=False, default=Decimal("1.00"))
    equipment: Mapped[Decimal] = mapped_column(sa.Numeric(4, 2), nullable=False, default=Decimal("1.00"))
    engaged: Mapped[bool] = mapped_column(sa.Boolean(), nullable=False, default=False)
    destroyed: Mapped[bool] = mapped_column(sa.Boolean(), nullable=False, default=False)
    is_offmap: Mapped[bool] = mapped_column(sa.Boolean(), nullable=False, default=False)
    crossed_river: Mapped[bool] = mapped_column(sa.Boolean(), nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now(), onupdate=sa.func.now()
    )

    __table_args__ = (
        sa.UniqueConstraint("session_id", "unit_key", name="uq_units_session_unit"),
        sa.CheckConstraint("ammo BETWEEN 0 AND 100", name="ammo_range"),
        sa.CheckConstraint("food BETWEEN 0 AND 100", name="food_range"),
        sa.CheckConstraint("fatigue BETWEEN 0 AND 100", name="fatigue_range"),
        sa.CheckConstraint("morale BETWEEN 0 AND 100", name="morale_range"),
        sa.CheckConstraint("troop_current >= 0 AND wounded >= 0", name="nonneg"),
        sa.CheckConstraint(
            "location_key IS NOT NULL OR march IS NOT NULL OR is_offmap", name="position_present"
        ),
    )


class IntelReport(Base):
    """玩家可见情报 —— 只存"玩家看到的"，永不存真值（data-model §2.14）。

    UPDATE 白名单：verified / superseded_by / telegram_id 三列。
    """

    __tablename__ = "intel_reports"

    id: Mapped[uuid.UUID] = mapped_column(sa.Uuid(), primary_key=True, default=uuid.uuid4)
    session_id: Mapped[uuid.UUID] = mapped_column(
        sa.Uuid(), sa.ForeignKey("game_sessions.id", ondelete="RESTRICT"), nullable=False
    )
    turn: Mapped[int] = mapped_column(sa.SmallInteger(), nullable=False)
    source: Mapped[IntelSource] = mapped_column(
        PgEnum(IntelSource, "intel_source_enum"), nullable=False
    )
    subject_unit_key: Mapped[str | None] = mapped_column(sa.String(64), nullable=True)
    location_key: Mapped[str | None] = mapped_column(sa.String(64), nullable=True)
    headline: Mapped[str] = mapped_column(sa.String(200), nullable=False)
    body_md: Mapped[str] = mapped_column(sa.Text(), nullable=False)
    estimate: Mapped[dict] = mapped_column(JSONB(), nullable=False)
    confidence: Mapped[int] = mapped_column(sa.SmallInteger(), nullable=False)
    verifiable: Mapped[bool] = mapped_column(sa.Boolean(), nullable=False, default=True)
    verified: Mapped[bool] = mapped_column(sa.Boolean(), nullable=False, default=False)
    verification_cost: Mapped[int | None] = mapped_column(sa.SmallInteger(), nullable=True)
    superseded_by: Mapped[uuid.UUID | None] = mapped_column(
        sa.Uuid(), sa.ForeignKey("intel_reports.id", ondelete="RESTRICT"), nullable=True
    )
    # 逻辑引用 telegrams(id)：与 telegrams 互为循环引用，FK 只在 PG 迁移中以
    # ALTER TABLE 补建（模型层留普通列，保 sqlite create_all 可用）
    telegram_id: Mapped[int | None] = mapped_column(sa.BigInteger(), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
    )

    __table_args__ = (
        sa.Index("ix_intel_session_turn", "session_id", "turn"),
        sa.Index("ix_intel_session_subject", "session_id", "subject_unit_key"),
    )


class Order(Base):
    __tablename__ = "orders"

    id: Mapped[uuid.UUID] = mapped_column(sa.Uuid(), primary_key=True, default=uuid.uuid4)
    session_id: Mapped[uuid.UUID] = mapped_column(
        sa.Uuid(), sa.ForeignKey("game_sessions.id", ondelete="RESTRICT"), nullable=False
    )
    turn: Mapped[int] = mapped_column(sa.SmallInteger(), nullable=False)
    source: Mapped[OrderSource] = mapped_column(
        PgEnum(OrderSource, "order_source_enum"), nullable=False
    )
    raw_text: Mapped[str | None] = mapped_column(sa.Text(), nullable=True)
    map_refs: Mapped[list] = mapped_column(JSONB(), nullable=False, default=list)
    player_intent: Mapped[dict | None] = mapped_column(JSONB(), nullable=True)
    items: Mapped[list] = mapped_column(JSONB(), nullable=False, default=list)
    status: Mapped[OrderStatus] = mapped_column(
        PgEnum(OrderStatus, "order_status_enum"), nullable=False, default=OrderStatus.SUBMITTED
    )
    priority: Mapped[OrderPriority] = mapped_column(
        PgEnum(OrderPriority, "order_priority_enum"), nullable=False, default=OrderPriority.NORMAL
    )
    capacity_cost: Mapped[int | None] = mapped_column(sa.SmallInteger(), nullable=True)
    council_meeting_id: Mapped[uuid.UUID | None] = mapped_column(
        sa.Uuid(), sa.ForeignKey("council_meetings.id", ondelete="RESTRICT"), nullable=True
    )
    reject_reason: Mapped[str | None] = mapped_column(sa.Text(), nullable=True)
    parse_llm_call_id: Mapped[int | None] = mapped_column(
        sa.BigInteger(), sa.ForeignKey("llm_call_logs.id", ondelete="RESTRICT"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now(), onupdate=sa.func.now()
    )

    __table_args__ = (
        sa.Index("ix_orders_session_turn", "session_id", "turn"),
        sa.Index("ix_orders_session_status", "session_id", "status"),
    )


class Telegram(Base):
    """电文（BIGSERIAL，data-model §2.16）。is_read 是唯一允许 UPDATE 的列。"""

    __tablename__ = "telegrams"

    id: Mapped[int] = mapped_column(BigSerial(), primary_key=True, autoincrement=True)
    session_id: Mapped[uuid.UUID] = mapped_column(
        sa.Uuid(), sa.ForeignKey("game_sessions.id", ondelete="RESTRICT"), nullable=False
    )
    turn: Mapped[int] = mapped_column(sa.SmallInteger(), nullable=False)
    kind: Mapped[TelegramKind] = mapped_column(
        PgEnum(TelegramKind, "telegram_kind_enum"), nullable=False
    )
    sender_commander_key: Mapped[str | None] = mapped_column(
        sa.String(64), sa.ForeignKey("commanders.commander_key", ondelete="RESTRICT"), nullable=True
    )
    sender_label: Mapped[str] = mapped_column(sa.String(64), nullable=False)
    body_md: Mapped[str] = mapped_column(sa.Text(), nullable=False)
    payload: Mapped[dict] = mapped_column(JSONB(), nullable=False, default=dict)
    historical_note: Mapped[str] = mapped_column(
        sa.String(64), nullable=False, default="剧情化回电，非史实原话"
    )
    claim_refs: Mapped[list] = mapped_column(JSONB(), nullable=False, default=list)
    order_id: Mapped[uuid.UUID | None] = mapped_column(
        sa.Uuid(), sa.ForeignKey("orders.id", ondelete="RESTRICT"), nullable=True
    )
    intel_report_id: Mapped[uuid.UUID | None] = mapped_column(
        sa.Uuid(), sa.ForeignKey("intel_reports.id", ondelete="RESTRICT"), nullable=True
    )
    council_meeting_id: Mapped[uuid.UUID | None] = mapped_column(
        sa.Uuid(), sa.ForeignKey("council_meetings.id", ondelete="RESTRICT"), nullable=True
    )
    llm_call_log_id: Mapped[int | None] = mapped_column(
        sa.BigInteger(), sa.ForeignKey("llm_call_logs.id", ondelete="RESTRICT"), nullable=True
    )
    is_read: Mapped[bool] = mapped_column(sa.Boolean(), nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
    )

    __table_args__ = (
        sa.Index("ix_telegrams_session_id", "session_id", "id"),
        sa.Index("ix_telegrams_session_turn_kind", "session_id", "turn", "kind"),
    )


class CouncilMeeting(Base):
    __tablename__ = "council_meetings"

    id: Mapped[uuid.UUID] = mapped_column(sa.Uuid(), primary_key=True, default=uuid.uuid4)
    session_id: Mapped[uuid.UUID] = mapped_column(
        sa.Uuid(), sa.ForeignKey("game_sessions.id", ondelete="RESTRICT"), nullable=False
    )
    turn: Mapped[int] = mapped_column(sa.SmallInteger(), nullable=False)
    topic: Mapped[CouncilTopic] = mapped_column(
        PgEnum(CouncilTopic, "council_topic_enum"), nullable=False
    )
    topic_detail: Mapped[str | None] = mapped_column(sa.String(200), nullable=True)
    status: Mapped[CouncilStatus] = mapped_column(
        PgEnum(CouncilStatus, "council_status_enum"), nullable=False, default=CouncilStatus.CONVENED
    )
    locked_snapshot_id: Mapped[uuid.UUID] = mapped_column(
        sa.Uuid(), sa.ForeignKey("game_state_snapshots.id", ondelete="RESTRICT"), nullable=False
    )
    attendee_keys: Mapped[list] = mapped_column(JSONB(), nullable=False, default=list)
    staff_summary_md: Mapped[str | None] = mapped_column(sa.Text(), nullable=True)
    synthesis: Mapped[dict] = mapped_column(JSONB(), nullable=False, default=dict)
    resolution: Mapped[dict | None] = mapped_column(JSONB(), nullable=True)
    capacity_cost: Mapped[int] = mapped_column(sa.SmallInteger(), nullable=False, default=3)
    fallback_applied: Mapped[bool] = mapped_column(sa.Boolean(), nullable=False, default=False)
    convened_at: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
    )
    resolved_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now(), onupdate=sa.func.now()
    )

    __table_args__ = (sa.Index("ix_councils_session_turn", "session_id", "turn"),)


class Replay(Base):
    __tablename__ = "replays"

    id: Mapped[uuid.UUID] = mapped_column(sa.Uuid(), primary_key=True, default=uuid.uuid4)
    session_id: Mapped[uuid.UUID] = mapped_column(
        sa.Uuid(), sa.ForeignKey("game_sessions.id", ondelete="RESTRICT"), nullable=False, unique=True
    )
    share_code: Mapped[str] = mapped_column(sa.String(16), nullable=False, unique=True)
    title: Mapped[str] = mapped_column(sa.String(64), nullable=False)
    summary_md: Mapped[str] = mapped_column(sa.Text(), nullable=False)
    report: Mapped[dict] = mapped_column(JSONB(), nullable=False)
    timeline: Mapped[list] = mapped_column(JSONB(), nullable=False)
    ending_type: Mapped[EndingType] = mapped_column(
        PgEnum(EndingType, "ending_type_enum"), nullable=False
    )
    counterfactual_zone: Mapped[CounterfactualZone] = mapped_column(
        PgEnum(CounterfactualZone, "counterfactual_zone_enum"), nullable=False
    )
    is_public: Mapped[bool] = mapped_column(sa.Boolean(), nullable=False, default=False)
    view_count: Mapped[int] = mapped_column(sa.Integer(), nullable=False, default=0)
    published_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now(), onupdate=sa.func.now()
    )
