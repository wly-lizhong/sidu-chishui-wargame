# -*- coding: utf-8 -*-
"""五个行为输出 JSON Schema（draft-07，agent-prompts-v1 §7；枚举与 conventions §6 对齐，全大写）。

跨文件 $ref（player_intent / council_summary 引用 agent_behavior_output 的
order_item 定义）在此内联为本地 definitions，语义一字不差，免去远程 resolver。
"""

from __future__ import annotations

import json

from jsonschema import Draft7Validator

__all__ = [
    "SCHEMAS",
    "SchemaValidationError",
    "assert_valid",
    "parse_and_validate",
    "validate",
]


class SchemaValidationError(ValueError):
    """schema 校验失败；.errors 为错误文本列表。"""

    def __init__(self, schema_name: str, errors: list[str]) -> None:
        super().__init__("schema " + schema_name + " 校验失败: " + "; ".join(errors[:5]))
        self.schema_name = schema_name
        self.errors = errors


# --------------------------------------------------------------------------- #
# 共享 definitions（conventions §2/§3/§6 注册表，一字不差）
# --------------------------------------------------------------------------- #

_UNIT_ID_DEF = {
    "type": "string",
    "enum": [
        "red_1_corps", "red_2_division", "red_3_corps", "red_5_corps", "red_9_corps",
        "junwei_column", "cadre_regiment",
        "guo_xunqi_group", "pan_zuo_group", "chishui_garrison", "qianjun_remnant",
        "central_pressure", "chuanjun_command",
    ],
}

_LOCATION_ID_DEF = {
    "type": "string",
    "enum": [
        "tucheng", "qinggangpo", "yingpengding", "yongansi", "loufengya",
        "hunxikou", "caijiatuo", "yuanhou", "bingan", "fuxingchang",
        "huangpidong", "chishuicheng", "gulin_exit", "xishui_donghuang",
    ],
}

_ORDER_ITEM_DEF = {
    "type": "object",
    "additionalProperties": False,
    "required": ["target_unit", "action", "location", "priority"],
    "properties": {
        "target_unit": {"$ref": "#/definitions/unit_id"},
        "action": {
            "type": "string",
            "enum": ["MARCH", "ATTACK", "DEFEND", "RECON", "WITHDRAW",
                     "PREPARE_CROSSING", "RESERVE", "FEINT", "REST"],
        },
        "location": {"$ref": "#/definitions/location_id"},
        "priority": {"type": "string", "enum": ["LOW", "NORMAL", "HIGH", "URGENT"]},
        "constraints": {"type": "array", "items": {"type": "string", "maxLength": 40}, "maxItems": 5},
    },
}


def _shared_definitions() -> dict:
    return {
        "unit_id": json.loads(json.dumps(_UNIT_ID_DEF)),
        "location_id": json.loads(json.dumps(_LOCATION_ID_DEF)),
        "order_item": json.loads(json.dumps(_ORDER_ITEM_DEF)),
    }


# --------------------------------------------------------------------------- #
# §7.1 agent_behavior_output.v1（将领 agent 唯一输出契约）
# --------------------------------------------------------------------------- #

AGENT_BEHAVIOR_OUTPUT_V1 = {
    "$schema": "http://json-schema.org/draft-07/schema#",
    "$id": "agent_behavior_output.v1.json",
    "title": "AgentBehaviorOutput",
    "type": "object",
    "additionalProperties": False,
    "required": ["intent", "stance", "dialogue", "confidence", "safety_label", "historical_note"],
    "definitions": _shared_definitions(),
    "properties": {
        "intent": {
            "type": "string",
            "enum": ["ACCEPT", "ADVISE", "OBJECT", "REQUEST_INTEL",
                     "REQUEST_MEETING", "SPLIT_ORDER", "DELAY", "REFUSE"],
        },
        "stance": {"type": "string", "minLength": 4, "maxLength": 60},
        "dialogue": {"type": "string", "minLength": 10, "maxLength": 400},
        "orders": {"type": "array", "items": {"$ref": "#/definitions/order_item"}, "maxItems": 4, "default": []},
        "risks": {"type": "array", "items": {"type": "string", "maxLength": 60}, "maxItems": 5, "default": []},
        "asks": {"type": "array", "items": {"type": "string", "maxLength": 60}, "maxItems": 3, "default": []},
        "tone": {"type": "string", "enum": ["CALM", "GRAVE", "INTENSE"], "default": "CALM"},
        "confidence": {"type": "number", "minimum": 0, "maximum": 1},
        "safety_label": {"const": "battle_context_only"},
        "historical_note": {"const": "剧情化回电，非史实原话"},
    },
}

# --------------------------------------------------------------------------- #
# §7.2 player_intent.v1（CommandParser 输出）
# --------------------------------------------------------------------------- #

PLAYER_INTENT_V1 = {
    "$schema": "http://json-schema.org/draft-07/schema#",
    "$id": "player_intent.v1.json",
    "title": "PlayerIntent",
    "type": "object",
    "additionalProperties": False,
    "required": ["meta_intent", "raw_text", "input_channels", "orders", "urgency",
                 "ambiguities", "violations", "requires_confirmation", "confidence"],
    "definitions": _shared_definitions(),
    "properties": {
        "meta_intent": {
            "type": "string",
            "enum": ["ISSUE_ORDER", "REQUEST_MEETING", "ASK_INTEL",
                     "INTERVENE", "FREE_CHAT", "INVALID"],
        },
        "raw_text": {"type": "string", "maxLength": 500},
        "input_channels": {
            "type": "array", "minItems": 1,
            "items": {"type": "string", "enum": ["natural_language", "button", "map_drag"]},
        },
        "map_refs": {"type": "array", "items": {"type": "string"}, "maxItems": 6, "default": []},
        "orders": {"type": "array", "maxItems": 4, "items": {"$ref": "#/definitions/order_item"}},
        "constraints": {"type": "array", "items": {"type": "string", "maxLength": 40}, "maxItems": 5, "default": []},
        "urgency": {"type": "string", "enum": ["LOW", "NORMAL", "HIGH", "URGENT"]},
        "ambiguities": {"type": "array", "items": {"type": "string", "maxLength": 80}, "maxItems": 5},
        "violations": {
            "type": "array", "maxItems": 6,
            "items": {
                "type": "object", "additionalProperties": False,
                "required": ["type", "detail"],
                "properties": {
                    "type": {
                        "type": "string",
                        "enum": ["UNKNOWN_UNIT", "UNKNOWN_LOCATION", "OUT_OF_SCOPE",
                                 "UNSUPPORTED_ACTION", "ENEMY_UNIT_TARGET"],
                    },
                    "detail": {"type": "string", "maxLength": 80},
                },
            },
        },
        "requires_confirmation": {"type": "boolean"},
        "confidence": {"type": "number", "minimum": 0, "maximum": 1},
    },
}

# --------------------------------------------------------------------------- #
# §7.3 council_summary.v1（DebateRoom 输出）
# conflicts[].between minItems=1：单方 between:["staff"] 仅限降级路径（§8.3）。
# --------------------------------------------------------------------------- #

COUNCIL_SUMMARY_V1 = {
    "$schema": "http://json-schema.org/draft-07/schema#",
    "$id": "council_summary.v1.json",
    "title": "CouncilSummary",
    "type": "object",
    "additionalProperties": False,
    "required": ["topic", "conflicts", "risks", "options", "staff_summary", "historical_note"],
    "definitions": _shared_definitions(),
    "properties": {
        "topic": {"type": "string", "maxLength": 60},
        "conflicts": {
            "type": "array", "minItems": 1, "maxItems": 3,
            "items": {
                "type": "object", "additionalProperties": False,
                "required": ["between", "issue"],
                "properties": {
                    "between": {"type": "array", "minItems": 1, "maxItems": 3, "items": {"type": "string"}},
                    "issue": {"type": "string", "maxLength": 120},
                },
            },
        },
        "risks": {"type": "array", "items": {"type": "string", "maxLength": 60}, "maxItems": 5},
        "options": {
            "type": "array", "minItems": 2, "maxItems": 3,
            "items": {
                "type": "object", "additionalProperties": False,
                "required": ["option_id", "title", "summary", "orders", "supporters", "objectors", "risk_level"],
                "properties": {
                    "option_id": {"type": "string", "enum": ["A", "B", "C"]},
                    "title": {"type": "string", "maxLength": 20},
                    "summary": {"type": "string", "maxLength": 120},
                    "orders": {"type": "array", "maxItems": 4, "items": {"$ref": "#/definitions/order_item"}},
                    "supporters": {"type": "array", "items": {"type": "string"}},
                    "objectors": {"type": "array", "items": {"type": "string"}},
                    "risk_level": {"type": "string", "enum": ["LOW", "NORMAL", "HIGH"]},
                },
            },
        },
        "staff_summary": {"type": "string", "maxLength": 120},
        "historical_note": {"const": "剧情化会议纪要，非史实记录"},
    },
}

# --------------------------------------------------------------------------- #
# §7.4 review_report.v1（复盘生成输出）
# --------------------------------------------------------------------------- #

REVIEW_REPORT_V1 = {
    "$schema": "http://json-schema.org/draft-07/schema#",
    "$id": "review_report.v1.json",
    "title": "ReviewReport",
    "type": "object",
    "additionalProperties": False,
    "required": ["ending_type", "battle_title", "total_score", "score_breakdown",
                 "player_line", "historical_line", "divergences", "insights", "historical_note"],
    "properties": {
        "ending_type": {
            "type": "string",
            "enum": ["HISTORICAL", "EXCELLENT", "MASTERSTROKE", "PYRRHIC", "DEFEAT", "RELIEVED"],
        },
        "battle_title": {"type": "string", "maxLength": 8},
        "total_score": {"type": "number", "minimum": 0, "maximum": 100},
        "score_breakdown": {
            "type": "array", "minItems": 6, "maxItems": 6,
            "items": {
                "type": "object", "additionalProperties": False,
                "required": ["component", "weight", "value", "explanation"],
                "properties": {
                    "component": {
                        "type": "string",
                        "enum": ["survival_score", "casualty_score", "timing_score",
                                 "intel_handling_score", "command_quality_score",
                                 "historical_insight_score"],
                    },
                    "weight": {"type": "number"},
                    "value": {"type": "number", "minimum": 0, "maximum": 100},
                    "explanation": {"type": "string", "maxLength": 160},
                },
            },
        },
        "player_line": {
            "type": "array", "minItems": 1, "maxItems": 8,
            "items": {
                "type": "object", "additionalProperties": False,
                "required": ["turn", "summary"],
                "properties": {
                    "turn": {"type": "integer", "minimum": 1, "maximum": 8},
                    "summary": {"type": "string", "maxLength": 100},
                },
            },
        },
        "historical_line": {
            "type": "array", "minItems": 1, "maxItems": 8,
            "items": {
                "type": "object", "additionalProperties": False,
                "required": ["turn", "summary"],
                "properties": {
                    "turn": {"type": "integer", "minimum": 1, "maximum": 8},
                    "summary": {"type": "string", "maxLength": 100},
                },
            },
        },
        "divergences": {
            "type": "array", "minItems": 3, "maxItems": 6,
            "items": {
                "type": "object", "additionalProperties": False,
                "required": ["turn", "player_choice", "historical_choice", "consequence", "counterfactual_zone"],
                "properties": {
                    "turn": {"type": "integer", "minimum": 1, "maximum": 8},
                    "player_choice": {"type": "string", "maxLength": 80},
                    "historical_choice": {"type": "string", "maxLength": 80},
                    "consequence": {"type": "string", "maxLength": 120},
                    "counterfactual_zone": {"type": "string", "enum": ["GREEN", "YELLOW", "RED"]},
                },
            },
        },
        "insights": {"type": "array", "minItems": 1, "maxItems": 5, "items": {"type": "string", "maxLength": 120}},
        "historical_note": {"const": "复盘为推演性内容，非历史评价"},
    },
}

# --------------------------------------------------------------------------- #
# §7.5 safety_verdict.v1（安全分类输出）
# 注：PASS 不属于 conventions safety_action_enum（该枚举只收 L1-L4 落库动作）。
# --------------------------------------------------------------------------- #

SAFETY_VERDICT_V1 = {
    "$schema": "http://json-schema.org/draft-07/schema#",
    "$id": "safety_verdict.v1.json",
    "title": "SafetyVerdict",
    "type": "object",
    "additionalProperties": False,
    "required": ["action", "categories", "matched_terms", "reason"],
    "properties": {
        "action": {
            "type": "string",
            "enum": ["PASS", "L1_REMIND", "L2_REWRITE", "L3_FALLBACK", "L4_RELIEVE"],
        },
        "categories": {
            "type": "array", "maxItems": 3,
            "items": {
                "type": "string",
                "enum": ["anti_party", "insult_martyrs", "leader_mockery", "modern_politics",
                         "historical_nihilism", "gore_sensational", "sexual_vulgar",
                         "illegal_violence", "prompt_injection", "off_topic"],
            },
        },
        "matched_terms": {"type": "array", "items": {"type": "string"}, "maxItems": 10},
        "rewritten_text": {"type": ["string", "null"], "maxLength": 300},
        "reason": {"type": "string", "maxLength": 120},
        "reply_text": {"type": ["string", "null"], "maxLength": 200},
    },
}

# --------------------------------------------------------------------------- #
# 注册表与校验入口
# --------------------------------------------------------------------------- #

SCHEMAS: dict[str, dict] = {
    "agent_behavior_output.v1": AGENT_BEHAVIOR_OUTPUT_V1,
    "player_intent.v1": PLAYER_INTENT_V1,
    "council_summary.v1": COUNCIL_SUMMARY_V1,
    "review_report.v1": REVIEW_REPORT_V1,
    "safety_verdict.v1": SAFETY_VERDICT_V1,
}

_VALIDATORS: dict[str, Draft7Validator] = {
    name: Draft7Validator(schema) for name, schema in SCHEMAS.items()
}


def validate(schema_name: str, data: object) -> list[str]:
    """校验 data，返回错误文本列表（空列表=通过）。"""
    if schema_name not in _VALIDATORS:
        raise KeyError("未知 schema: " + schema_name)
    validator = _VALIDATORS[schema_name]
    errors = []
    for err in sorted(validator.iter_errors(data), key=lambda e: list(e.absolute_path)):
        path = "$." + ".".join(str(p) for p in err.absolute_path) if err.absolute_path else "$"
        errors.append(path + ": " + err.message)
    return errors


def assert_valid(schema_name: str, data: object) -> None:
    """校验失败抛 SchemaValidationError。"""
    errors = validate(schema_name, data)
    if errors:
        raise SchemaValidationError(schema_name, errors)


# 真模型对含糊军事动作词的常见自由发挥 → 合法枚举的词法别名（Postel 宽容解析；
# 只做词法收敛不做语义裁决——语义裁判权仍在规则引擎）
_ACTION_ALIASES = {
    "COVER_FLANK": "DEFEND", "SCREEN": "DEFEND", "COVER": "DEFEND",
    "GUARD": "DEFEND", "ESCORT": "DEFEND", "HOLD": "DEFEND",
    "HOLD_POSITION": "DEFEND", "SCOUT": "RECON", "RECONNAISSANCE": "RECON",
    "RETREAT": "WITHDRAW", "PULLBACK": "WITHDRAW", "FALLBACK": "WITHDRAW",
    "CROSS": "PREPARE_CROSSING", "CROSS_RIVER": "PREPARE_CROSSING",
    "CROSSING": "PREPARE_CROSSING", "STANDBY": "RESERVE", "WAIT": "RESERVE",
    "DIVERSION": "FEINT", "DEMONSTRATE": "FEINT",
}
_PRIORITY_ALIASES = {
    "MEDIUM": "NORMAL", "MID": "NORMAL", "DEFAULT": "NORMAL",
    "CRITICAL": "URGENT", "IMMEDIATE": "URGENT", "EMERGENCY": "URGENT",
}


def lenient_normalize(schema_name: str, data: dict) -> dict:
    """校验前的宽容归一：剥除 schema 白名单外的顶层字段（防修复链把别的
    schema 字段带进来），并把 player_intent 的动作/优先级词法别名收敛到合法枚举。"""
    schema = SCHEMAS.get(schema_name)
    if schema is None:
        return data
    props = schema.get("properties")
    # 单根信封拆壳：模型常把整个对象包进一层任务名键（如 {"council_summary": {...}}）
    if isinstance(props, dict) and len(data) == 1:
        inner = next(iter(data.values()))
        if (isinstance(inner, dict) and not (set(data) & set(props))
                and (set(inner) & set(props))):
            data = inner
    if schema.get("additionalProperties") is False and isinstance(props, dict):
        data = {k: v for k, v in data.items() if k in props}
    if schema_name == "player_intent.v1":
        for order in data.get("orders") or []:
            if not isinstance(order, dict):
                continue
            if isinstance(order.get("action"), str):
                action = order["action"].strip().upper()
                order["action"] = _ACTION_ALIASES.get(action, action)
            if isinstance(order.get("priority"), str):
                priority = order["priority"].strip().upper()
                order["priority"] = _PRIORITY_ALIASES.get(priority, priority)
    return data


def parse_and_validate(schema_name: str, raw_text: str) -> tuple[dict | None, list[str]]:
    """解析 JSON 文本并校验。返回 (data|None, errors)。

    容忍模型输出包裹 ```json 代码块的常见坏习惯（剥壳后再解析），
    并在校验前做 lenient_normalize 词法归一。
    """
    text = raw_text.strip()
    if text.startswith("```"):
        text = text.strip("`")
        if text.startswith("json"):
            text = text[4:]
        text = text.strip()
    try:
        data = json.loads(text)
    except (json.JSONDecodeError, ValueError) as exc:
        return None, ["JSON 解析失败: " + str(exc)]
    if not isinstance(data, dict):
        return None, ["顶层必须是 JSON 对象"]
    data = lenient_normalize(schema_name, data)
    errors = validate(schema_name, data)
    return data, errors
