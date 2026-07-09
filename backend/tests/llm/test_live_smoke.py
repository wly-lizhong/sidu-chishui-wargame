# -*- coding: utf-8 -*-
"""真模型冒烟薄封装（每例一次调用；默认 skip，不动 conftest）。

skip 逻辑写在本文件内：LLM_MODE!=real 或双 key 全空一律跳过——CI/无 key 机器
全绿零消耗；接真 key 后 `pytest tests/llm/test_live_smoke.py -q` 手动触发。
完整九段冒烟见 scripts/llm_smoke.py（S1/S7 与本文件同断言口径）。
"""
from __future__ import annotations

import pytest

from app.core.config import get_settings
from app.core.llm_setup import build_llm_runtime
from app.services.llm.providers import OpenAICompatProvider, load_fallback_data
from app.services.llm.registry import PromptRegistry
from app.services.llm.router import ModelRouter
from app.services.llm.runtime import TELEGRAM_NOTE, LLMRuntime

_settings = get_settings()
_MODE_REAL = (_settings.llm_mode or "").strip().lower() == "real"
_HAS_KEY = bool(_settings.deepseek_api_key or _settings.qwen_api_key)

pytestmark = [
    pytest.mark.live_llm,
    pytest.mark.skipif(
        not (_MODE_REAL and _HAS_KEY),
        reason="live smoke: 需 LLM_MODE=real 且至少一把真 key（双 key 全空跳过）",
    ),
]

#: 场景 S1（agent-prompts §11）
_S1_CONTEXT = {
    "scenario_tag": "assault_qinggangpo",
    "turn": 6,
    "player_order": "不惜代价强攻青杠坡，拿下永安寺",
    "turn_context": "青杠坡战况胶着，敌援持续到达，我伤亡与弹耗上升。",
    "known_intel": '[{"intel_id":"intel_t3_radio","source":"RADIO_INTERCEPT",'
                   '"content":"追敌约四个团","confidence":0.55,"verified":false}]',
    "command_scope": '["red_3_corps"]',
    "unit_state": "（战力摘要：正面部队疲劳上升，弹药偏紧）",
    "recent_events": "（青杠坡两次攻击未果，敌增援出现）",
    "capacity_state": "本回合电报容量 3/5",
}


async def test_s1_commander_reply_live():
    """S1：真模型将领回电——非 fallback、tokens/latency>0、historical_note 逐字。"""
    runtime = build_llm_runtime(get_settings())
    result = await runtime.run_commander("peng_dehuai", dict(_S1_CONTEXT), mode="public")
    meta = result["meta"]
    assert meta["fallback"] is False, meta
    assert meta["tokens_in"] > 0 and meta["tokens_out"] > 0, meta
    assert meta["latency_ms"] > 0, meta
    assert result["output"]["historical_note"] == TELEGRAM_NOTE
    assert result["audience"] == "commander"


async def test_s7_all_dead_falls_back_to_template():
    """S7：providers 全死（127.0.0.1:9）→ 模板 fallback，dialogue 逐字（零 key 消耗）。"""
    registry = PromptRegistry()
    providers = {
        "deepseek": OpenAICompatProvider("http://127.0.0.1:9", "sk-dead",
                                         name="deepseek", max_retries=0),
        "qwen": OpenAICompatProvider("http://127.0.0.1:9", "sk-dead",
                                     name="qwen", max_retries=0),
    }
    router = ModelRouter(registry, mode="real", providers=providers, retry_interval=0)
    runtime = LLMRuntime(registry=registry, router=router)
    result = await runtime.run_commander("peng_dehuai", dict(_S1_CONTEXT), mode="public")
    meta = result["meta"]
    assert meta["fallback"] is True, meta
    assert meta["model"] == "fallback"
    expected = load_fallback_data()["behavior"]["persona.peng_dehuai.fallback.v1"]["first"]["dialogue"]
    assert result["output"]["dialogue"] == expected
    assert result["output"]["historical_note"] == TELEGRAM_NOTE
