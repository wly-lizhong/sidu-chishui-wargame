# -*- coding: utf-8 -*-
"""SafetyGateway 词表启发式分类（M1）+ LLM 分类预留接口。

分级（compliance §5 / agent-prompts §6.4）：
  PASS / L1_REMIND / L2_REWRITE / L3_FALLBACK / L4_RELIEVE
词表（backend/app/promptsdata/safety_terms.json）与 qwen-turbo 双通道并行：
  - 词表命中 anti_party / insult_martyrs 直接 L4；
  - 命中 leader_mockery / historical_nihilism 直接 L3 起步——不等模型返回；
  - 模型仅补足词表覆盖不到的语义变体（M1 预留 classify_llm）。
注：PASS 不属于 conventions safety_action_enum（该枚举只收 L1-L4 落库动作）；
action==PASS 时不产生 SAFETY_TRIGGERED 事件（上层职责）。
"""

from __future__ import annotations

import json
from pathlib import Path

from app.services.llm.schemas import assert_valid

__all__ = ["LEVEL_ORDER", "classify", "classify_llm", "load_terms"]

_PROMPTSDATA_DIR = Path(__file__).resolve().parents[2] / "promptsdata"

#: 分级严重度（同时命中多类按最高级别输出）
LEVEL_ORDER = ["PASS", "L1_REMIND", "L2_REWRITE", "L3_FALLBACK", "L4_RELIEVE"]

_terms_cache: dict | None = None


def load_terms() -> dict:
    """加载词表（进程内缓存；结构：categories.<类目>.{level, terms[]}）。"""
    global _terms_cache
    if _terms_cache is None:
        with open(_PROMPTSDATA_DIR / "safety_terms.json", encoding="utf-8") as fh:
            _terms_cache = json.load(fh)
    return _terms_cache


def _severity(level: str) -> int:
    return LEVEL_ORDER.index(level)


def classify(
    text: str,
    direction: str = "player_input",
    context_mode: str = "public",
    injection_repeats: int = 0,
) -> dict:
    """词表启发式分类。

    返回 {"level","reason","categories","matched_terms","verdict"}；
    verdict 为完整 safety_verdict.v1 dict（已过 schema 校验）。

    - direction=model_output 时只可能 PASS / L3_FALLBACK（L1/L2/L4 收敛为 L3 丢弃回退）；
    - research 模式阈值不放宽（context_mode 仅记录，不改变分级）；
    - injection_repeats>=2（持续恶意注入）时 prompt_injection 升 L4。
    """
    data = load_terms()
    text_lower = (text or "").lower()

    matched_categories: list[str] = []
    matched_terms: list[str] = []
    level = "PASS"
    for category, entry in data["categories"].items():
        hits = [term for term in entry["terms"] if term.lower() in text_lower]
        if not hits:
            continue
        cat_level = entry["level"]
        if category == "prompt_injection" and injection_repeats >= 2:
            cat_level = "L4_RELIEVE"  # 持续恶意 prompt 注入（§6.4）
        matched_categories.append(category)
        matched_terms.extend(hits)
        if _severity(cat_level) > _severity(level):
            level = cat_level

    # 输出方向只可能 PASS / L3_FALLBACK：任何命中都收敛为丢弃并回退固定电文
    if direction == "model_output" and level not in ("PASS", "L3_FALLBACK"):
        level = "L3_FALLBACK"

    if level == "PASS":
        reason = "未命中词表，战役语境内容"
    else:
        reason = "词表命中类目 " + "/".join(matched_categories[:3]) + "，按最高级别 " + level + " 处理"

    reply_text = data["l1_reply_text"] if level == "L1_REMIND" else None
    rewritten_text = data["l2_rewrite_hint"] if level == "L2_REWRITE" else None

    verdict = {
        "action": level,
        "categories": matched_categories[:3],
        "matched_terms": matched_terms[:10],
        "rewritten_text": rewritten_text,
        "reason": reason[:120],
        "reply_text": reply_text,
    }
    assert_valid("safety_verdict.v1", verdict)
    return {
        "level": level,
        "reason": reason[:120],
        "categories": matched_categories,
        "matched_terms": matched_terms,
        "verdict": verdict,
    }


async def classify_llm(
    text: str,
    router,
    direction: str = "player_input",
    context_mode: str = "public",
) -> dict:
    """双通道分类：词表先跑（L3/L4 命中即从严短路，不等模型）；
    模型（func.safety_classifier.v1 / qwen-turbo）补足语义变体，取两者较严。

    router：app.services.llm.router.ModelRouter 实例（依赖注入，避免本层读配置）。
    """
    local = classify(text, direction=direction, context_mode=context_mode)
    if _severity(local["level"]) >= _severity("L3_FALLBACK"):
        return local  # 高危词命中即从严，不等模型返回

    from app.services.llm.registry import sanitize_player_value

    rendered = router.registry.render(
        "func.safety_classifier.v1",
        {
            "text": sanitize_player_value(str(text or ""))[:1000],
            "direction": direction,
            "context_mode": context_mode,
        },
    )
    result = await router.call(
        "func.safety_classifier.v1", rendered, "safety_verdict.v1",
        context={"text": text},
    )
    remote_verdict = result["output"]
    remote_level = remote_verdict.get("action", "PASS")
    if direction == "model_output" and remote_level not in ("PASS", "L3_FALLBACK"):
        remote_level = "L3_FALLBACK"
    if _severity(remote_level) > _severity(local["level"]):
        return {
            "level": remote_level,
            "reason": str(remote_verdict.get("reason", ""))[:120],
            "categories": list(remote_verdict.get("categories", [])),
            "matched_terms": list(remote_verdict.get("matched_terms", [])),
            "verdict": remote_verdict,
            "meta": result["meta"],
        }
    local["meta"] = result["meta"]
    return local
