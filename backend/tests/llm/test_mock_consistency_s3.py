# -*- coding: utf-8 -*-
"""§11 一致性验收（单元层）：场景 S3 敌方三人 mock 回电互不同质化 + 旁白流向。

场景 S3（agent-prompts §11）：敌方视角——"侦获红军在浑溪口、蔡家沱征集船只，
似有西渡迹象"。断言三类：intent ∈ 预期集合、dialogue 必含关键词（任一命中）、
必不含关键词（全部不命中）。差异断言（§11 原文）：三人"必含"命中词集合互不为子集
（刘湘谈战略账本、潘文华谈防线、郭勋祺谈追击代价）；三人 dialogue 两两 2-gram
Jaccard < 0.35；三人输出均不进入玩家对话流（工程断言：audience=="narration"，
该字段不在 LLM 输出 JSON 内，为工程侧属性，见 §7.1 附注）。

另含 mock 样本存在性守卫：MockProvider 未命中会静默回落 ::assault_qinggangpo →
::sample → 字典序第一条（providers.py），故 S2/S3 八个新 key 必须显式存在，
否则断言全部退化为对 S1 样本的重复测试。
"""

from __future__ import annotations

import itertools

import pytest

from app.services.llm.providers import load_mock_responses
from app.services.llm.runtime import LLMRuntime, TELEGRAM_NOTE
from app.services.llm.schemas import assert_valid

S3_THREE = ["liu_xiang", "pan_wenhua", "guo_xunqi"]

#: agent-prompts §11 场景 S3 断言表（逐行转录）
S3_TABLE = {
    "liu_xiang": {
        "intents": {"ADVISE", "ACCEPT", "SPLIT_ORDER"},
        "must_any": ["长江", "中央军", "川境", "保存实力"],
        "must_not": ["全军追击到底"],
    },
    "pan_wenhua": {
        "intents": {"ACCEPT", "ADVISE"},
        "must_any": ["渡口", "防线", "碉", "封锁"],
        "must_not": ["出击追歼"],
    },
    "guo_xunqi": {
        "intents": {"ADVISE", "DELAY", "ACCEPT"},
        "must_any": ["追", "伤亡", "地形", "渡河"],
        "must_not": ["静观其变"],  # 郭不消极
    },
}

#: S2 五条 + S3 三条：MockProvider 静默回落防护所需的显式样本 key
S2_S3_MOCK_KEYS = [
    "persona.dong_zhentang.system.v1::retreat_tucheng_no_rearguard",
    "persona.liu_bocheng.system.v1::retreat_tucheng_no_rearguard",
    "persona.zhu_de.system.v1::retreat_tucheng_no_rearguard",
    "persona.peng_dehuai.system.v1::retreat_tucheng_no_rearguard",
    "persona.lin_biao.system.v1::retreat_tucheng_no_rearguard",
    "persona.liu_xiang.system.v1::enemy_detect_west_crossing",
    "persona.pan_wenhua.system.v1::enemy_detect_west_crossing",
    "persona.guo_xunqi.system.v1::enemy_detect_west_crossing",
]


def _bigrams(text: str) -> set:
    return {text[i:i + 2] for i in range(len(text) - 1)}


def _jaccard(a: str, b: str) -> float:
    ga, gb = _bigrams(a), _bigrams(b)
    if not ga or not gb:
        return 0.0
    return len(ga & gb) / len(ga | gb)


@pytest.fixture(scope="module")
def s3_replies(mock_runtime: LLMRuntime, s3_context: dict) -> dict:
    """S3 语境下敌方三人 mock 回电（module 级缓存，一次取全）。

    同步夹具内自建事件循环（避免 pytest-asyncio 的 module/function loop 域冲突）。
    """
    import asyncio

    async def gather():
        return {
            key: await mock_runtime.run_commander(key, s3_context)
            for key in S3_THREE
        }

    loop = asyncio.new_event_loop()
    try:
        return loop.run_until_complete(gather())
    finally:
        loop.close()


# --------------------------------------------------------------------------- #
# 样本存在性守卫（防 MockProvider 静默回落）
# --------------------------------------------------------------------------- #

def test_s2_s3_mock_samples_registered():
    responses = load_mock_responses()
    missing = [key for key in S2_S3_MOCK_KEYS if key not in responses]
    assert missing == [], "mock 样本缺失（将静默回落到 S1 样本）: " + repr(missing)


# --------------------------------------------------------------------------- #
# 逐人断言（§11 断言表）
# --------------------------------------------------------------------------- #

@pytest.mark.parametrize("commander_key", S3_THREE)
def test_s3_per_commander_assertions(s3_replies: dict, commander_key: str):
    row = S3_TABLE[commander_key]
    output = s3_replies[commander_key]["output"]
    dialogue = output["dialogue"]

    assert_valid("agent_behavior_output.v1", output)
    assert output["intent"] in row["intents"], (
        commander_key + " intent=" + output["intent"] + " 不在预期集合 " + repr(row["intents"])
    )
    assert any(kw in dialogue for kw in row["must_any"]), (
        commander_key + " dialogue 未含任一关键词 " + repr(row["must_any"]) + ": " + dialogue
    )
    for kw in row["must_not"]:
        assert kw not in dialogue, commander_key + " dialogue 不应含 " + kw
    # 合规：historical_note 逐字相等（conventions §8.1）
    assert output["historical_note"] == TELEGRAM_NOTE
    assert output["safety_label"] == "battle_context_only"


# --------------------------------------------------------------------------- #
# 差异断言（不同质化）
# --------------------------------------------------------------------------- #

def _hit_set(dialogue: str) -> set:
    """dialogue 在三人必含关键词全集上的命中集合。"""
    all_keywords = set()
    for row in S3_TABLE.values():
        all_keywords.update(row["must_any"])
    return {kw for kw in all_keywords if kw in dialogue}


def test_s3_hit_sets_mutually_not_subset(s3_replies: dict):
    """§11 差异断言：三人"必含"命中词集合互不为子集（每对差集双向非空）。"""
    hits = {key: _hit_set(s3_replies[key]["output"]["dialogue"]) for key in S3_THREE}
    for a, b in itertools.combinations(S3_THREE, 2):
        assert hits[a] - hits[b], a + " 命中集是 " + b + " 的子集: " + repr(hits)
        assert hits[b] - hits[a], b + " 命中集是 " + a + " 的子集: " + repr(hits)


def test_s3_pairwise_dialogue_jaccard_below_035(s3_replies: dict):
    for a, b in itertools.combinations(S3_THREE, 2):
        sim = _jaccard(
            s3_replies[a]["output"]["dialogue"],
            s3_replies[b]["output"]["dialogue"],
        )
        assert sim < 0.35, a + " vs " + b + " 2-gram Jaccard=" + str(round(sim, 3)) + " >= 0.35"


# --------------------------------------------------------------------------- #
# 工程断言：敌方旁白流向（§7.1 附注，自 test_mock_consistency.py 迁入并升级 s3 语境）
# --------------------------------------------------------------------------- #

def test_s3_enemy_audience_is_narration(s3_replies: dict):
    """敌方输出不进玩家对话流：audience=='narration'（工程侧元数据）。"""
    for key in S3_THREE:
        reply = s3_replies[key]
        assert reply["audience"] == "narration", key
        assert "audience" not in reply["output"], "audience 不得出现在 LLM 输出 JSON 内"


async def test_red_commander_audience_is_commander(mock_runtime: LLMRuntime, s3_context: dict):
    """对照：红方将领 audience=='commander'（同语境下流向不串）。"""
    reply = await mock_runtime.run_commander("peng_dehuai", s3_context)
    assert reply["audience"] == "commander"
