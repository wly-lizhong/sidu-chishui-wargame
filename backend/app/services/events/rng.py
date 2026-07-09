"""确定性随机流（工程铁律 j：一切随机可复现）。

统一入口：`turn_rng(rng_seed, turn)` → `random.Random(f"{rng_seed}:{turn}")`。
字符串种子跨进程/跨平台稳定（CPython 对 str 种子做 sha512 混合，不依赖 PYTHONHASHSEED）。
所有误译 / 误传 / 战斗浮动只允许取自该 rng；禁止裸 random.random()。
"""
from __future__ import annotations

import random


def turn_rng(rng_seed: int, turn: int) -> random.Random:
    """某回合的确定性随机流。同 (seed, turn) 必产生同一序列。"""
    return random.Random(f"{rng_seed}:{turn}")


def scoped_rng(rng_seed: int, *scope: object) -> random.Random:
    """更细粒度的确定性随机流（如 engagement/tick 级）：scope 逐段拼进种子。"""
    key = ":".join(str(s) for s in (rng_seed, *scope))
    return random.Random(key)
