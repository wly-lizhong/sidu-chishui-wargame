"""SQLAlchemy 模型全集（22 表，data-model §2）。

import 本包即注册全部表到 Base.metadata（alembic env 与测试 create_all 依赖此行为）。
"""
from app.db.base import Base
from app.models import enums
from app.models.claim import HistoricalClaim
from app.models.events import GameEvent
from app.models.logs import LlmCallLog, SafetyAuditLog
from app.models.memory import PlayerMemory
from app.models.scenario import Commander, Scenario, ScenarioLocation, ScenarioNode, ScenarioUnit
from app.models.session import (
    CouncilMeeting,
    GameSession,
    GameStateSnapshot,
    IntelReport,
    Order,
    Replay,
    Telegram,
    Unit,
)
from app.models.user import GuestIdentity, User, UserQuota, UserSettings

__all__ = [
    "Base",
    "enums",
    "User",
    "GuestIdentity",
    "UserSettings",
    "UserQuota",
    "Scenario",
    "ScenarioNode",
    "ScenarioLocation",
    "ScenarioUnit",
    "Commander",
    "HistoricalClaim",
    "GameSession",
    "GameStateSnapshot",
    "Unit",
    "IntelReport",
    "Order",
    "Telegram",
    "CouncilMeeting",
    "Replay",
    "GameEvent",
    "LlmCallLog",
    "SafetyAuditLog",
    "PlayerMemory",
]
