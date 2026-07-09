# -*- coding: utf-8 -*-
"""Schema 校验与降级链测试（agent-prompts §7/§8/§9）。

覆盖：
- 13 条 mock 样本全过 §7 schema（CI 断言，§9）；
- §8.2 九人+模板 fallback 电文、§8.3 会议降级、§10.1 research fallback
  同样纳入 schema 断言（§9 CI 范围）；
- 坏 JSON → repair 一次 → fallback 的完整降级链（router 层）；
- 双供应商全挂 → 固定 fallback；解析器降级带固定文案。
"""

from __future__ import annotations

import json

import pytest

from app.services.llm.providers import (
    MockProvider,
    ProviderError,
    load_fallback_data,
    load_mock_responses,
)
from app.services.llm.registry import PromptRegistry
from app.services.llm.router import ModelRouter, build_fallback
from app.services.llm.schemas import (
    SCHEMAS,
    SchemaValidationError,
    assert_valid,
    parse_and_validate,
    validate,
)

#: prompt_key 前缀 → schema 名（mock 样本归属判定）
_PREFIX_TO_SCHEMA = [
    ("persona.", "agent_behavior_output.v1"),
    ("template.", "agent_behavior_output.v1"),
    ("research.", "agent_behavior_output.v1"),
    ("func.command_parser.", "player_intent.v1"),
    ("func.debate_room.", "council_summary.v1"),
    ("func.review_generator.", "review_report.v1"),
    ("func.safety_classifier.", "safety_verdict.v1"),
]


def _schema_for(mock_key: str) -> str:
    for prefix, schema_name in _PREFIX_TO_SCHEMA:
        if mock_key.startswith(prefix):
            return schema_name
    raise AssertionError("无法判定 schema 的 mock key: " + mock_key)


# --------------------------------------------------------------------------- #
# §9 mock 样本全过 schema（21 条 = 13 基础 + §11 S2 五条 + §11 S3 三条）
# --------------------------------------------------------------------------- #

def test_mock_samples_count_is_21():
    assert len(load_mock_responses()) == 21


@pytest.mark.parametrize("mock_key", sorted(load_mock_responses()))
def test_each_mock_sample_passes_schema(mock_key: str):
    payload = load_mock_responses()[mock_key]
    errors = validate(_schema_for(mock_key), payload)
    assert errors == [], mock_key + ": " + "; ".join(errors[:3])


def test_mock_samples_historical_note_consts():
    """三类文书的 historical_note 逐字比对（conventions §8.1）。"""
    for mock_key, payload in load_mock_responses().items():
        schema_name = _schema_for(mock_key)
        if schema_name == "agent_behavior_output.v1":
            assert payload["historical_note"] == "剧情化回电，非史实原话", mock_key
        elif schema_name == "council_summary.v1":
            assert payload["historical_note"] == "剧情化会议纪要，非史实记录", mock_key
        elif schema_name == "review_report.v1":
            assert payload["historical_note"] == "复盘为推演性内容，非历史评价", mock_key


# --------------------------------------------------------------------------- #
# §8.2/§8.3/§10.1 fallback 数据文件同样纳入 schema 断言（§9 CI 范围）
# --------------------------------------------------------------------------- #

def test_behavior_fallbacks_pass_schema_first_and_second():
    data = load_fallback_data()
    # 9 persona + 2 template = 11 条
    assert len(data["behavior"]) == 11
    for key, entry in data["behavior"].items():
        assert_valid("agent_behavior_output.v1", entry["first"])
        second = dict(entry["first"])
        second["dialogue"] = entry["second_dialogue"]  # 二次触发仅换 dialogue（§8.2）
        assert_valid("agent_behavior_output.v1", second)
        assert entry["first"]["historical_note"] == "剧情化回电，非史实原话", key


def test_research_fallback_passes_schema():
    assert_valid("agent_behavior_output.v1", load_fallback_data()["research_fallback"])


def test_council_fallback_passes_schema():
    """§8.3 会议降级：between:['staff'] 单方仅限降级路径（minItems=1 放宽）。"""
    council = load_fallback_data()["council_fallback"]
    assert_valid("council_summary.v1", council)
    assert council["conflicts"][0]["between"] == ["staff"]


def test_build_fallback_outputs_pass_schema():
    for prompt_key, schema_name, commander in [
        ("persona.peng_dehuai.system.v1", "agent_behavior_output.v1", "peng_dehuai"),
        ("template.nie_rongzhen.system.v1", "agent_behavior_output.v1", "nie_rongzhen"),
        ("research.mao_zedong.system.v1", "agent_behavior_output.v1", "mao_zedong"),
        ("func.command_parser.v1", "player_intent.v1", None),
        ("func.debate_room.v1", "council_summary.v1", None),
        ("func.review_generator.v1", "review_report.v1", None),
    ]:
        output = build_fallback(prompt_key, schema_name, commander_key=commander)
        assert_valid(schema_name, output)


def test_build_fallback_second_trigger_swaps_dialogue():
    first = build_fallback("persona.zhu_de.system.v1", "agent_behavior_output.v1",
                           commander_key="zhu_de", context={"fallback_count": 0})
    second = build_fallback("persona.zhu_de.system.v1", "agent_behavior_output.v1",
                            commander_key="zhu_de", context={"fallback_count": 1})
    assert first["dialogue"] != second["dialogue"]
    assert first["stance"] == second["stance"]  # 其余字段复用第 1 条


# --------------------------------------------------------------------------- #
# validate / parse_and_validate 基础行为
# --------------------------------------------------------------------------- #

def test_schema_registry_has_five_schemas():
    assert set(SCHEMAS) == {
        "agent_behavior_output.v1", "player_intent.v1", "council_summary.v1",
        "review_report.v1", "safety_verdict.v1",
    }


def test_validate_rejects_wrong_enums_and_missing_fields():
    bad = {
        "intent": "object",  # 小写非法（PG 枚举全大写纪律）
        "stance": "立场立场",
        "dialogue": "这是一段超过十个字的电文正文内容。",
        "confidence": 0.5,
        "safety_label": "battle_context_only",
        # historical_note 缺失
    }
    errors = validate("agent_behavior_output.v1", bad)
    assert any("intent" in e for e in errors)
    assert any("historical_note" in e for e in errors)


def test_validate_rejects_tampered_historical_note():
    sample = json.loads(json.dumps(
        load_mock_responses()["persona.zhu_de.system.v1::assault_qinggangpo"]
    ))
    sample["historical_note"] = "史实原话"  # 改动 const 必炸
    with pytest.raises(SchemaValidationError):
        assert_valid("agent_behavior_output.v1", sample)


def test_parse_and_validate_strips_code_fence():
    payload = load_mock_responses()["persona.lin_biao.system.v1::assault_qinggangpo"]
    fenced = "```json\n" + json.dumps(payload, ensure_ascii=False) + "\n```"
    data, errors = parse_and_validate("agent_behavior_output.v1", fenced)
    assert errors == []
    assert data["intent"] == payload["intent"]


def test_parse_and_validate_bad_json_and_non_object():
    data, errors = parse_and_validate("agent_behavior_output.v1", "对不起，我无法输出")
    assert data is None and errors
    data, errors = parse_and_validate("agent_behavior_output.v1", "[1,2,3]")
    assert data is None and errors == ["顶层必须是 JSON 对象"]


# --------------------------------------------------------------------------- #
# 降级链：坏 JSON → repair 一次 → fallback（router 层）
# --------------------------------------------------------------------------- #

class ScriptedProvider:
    """按 prompt_key 返回预置文本 / 抛预置异常的桩 provider。"""

    name = "scripted"

    def __init__(self, script: dict) -> None:
        self._script = script
        self.calls: list[str] = []

    async def complete(self, request: dict) -> dict:
        prompt_key = request["prompt_key"]
        self.calls.append(prompt_key)
        item = self._script.get(prompt_key)
        if item is None:
            raise ProviderError("scripted: 无脚本 " + prompt_key)
        if isinstance(item, Exception):
            raise item
        return {"text": item, "tokens_in": 10, "tokens_out": 10, "model": request["model"]}


BAD_JSON = '{"intent": "object", "dialogue": "残缺'
INVALID_SCHEMA_JSON = json.dumps({
    "intent": "object",  # 非法小写枚举 → schema fail
    "stance": "立场立场",
    "dialogue": "这是一段超过十个字的电文正文内容。",
    "confidence": 0.5,
    "safety_label": "battle_context_only",
    "historical_note": "剧情化回电，非史实原话",
}, ensure_ascii=False)


def _real_router(registry: PromptRegistry, provider) -> ModelRouter:
    return ModelRouter(
        registry, mode="real",
        providers={"deepseek": provider, "qwen": provider},
        retry_interval=0,
    )


async def test_bad_json_then_repair_succeeds(registry: PromptRegistry):
    """校验失败 → json_repair 修复一次成功 → 不落 fallback（§8 链路第一跳）。"""
    good = json.dumps(
        load_mock_responses()["persona.peng_dehuai.system.v1::assault_qinggangpo"],
        ensure_ascii=False,
    )
    provider = ScriptedProvider({
        "persona.peng_dehuai.system.v1": INVALID_SCHEMA_JSON,
        "func.json_repair.v1": good,
    })
    router = _real_router(registry, provider)
    result = await router.call(
        "persona.peng_dehuai.system.v1", "PROMPT", "agent_behavior_output.v1",
        commander_key="peng_dehuai",
    )
    assert result["meta"]["repair_used"] is True
    assert result["meta"]["fallback"] is False
    assert_valid("agent_behavior_output.v1", result["output"])
    assert "func.json_repair.v1" in provider.calls


async def test_bad_json_repair_also_fails_then_fallback(registry: PromptRegistry):
    """修复后仍坏 → 互备也坏 → 固定 fallback 电文（§8.2）。"""
    provider = ScriptedProvider({
        "persona.peng_dehuai.system.v1": BAD_JSON,
        "func.json_repair.v1": BAD_JSON,
    })
    router = _real_router(registry, provider)
    result = await router.call(
        "persona.peng_dehuai.system.v1", "PROMPT", "agent_behavior_output.v1",
        commander_key="peng_dehuai",
    )
    assert result["meta"]["fallback"] is True
    assert_valid("agent_behavior_output.v1", result["output"])
    # 落到彭德怀固定电文第 1 条
    expected = load_fallback_data()["behavior"]["persona.peng_dehuai.fallback.v1"]["first"]
    assert result["output"] == expected
    # 链路痕迹：deepseek 与 qwen 两跳都尝试过修复
    assert any("SCHEMA_FAIL" in a for a in result["meta"]["attempts"])
    assert any("REPAIR_FAIL" in a for a in result["meta"]["attempts"])


async def test_both_providers_down_goes_fallback(registry: PromptRegistry):
    """双供应商超时/报错 → 直接 fallback（不经过修复）。"""
    provider = ScriptedProvider({})  # 一切调用都抛 ProviderError
    router = _real_router(registry, provider)
    result = await router.call(
        "persona.dong_zhentang.system.v1", "PROMPT", "agent_behavior_output.v1",
        commander_key="dong_zhentang",
    )
    assert result["meta"]["fallback"] is True
    expected = load_fallback_data()["behavior"]["persona.dong_zhentang.fallback.v1"]["first"]
    assert result["output"] == expected
    # retry=1 → 每家 2 次尝试 × 2 家 = 4 次将领调用
    assert provider.calls.count("persona.dong_zhentang.system.v1") == 4


async def test_parser_fallback_carries_fixed_text(registry: PromptRegistry):
    """解析两次失败 → INVALID intent + §8.4 固定文案（meta.fallback_text）。"""
    provider = ScriptedProvider({})
    router = _real_router(registry, provider)
    result = await router.call(
        "func.command_parser.v1", "PROMPT", "player_intent.v1",
        context={"raw_text": "命令红七军团空降娄山关"},
    )
    assert result["meta"]["fallback"] is True
    assert result["output"]["meta_intent"] == "INVALID"
    assert result["output"]["requires_confirmation"] is True
    assert result["output"]["raw_text"] == "命令红七军团空降娄山关"
    assert "单位＋行动＋地点" in result["meta"]["fallback_text"]
    assert_valid("player_intent.v1", result["output"])


async def test_template_agent_skips_repair(registry: PromptRegistry):
    """模板 agent repair=False：坏 JSON 不走修复直接 fallback（§10.1）。"""
    provider = ScriptedProvider({
        "template.luo_binghui.system.v1": INVALID_SCHEMA_JSON,
        "func.json_repair.v1": json.dumps(
            load_mock_responses()["persona.zhu_de.system.v1::assault_qinggangpo"],
            ensure_ascii=False,
        ),
    })
    router = _real_router(registry, provider)
    result = await router.call(
        "template.luo_binghui.system.v1", "PROMPT", "agent_behavior_output.v1",
        commander_key="luo_binghui",
    )
    assert result["meta"]["fallback"] is True
    assert "func.json_repair.v1" not in provider.calls
    expected = load_fallback_data()["behavior"]["template.luo_binghui.fallback.v1"]["first"]
    assert result["output"] == expected


async def test_mock_mode_router_returns_samples(registry: PromptRegistry):
    """mock 模式全部走 MockProvider，无网络路径。"""
    router = ModelRouter(registry, mode="mock", retry_interval=0)
    result = await router.call(
        "func.debate_room.v1", "PROMPT", "council_summary.v1",
        scenario_tag="assault_qinggangpo",
    )
    assert result["meta"]["fallback"] is False
    assert result["meta"]["model"] == "mock"
    assert result["output"]["topic"] == "青杠坡战局：继续强攻还是止损西渡"


def test_real_mode_requires_providers(registry: PromptRegistry):
    with pytest.raises(ValueError):
        ModelRouter(registry, mode="real")
    with pytest.raises(ValueError):
        ModelRouter(registry, mode="banana")


def test_mock_provider_deterministic_lookup():
    provider = MockProvider()
    entry = provider._lookup("func.review_generator.v1", None)
    assert entry["ending_type"] == "PYRRHIC"  # ::sample 兜底命中
