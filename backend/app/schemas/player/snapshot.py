"""PlayerSnapshotOut 与 player_view 白名单模型（data-model §5.1 逐字段）。

任何未声明字段（含 engine 分支泄漏）→ pydantic ValidationError，出不了网。
"""
from __future__ import annotations

import uuid
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict

_FORBID = ConfigDict(extra="forbid")

Sides = Literal["RED", "CHUAN", "QIAN", "CENTRAL", "NEUTRAL"]
Postures = Literal[
    "MARCH", "ATTACK", "DEFEND", "RECON", "WITHDRAW",
    "PREPARE_CROSSING", "RESERVE", "FEINT", "REST",
]


class MarchState(BaseModel):
    model_config = _FORBID

    path: list[str]
    leg_index: int
    leg_progress: float
    speed_kmh: float | None = None
    eta_hours: float | None = None
    night: bool | None = None
    forced: bool | None = None


class PlayerUnit(BaseModel):
    """仅 side=RED 的己方单位（己方全透明）。敌军单位不出现在本模型。"""

    model_config = _FORBID

    unit_key: str
    name: str | None = None
    side: Sides
    echelon: str
    commander_key: str | None = None
    posture: Postures
    location_key: str | None = None
    march: MarchState | None = None
    troop_initial: int
    troop_current: int
    ammo: int
    food: int
    fatigue: int
    morale: int
    wounded: int
    engaged: bool = False
    destroyed: bool = False
    crossed_river: bool = False
    is_offmap: bool = False


class EnemyEstimate(BaseModel):
    """由 intel_reports 聚合出的敌情推测——玩家看到的唯一敌军数据（显示值）。"""

    model_config = _FORBID

    subject_unit_key: str
    scale_text: str
    troop_low: int | None = None
    troop_high: int | None = None
    last_known_location_key: str | None = None
    direction: str | None = None
    confidence: int
    based_on_report_ids: list[str]


class IntelReportBrief(BaseModel):
    model_config = _FORBID

    intel_report_id: str
    turn: int
    source: str
    headline: str
    confidence: int
    verified: bool


class SignalCapacity(BaseModel):
    model_config = _FORBID

    turn_capacity: int
    used: int
    overloaded: bool
    delay_chance: float | None = None


class CrossingSite(BaseModel):
    model_config = _FORBID

    location_key: str
    boats: int
    boat_capacity_per_hour: int | None = None
    bridge_status: Literal["NONE", "BUILDING", "READY", "DESTROYED"]
    bridge_progress_hours: float | None = None
    bridge_capacity_per_hour: int | None = None
    blocked_by_enemy: bool | None = None


class CrossingAssets(BaseModel):
    model_config = _FORBID

    sites: list[CrossingSite]


class PendingOrderItem(BaseModel):
    model_config = _FORBID

    item_id: str
    target_unit: str
    action: Postures
    location: str | None = None
    priority: str | None = None
    constraints: list[str] | None = None
    assigned_commander: str | None = None


class PendingOrder(BaseModel):
    model_config = _FORBID

    order_id: str
    status: str
    items: list[PendingOrderItem]
    capacity_cost: int | None = None
    effective_turn: int | None = None
    suborders: list[PendingOrderItem] | None = None


class CouncilView(BaseModel):
    model_config = _FORBID

    active: bool
    council_meeting_id: str | None = None
    topic: str | None = None
    status: str | None = None
    statements_count: int | None = None
    options: list[dict[str, Any]] | None = None


class Objective(BaseModel):
    model_config = _FORBID

    key: str | None = None
    text: str | None = None
    done: bool = False
    weight: float | None = None


class PlayerView(BaseModel):
    """data-model §5.1 player_view 分支，一字不差。"""

    model_config = _FORBID

    units: list[PlayerUnit]
    enemy_estimates: list[EnemyEstimate]
    intel_reports: list[IntelReportBrief]
    hq_threat: int
    signal_capacity: SignalCapacity
    crossing_assets: CrossingAssets
    pending_orders: list[PendingOrder]
    council: CouncilView
    objectives: list[Objective]
    available_interventions: list[str] = []
    recent_telegram_ids: list[int] = []


class SnapshotBasis(BaseModel):
    model_config = _FORBID

    snapshot_id: uuid.UUID
    event_seq: int


class PlayerSnapshotOut(BaseModel):
    """GET /api/sessions/{id}/snapshot 响应（api-contract §1.9 PlayerSnapshotOut）。"""

    model_config = _FORBID

    session_id: uuid.UUID
    turn: int
    node_key: str
    session_status: str
    weather: str
    game_time: str | None = None
    basis: SnapshotBasis
    latest_event_seq: int
    player_view: PlayerView
