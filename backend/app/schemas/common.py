"""认证/用户/剧本/战局元信息/事件/电文 的请求与响应模型（api-contract §2.1/§2.2/§2.3）。

响应模型同样 extra="forbid"；内部审计字段（rng_seed、last_event_seq 分配器、
llm_call_log_id、parse_llm_call_id、scenarios.config …）不存在于任何响应模型。
"""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

_FORBID = ConfigDict(extra="forbid")


# ---------------------------------------------------------------- auth / me

class GuestAuthIn(BaseModel):
    model_config = _FORBID

    device_fingerprint: str = Field(min_length=16, max_length=128)
    user_agent_summary: str | None = Field(default=None, max_length=200)


class UserOut(BaseModel):
    model_config = _FORBID

    id: uuid.UUID
    kind: str
    display_name: str
    created_at: datetime


class GuestAuthOut(BaseModel):
    model_config = _FORBID

    token: str
    token_type: Literal["Bearer"] = "Bearer"
    expires_at: datetime | None = None
    user: UserOut


class SettingsOut(BaseModel):
    model_config = _FORBID

    research_mode: bool
    long_term_memory: bool
    content_safety_level: int
    theater_speed: str
    model_quality: str
    ui_prefs: dict[str, Any]


class QuotasOut(BaseModel):
    model_config = _FORBID

    daily_sessions_limit: int | None
    daily_sessions_used: int
    resets_at: datetime


class MeOut(BaseModel):
    model_config = _FORBID

    user: UserOut
    settings: SettingsOut
    quotas: QuotasOut


# ---------------------------------------------------------------- scenarios

class ScenarioListItem(BaseModel):
    model_config = _FORBID

    id: uuid.UUID
    code: str
    version: str
    title: str
    subtitle: str | None = None
    start_date: str
    end_date: str
    total_turns: int


class ScenarioListOut(BaseModel):
    model_config = _FORBID

    items: list[ScenarioListItem]


class ScenarioDetail(ScenarioListItem):
    model_config = _FORBID

    briefing_md: str


class ScenarioNodeBrief(BaseModel):
    """仅 4 字段（scripted_events/transition_rules/objectives 防剧透不出网）。"""

    model_config = _FORBID

    turn: int
    node_key: str
    title: str
    battle_date_label: str


class ScenarioLocationBrief(BaseModel):
    """沙盘打点用（terrain/adjacency/ferry_props 不出网）。"""

    model_config = _FORBID

    location_key: str
    name_1935: str
    name_modern: str | None = None
    x: int
    y: int
    location_type: str


class ScenarioDetailOut(BaseModel):
    model_config = _FORBID

    scenario: ScenarioDetail
    nodes: list[ScenarioNodeBrief]
    locations: list[ScenarioLocationBrief]


# ---------------------------------------------------------------- sessions

class SessionCreateIn(BaseModel):
    model_config = _FORBID

    scenario_code: str
    scenario_version: str | None = None
    mode: Literal["NOVICE", "STANDARD", "HISTORICAL", "RESEARCH"] = "STANDARD"


class SessionScenarioRef(BaseModel):
    model_config = _FORBID

    id: uuid.UUID
    code: str
    version: str
    title: str


class SessionOut(BaseModel):
    """api-contract §1.9 SessionOut（rng_seed/llm_budget 明细/last_event_seq 分配器不出网）。"""

    model_config = _FORBID

    id: uuid.UUID
    scenario: SessionScenarioRef
    mode: str
    status: str
    current_turn: int
    current_node_key: str
    paused: bool = False
    ending_type: str | None = None
    counterfactual_zone: str | None = None
    score: dict[str, Any] | None = None
    latest_event_seq: int
    llm_degraded: bool = False
    started_at: datetime | None = None
    finished_at: datetime | None = None
    created_at: datetime


class SessionEnvelope(BaseModel):
    model_config = _FORBID

    session: SessionOut


# ---------------------------------------------------------------- events

class EventOut(BaseModel):
    """api-contract §1.9 EventOut（id(BIGSERIAL) 不出网，业务序号是 seq）。"""

    model_config = _FORBID

    seq: int
    turn: int
    event_type: str
    actor: str
    visibility: Literal["PLAYER", "REVIEW"]
    payload: dict[str, Any]
    caused_by_seq: int | None = None
    created_at: datetime


class EventPageOut(BaseModel):
    model_config = _FORBID

    items: list[EventOut]
    latest_seq: int
    has_more: bool


# ---------------------------------------------------------------- telegrams

class TelegramOut(BaseModel):
    """api-contract §1.9 TelegramOut（llm_call_log_id 内部审计字段不出网）。"""

    model_config = _FORBID

    id: int
    turn: int
    kind: str
    sender_commander_key: str | None = None
    sender_label: str
    body_md: str
    payload: dict[str, Any]
    tone: Literal["CALM", "GRAVE", "INTENSE"] = "CALM"
    historical_note: str
    claim_refs: list[str]
    order_id: uuid.UUID | None = None
    intel_report_id: uuid.UUID | None = None
    council_meeting_id: uuid.UUID | None = None
    is_read: bool
    created_at: datetime


class TelegramPageOut(BaseModel):
    model_config = _FORBID

    items: list[TelegramOut]
    latest_id: int
    has_more: bool


# ---------------------------------------------------------------- orders

_ACTIONS = Literal[
    "MARCH", "ATTACK", "DEFEND", "RECON", "WITHDRAW",
    "PREPARE_CROSSING", "RESERVE", "FEINT", "REST",
]
_PRIORITIES = Literal["LOW", "NORMAL", "HIGH", "URGENT"]


class OrderItemIn(BaseModel):
    model_config = _FORBID

    target_unit: str = Field(pattern=r"^[a-z0-9_]+$")
    action: _ACTIONS
    location: str | None = Field(default=None, pattern=r"^[a-z0-9_]+$")
    priority: _PRIORITIES | None = None
    constraints: list[str] | None = Field(default=None, max_length=5)


class OrderCreateIn(BaseModel):
    model_config = _FORBID

    source: Literal["NATURAL_LANGUAGE", "TELEGRAM_PANEL", "MAP_ACTION", "BUTTON"]
    raw_text: str | None = Field(default=None, min_length=2, max_length=500)
    map_refs: list[str] | None = Field(default=None, max_length=10)
    items: list[OrderItemIn] | None = Field(default=None, min_length=1, max_length=6)
    priority: _PRIORITIES = "NORMAL"


class OrderOut(BaseModel):
    """api-contract §1.9 OrderOut（parse_llm_call_id 不出网）。"""

    model_config = _FORBID

    id: uuid.UUID
    turn: int
    source: str
    raw_text: str | None = None
    map_refs: list[str]
    player_intent: dict[str, Any] | None = None
    items: list[dict[str, Any]]
    status: str
    priority: str
    capacity_cost: int | None = None
    council_meeting_id: uuid.UUID | None = None
    reject_reason: str | None = None
    created_at: datetime
    updated_at: datetime


class CapacityBlock(BaseModel):
    model_config = _FORBID

    cost: int
    used: int
    capacity: int
    overloaded: bool


class SafetyBlockOut(BaseModel):
    model_config = _FORBID

    action: str
    notice: str
    rewritten_text: str | None = None


class OrderSubmitOut(BaseModel):
    model_config = _FORBID

    order: OrderOut
    capacity: CapacityBlock | None = None
    safety: SafetyBlockOut | None = None


class OrderListOut(BaseModel):
    model_config = _FORBID

    items: list[OrderOut]


# ---------------------------------------------------------------- advance

class AdvanceIn(BaseModel):
    model_config = _FORBID

    expected_turn: int | None = None
    expected_status: str | None = None


class AdvanceOut(BaseModel):
    model_config = _FORBID

    from_status: str
    to_status: str
    phase: Literal["START_TURN", "SHOW_BRIEFING", "RESOLVE_TURN"]
    turn: int
    task_dispatched: bool
    replayed: bool | None = None


# ---------------------------------------------------------------- interventions

class InterventionIn(BaseModel):
    model_config = _FORBID

    intervention_key: str
    params: dict[str, Any] | None = None


class InterventionOut(BaseModel):
    model_config = _FORBID

    event_seq: int
    intervention_key: str
    accepted: bool
    effects_summary: str
    replayed: bool | None = None


# ---------------------------------------------------------------- council

class CouncilIn(BaseModel):
    model_config = _FORBID

    topic: Literal[
        "NORTH_PLAN", "CONTINUE_ASSAULT", "WITHDRAW", "CROSS_WEST",
        "REDEPLOY", "INTEL_REVIEW", "OTHER",
    ]
    topic_detail: str | None = Field(default=None, max_length=200)
    attendee_keys: list[str] | None = Field(default=None, min_length=2, max_length=8)


class CouncilOut(BaseModel):
    model_config = _FORBID

    id: uuid.UUID
    turn: int
    topic: str
    topic_detail: str | None = None
    status: str
    attendee_keys: list[str]
    staff_summary_md: str | None = None
    synthesis: dict[str, Any]
    resolution: dict[str, Any] | None = None
    capacity_cost: int
    fallback_applied: bool
    convened_at: datetime
    resolved_at: datetime | None = None


class CouncilEnvelope(BaseModel):
    model_config = _FORBID

    council: CouncilOut


class CouncilResolveIn(BaseModel):
    model_config = _FORBID

    chosen_option_id: str | None = None
    decree_text: str | None = Field(default=None, max_length=300)
    dismiss: bool = False


class CouncilResolveOut(BaseModel):
    model_config = _FORBID

    council: CouncilOut
    order: OrderOut | None = None


# ---------------------------------------------------------------- intel verify

class IntelVerifyIn(BaseModel):
    model_config = _FORBID

    method: Literal["SCOUT", "PRISONER", "RADIO_INTERCEPT"]


class IntelVerifyOut(BaseModel):
    model_config = _FORBID

    intel_report_id: uuid.UUID
    method: str
    capacity_cost: int
    result_expected_turn: int


# ---------------------------------------------------------------- replay / AAR

class ReplayPublishIn(BaseModel):
    model_config = _FORBID

    publish: bool = True
    title: str | None = Field(default=None, max_length=64)


class ReplayPublishOut(BaseModel):
    model_config = _FORBID

    share_code: str
    share_url: str
    is_public: bool
    published_at: datetime | None = None


class ShareBlock(BaseModel):
    model_config = _FORBID

    is_public: bool
    share_code: str | None = None


class AfterActionReportOut(BaseModel):
    model_config = _FORBID

    session_id: uuid.UUID
    ending_type: str
    counterfactual_zone: str
    score: dict[str, Any]
    report: dict[str, Any]
    timeline: list[dict[str, Any]]
    share: ShareBlock


class PublicReplayOut(BaseModel):
    model_config = _FORBID

    share_code: str
    title: str
    summary_md: str
    ending_type: str
    counterfactual_zone: str
    score: dict[str, Any] | None = None
    report: dict[str, Any]
    timeline: list[dict[str, Any]]
    view_count: int
    published_at: datetime | None = None


# ---------------------------------------------------------------- telegrams read

class TelegramsReadIn(BaseModel):
    model_config = _FORBID

    telegram_ids: list[int] | None = Field(default=None, min_length=1, max_length=200)
    up_to_id: int | None = None


class TelegramsReadOut(BaseModel):
    model_config = _FORBID

    updated: int


# ---------------------------------------------------------------- health

class HealthOut(BaseModel):
    model_config = _FORBID

    status: str
    db: bool
    redis: bool
