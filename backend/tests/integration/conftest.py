# -*- coding: utf-8 -*-
"""集成测试夹具（mvp-build-spec §7.2）。

- 关键闭环测试用 sqlite 内存库直跑（复用 tests/conftest 的 client/db 夹具），
  任何机器无 PG/Redis 也全绿；
- `@pytest.mark.integration` 标记的用例需要本机 PG(5433)，无环境自动 skip；
- `full_scenario`：把 backend/app/data 五 JSON（真实 seed）灌入测试库——
  与 scripts/load_seeds.py 共用同一批 upsert/校验函数（seed 打通验收）。
"""
from __future__ import annotations

import json
import socket
import sys
from pathlib import Path

import pytest

BACKEND_ROOT = Path(__file__).resolve().parents[2]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from scripts import load_seeds as ls  # noqa: E402

DATA_DIR = BACKEND_ROOT / "app" / "data"


def _pg_available() -> bool:
    try:
        socket.create_connection(("localhost", 5433), timeout=1).close()
        return True
    except OSError:
        return False


def pytest_collection_modifyitems(config, items):
    if _pg_available():
        return
    skip = pytest.mark.skip(reason="integration: PostgreSQL(5433) 未启动，自动跳过")
    for item in items:
        # 注意：目录名 integration 也会进 item.keywords，必须查显式 marker
        if item.get_closest_marker("integration") is not None:
            item.add_marker(skip)


def load_seed_docs() -> dict:
    files = ls._collect_files(DATA_DIR)
    return {kind: json.loads(path.read_text(encoding="utf-8")) for kind, path in files.items()}


@pytest.fixture
async def full_scenario(db_sessionmaker):
    """真实 seed 五 JSON 入库（交叉校验 + 幂等 upsert，load_seeds 同一代码路径）。"""
    docs = load_seed_docs()
    ls.validate(docs)
    async with db_sessionmaker() as db:
        await ls.upsert_commanders(db, docs["commanders"]["entries"])
        scenario, _ = await ls.upsert_scenario(db, docs["scenario"])
        await ls.upsert_locations(db, scenario.id, docs["locations"]["entries"])
        await ls.upsert_units(db, scenario.id, docs["units"]["entries"])
        if "claims" in docs:
            await ls.upsert_claims(db, docs["claims"]["entries"])
        await db.commit()
        await db.refresh(scenario)
        return scenario


@pytest.fixture
def ws_capture(monkeypatch):
    """捕获全部 WS 广播帧（manager.publish 打桩），供红队扫描与时序断言。"""
    from app.ws import manager as manager_mod

    frames: list[dict] = []
    original = manager_mod.manager.publish

    async def _record(session_id, msg_type, payload, event_seq=None):
        frames.append(manager_mod.envelope(msg_type, session_id, payload, event_seq))
        await original(session_id, msg_type, payload, event_seq)

    monkeypatch.setattr(manager_mod.manager, "publish", _record)
    return frames
