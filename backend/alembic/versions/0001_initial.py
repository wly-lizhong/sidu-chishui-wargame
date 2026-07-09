"""初始迁移：22 表 + 34 PG 枚举 + 索引/触发器（data-model §2/§3/§9）。

纪律：
- PG enum 手动 CREATE TYPE（checkfirst 幂等）；列定义处 create_type=False 防重复建。
- 枚举值全大写，与 conventions.md / app.models.enums.PG_ENUMS 一字不差
  （tests/test_api_smoke.py::test_migration_enums_match_models 双向断言）。
- game_events append-only：BEFORE UPDATE OR DELETE 触发器 RAISE EXCEPTION。
- 部分唯一索引用 postgresql_where（uq_snapshots_boundary / uq_events_idem /
  uq_users_email / uq_scenarios_code_active / player_memories 三条）。
- 本迁移只需对 PG 正确；sqlite 测试走 Base.metadata.create_all，不经此处。
- 开发期 schema 迭代 = 删库重跑本迁移（downgrade base && upgrade head），
  对外发布后冻结，改走增量迁移。

Revision ID: 0001_initial
Revises: None
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import context, op
from sqlalchemy.dialects import postgresql

revision = "0001_initial"
down_revision = None
branch_labels = None
depends_on = None

# ---------------------------------------------------------------- 34 枚举全集
# conventions §6/§3.1 既有 12 个 + data-model §3.2 新增 22 个；值全大写。
_ENUMS: dict[str, list[str]] = {
    # --- conventions §6 / data-model §3.1 ---
    "session_status_enum": [
        "CREATED", "BRIEFING", "ORDERING", "AI_CONSULTING", "RESOLVING",
        "BATTLE_THEATER", "WAITING_PLAYER", "REVIEW", "FINISHED_VICTORY",
        "FINISHED_FAILURE", "PLAYER_RELIEVED",
    ],
    "game_mode_enum": ["NOVICE", "STANDARD", "HISTORICAL", "RESEARCH"],
    "order_action_enum": [
        "MARCH", "ATTACK", "DEFEND", "RECON", "WITHDRAW",
        "PREPARE_CROSSING", "RESERVE", "FEINT", "REST",
    ],
    "order_priority_enum": ["LOW", "NORMAL", "HIGH", "URGENT"],
    "agent_intent_enum": [
        "ACCEPT", "ADVISE", "OBJECT", "REQUEST_INTEL", "REQUEST_MEETING",
        "SPLIT_ORDER", "DELAY", "REFUSE",
    ],
    "intel_source_enum": [
        "RADIO_INTERCEPT", "SCOUT", "PRISONER", "LOCAL_REPORT", "FRONTLINE_CONTACT",
    ],
    "safety_action_enum": ["L1_REMIND", "L2_REWRITE", "L3_FALLBACK", "L4_RELIEVE"],
    "ending_type_enum": [
        "HISTORICAL", "EXCELLENT", "MASTERSTROKE", "PYRRHIC", "DEFEAT", "RELIEVED",
    ],
    "counterfactual_zone_enum": ["GREEN", "YELLOW", "RED"],
    "side_enum": ["RED", "CHUAN", "QIAN", "CENTRAL", "NEUTRAL"],  # NEUTRAL 预留，首版即含
    "echelon_enum": [
        "HQ", "CORPS", "DIVISION", "REGIMENT", "GROUP", "GARRISON",
        "REMNANT", "OFFMAP", "COMMAND",
    ],
    "agent_mode_enum": [
        "LLM_REALTIME", "LLM_TEMPLATE", "SCRIPTED_PUBLIC", "LLM_RESEARCH",
        "RULE_CLOCK", "RULE_WEAK", "EVENT_SOURCE",
    ],
    # --- data-model §3.2 ---
    "user_kind_enum": ["GUEST", "REGISTERED"],
    "user_status_enum": ["ACTIVE", "BANNED", "DELETED"],
    "scenario_status_enum": ["DRAFT", "ACTIVE", "ARCHIVED"],
    "location_type_enum": [
        "TOWN", "BATTLEFIELD", "HIGHGROUND", "STRONGPOINT", "PASS", "FERRY",
        "CITY", "EXIT",
    ],
    "unit_posture_enum": [
        "MARCH", "ATTACK", "DEFEND", "RECON", "WITHDRAW",
        "PREPARE_CROSSING", "RESERVE", "FEINT", "REST",
    ],
    "order_source_enum": [
        "NATURAL_LANGUAGE", "TELEGRAM_PANEL", "MAP_ACTION", "BUTTON",
        "COUNCIL_RESOLUTION",
    ],
    "order_status_enum": [
        "SUBMITTED", "PARSING", "PARSED", "ACCEPTED", "REJECTED", "DISPATCHED",
        "DELAYED", "EXECUTED", "CANCELLED",
    ],
    "telegram_kind_enum": [
        "COMMANDER_REPLY", "SYSTEM_BULLETIN", "INTEL_REPORT", "COUNCIL_STATEMENT",
        "NARRATOR", "SAFETY_NOTICE", "ORDER_CONFIRM",
    ],
    "council_topic_enum": [
        "NORTH_PLAN", "CONTINUE_ASSAULT", "WITHDRAW", "CROSS_WEST", "REDEPLOY",
        "INTEL_REVIEW", "OTHER",
    ],
    "council_status_enum": ["CONVENED", "IN_PROGRESS", "RESOLVED", "FAILED", "CANCELLED"],
    "snapshot_kind_enum": ["TURN_START", "TURN_END", "COUNCIL_LOCK", "MANUAL", "FINAL"],
    "event_actor_enum": ["PLAYER", "RULE_ENGINE", "AGENT", "SYSTEM", "SAFETY"],
    "event_visibility_enum": ["PLAYER", "REVIEW", "SERVER"],
    "weather_enum": ["CLEAR", "LIGHT_RAIN", "RAIN", "FOG"],
    "memory_scope_enum": ["SESSION", "COMMANDER", "PROFILE"],
    "memory_mode_enum": ["PUBLIC", "RESEARCH"],
    "claim_category_enum": [
        "EVENT", "DATE", "LOCATION", "PERSON", "STRENGTH", "CASUALTY", "QUOTE",
        "ARTIFACT",
    ],
    "claim_status_enum": ["DRAFT", "REVIEWED", "FROZEN"],
    "source_level_enum": ["A", "B", "C"],
    "safety_direction_enum": ["INPUT", "OUTPUT"],
    "safety_stage_enum": ["INPUT_CLASSIFY", "OUTPUT_REVIEW", "POST_AUDIT"],
    "llm_call_status_enum": [
        "OK", "TIMEOUT", "HTTP_ERROR", "SCHEMA_FAIL", "SAFETY_BLOCKED", "CANCELLED",
    ],
}


def _e(name: str) -> postgresql.ENUM:
    """枚举列类型引用：create_type=False（类型已在 upgrade 开头集中建好）。"""
    return postgresql.ENUM(name=name, create_type=False)


def _uuid_pk() -> sa.Column:
    return sa.Column(
        "id", sa.Uuid(), primary_key=True, server_default=sa.text("gen_random_uuid()")
    )


def _bigserial_pk() -> sa.Column:
    return sa.Column("id", sa.BigInteger(), sa.Identity(always=False), primary_key=True)


def _created_at() -> sa.Column:
    return sa.Column(
        "created_at", sa.DateTime(timezone=True), nullable=False,
        server_default=sa.text("now()"),
    )


def _updated_at() -> sa.Column:
    # onupdate 由应用层（SQLAlchemy onupdate=func.now()）维护
    return sa.Column(
        "updated_at", sa.DateTime(timezone=True), nullable=False,
        server_default=sa.text("now()"),
    )


def upgrade() -> None:
    bind = op.get_bind()

    # 0) 扩展 + 枚举类型（checkfirst 幂等；offline --sql 模式无法探测 pg_type，直接发 CREATE TYPE）
    checkfirst = not context.is_offline_mode()
    op.execute("CREATE EXTENSION IF NOT EXISTS pgcrypto")
    for name, values in _ENUMS.items():
        postgresql.ENUM(*values, name=name).create(bind, checkfirst=checkfirst)

    # ---------------------------------------------------------- 用户域（4 表）
    op.create_table(
        "users",
        _uuid_pk(),
        sa.Column("kind", _e("user_kind_enum"), nullable=False, server_default="GUEST"),
        sa.Column("email", sa.Text(), nullable=True),
        sa.Column("password_hash", sa.Text(), nullable=True),
        sa.Column("display_name", sa.String(32), nullable=False, server_default="无名统帅"),
        sa.Column("status", _e("user_status_enum"), nullable=False, server_default="ACTIVE"),
        sa.Column("upgraded_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_login_at", sa.DateTime(timezone=True), nullable=True),
        _created_at(),
        _updated_at(),
        sa.CheckConstraint(
            "kind <> 'REGISTERED' OR email IS NOT NULL", name="ck_users_registered_has_email"
        ),
    )
    op.create_index(
        "uq_users_email", "users", [sa.text("lower(email)")], unique=True,
        postgresql_where=sa.text("email IS NOT NULL"),
    )

    op.create_table(
        "guest_identities",
        _uuid_pk(),
        sa.Column(
            "user_id", sa.Uuid(),
            sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, unique=True,
        ),
        sa.Column("device_hash", sa.String(64), nullable=False),
        sa.Column("guest_token_hash", sa.String(64), nullable=False, unique=True),
        sa.Column("user_agent_summary", sa.String(200), nullable=True),
        sa.Column(
            "last_seen_at", sa.DateTime(timezone=True), nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        _created_at(),
    )
    op.create_index("ix_guest_identities_device_hash", "guest_identities", ["device_hash"])

    op.create_table(
        "user_settings",
        _uuid_pk(),
        sa.Column(
            "user_id", sa.Uuid(),
            sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, unique=True,
        ),
        sa.Column("research_mode_enabled", sa.Boolean(), nullable=False, server_default="false"),
        sa.Column("research_mode_confirmed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("research_confirm_text_version", sa.String(32), nullable=True),
        sa.Column("memory_enabled", sa.Boolean(), nullable=False, server_default="false"),
        sa.Column("safety_level", sa.SmallInteger(), nullable=False, server_default="1"),
        sa.Column("ui_prefs", postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        _created_at(),
        _updated_at(),
        sa.CheckConstraint(
            "NOT research_mode_enabled OR research_mode_confirmed_at IS NOT NULL",
            name="ck_user_settings_research_confirmed",
        ),
    )

    op.create_table(
        "user_quotas",
        _uuid_pk(),
        sa.Column(
            "user_id", sa.Uuid(),
            sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, unique=True,
        ),
        sa.Column("daily_sessions_limit", sa.Integer(), nullable=True, server_default="3"),
        sa.Column("daily_sessions_used", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("daily_llm_tokens_limit", sa.BigInteger(), nullable=True),
        sa.Column("daily_llm_tokens_used", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("daily_llm_cost_limit_yuan", sa.Numeric(12, 6), nullable=True),
        sa.Column("daily_llm_cost_used_yuan", sa.Numeric(12, 6), nullable=False, server_default="0"),
        sa.Column("resets_at", sa.DateTime(timezone=True), nullable=False),
        _created_at(),
        _updated_at(),
    )

    # ---------------------------------------------------------- 剧本域（6 表）
    op.create_table(
        "commanders",
        _uuid_pk(),
        sa.Column("commander_key", sa.String(64), nullable=False, unique=True),
        sa.Column("name", sa.String(32), nullable=False),
        sa.Column("side", _e("side_enum"), nullable=False),
        sa.Column("role_1935", sa.String(128), nullable=False),
        sa.Column("agent_mode", _e("agent_mode_enum"), nullable=False),
        sa.Column("research_agent_mode", _e("agent_mode_enum"), nullable=True),
        sa.Column("authority_level", sa.SmallInteger(), nullable=False),
        sa.Column("command_scope", postgresql.JSONB(), nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("persona", postgresql.JSONB(), nullable=False),
        sa.Column("behavior_weights", postgresql.JSONB(), nullable=False),
        sa.Column("speech_style", postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("mechanics", postgresql.JSONB(), nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("prompt_key", sa.String(64), nullable=False),
        sa.Column("prompt_version", sa.String(32), nullable=False),
        sa.Column("source_level", sa.String(8), nullable=False, server_default="A/B"),
        sa.Column("public_bio_md", sa.Text(), nullable=True),
        sa.Column("portrait_asset", sa.String(128), nullable=True),
        _created_at(),
        _updated_at(),
        sa.CheckConstraint(
            "authority_level BETWEEN 0 AND 100", name="ck_commanders_authority_range"
        ),
    )

    op.create_table(
        "scenarios",
        _uuid_pk(),
        sa.Column("code", sa.String(64), nullable=False),
        sa.Column("version", sa.String(16), nullable=False),
        sa.Column("title", sa.String(64), nullable=False),
        sa.Column("subtitle", sa.String(128), nullable=True),
        sa.Column("status", _e("scenario_status_enum"), nullable=False, server_default="DRAFT"),
        sa.Column("start_date", sa.Date(), nullable=False),
        sa.Column("end_date", sa.Date(), nullable=False),
        sa.Column("total_turns", sa.SmallInteger(), nullable=False, server_default="8"),
        sa.Column("briefing_md", sa.Text(), nullable=False),
        sa.Column("config", postgresql.JSONB(), nullable=False),
        _created_at(),
        _updated_at(),
        sa.UniqueConstraint("code", "version", name="uq_scenarios_code_version"),
    )
    op.create_index(
        "uq_scenarios_code_active", "scenarios", ["code"], unique=True,
        postgresql_where=sa.text("status = 'ACTIVE'"),
    )

    op.create_table(
        "scenario_nodes",
        _uuid_pk(),
        sa.Column(
            "scenario_id", sa.Uuid(),
            sa.ForeignKey("scenarios.id", ondelete="RESTRICT"), nullable=False,
        ),
        sa.Column("turn", sa.SmallInteger(), nullable=False),
        sa.Column("node_key", sa.String(64), nullable=False),
        sa.Column("title", sa.String(64), nullable=False),
        sa.Column("battle_date_label", sa.String(32), nullable=False),
        sa.Column("briefing_md", sa.Text(), nullable=False),
        sa.Column("objectives", postgresql.JSONB(), nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("interventions", postgresql.JSONB(), nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("scripted_events", postgresql.JSONB(), nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("transition_rules", postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        _created_at(),
        _updated_at(),
        sa.UniqueConstraint("scenario_id", "turn", name="uq_scenario_nodes_turn"),
        sa.UniqueConstraint("scenario_id", "node_key", name="uq_scenario_nodes_node_key"),
        sa.CheckConstraint("turn BETWEEN 1 AND 8", name="ck_scenario_nodes_turn_range"),
    )

    op.create_table(
        "scenario_locations",
        _uuid_pk(),
        sa.Column(
            "scenario_id", sa.Uuid(),
            sa.ForeignKey("scenarios.id", ondelete="RESTRICT"), nullable=False,
        ),
        sa.Column("location_key", sa.String(64), nullable=False),
        sa.Column("name_1935", sa.String(32), nullable=False),
        sa.Column("name_modern", sa.String(64), nullable=True),
        sa.Column("x", sa.SmallInteger(), nullable=False),
        sa.Column("y", sa.SmallInteger(), nullable=False),
        sa.Column("location_type", _e("location_type_enum"), nullable=False),
        sa.Column("terrain", postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("ferry_props", postgresql.JSONB(), nullable=True),
        sa.Column("adjacency", postgresql.JSONB(), nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("notes", sa.Text(), nullable=True),
        _created_at(),
        _updated_at(),
        sa.UniqueConstraint("scenario_id", "location_key", name="uq_scenario_locations_key"),
        sa.CheckConstraint(
            "x BETWEEN 0 AND 1000 AND y BETWEEN 0 AND 1000",
            name="ck_scenario_locations_coord_range",
        ),
    )

    op.create_table(
        "scenario_units",
        _uuid_pk(),
        sa.Column(
            "scenario_id", sa.Uuid(),
            sa.ForeignKey("scenarios.id", ondelete="RESTRICT"), nullable=False,
        ),
        sa.Column("unit_key", sa.String(64), nullable=False),
        sa.Column("name", sa.String(32), nullable=False),
        sa.Column("side", _e("side_enum"), nullable=False),
        sa.Column("echelon", _e("echelon_enum"), nullable=False),
        sa.Column(
            "commander_key", sa.String(64),
            sa.ForeignKey("commanders.commander_key", ondelete="RESTRICT"), nullable=True,
        ),
        sa.Column("parent_unit_key", sa.String(64), nullable=True),
        sa.Column("initial_location_key", sa.String(64), nullable=True),
        sa.Column("initial_stats", postgresql.JSONB(), nullable=False),
        sa.Column("is_offmap", sa.Boolean(), nullable=False, server_default="false"),
        sa.Column("player_controllable", sa.Boolean(), nullable=False, server_default="false"),
        sa.Column("notes", sa.Text(), nullable=True),
        _created_at(),
        _updated_at(),
        sa.UniqueConstraint("scenario_id", "unit_key", name="uq_scenario_units_key"),
    )

    op.create_table(
        "historical_claims",
        _uuid_pk(),
        sa.Column("claim_key", sa.String(64), nullable=False, unique=True),
        sa.Column("category", _e("claim_category_enum"), nullable=False),
        sa.Column("statement", sa.Text(), nullable=False),
        sa.Column("event_date", sa.String(32), nullable=True),
        sa.Column("location_key", sa.String(64), nullable=True),
        sa.Column("subjects", postgresql.JSONB(), nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("value", postgresql.JSONB(), nullable=True),
        sa.Column("sources", postgresql.JSONB(), nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("source_level_best", _e("source_level_enum"), nullable=False),
        sa.Column("confidence", sa.SmallInteger(), nullable=False),
        sa.Column("gameable", sa.Boolean(), nullable=False, server_default="true"),
        sa.Column("review_status", _e("claim_status_enum"), nullable=False, server_default="DRAFT"),
        sa.Column("notes", sa.Text(), nullable=True),
        _created_at(),
        _updated_at(),
        sa.CheckConstraint(
            "NOT gameable OR source_level_best IN ('A','B')",
            name="ck_historical_claims_gameable_source_ab",
        ),
    )

    # ---------------------------------------------------------- 战局域（9 表）
    op.create_table(
        "game_sessions",
        _uuid_pk(),
        sa.Column(
            "user_id", sa.Uuid(),
            sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False,
        ),
        sa.Column(
            "scenario_id", sa.Uuid(),
            sa.ForeignKey("scenarios.id", ondelete="RESTRICT"), nullable=False,
        ),
        sa.Column("mode", _e("game_mode_enum"), nullable=False, server_default="STANDARD"),
        sa.Column("status", _e("session_status_enum"), nullable=False, server_default="CREATED"),
        sa.Column("current_turn", sa.SmallInteger(), nullable=False, server_default="1"),
        sa.Column(
            "current_node_key", sa.String(64), nullable=False, server_default="occupy_tucheng"
        ),
        sa.Column("rng_seed", sa.BigInteger(), nullable=False),
        sa.Column("last_event_seq", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("llm_budget", postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("ending_type", _e("ending_type_enum"), nullable=True),
        sa.Column("counterfactual_zone", _e("counterfactual_zone_enum"), nullable=True),
        sa.Column("score", postgresql.JSONB(), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        _created_at(),
        _updated_at(),
        sa.CheckConstraint("current_turn BETWEEN 1 AND 8", name="ck_game_sessions_turn_range"),
    )
    op.create_index(
        "ix_game_sessions_user_created", "game_sessions",
        ["user_id", sa.text("created_at DESC")],
    )
    op.create_index("ix_game_sessions_status", "game_sessions", ["status"])

    op.create_table(
        "game_state_snapshots",
        _uuid_pk(),
        sa.Column(
            "session_id", sa.Uuid(),
            sa.ForeignKey("game_sessions.id", ondelete="RESTRICT"), nullable=False,
        ),
        sa.Column("turn", sa.SmallInteger(), nullable=False),
        sa.Column("kind", _e("snapshot_kind_enum"), nullable=False),
        sa.Column("event_seq", sa.BigInteger(), nullable=False),
        sa.Column("state", postgresql.JSONB(), nullable=False),
        sa.Column("state_hash", sa.CHAR(64), nullable=False),
        sa.Column("schema_version", sa.SmallInteger(), nullable=False, server_default="1"),
        _created_at(),
        sa.UniqueConstraint("session_id", "event_seq", name="uq_snapshots_session_event_seq"),
    )
    op.create_index("ix_snapshots_session_turn", "game_state_snapshots", ["session_id", "turn"])
    # 回合边界快照唯一（BLOCKER-4：COUNCIL_LOCK / MANUAL 不受此约束）
    op.create_index(
        "uq_snapshots_boundary", "game_state_snapshots",
        ["session_id", "turn", "kind"], unique=True,
        postgresql_where=sa.text("kind IN ('TURN_START','TURN_END','FINAL')"),
    )

    op.create_table(
        "llm_call_logs",
        _bigserial_pk(),
        sa.Column(
            "user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=True
        ),
        sa.Column(
            "session_id", sa.Uuid(),
            sa.ForeignKey("game_sessions.id", ondelete="RESTRICT"), nullable=True,
        ),
        sa.Column(
            "commander_key", sa.String(64),
            sa.ForeignKey("commanders.commander_key", ondelete="RESTRICT"), nullable=True,
        ),
        sa.Column("task_name", sa.String(64), nullable=False),
        sa.Column("provider", sa.String(16), nullable=False),
        sa.Column("model", sa.String(64), nullable=False),
        sa.Column("prompt_key", sa.String(64), nullable=True),
        sa.Column("prompt_version", sa.String(32), nullable=True),
        sa.Column("prompt_hash", sa.CHAR(64), nullable=False),
        sa.Column("state_hash", sa.CHAR(64), nullable=True),
        sa.Column("cache_hit", sa.Boolean(), nullable=False, server_default="false"),
        sa.Column("request_summary", sa.Text(), nullable=True),
        sa.Column("response_json", postgresql.JSONB(), nullable=True),
        sa.Column("schema_valid", sa.Boolean(), nullable=True),
        sa.Column("schema_error", sa.Text(), nullable=True),
        sa.Column("retry_count", sa.SmallInteger(), nullable=False, server_default="0"),
        sa.Column("fallback_level", sa.SmallInteger(), nullable=False, server_default="0"),
        sa.Column("status", _e("llm_call_status_enum"), nullable=False),
        sa.Column("prompt_tokens", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("completion_tokens", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("cost_yuan", sa.Numeric(12, 6), nullable=False, server_default="0"),
        sa.Column("latency_ms", sa.Integer(), nullable=True),
        sa.Column("safety_action", _e("safety_action_enum"), nullable=True),
        _created_at(),
    )
    op.create_index("ix_llm_logs_session", "llm_call_logs", ["session_id"])
    op.create_index("ix_llm_logs_user_created", "llm_call_logs", ["user_id", "created_at"])
    op.create_index("ix_llm_logs_created", "llm_call_logs", ["created_at"])
    op.create_index("ix_llm_logs_cache", "llm_call_logs", ["state_hash", "prompt_hash"])

    op.create_table(
        "council_meetings",
        _uuid_pk(),
        sa.Column(
            "session_id", sa.Uuid(),
            sa.ForeignKey("game_sessions.id", ondelete="RESTRICT"), nullable=False,
        ),
        sa.Column("turn", sa.SmallInteger(), nullable=False),
        sa.Column("topic", _e("council_topic_enum"), nullable=False),
        sa.Column("topic_detail", sa.String(200), nullable=True),
        sa.Column("status", _e("council_status_enum"), nullable=False, server_default="CONVENED"),
        sa.Column(
            "locked_snapshot_id", sa.Uuid(),
            sa.ForeignKey("game_state_snapshots.id", ondelete="RESTRICT"), nullable=False,
        ),
        sa.Column("attendee_keys", postgresql.JSONB(), nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("staff_summary_md", sa.Text(), nullable=True),
        sa.Column("synthesis", postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("resolution", postgresql.JSONB(), nullable=True),
        sa.Column("capacity_cost", sa.SmallInteger(), nullable=False, server_default="3"),
        sa.Column("fallback_applied", sa.Boolean(), nullable=False, server_default="false"),
        sa.Column(
            "convened_at", sa.DateTime(timezone=True), nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        _created_at(),
        _updated_at(),
    )
    op.create_index("ix_councils_session_turn", "council_meetings", ["session_id", "turn"])

    op.create_table(
        "intel_reports",
        _uuid_pk(),
        sa.Column(
            "session_id", sa.Uuid(),
            sa.ForeignKey("game_sessions.id", ondelete="RESTRICT"), nullable=False,
        ),
        sa.Column("turn", sa.SmallInteger(), nullable=False),
        sa.Column("source", _e("intel_source_enum"), nullable=False),
        sa.Column("subject_unit_key", sa.String(64), nullable=True),
        sa.Column("location_key", sa.String(64), nullable=True),
        sa.Column("headline", sa.String(200), nullable=False),
        sa.Column("body_md", sa.Text(), nullable=False),
        sa.Column("estimate", postgresql.JSONB(), nullable=False),
        sa.Column("confidence", sa.SmallInteger(), nullable=False),
        sa.Column("verifiable", sa.Boolean(), nullable=False, server_default="true"),
        sa.Column("verified", sa.Boolean(), nullable=False, server_default="false"),
        sa.Column("verification_cost", sa.SmallInteger(), nullable=True),
        sa.Column(
            "superseded_by", sa.Uuid(),
            sa.ForeignKey("intel_reports.id", ondelete="RESTRICT"), nullable=True,
        ),
        # FK → telegrams(id) 与 telegrams 循环引用，建完 telegrams 后 ALTER 补建
        sa.Column("telegram_id", sa.BigInteger(), nullable=True),
        _created_at(),
    )
    op.create_index("ix_intel_session_turn", "intel_reports", ["session_id", "turn"])
    op.create_index("ix_intel_session_subject", "intel_reports", ["session_id", "subject_unit_key"])

    op.create_table(
        "orders",
        _uuid_pk(),
        sa.Column(
            "session_id", sa.Uuid(),
            sa.ForeignKey("game_sessions.id", ondelete="RESTRICT"), nullable=False,
        ),
        sa.Column("turn", sa.SmallInteger(), nullable=False),
        sa.Column("source", _e("order_source_enum"), nullable=False),
        sa.Column("raw_text", sa.Text(), nullable=True),
        sa.Column("map_refs", postgresql.JSONB(), nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("player_intent", postgresql.JSONB(), nullable=True),
        sa.Column("items", postgresql.JSONB(), nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("status", _e("order_status_enum"), nullable=False, server_default="SUBMITTED"),
        sa.Column("priority", _e("order_priority_enum"), nullable=False, server_default="NORMAL"),
        sa.Column("capacity_cost", sa.SmallInteger(), nullable=True),
        sa.Column(
            "council_meeting_id", sa.Uuid(),
            sa.ForeignKey("council_meetings.id", ondelete="RESTRICT"), nullable=True,
        ),
        sa.Column("reject_reason", sa.Text(), nullable=True),
        sa.Column(
            "parse_llm_call_id", sa.BigInteger(),
            sa.ForeignKey("llm_call_logs.id", ondelete="RESTRICT"), nullable=True,
        ),
        _created_at(),
        _updated_at(),
    )
    op.create_index("ix_orders_session_turn", "orders", ["session_id", "turn"])
    op.create_index("ix_orders_session_status", "orders", ["session_id", "status"])

    op.create_table(
        "telegrams",
        _bigserial_pk(),
        sa.Column(
            "session_id", sa.Uuid(),
            sa.ForeignKey("game_sessions.id", ondelete="RESTRICT"), nullable=False,
        ),
        sa.Column("turn", sa.SmallInteger(), nullable=False),
        sa.Column("kind", _e("telegram_kind_enum"), nullable=False),
        sa.Column(
            "sender_commander_key", sa.String(64),
            sa.ForeignKey("commanders.commander_key", ondelete="RESTRICT"), nullable=True,
        ),
        sa.Column("sender_label", sa.String(64), nullable=False),
        sa.Column("body_md", sa.Text(), nullable=False),
        sa.Column("payload", postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column(
            "historical_note", sa.String(64), nullable=False,
            server_default="剧情化回电，非史实原话",
        ),
        sa.Column("claim_refs", postgresql.JSONB(), nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column(
            "order_id", sa.Uuid(), sa.ForeignKey("orders.id", ondelete="RESTRICT"), nullable=True
        ),
        sa.Column(
            "intel_report_id", sa.Uuid(),
            sa.ForeignKey("intel_reports.id", ondelete="RESTRICT"), nullable=True,
        ),
        sa.Column(
            "council_meeting_id", sa.Uuid(),
            sa.ForeignKey("council_meetings.id", ondelete="RESTRICT"), nullable=True,
        ),
        sa.Column(
            "llm_call_log_id", sa.BigInteger(),
            sa.ForeignKey("llm_call_logs.id", ondelete="RESTRICT"), nullable=True,
        ),
        sa.Column("is_read", sa.Boolean(), nullable=False, server_default="false"),
        _created_at(),
    )
    op.create_index("ix_telegrams_session_id", "telegrams", ["session_id", "id"])
    op.create_index("ix_telegrams_session_turn_kind", "telegrams", ["session_id", "turn", "kind"])

    # intel_reports.telegram_id → telegrams(id)（循环引用补建）
    op.create_foreign_key(
        "fk_intel_reports_telegram_id_telegrams",
        "intel_reports", "telegrams", ["telegram_id"], ["id"], ondelete="RESTRICT",
    )

    op.create_table(
        "units",
        _uuid_pk(),
        sa.Column(
            "session_id", sa.Uuid(),
            sa.ForeignKey("game_sessions.id", ondelete="RESTRICT"), nullable=False,
        ),
        sa.Column("unit_key", sa.String(64), nullable=False),
        sa.Column("name", sa.String(32), nullable=False),
        sa.Column("side", _e("side_enum"), nullable=False),
        sa.Column("echelon", _e("echelon_enum"), nullable=False),
        sa.Column(
            "commander_key", sa.String(64),
            sa.ForeignKey("commanders.commander_key", ondelete="RESTRICT"), nullable=True,
        ),
        sa.Column("parent_unit_key", sa.String(64), nullable=True),
        sa.Column("posture", _e("unit_posture_enum"), nullable=False, server_default="REST"),
        sa.Column("location_key", sa.String(64), nullable=True),
        sa.Column("march", postgresql.JSONB(), nullable=True),
        sa.Column("troop_initial", sa.Integer(), nullable=False),
        sa.Column("troop_current", sa.Integer(), nullable=False),
        sa.Column("ammo", sa.SmallInteger(), nullable=False),
        sa.Column("food", sa.SmallInteger(), nullable=False),
        sa.Column("fatigue", sa.SmallInteger(), nullable=False, server_default="0"),
        sa.Column("morale", sa.SmallInteger(), nullable=False),
        sa.Column("wounded", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("training", sa.Numeric(4, 2), nullable=False, server_default="1.00"),
        sa.Column("equipment", sa.Numeric(4, 2), nullable=False, server_default="1.00"),
        sa.Column("engaged", sa.Boolean(), nullable=False, server_default="false"),
        sa.Column("destroyed", sa.Boolean(), nullable=False, server_default="false"),
        sa.Column("is_offmap", sa.Boolean(), nullable=False, server_default="false"),
        sa.Column("crossed_river", sa.Boolean(), nullable=False, server_default="false"),
        _created_at(),
        _updated_at(),
        sa.UniqueConstraint("session_id", "unit_key", name="uq_units_session_unit"),
        sa.CheckConstraint("ammo BETWEEN 0 AND 100", name="ck_units_ammo_range"),
        sa.CheckConstraint("food BETWEEN 0 AND 100", name="ck_units_food_range"),
        sa.CheckConstraint("fatigue BETWEEN 0 AND 100", name="ck_units_fatigue_range"),
        sa.CheckConstraint("morale BETWEEN 0 AND 100", name="ck_units_morale_range"),
        sa.CheckConstraint("troop_current >= 0 AND wounded >= 0", name="ck_units_nonneg"),
        sa.CheckConstraint(
            "location_key IS NOT NULL OR march IS NOT NULL OR is_offmap",
            name="ck_units_position_present",
        ),
    )

    op.create_table(
        "replays",
        _uuid_pk(),
        sa.Column(
            "session_id", sa.Uuid(),
            sa.ForeignKey("game_sessions.id", ondelete="RESTRICT"),
            nullable=False, unique=True,
        ),
        sa.Column("share_code", sa.String(16), nullable=False, unique=True),
        sa.Column("title", sa.String(64), nullable=False),
        sa.Column("summary_md", sa.Text(), nullable=False),
        sa.Column("report", postgresql.JSONB(), nullable=False),
        sa.Column("timeline", postgresql.JSONB(), nullable=False),
        sa.Column("ending_type", _e("ending_type_enum"), nullable=False),
        sa.Column("counterfactual_zone", _e("counterfactual_zone_enum"), nullable=False),
        sa.Column("is_public", sa.Boolean(), nullable=False, server_default="false"),
        sa.Column("view_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
        _created_at(),
        _updated_at(),
    )

    op.create_table(
        "game_events",
        _bigserial_pk(),
        sa.Column(
            "session_id", sa.Uuid(),
            sa.ForeignKey("game_sessions.id", ondelete="RESTRICT"), nullable=False,
        ),
        sa.Column("seq", sa.BigInteger(), nullable=False),
        sa.Column("turn", sa.SmallInteger(), nullable=False),
        sa.Column("event_type", sa.String(64), nullable=False),
        sa.Column("actor", _e("event_actor_enum"), nullable=False),
        sa.Column("visibility", _e("event_visibility_enum"), nullable=False, server_default="PLAYER"),
        sa.Column("payload", postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("idempotency_key", sa.String(300), nullable=True),
        sa.Column("caused_by_seq", sa.BigInteger(), nullable=True),
        _created_at(),
        sa.UniqueConstraint("session_id", "seq", name="uq_events_session_seq"),
    )
    op.create_index(
        "uq_events_idem", "game_events", ["idempotency_key"], unique=True,
        postgresql_where=sa.text("idempotency_key IS NOT NULL"),
    )
    op.create_index("ix_events_session_turn", "game_events", ["session_id", "turn"])
    op.create_index("ix_events_session_type", "game_events", ["session_id", "event_type"])

    # ---------------------------------------------------------- 平台域（player_memories）
    op.create_table(
        "player_memories",
        _uuid_pk(),
        sa.Column(
            "user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("scope", _e("memory_scope_enum"), nullable=False),
        sa.Column("runtime_mode", _e("memory_mode_enum"), nullable=False, server_default="PUBLIC"),
        sa.Column(
            "session_id", sa.Uuid(),
            sa.ForeignKey("game_sessions.id", ondelete="RESTRICT"), nullable=True,
        ),
        sa.Column(
            "commander_key", sa.String(64),
            sa.ForeignKey("commanders.commander_key", ondelete="RESTRICT"), nullable=True,
        ),
        sa.Column("summary", sa.Text(), nullable=False),
        sa.Column("payload", postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        _created_at(),
        _updated_at(),
        sa.CheckConstraint(
            "scope <> 'SESSION' OR session_id IS NOT NULL", name="ck_player_memories_session_scope"
        ),
        sa.CheckConstraint(
            "scope <> 'COMMANDER' OR commander_key IS NOT NULL",
            name="ck_player_memories_commander_scope",
        ),
    )
    op.create_index(
        "uq_memories_commander", "player_memories",
        ["user_id", "runtime_mode", "commander_key"], unique=True,
        postgresql_where=sa.text("scope = 'COMMANDER'"),
    )
    op.create_index(
        "uq_memories_profile", "player_memories",
        ["user_id", "runtime_mode"], unique=True,
        postgresql_where=sa.text("scope = 'PROFILE'"),
    )
    op.create_index(
        "uq_memories_session", "player_memories",
        ["user_id", "runtime_mode", "session_id"], unique=True,
        postgresql_where=sa.text("scope = 'SESSION'"),
    )

    op.create_table(
        "safety_audit_logs",
        _bigserial_pk(),
        sa.Column(
            "user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
        ),
        sa.Column(
            "session_id", sa.Uuid(),
            sa.ForeignKey("game_sessions.id", ondelete="RESTRICT"), nullable=True,
        ),
        sa.Column("direction", _e("safety_direction_enum"), nullable=False),
        sa.Column("stage", _e("safety_stage_enum"), nullable=False),
        sa.Column("content_masked", sa.Text(), nullable=False),
        sa.Column("content_hash", sa.CHAR(64), nullable=False),
        sa.Column("matched_rules", postgresql.JSONB(), nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("classifier_model", sa.String(64), nullable=True),
        sa.Column("action", _e("safety_action_enum"), nullable=False),
        sa.Column("final_text", sa.Text(), nullable=True),
        sa.Column(
            "llm_call_log_id", sa.BigInteger(),
            sa.ForeignKey("llm_call_logs.id", ondelete="RESTRICT"), nullable=True,
        ),
        sa.Column(
            "telegram_id", sa.BigInteger(),
            sa.ForeignKey("telegrams.id", ondelete="RESTRICT"), nullable=True,
        ),
        _created_at(),
    )
    op.create_index("ix_safety_logs_session", "safety_audit_logs", ["session_id"])
    op.create_index("ix_safety_logs_user_created", "safety_audit_logs", ["user_id", "created_at"])
    op.create_index("ix_safety_logs_action", "safety_audit_logs", ["action"])

    # ---------------------------------------------------------- append-only 触发器
    # 写错事件 = 追加补偿事件，不改历史（工程铁律 j）。
    # telegrams（is_read）与 intel_reports（verified/superseded_by/telegram_id）
    # 允许白名单列 UPDATE，不挂全表触发器，靠 ORM 更新纪律。
    op.execute(
        """
        CREATE OR REPLACE FUNCTION reject_mutation() RETURNS trigger AS $$
        BEGIN
            RAISE EXCEPTION '% is append-only', TG_TABLE_NAME;
        END;
        $$ LANGUAGE plpgsql;

        CREATE TRIGGER trg_game_events_append_only
          BEFORE UPDATE OR DELETE ON game_events
          FOR EACH ROW EXECUTE FUNCTION reject_mutation();
        """
    )


def downgrade() -> None:
    bind = op.get_bind()
    op.execute("DROP TRIGGER IF EXISTS trg_game_events_append_only ON game_events")
    op.execute("DROP FUNCTION IF EXISTS reject_mutation()")

    op.drop_constraint(
        "fk_intel_reports_telegram_id_telegrams", "intel_reports", type_="foreignkey"
    )
    for table in (
        "safety_audit_logs",
        "player_memories",
        "game_events",
        "replays",
        "units",
        "telegrams",
        "orders",
        "intel_reports",
        "council_meetings",
        "llm_call_logs",
        "game_state_snapshots",
        "game_sessions",
        "historical_claims",
        "scenario_units",
        "scenario_locations",
        "scenario_nodes",
        "scenarios",
        "commanders",
        "user_quotas",
        "user_settings",
        "guest_identities",
        "users",
    ):
        op.drop_table(table)

    checkfirst = not context.is_offline_mode()
    for name in reversed(list(_ENUMS)):
        postgresql.ENUM(name=name).drop(bind, checkfirst=checkfirst)
