# -*- coding: utf-8 -*-
"""回放确定性（工程铁律 j / mvp-build-spec §7.4）。

① 同 rng_seed 两局（HTTP 全链路，advance-only → 史实脚本驱动）逐 seq 对比事件流
   （event_type/actor/visibility/payload；telegram_id 为跨局 BIGSERIAL 非确定量，
   对比时归一化）与最终快照 state_hash 完全一致；
② 任取一局：从 seq=1 reduce 至每个 snapshot 点，与落库 snapshot 深比较相等
   （事件是唯一事实源，append-only 可重放）。
"""
from __future__ import annotations

import copy
import uuid

import pytest
import sqlalchemy as sa

from tests.integration.driver import LoopDriver

FIXED_SEED = 4242424242


@pytest.fixture
def fixed_rng_seed(monkeypatch):
    from app.api import sessions as sessions_mod

    monkeypatch.setattr(sessions_mod, "_new_rng_seed", lambda: FIXED_SEED)


def _normalize_payload(payload):
    """telegram_id 是全库 BIGSERIAL（跨 session 递增），确定性对比时归一化。"""
    payload = copy.deepcopy(payload)

    def _walk(obj):
        if isinstance(obj, dict):
            for k in list(obj):
                if k in ("telegram_id", "replay_id"):
                    obj[k] = "<id>"
                else:
                    _walk(obj[k])
        elif isinstance(obj, list):
            for item in obj:
                _walk(item)

    _walk(payload)
    return payload


async def _run_to_end(driver: LoopDriver) -> str:
    sid = await driver.create_session()
    for _ in range(1, 10):
        session = await driver.session()
        if session["status"] in ("FINISHED_VICTORY", "FINISHED_FAILURE", "REVIEW"):
            break
        await driver.advance()                               # START_TURN
        await driver.advance(expected_status="BRIEFING")     # SHOW_BRIEFING
        await driver.advance()                               # RESOLVE_TURN（无人工命令 → 史实脚本）
    return sid


async def _events_of(db, session_id: str):
    from app.models.events import GameEvent

    rows = (
        await db.scalars(
            sa.select(GameEvent)
            .where(GameEvent.session_id == uuid.UUID(session_id))
            .order_by(GameEvent.seq)
        )
    ).all()
    return rows


async def test_same_seed_twice_identical(
    client, full_scenario, auth_headers, db, fixed_rng_seed
):
    d1 = LoopDriver(client, auth_headers)
    d2 = LoopDriver(client, auth_headers)
    sid1 = await _run_to_end(d1)
    sid2 = await _run_to_end(d2)

    s1 = await d1.session()
    s2 = await d2.session()
    assert s1["status"] == s2["status"]
    assert s1["ending_type"] == s2["ending_type"]
    assert s1["score"] == s2["score"]

    rows1 = await _events_of(db, sid1)
    rows2 = await _events_of(db, sid2)
    assert len(rows1) == len(rows2), (len(rows1), len(rows2))
    for r1, r2 in zip(rows1, rows2):
        assert r1.seq == r2.seq
        assert r1.turn == r2.turn, (r1.seq, r1.event_type)
        assert r1.event_type == r2.event_type, (r1.seq, r1.event_type, r2.event_type)
        assert r1.actor == r2.actor
        assert r1.visibility == r2.visibility
        p1, p2 = _normalize_payload(r1.payload), _normalize_payload(r2.payload)
        if r1.event_type == "SESSION_CREATED":
            p1.pop("user_id", None), p2.pop("user_id", None)  # 两局同用户其实相同，防御性
        assert p1 == p2, (r1.seq, r1.event_type)

    # 最终快照 state_hash 逐字节一致
    from app.models.session import GameStateSnapshot

    async def _final_hash(sid):
        row = await db.scalar(
            sa.select(GameStateSnapshot)
            .where(GameStateSnapshot.session_id == uuid.UUID(sid))
            .order_by(GameStateSnapshot.event_seq.desc())
            .limit(1)
        )
        return row.state_hash

    assert await _final_hash(sid1) == await _final_hash(sid2)


async def test_reduce_stream_matches_every_snapshot(
    client, full_scenario, auth_headers, db, fixed_rng_seed
):
    """事件流从 seq=1 reduce 至每个 snapshot 点 == 落库 snapshot（回放验收）。"""
    from app.models.scenario import Scenario
    from app.models.session import GameStateSnapshot
    from app.services.events.reducer import apply_event
    from app.services.game.state import scenario_ctx

    driver = LoopDriver(client, auth_headers)
    sid = await _run_to_end(driver)

    scenario = await db.scalar(sa.select(Scenario).where(Scenario.code == "yidu_chishui"))
    ctx = await scenario_ctx(db, scenario)
    rows = await _events_of(db, sid)
    snapshots = (
        await db.scalars(
            sa.select(GameStateSnapshot)
            .where(GameStateSnapshot.session_id == uuid.UUID(sid))
            .order_by(GameStateSnapshot.event_seq)
        )
    ).all()
    assert snapshots, "至少应有 MANUAL/TURN_START/TURN_END/FINAL 快照"
    snap_by_seq = {s.event_seq: s for s in snapshots}
    kinds = {s.kind.value for s in snapshots}
    assert {"MANUAL", "TURN_START", "TURN_END", "FINAL"} <= kinds, kinds

    state = None
    for row in rows:
        state = apply_event(
            state,
            {
                "event_type": row.event_type,
                "turn": row.turn,
                "visibility": row.visibility.value,
                "payload": row.payload,
            },
            ctx,
        )
        snap = snap_by_seq.get(row.seq)
        if snap is not None:
            assert state == snap.state, f"seq={row.seq} kind={snap.kind} 回放不一致"
