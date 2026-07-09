"""剧本域：scenarios / scenario_nodes / scenario_locations / scenario_units（data-model §2.5-§2.8）。"""
from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal

import sqlalchemy as sa
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import JSONB, Base, PgEnum
from app.models.enums import AgentMode, Echelon, LocationType, ScenarioStatus, Side


class Scenario(Base):
    __tablename__ = "scenarios"

    id: Mapped[uuid.UUID] = mapped_column(sa.Uuid(), primary_key=True, default=uuid.uuid4)
    code: Mapped[str] = mapped_column(sa.String(64), nullable=False)
    version: Mapped[str] = mapped_column(sa.String(16), nullable=False)
    title: Mapped[str] = mapped_column(sa.String(64), nullable=False)
    subtitle: Mapped[str | None] = mapped_column(sa.String(128), nullable=True)
    status: Mapped[ScenarioStatus] = mapped_column(
        PgEnum(ScenarioStatus, "scenario_status_enum"), nullable=False, default=ScenarioStatus.DRAFT
    )
    start_date: Mapped[date] = mapped_column(sa.Date(), nullable=False)
    end_date: Mapped[date] = mapped_column(sa.Date(), nullable=False)
    total_turns: Mapped[int] = mapped_column(sa.SmallInteger(), nullable=False, default=8)
    briefing_md: Mapped[str] = mapped_column(sa.Text(), nullable=False)
    config: Mapped[dict] = mapped_column(JSONB(), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now(), onupdate=sa.func.now()
    )

    __table_args__ = (
        sa.UniqueConstraint("code", "version", name="uq_scenarios_code_version"),
        # ACTIVE 状态同 code 至多一行（部分唯一索引）
        sa.Index(
            "uq_scenarios_code_active",
            "code",
            unique=True,
            postgresql_where=sa.text("status = 'ACTIVE'"),
            sqlite_where=sa.text("status = 'ACTIVE'"),
        ),
    )


class ScenarioNode(Base):
    __tablename__ = "scenario_nodes"

    id: Mapped[uuid.UUID] = mapped_column(sa.Uuid(), primary_key=True, default=uuid.uuid4)
    scenario_id: Mapped[uuid.UUID] = mapped_column(
        sa.Uuid(), sa.ForeignKey("scenarios.id", ondelete="RESTRICT"), nullable=False
    )
    turn: Mapped[int] = mapped_column(sa.SmallInteger(), nullable=False)
    node_key: Mapped[str] = mapped_column(sa.String(64), nullable=False)
    title: Mapped[str] = mapped_column(sa.String(64), nullable=False)
    battle_date_label: Mapped[str] = mapped_column(sa.String(32), nullable=False)
    briefing_md: Mapped[str] = mapped_column(sa.Text(), nullable=False)
    objectives: Mapped[list] = mapped_column(JSONB(), nullable=False, default=list)
    interventions: Mapped[list] = mapped_column(JSONB(), nullable=False, default=list)
    scripted_events: Mapped[list] = mapped_column(JSONB(), nullable=False, default=list)
    transition_rules: Mapped[dict] = mapped_column(JSONB(), nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now(), onupdate=sa.func.now()
    )

    __table_args__ = (
        sa.UniqueConstraint("scenario_id", "turn", name="uq_scenario_nodes_turn"),
        sa.UniqueConstraint("scenario_id", "node_key", name="uq_scenario_nodes_node_key"),
        sa.CheckConstraint("turn BETWEEN 1 AND 8", name="turn_range"),
    )


class ScenarioLocation(Base):
    __tablename__ = "scenario_locations"

    id: Mapped[uuid.UUID] = mapped_column(sa.Uuid(), primary_key=True, default=uuid.uuid4)
    scenario_id: Mapped[uuid.UUID] = mapped_column(
        sa.Uuid(), sa.ForeignKey("scenarios.id", ondelete="RESTRICT"), nullable=False
    )
    location_key: Mapped[str] = mapped_column(sa.String(64), nullable=False)
    name_1935: Mapped[str] = mapped_column(sa.String(32), nullable=False)
    name_modern: Mapped[str | None] = mapped_column(sa.String(64), nullable=True)
    x: Mapped[int] = mapped_column(sa.SmallInteger(), nullable=False)
    y: Mapped[int] = mapped_column(sa.SmallInteger(), nullable=False)
    location_type: Mapped[LocationType] = mapped_column(
        PgEnum(LocationType, "location_type_enum"), nullable=False
    )
    terrain: Mapped[dict] = mapped_column(JSONB(), nullable=False, default=dict)
    ferry_props: Mapped[dict | None] = mapped_column(JSONB(), nullable=True)
    adjacency: Mapped[list] = mapped_column(JSONB(), nullable=False, default=list)
    notes: Mapped[str | None] = mapped_column(sa.Text(), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now(), onupdate=sa.func.now()
    )

    __table_args__ = (
        sa.UniqueConstraint("scenario_id", "location_key", name="uq_scenario_locations_key"),
        sa.CheckConstraint("x BETWEEN 0 AND 1000 AND y BETWEEN 0 AND 1000", name="coord_range"),
    )


class ScenarioUnit(Base):
    __tablename__ = "scenario_units"

    id: Mapped[uuid.UUID] = mapped_column(sa.Uuid(), primary_key=True, default=uuid.uuid4)
    scenario_id: Mapped[uuid.UUID] = mapped_column(
        sa.Uuid(), sa.ForeignKey("scenarios.id", ondelete="RESTRICT"), nullable=False
    )
    unit_key: Mapped[str] = mapped_column(sa.String(64), nullable=False)
    name: Mapped[str] = mapped_column(sa.String(32), nullable=False)
    side: Mapped[Side] = mapped_column(PgEnum(Side, "side_enum"), nullable=False)
    echelon: Mapped[Echelon] = mapped_column(PgEnum(Echelon, "echelon_enum"), nullable=False)
    commander_key: Mapped[str | None] = mapped_column(
        sa.String(64), sa.ForeignKey("commanders.commander_key", ondelete="RESTRICT"), nullable=True
    )
    parent_unit_key: Mapped[str | None] = mapped_column(sa.String(64), nullable=True)
    initial_location_key: Mapped[str | None] = mapped_column(sa.String(64), nullable=True)
    initial_stats: Mapped[dict] = mapped_column(JSONB(), nullable=False)
    is_offmap: Mapped[bool] = mapped_column(sa.Boolean(), nullable=False, default=False)
    player_controllable: Mapped[bool] = mapped_column(sa.Boolean(), nullable=False, default=False)
    notes: Mapped[str | None] = mapped_column(sa.Text(), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now(), onupdate=sa.func.now()
    )

    __table_args__ = (
        sa.UniqueConstraint("scenario_id", "unit_key", name="uq_scenario_units_key"),
    )


class Commander(Base):
    """将领档案（data-model §2.9）。commander_key 全局唯一，供字符串 FK。"""

    __tablename__ = "commanders"

    id: Mapped[uuid.UUID] = mapped_column(sa.Uuid(), primary_key=True, default=uuid.uuid4)
    commander_key: Mapped[str] = mapped_column(sa.String(64), nullable=False, unique=True)
    name: Mapped[str] = mapped_column(sa.String(32), nullable=False)
    side: Mapped[Side] = mapped_column(PgEnum(Side, "side_enum"), nullable=False)
    role_1935: Mapped[str] = mapped_column(sa.String(128), nullable=False)
    agent_mode: Mapped[AgentMode] = mapped_column(
        PgEnum(AgentMode, "agent_mode_enum"), nullable=False
    )
    research_agent_mode: Mapped[AgentMode | None] = mapped_column(
        PgEnum(AgentMode, "agent_mode_enum"), nullable=True
    )
    authority_level: Mapped[int] = mapped_column(sa.SmallInteger(), nullable=False)
    command_scope: Mapped[list] = mapped_column(JSONB(), nullable=False, default=list)
    persona: Mapped[dict] = mapped_column(JSONB(), nullable=False)
    behavior_weights: Mapped[dict] = mapped_column(JSONB(), nullable=False)
    speech_style: Mapped[dict] = mapped_column(JSONB(), nullable=False, default=dict)
    mechanics: Mapped[list] = mapped_column(JSONB(), nullable=False, default=list)
    prompt_key: Mapped[str] = mapped_column(sa.String(64), nullable=False)
    prompt_version: Mapped[str] = mapped_column(sa.String(32), nullable=False)
    source_level: Mapped[str] = mapped_column(sa.String(8), nullable=False, default="A/B")
    public_bio_md: Mapped[str | None] = mapped_column(sa.Text(), nullable=True)
    portrait_asset: Mapped[str | None] = mapped_column(sa.String(128), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now(), onupdate=sa.func.now()
    )

    __table_args__ = (
        sa.CheckConstraint("authority_level BETWEEN 0 AND 100", name="authority_range"),
    )
