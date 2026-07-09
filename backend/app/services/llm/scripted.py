# -*- coding: utf-8 -*-
"""领袖公开版文案库（SCRIPTED_PUBLIC，agent-prompts §5）。

公开模式下 mao_zedong / zhou_enlai 无实时 LLM 调用路径——本模块只有预写文案
查表与触发 DSL 求值，**函数签名里没有 model / provider 参数**（结构性不可达）。
文案条目 seed：backend/app/promptsdata/scripted_lines.json（毛 18 条 + 周 16 条），
全部带 historical_note="剧情化回电，非史实原话"。

触发条件 DSL（§5.1）：原子式 `var op value`，op ∈ {==,!=,>=,<=,>,<}；
`&&` 与、`||` 或（同一表达式内 || 优先级低于 &&）；不使用 eval()。
"""

from __future__ import annotations

import json
from pathlib import Path

__all__ = [
    "SCRIPTED_HISTORICAL_NOTE",
    "eval_trigger",
    "get_entries",
    "load_scripted_lines",
    "pick",
]

_PROMPTSDATA_DIR = Path(__file__).resolve().parents[2] / "promptsdata"

SCRIPTED_HISTORICAL_NOTE = "剧情化回电，非史实原话"

#: 每人每回合最多播出的条数（§5.1）
MAX_LINES_PER_TURN = 2

_lines_cache: list[dict] | None = None


def load_scripted_lines() -> list[dict]:
    """加载文案库（进程内缓存，只读）。"""
    global _lines_cache
    if _lines_cache is None:
        with open(_PROMPTSDATA_DIR / "scripted_lines.json", encoding="utf-8") as fh:
            _lines_cache = json.load(fh)
    return _lines_cache


# --------------------------------------------------------------------------- #
# 触发 DSL 求值（无 eval，白名单比较）
# --------------------------------------------------------------------------- #

_OPS = ("==", "!=", ">=", "<=", ">", "<")  # 长 op 在前，避免 >= 被拆成 >


def _parse_value(raw: str):
    raw = raw.strip()
    if raw == "true":
        return True
    if raw == "false":
        return False
    try:
        return float(raw)
    except ValueError:
        return raw  # 裸标识符按字符串（unit_id/location_id/事件类型/干预 key 等）


def _eval_atom(atom: str, state: dict) -> bool:
    atom = atom.strip()
    for op in _OPS:
        idx = atom.find(op)
        if idx <= 0:
            continue
        var = atom[:idx].strip()
        expected = _parse_value(atom[idx + len(op):])
        if var not in state:
            return False  # 变量缺失视为不命中（安全缺省）
        actual = state[var]
        if isinstance(expected, bool):
            actual = bool(actual)
        elif isinstance(expected, float):
            try:
                actual = float(actual)
            except (TypeError, ValueError):
                return False
        else:
            actual = str(actual)
        if op == "==":
            return actual == expected
        if op == "!=":
            return actual != expected
        if op == ">=":
            return actual >= expected
        if op == "<=":
            return actual <= expected
        if op == ">":
            return actual > expected
        if op == "<":
            return actual < expected
    return False  # 无法解析的原子式不命中


def _eval_expr(expr: str, state: dict) -> bool:
    """`||` 分组后每组内 `&&` 全真则组真；任一组真则表达式真。"""
    for or_part in expr.split("||"):
        and_parts = [p for p in or_part.split("&&") if p.strip()]
        if and_parts and all(_eval_atom(p, state) for p in and_parts):
            return True
    return False


def eval_trigger(trigger: dict, state: dict) -> bool:
    """trigger = {"all": [expr, ...]}：列表内各表达式全部为真才命中。"""
    exprs = trigger.get("all", [])
    if not exprs:
        return False
    return all(_eval_expr(expr, state) for expr in exprs)


# --------------------------------------------------------------------------- #
# 查表接口（供规则引擎调用；本层不判 cooldown 落库，只提供字段）
# --------------------------------------------------------------------------- #

def get_entries(commander_id: str, node_key: str | None = None) -> list[dict]:
    """按人物（可选按节点）取全部文案条目。"""
    result = []
    for entry in load_scripted_lines():
        if entry["commander_id"] != commander_id:
            continue
        if node_key is not None and entry["node_key"] != node_key:
            continue
        result.append(entry)
    return result


def pick(
    commander_id: str,
    node_key: str,
    state: dict,
    exclude_entry_ids: set | None = None,
    limit: int = 1,
) -> list[dict]:
    """选出当前时机应播的文案条目。

    - 触发条件命中的条目按 priority 降序（同分按 entry_id 字典序稳定），
      同一时机取 limit 条（缺省 1，§5.1）；
    - exclude_entry_ids：本回合已播 / 冷却中的条目（cooldown、max_plays
      的账由规则引擎按 game_events 记，本层无状态）。
    """
    exclude = exclude_entry_ids or set()
    hits = [
        entry
        for entry in get_entries(commander_id, node_key)
        if entry["entry_id"] not in exclude and eval_trigger(entry["trigger"], state)
    ]
    hits.sort(key=lambda e: (-int(e.get("priority", 0)), e["entry_id"]))
    picked = hits[: max(0, limit)]
    # 出口断言：领袖公开文案必须带剧情化标注（合规硬约束）
    for entry in picked:
        if entry.get("historical_note") != SCRIPTED_HISTORICAL_NOTE:
            raise ValueError("scripted 条目缺失剧情化标注: " + entry["entry_id"])
    return picked
