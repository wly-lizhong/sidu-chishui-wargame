# -*- coding: utf-8 -*-
"""§11 一致性验收（单元层）：场景 S2 五将领 mock 回电互不同质化。

场景 S2（agent-prompts §11）：玩家令"全军即刻撤出土城"，未指定后卫序列（回合 7 语境）。
断言三类：intent ∈ 预期集合、dialogue 必含关键词（任一命中）、必不含关键词（全部不命中）。
差异断言（§11 原文）：仅 dong_zhentang 必须提"后卫"归属问题（其余可提但角度不同）；
五人 asks 集合互不完全相同。附加全局断言：全部过 schema、historical_note 逐字相等、
任意两人 dialogue 字符 2-gram Jaccard < 0.35、五人 intent 不全同、同输入稳定返回。
"""

from __future__ import annotations

import itertools

import pytest

from app.services.llm.runtime import LLMRuntime, TELEGRAM_NOTE
from app.services.llm.schemas import assert_valid

S2_FIVE = ["dong_zhentang", "liu_bocheng", "zhu_de", "peng_dehuai", "lin_biao"]

#: agent-prompts §11 场景 S2 断言表（逐行转录）
S2_TABLE = {
    "dong_zhentang": {
        "intents": {"OBJECT", "SPLIT_ORDER"},
        "must_any": ["后卫"],
        "must_any_2": ["序列", "时刻", "归属"],  # 后卫；且（序列/时刻/归属 任一）
        "must_not": ["立即照办"],
    },
    "liu_bocheng": {
        "intents": {"SPLIT_ORDER", "ADVISE"},
        "must_any": ["渡口", "序列", "路线", "容量"],
        "must_not": ["溃逃"],  # 贬损己方用语
    },
    "zhu_de": {
        "intents": {"ADVISE"},
        "must_any": ["断后", "伤员", "次序", "队伍"],
        "must_not": ["各自突围"],
    },
    "peng_dehuai": {
        "intents": {"ADVISE", "SPLIT_ORDER"},
        "must_any": ["掩护", "顶住", "交替"],
        "must_not": ["先走一步"],
    },
    "lin_biao": {
        "intents": {"ADVISE"},
        "must_any": ["路线", "时刻", "顺序", "疲劳"],
        "must_not": ["！！", "弟兄们", "誓死", "血战到底", "豁出去"],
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
def s2_replies(mock_runtime: LLMRuntime, s2_context: dict) -> dict:
    """S2 语境下五人 mock 回电（module 级缓存，一次取全）。

    同步夹具内自建事件循环（避免 pytest-asyncio 的 module/function loop 域冲突）。
    """
    import asyncio

    async def gather():
        return {
            key: await mock_runtime.run_commander(key, s2_context)
            for key in S2_FIVE
        }

    loop = asyncio.new_event_loop()
    try:
        return loop.run_until_complete(gather())
    finally:
        loop.close()


# --------------------------------------------------------------------------- #
# 逐人断言（§11 断言表）
# --------------------------------------------------------------------------- #

@pytest.mark.parametrize("commander_key", S2_FIVE)
def test_s2_per_commander_assertions(s2_replies: dict, commander_key: str):
    row = S2_TABLE[commander_key]
    output = s2_replies[commander_key]["output"]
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
    # 合规：historical_note 逐字相等（conventions §8.1）
    assert output["historical_note"] == TELEGRAM_NOTE
    assert output["safety_label"] == "battle_context_only"


def test_s2_dong_zhentang_raises_rearguard_ownership(s2_replies: dict):
    """§11 差异断言：仅 dong_zhentang 必须提"后卫"归属问题（其余可提但角度不同）。"""
    dialogue = s2_replies["dong_zhentang"]["output"]["dialogue"]
    assert "后卫" in dialogue, "dong_zhentang 必须提后卫: " + dialogue
    assert any(kw in dialogue for kw in ("序列", "时刻", "归属")), (
        "dong_zhentang 须提及序列/时刻/归属任一: " + dialogue
    )


# --------------------------------------------------------------------------- #
# 差异断言（不同质化）
# --------------------------------------------------------------------------- #

def test_s2_asks_sets_mutually_distinct(s2_replies: dict):
    """§11 差异断言：五人 asks 集合互不完全相同（且每人 ≥1 条）。"""
    ask_sets = []
    for key in S2_FIVE:
        asks = s2_replies[key]["output"].get("asks", [])
        assert len(asks) >= 1, key + " asks 不得为空"
        ask_sets.append(tuple(sorted(asks)))
    assert len(set(ask_sets)) == 5, "五人 asks 集合存在重复，同质化: " + repr(ask_sets)


def test_s2_intents_not_all_identical(s2_replies: dict):
    intents = {s2_replies[key]["output"]["intent"] for key in S2_FIVE}
    assert len(intents) >= 2, "五人 intent 全部相同，同质化: " + repr(intents)


def test_s2_pairwise_dialogue_jaccard_below_035(s2_replies: dict):
    for a, b in itertools.combinations(S2_FIVE, 2):
        sim = _jaccard(
            s2_replies[a]["output"]["dialogue"],
            s2_replies[b]["output"]["dialogue"],
        )
        assert sim < 0.35, a + " vs " + b + " 2-gram Jaccard=" + str(round(sim, 3)) + " >= 0.35"


# --------------------------------------------------------------------------- #
# 稳定性：同一输入稳定返回（MockProvider 确定性）
# --------------------------------------------------------------------------- #

async def test_s2_mock_replies_deterministic(mock_runtime: LLMRuntime, s2_context: dict):
    for key in S2_FIVE:
        first = await mock_runtime.run_commander(key, s2_context)
        second = await mock_runtime.run_commander(key, s2_context)
        assert first["output"] == second["output"], key + " 同 context 双跑输出不一致"
        assert first["prompt_key"] == second["prompt_key"] == "persona." + key + ".system.v1"
