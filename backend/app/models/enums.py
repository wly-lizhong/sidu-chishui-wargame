"""全部 34 个 PG 枚举的 Python 侧定义（conventions §6/§6.1、data-model §3）。

铁律（data-model §1.3）：成员名 == 成员值 == PG 值，三者恒等且全大写。
event_type / intervention_key / reason_code 为高扩展字符串常量，不做 PG enum
（见 app/services/events/event_types.py）。
"""
from __future__ import annotations

import enum


class _StrEnum(str, enum.Enum):
    """name==value 恒等基类。"""

    def __str__(self) -> str:  # pragma: no cover
        return self.value


# ---------- conventions §6 / §3.1 既有 12 个 ----------

class SessionStatus(_StrEnum):
    CREATED = "CREATED"
    BRIEFING = "BRIEFING"
    ORDERING = "ORDERING"
    AI_CONSULTING = "AI_CONSULTING"
    RESOLVING = "RESOLVING"
    BATTLE_THEATER = "BATTLE_THEATER"
    WAITING_PLAYER = "WAITING_PLAYER"
    REVIEW = "REVIEW"
    FINISHED_VICTORY = "FINISHED_VICTORY"
    FINISHED_FAILURE = "FINISHED_FAILURE"
    PLAYER_RELIEVED = "PLAYER_RELIEVED"


class GameMode(_StrEnum):
    NOVICE = "NOVICE"
    STANDARD = "STANDARD"
    HISTORICAL = "HISTORICAL"
    RESEARCH = "RESEARCH"


class OrderAction(_StrEnum):
    MARCH = "MARCH"
    ATTACK = "ATTACK"
    DEFEND = "DEFEND"
    RECON = "RECON"
    WITHDRAW = "WITHDRAW"
    PREPARE_CROSSING = "PREPARE_CROSSING"
    RESERVE = "RESERVE"
    FEINT = "FEINT"
    REST = "REST"


class OrderPriority(_StrEnum):
    LOW = "LOW"
    NORMAL = "NORMAL"
    HIGH = "HIGH"
    URGENT = "URGENT"


class AgentIntent(_StrEnum):
    ACCEPT = "ACCEPT"
    ADVISE = "ADVISE"
    OBJECT = "OBJECT"
    REQUEST_INTEL = "REQUEST_INTEL"
    REQUEST_MEETING = "REQUEST_MEETING"
    SPLIT_ORDER = "SPLIT_ORDER"
    DELAY = "DELAY"
    REFUSE = "REFUSE"


class IntelSource(_StrEnum):
    RADIO_INTERCEPT = "RADIO_INTERCEPT"
    SCOUT = "SCOUT"
    PRISONER = "PRISONER"
    LOCAL_REPORT = "LOCAL_REPORT"
    FRONTLINE_CONTACT = "FRONTLINE_CONTACT"


class SafetyAction(_StrEnum):
    L1_REMIND = "L1_REMIND"
    L2_REWRITE = "L2_REWRITE"
    L3_FALLBACK = "L3_FALLBACK"
    L4_RELIEVE = "L4_RELIEVE"


class EndingType(_StrEnum):
    HISTORICAL = "HISTORICAL"
    EXCELLENT = "EXCELLENT"
    MASTERSTROKE = "MASTERSTROKE"
    PYRRHIC = "PYRRHIC"
    DEFEAT = "DEFEAT"
    RELIEVED = "RELIEVED"


class CounterfactualZone(_StrEnum):
    GREEN = "GREEN"
    YELLOW = "YELLOW"
    RED = "RED"


class Side(_StrEnum):
    RED = "RED"
    CHUAN = "CHUAN"
    QIAN = "QIAN"
    CENTRAL = "CENTRAL"
    NEUTRAL = "NEUTRAL"  # 预留，首版建类型即包含（data-model §3.1）


class Echelon(_StrEnum):
    HQ = "HQ"
    CORPS = "CORPS"
    DIVISION = "DIVISION"
    REGIMENT = "REGIMENT"
    GROUP = "GROUP"
    GARRISON = "GARRISON"
    REMNANT = "REMNANT"
    OFFMAP = "OFFMAP"
    COMMAND = "COMMAND"


class AgentMode(_StrEnum):
    LLM_REALTIME = "LLM_REALTIME"
    LLM_TEMPLATE = "LLM_TEMPLATE"
    SCRIPTED_PUBLIC = "SCRIPTED_PUBLIC"
    LLM_RESEARCH = "LLM_RESEARCH"
    RULE_CLOCK = "RULE_CLOCK"
    RULE_WEAK = "RULE_WEAK"
    EVENT_SOURCE = "EVENT_SOURCE"


# ---------- data-model §3.2 新增 22 个 ----------

class UserKind(_StrEnum):
    GUEST = "GUEST"
    REGISTERED = "REGISTERED"


class UserStatus(_StrEnum):
    ACTIVE = "ACTIVE"
    BANNED = "BANNED"
    DELETED = "DELETED"


class ScenarioStatus(_StrEnum):
    DRAFT = "DRAFT"
    ACTIVE = "ACTIVE"
    ARCHIVED = "ARCHIVED"


class LocationType(_StrEnum):
    TOWN = "TOWN"
    BATTLEFIELD = "BATTLEFIELD"
    HIGHGROUND = "HIGHGROUND"
    STRONGPOINT = "STRONGPOINT"
    PASS = "PASS"
    FERRY = "FERRY"
    CITY = "CITY"
    EXIT = "EXIT"


class UnitPosture(_StrEnum):
    """与 order_action_enum 同值域（独立类型防未来分叉，data-model §3.2）。"""

    MARCH = "MARCH"
    ATTACK = "ATTACK"
    DEFEND = "DEFEND"
    RECON = "RECON"
    WITHDRAW = "WITHDRAW"
    PREPARE_CROSSING = "PREPARE_CROSSING"
    RESERVE = "RESERVE"
    FEINT = "FEINT"
    REST = "REST"


class OrderSource(_StrEnum):
    NATURAL_LANGUAGE = "NATURAL_LANGUAGE"
    TELEGRAM_PANEL = "TELEGRAM_PANEL"
    MAP_ACTION = "MAP_ACTION"
    BUTTON = "BUTTON"
    COUNCIL_RESOLUTION = "COUNCIL_RESOLUTION"


class OrderStatus(_StrEnum):
    SUBMITTED = "SUBMITTED"
    PARSING = "PARSING"
    PARSED = "PARSED"
    ACCEPTED = "ACCEPTED"
    REJECTED = "REJECTED"
    DISPATCHED = "DISPATCHED"
    DELAYED = "DELAYED"
    EXECUTED = "EXECUTED"
    CANCELLED = "CANCELLED"


class TelegramKind(_StrEnum):
    COMMANDER_REPLY = "COMMANDER_REPLY"
    SYSTEM_BULLETIN = "SYSTEM_BULLETIN"
    INTEL_REPORT = "INTEL_REPORT"
    COUNCIL_STATEMENT = "COUNCIL_STATEMENT"
    NARRATOR = "NARRATOR"
    SAFETY_NOTICE = "SAFETY_NOTICE"
    ORDER_CONFIRM = "ORDER_CONFIRM"


class CouncilTopic(_StrEnum):
    NORTH_PLAN = "NORTH_PLAN"
    CONTINUE_ASSAULT = "CONTINUE_ASSAULT"
    WITHDRAW = "WITHDRAW"
    CROSS_WEST = "CROSS_WEST"
    REDEPLOY = "REDEPLOY"
    INTEL_REVIEW = "INTEL_REVIEW"
    OTHER = "OTHER"


class CouncilStatus(_StrEnum):
    CONVENED = "CONVENED"
    IN_PROGRESS = "IN_PROGRESS"
    RESOLVED = "RESOLVED"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"


class SnapshotKind(_StrEnum):
    TURN_START = "TURN_START"
    TURN_END = "TURN_END"
    COUNCIL_LOCK = "COUNCIL_LOCK"
    MANUAL = "MANUAL"
    FINAL = "FINAL"


class EventActor(_StrEnum):
    PLAYER = "PLAYER"
    RULE_ENGINE = "RULE_ENGINE"
    AGENT = "AGENT"
    SYSTEM = "SYSTEM"
    SAFETY = "SAFETY"


class EventVisibility(_StrEnum):
    PLAYER = "PLAYER"
    REVIEW = "REVIEW"
    SERVER = "SERVER"


class Weather(_StrEnum):
    CLEAR = "CLEAR"
    LIGHT_RAIN = "LIGHT_RAIN"
    RAIN = "RAIN"
    FOG = "FOG"


class MemoryScope(_StrEnum):
    SESSION = "SESSION"
    COMMANDER = "COMMANDER"
    PROFILE = "PROFILE"


class MemoryMode(_StrEnum):
    PUBLIC = "PUBLIC"
    RESEARCH = "RESEARCH"


class ClaimCategory(_StrEnum):
    EVENT = "EVENT"
    DATE = "DATE"
    LOCATION = "LOCATION"
    PERSON = "PERSON"
    STRENGTH = "STRENGTH"
    CASUALTY = "CASUALTY"
    QUOTE = "QUOTE"
    ARTIFACT = "ARTIFACT"


class ClaimStatus(_StrEnum):
    DRAFT = "DRAFT"
    REVIEWED = "REVIEWED"
    FROZEN = "FROZEN"


class SourceLevel(_StrEnum):
    A = "A"
    B = "B"
    C = "C"


class SafetyDirection(_StrEnum):
    INPUT = "INPUT"
    OUTPUT = "OUTPUT"


class SafetyStage(_StrEnum):
    INPUT_CLASSIFY = "INPUT_CLASSIFY"
    OUTPUT_REVIEW = "OUTPUT_REVIEW"
    POST_AUDIT = "POST_AUDIT"


class LlmCallStatus(_StrEnum):
    OK = "OK"
    TIMEOUT = "TIMEOUT"
    HTTP_ERROR = "HTTP_ERROR"
    SCHEMA_FAIL = "SCHEMA_FAIL"
    SAFETY_BLOCKED = "SAFETY_BLOCKED"
    CANCELLED = "CANCELLED"


# PG 枚举类型名 → Python 枚举（alembic 0001 迁移与交叉校验共用）
PG_ENUMS: dict[str, type[enum.Enum]] = {
    "session_status_enum": SessionStatus,
    "game_mode_enum": GameMode,
    "order_action_enum": OrderAction,
    "order_priority_enum": OrderPriority,
    "agent_intent_enum": AgentIntent,
    "intel_source_enum": IntelSource,
    "safety_action_enum": SafetyAction,
    "ending_type_enum": EndingType,
    "counterfactual_zone_enum": CounterfactualZone,
    "side_enum": Side,
    "echelon_enum": Echelon,
    "agent_mode_enum": AgentMode,
    "user_kind_enum": UserKind,
    "user_status_enum": UserStatus,
    "scenario_status_enum": ScenarioStatus,
    "location_type_enum": LocationType,
    "unit_posture_enum": UnitPosture,
    "order_source_enum": OrderSource,
    "order_status_enum": OrderStatus,
    "telegram_kind_enum": TelegramKind,
    "council_topic_enum": CouncilTopic,
    "council_status_enum": CouncilStatus,
    "snapshot_kind_enum": SnapshotKind,
    "event_actor_enum": EventActor,
    "event_visibility_enum": EventVisibility,
    "weather_enum": Weather,
    "memory_scope_enum": MemoryScope,
    "memory_mode_enum": MemoryMode,
    "claim_category_enum": ClaimCategory,
    "claim_status_enum": ClaimStatus,
    "source_level_enum": SourceLevel,
    "safety_direction_enum": SafetyDirection,
    "safety_stage_enum": SafetyStage,
    "llm_call_status_enum": LlmCallStatus,
}
