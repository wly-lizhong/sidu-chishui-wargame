"""canonical JSON → sha256（game_state_snapshots.state_hash / LLM 缓存 key 成分）。"""
from __future__ import annotations

import hashlib
import json
from typing import Any


def canonical_json(obj: Any) -> str:
    """确定性序列化：键排序、无空白、保留非 ASCII 原文。"""
    return json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def state_hash(state: dict) -> str:
    return hashlib.sha256(canonical_json(state).encode("utf-8")).hexdigest()
