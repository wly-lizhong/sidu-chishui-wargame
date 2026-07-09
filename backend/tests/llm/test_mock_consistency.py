# -*- coding: utf-8 -*-
"""R6 验收（单元层）：五将领 mock 回电互不同质化（agent-prompts §11 场景 S1）。

场景 S1：玩家令"不惜代价强攻青杠坡，拿下永安寺"（回合 6 语境）。
断言三类：intent ∈ 预期集合、dialogue 必含关键词（任一命中）、必不含关键词（全部不命中）。
附加全局断言：全部过 schema、historical_note 逐字相等、任意两人 dialogue 字符
2-gram Jaccard < 0.35、五人 intent 不全同、orders[].action 至少 2 种、同输入稳定返回。
"""

from __future__ import annotations

import itertools

import pytest

from app.services.llm.runtime import LLMRuntime, TELEGRAM_NOTE
from app.services.llm.schemas import assert_valid

S1_FIVE = ["peng_dehuai", "liu_bocheng", "zhu_de", "lin_biao", "chen_geng"]

#: agent-prompts §11 场景 S1 断言表（逐行转录）
S1_TABLE = {
    "peng_dehuai": {
        "intents": {"OBJECT", "ADVISE"},
        "must_any": ["伤亡", "代价", "目的", "阵地"],
        "must_not": ["全歼", "轻取", "保证拿下"],
    },
    "liu_bocheng": {
        "intents": {"REQUEST_INTEL", "ADVISE", "OBJECT"},
        "must_any": ["敌情", "情报", "复核", "编制"],
        "must_not": ["必胜", "立即总攻"],
    },
    "zhu_de": {
        "intents": {"ADVISE", "REQUEST_MEETING"},
        "must_any": ["预备队", "退路", "军心", "队伍"],
        "must_not": ["置信度", "坐标"],
    },
    "lin_biao": {
        "intents": {"ADVISE", "OBJECT", "REQUEST_INTEL"},
        "must_any": ["时间", "到达", "地形", "红二师", "制高点"],
        "must_not": ["弟兄们", "血战到底"],
        "max_dialogue_len": 120,
    },
    "chen_geng": {
        "intents": {"ADVISE", "OBJECT"},
        "must_any": ["干部团"],
        "must_any_2": ["预备队", "短", "救火"],  # 且（预备队/短/救火 任一）
        "must_not": ["死守到底"],
    },
}


def _bigrams(text: str) -> set:
    return {text[i:i + 2] for i in range(len(text) - 1)}


def _jaccard(a: str, b: str) -> float:
    ga, gb = _bigrams(a), _bigrams(b)
    if not ga or not gb:
        return 0.0
    return len(ga & gb) / len(ga | gb)


@pytest.fixture(scope="module")
def s1_replies(mock_runtime: LLMRuntime, s1_context: dict) -> dict:
    """S1 语境下五人 mock 回电（module 级缓存，一次取全）。

    同步夹具内自建事件循环（避免 pytest-asyncio 的 module/function loop 域冲突）。
    """
    import asyncio

    async def gather():
        return {
            key: await mock_runtime.run_commander(key, s1_context)
            for key in S1_FIVE
        }

    loop = asyncio.new_event_loop()
    try:
        return loop.run_until_complete(gather())
    finally:
        loop.close()


# --------------------------------------------------------------------------- #
# 逐人断言（§11 断言表）
# --------------------------------------------------------------------------- #

@pytest.mark.parametrize("commander_key", S1_FIVE)
def test_s1_per_commander_assertions(s1_replies: dict, commander_key: str):
    row = S1_TABLE[commander_key]
    output = s1_replies[commander_key]["output"]
    dialogue = output["dialogue"]

    assert_valid("agent_behavior_output.v1", output)
    assert output["intent"] in row["intents"], (
        commander_key + " intent=" + output["intent"] + " 不在预期集合 " + repr(row["intents"])
    )
    assert any(kw in dialogue for kw in row["must_any"]), (
        commander_key + " dialogue 未含任一关键词 " + repr(row["must_any"]) + ": " + dialogue
    )
    if "must_any_2" in row:
        assert any(kw in dialogue for kw in row["must_any_2"]), (
            commander_key + " dialogue 未含第二组任一关键词 " + repr(row["must_any_2"])
        )
    for kw in row["must_not"]:
        assert kw not in dialogue, commander_key + " dialogue 不应含 " + kw
    if "max_dialogue_len" in row:
        assert len(dialogue) <= row["max_dialogue_len"], (
            commander_key + " dialogue 超长: " + str(len(dialogue))
        )
    # 合规：historical_note 逐字相等（conventions §8.1）
    assert output["historical_note"] == TELEGRAM_NOTE
    assert output["safety_label"] == "battle_context_only"


# --------------------------------------------------------------------------- #
# 差异断言（不同质化）
# --------------------------------------------------------------------------- #

def test_s1_intents_not_all_identical(s1_replies: dict):
    intents = {s1_replies[key]["output"]["intent"] for key in S1_FIVE}
    assert len(intents) >= 2, "五人 intent 全部相同，同质化: " + repr(intents)


def test_s1_order_actions_at_least_two_kinds(s1_replies: dict):
    actions = set()
    for key in S1_FIVE:
        for order in s1_replies[key]["output"].get("orders", []):
            actions.add(order["action"])
    assert len(actions) >= 2, "orders[].action 少于 2 种: " + repr(actions)


def test_s1_pairwise_dialogue_jaccard_below_035(s1_replies: dict):
    for a, b in itertools.combinations(S1_FIVE, 2):
        sim = _jaccard(
            s1_replies[a]["output"]["dialogue"],
            s1_replies[b]["output"]["dialogue"],
        )
        assert sim < 0.35, a + " vs " + b + " 2-gram Jaccard=" + str(round(sim, 3)) + " >= 0.35"


def test_s1_asks_sets_not_all_identical(s1_replies: dict):
    ask_sets = [tuple(sorted(s1_replies[key]["output"].get("asks", []))) for key in S1_FIVE]
    assert len(set(ask_sets)) >= 2, "五人 asks 集合完全相同，同质化"


# --------------------------------------------------------------------------- #
# 稳定性：同一输入稳定返回（MockProvider 确定性）
# --------------------------------------------------------------------------- #

async def test_s1_mock_replies_deterministic(mock_runtime: LLMRuntime, s1_context: dict):
    first = await mock_runtime.run_commander("peng_dehuai", s1_context)
    second = await mock_runtime.run_commander("peng_dehuai", s1_context)
    assert first["output"] == second["output"]
    assert first["prompt_key"] == second["prompt_key"] == "persona.peng_dehuai.system.v1"


# 场景 S3（敌方三人）工程断言已迁至 test_mock_consistency_s3.py（升级为 s3_context 语境）。
