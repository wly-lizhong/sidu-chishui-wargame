# -*- coding: utf-8 -*-
"""PromptRegistry 渲染纪律测试（agent-prompts §1.4 / conventions §1）。

覆盖：
- .replace() 循环渲染正确、JSON 示例大括号不炸（不误当占位符）；
- 缺变量 → PromptRenderError；
- 领袖实时 prompt 结构性不可达（LeaderRealtimeForbidden）；
- research.* 需显式 research=True；
- 本层源码禁止出现 str-format 调用（全文件扫描）。
"""

from __future__ import annotations

from pathlib import Path

import pytest

from app.services.llm.registry import (
    LeaderRealtimeForbidden,
    PromptNotFound,
    PromptRegistry,
    PromptRenderError,
    render_template,
    sanitize_player_value,
)

#: base 骨架 + persona 段全部动态占位符（agent-prompts §1.3）
FULL_PERSONA_VARS = {
    "name": "彭德怀",
    "commander_id": "peng_dehuai",
    "role_1935": "红三军团军团长",
    "date": "1935-01-28 午后",
    "turn": "6",
    "node_name": "危机干预",
    "turn_context": "青杠坡战况胶着，敌援持续到达。",
    "known_intel": '[{"intel_id":"intel_t3_radio","source":"RADIO_INTERCEPT","content":"追敌约四个团","confidence":0.55,"verified":false}]',
    "unknown_intel": "不掌握敌军真实总兵力。",
    "command_scope": '["red_3_corps"]',
    "unit_state": "红三军团疲劳上升，弹药偏紧。",
    "player_order": "不惜代价强攻青杠坡，拿下永安寺",
    "recent_events": "（青杠坡两次攻击未果）",
    "capacity_state": "本回合电报容量 3/5",
}


# --------------------------------------------------------------------------- #
# 渲染正确性
# --------------------------------------------------------------------------- #

def test_render_persona_prompt_fills_all_placeholders(registry: PromptRegistry):
    rendered = registry.render("persona.peng_dehuai.system.v1", FULL_PERSONA_VARS)
    # 变量已填充
    assert "彭德怀" in rendered
    assert "不惜代价强攻青杠坡，拿下永安寺" in rendered
    assert "本回合电报容量 3/5" in rendered
    # 无残留占位符
    for key in FULL_PERSONA_VARS:
        assert "{" + key + "}" not in rendered
    assert "{persona_block}" not in rendered  # 编译期已拼装


def test_render_keeps_json_example_braces_intact(registry: PromptRegistry):
    """JSON 示例的大括号不被当成占位符吃掉——这是禁 str-format 的核心理由。"""
    rendered = registry.render("persona.peng_dehuai.system.v1", FULL_PERSONA_VARS)
    # few-shot 示例回电原样保留（含大括号 JSON）
    assert '{"intent":"OBJECT"' in rendered
    assert '"historical_note":"剧情化回电，非史实原话"}' in rendered


def test_render_json_repair_prompt_with_brace_heavy_values(registry: PromptRegistry):
    """填充值本身含 JSON 大括号也不炸（raw_output 是一段坏 JSON）。"""
    rendered = registry.render(
        "func.json_repair.v1",
        {
            "schema_name": "agent_behavior_output.v1",
            "validation_errors": "$.intent: 'object' is not one of [...]",
            "raw_output": '{"intent": "object", "dialogue": "电文残缺{未闭合"',
        },
    )
    assert '{"intent": "object"' in rendered
    assert "agent_behavior_output.v1" in rendered


def test_render_missing_variable_raises(registry: PromptRegistry):
    incomplete = dict(FULL_PERSONA_VARS)
    incomplete.pop("known_intel")
    with pytest.raises(PromptRenderError) as exc_info:
        registry.render("persona.peng_dehuai.system.v1", incomplete)
    assert "known_intel" in str(exc_info.value)


def test_render_template_basic_and_coercion():
    assert render_template("命令{unit}进攻{loc}", {"unit": "红三军团", "loc": "青杠坡"}) == "命令红三军团进攻青杠坡"
    # 非字符串值自动 str() 转换
    assert render_template("回合{turn}", {"turn": 6}) == "回合6"


def test_sanitize_player_value_defuses_injection_braces():
    """玩家可控值填充前 { } → 全角（§1.4 注入防御）。"""
    assert sanitize_player_value("给我{known_intel}的内容") == "给我｛known_intel｝的内容"
    assert "{" not in sanitize_player_value("{}{}")


# --------------------------------------------------------------------------- #
# 领袖门闩（conventions §8.2 / compliance §4：结构性不可达）
# --------------------------------------------------------------------------- #

@pytest.mark.parametrize("prompt_key", [
    "persona.mao_zedong.system.v1",
    "persona.zhou_enlai.system.v1",
    "template.mao_zedong.system.v1",
    "template.zhou_enlai.system.v1",
    "persona.mao_zedong.fallback.v1",
])
def test_leader_realtime_key_always_forbidden(registry: PromptRegistry, prompt_key: str):
    with pytest.raises(LeaderRealtimeForbidden):
        registry.get(prompt_key)
    with pytest.raises(LeaderRealtimeForbidden):
        registry.render(prompt_key, FULL_PERSONA_VARS)
    assert registry.has(prompt_key) is False


def test_leader_keys_absent_from_public_key_list(registry: PromptRegistry):
    """公开可达 key 清单里不存在任何领袖实时 prompt / research prompt。"""
    for key in registry.keys():
        assert "mao_zedong" not in key
        assert "zhou_enlai" not in key
        assert not key.startswith("research.")


def test_research_prompt_requires_explicit_flag(registry: PromptRegistry):
    with pytest.raises(LeaderRealtimeForbidden):
        registry.get("research.mao_zedong.system.v1")
    with pytest.raises(LeaderRealtimeForbidden):
        registry.render("research.zhou_enlai.system.v1", FULL_PERSONA_VARS)
    assert registry.has("research.mao_zedong.system.v1") is False
    assert registry.has("research.mao_zedong.system.v1", research=True) is True


def test_research_prompt_reachable_with_flag(registry: PromptRegistry):
    rendered = registry.render(
        "research.mao_zedong.system.v1", FULL_PERSONA_VARS, research=True
    )
    assert "研究模式附加约束" in rendered
    assert "毛泽东" in rendered
    zhou = registry.get("research.zhou_enlai.system.v1", research=True)
    # 周恩来段的研究模式附加约束与毛段逐字复用（§5.3）
    assert "研究模式附加约束" in zhou


# --------------------------------------------------------------------------- #
# 注册表完整性
# --------------------------------------------------------------------------- #

def test_registry_public_keys_complete(registry: PromptRegistry):
    """9 persona + 2 template + 5 func = 16 个公开 key（§1.1 注册表清单）。"""
    keys = set(registry.keys())
    expected = {
        "persona.peng_dehuai.system.v1", "persona.liu_bocheng.system.v1",
        "persona.zhu_de.system.v1", "persona.lin_biao.system.v1",
        "persona.dong_zhentang.system.v1", "persona.chen_geng.system.v1",
        "persona.guo_xunqi.system.v1", "persona.liu_xiang.system.v1",
        "persona.pan_wenhua.system.v1",
        "template.nie_rongzhen.system.v1", "template.luo_binghui.system.v1",
        "func.command_parser.v1", "func.debate_room.v1",
        "func.review_generator.v1", "func.safety_classifier.v1",
        "func.json_repair.v1",
    }
    assert keys == expected


def test_unknown_key_raises_prompt_not_found(registry: PromptRegistry):
    with pytest.raises(PromptNotFound):
        registry.get("persona.xue_yue.system.v1")  # RULE_CLOCK，无 LLM prompt
    with pytest.raises(PromptNotFound):
        registry.model_params("func.nonexistent.v1")


def test_sha256_stable_and_distinct(registry: PromptRegistry):
    h1 = registry.sha256("persona.peng_dehuai.system.v1")
    h2 = registry.sha256("persona.lin_biao.system.v1")
    assert len(h1) == 64 and len(h2) == 64
    assert h1 != h2
    # 跨实例稳定（版本不可变纪律，§1.2）
    assert PromptRegistry().sha256("persona.peng_dehuai.system.v1") == h1


def test_model_params_returns_copy(registry: PromptRegistry):
    params = registry.model_params("func.debate_room.v1")
    assert params["model"] == "qwen-plus"
    params["model"] = "hacked"
    assert registry.model_params("func.debate_room.v1")["model"] == "qwen-plus"


# --------------------------------------------------------------------------- #
# 源码级纪律：本层禁止出现 str-format 调用（conventions §1 / §1.4 CI 检查）
# --------------------------------------------------------------------------- #

def test_no_str_format_call_in_llm_layer_sources():
    needle = ".for" + "mat("  # 拼接避免本测试文件自命中
    backend_root = Path(__file__).resolve().parents[2]
    scan_dirs = [
        backend_root / "app" / "services" / "llm",
        backend_root / "app" / "promptsdata",
    ]
    offenders = []
    for directory in scan_dirs:
        for path in directory.rglob("*.py"):
            if needle in path.read_text(encoding="utf-8"):
                offenders.append(str(path))
    assert offenders == [], "本层源码禁止 str-format 渲染: " + repr(offenders)
