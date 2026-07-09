# -*- coding: utf-8 -*-
"""API 冒烟：guest → create session → snapshot / events / telegrams。

重点契约：
- 快照响应递归无任何 engine/私有键（真实敌情结构性不出网，工程铁律 h）；
- 敌军真值 10000 不出现在任何响应角落；
- events 的 visibility 强制过滤（SERVER 占号不返回）与 after_seq 增量拉取；
- 归属校验一律 404 SESSION_NOT_FOUND；统一错误信封；
- 0001 迁移的枚举清单与 app.models.enums.PG_ENUMS 一字不差。
"""
from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

from app.services.events import event_types as et
from app.services.events.append import append_events

BACKEND_DIR = Path(__file__).resolve().parents[1]

# 私有/真值标识：任何玩家侧响应中作为 JSON 键出现即违规（data-model §6.2-5）
FORBIDDEN_KEYS = {
    "engine", "rng_seed", "rng_state", "real_troop", "multiplier",
    "mistranslation_ledger", "mistranslation", "enemy_ai_memo", "pressure_clock",
    "true_strength", "displayed_low", "displayed_high", "confidence_inflation",
    "last_event_seq", "idempotency_key", "llm_call_log_id", "parse_llm_call_id",
    "config", "scripted_events", "transition_rules",
}
ENEMY_REAL_TROOP = 10000  # conftest 最小剧本里郭部真值


def _scan_forbidden(obj, path="$"):
    """递归收集违规键与真值数字出现位置。"""
    hits = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k in FORBIDDEN_KEYS:
                hits.append(f"key {k} at {path}")
            hits.extend(_scan_forbidden(v, f"{path}.{k}"))
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            hits.extend(_scan_forbidden(v, f"{path}[{i}]"))
    elif isinstance(obj, (int, float)) and not isinstance(obj, bool):
        if obj == ENEMY_REAL_TROOP:
            hits.append(f"enemy real troop {ENEMY_REAL_TROOP} at {path}")
    return hits


async def _create_session(client, auth_headers, **kwargs):
    resp = await client.post(
        "/api/sessions",
        json={"scenario_code": "yidu_chishui", "mode": "STANDARD"},
        headers=auth_headers,
        **kwargs,
    )
    assert resp.status_code == 201, resp.text
    return resp.json()["session"]


# ---------------------------------------------------------------- 基础

async def test_health(client):
    resp = await client.get("/api/health")
    assert resp.status_code == 200
    body = resp.json()
    assert set(body) == {"status", "db", "redis"}


async def test_auth_required_envelope(client):
    resp = await client.get("/api/me")
    assert resp.status_code == 401
    err = resp.json()["error"]
    assert err["code"] == "AUTH_MISSING_TOKEN"
    assert set(err) == {"code", "message", "detail", "request_id"}


async def test_invalid_token_rejected(client):
    resp = await client.get("/api/me", headers={"Authorization": "Bearer gt_bogus"})
    assert resp.status_code == 401
    assert resp.json()["error"]["code"] == "AUTH_INVALID_TOKEN"


async def test_guest_then_me(client, auth_headers):
    resp = await client.get("/api/me", headers=auth_headers)
    assert resp.status_code == 200
    body = resp.json()
    assert body["user"]["kind"] == "GUEST"
    assert body["settings"]["research_mode"] is False
    assert body["quotas"]["daily_sessions_used"] == 0


# ---------------------------------------------------------------- 剧本

async def test_scenarios_list_and_detail(client, auth_headers, mini_scenario):
    resp = await client.get("/api/scenarios", headers=auth_headers)
    assert resp.status_code == 200
    items = resp.json()["items"]
    assert len(items) == 1
    assert items[0]["code"] == "yidu_chishui"

    detail = await client.get(f"/api/scenarios/{items[0]['id']}", headers=auth_headers)
    assert detail.status_code == 200
    body = detail.json()
    assert len(body["nodes"]) == 2
    assert len(body["locations"]) == 3
    # config / scripted_events / transition_rules 防剧透不出网
    assert _scan_forbidden(body) == []


# ---------------------------------------------------------------- 建局 → 快照

async def test_create_session_snapshot_no_private_leak(client, auth_headers, mini_scenario):
    session = await _create_session(client, auth_headers)
    assert session["status"] == "CREATED"
    assert session["current_turn"] == 1
    assert session["latest_event_seq"] == 1
    assert session["scenario"]["code"] == "yidu_chishui"
    assert _scan_forbidden(session) == []

    sid = session["id"]
    meta = await client.get(f"/api/sessions/{sid}", headers=auth_headers)
    assert meta.status_code == 200

    snap = await client.get(f"/api/sessions/{sid}/snapshot", headers=auth_headers)
    assert snap.status_code == 200, snap.text
    body = snap.json()
    assert body["session_id"] == sid
    assert body["turn"] == 1
    assert body["node_key"] == "occupy_tucheng"
    assert body["session_status"] == "CREATED"
    assert body["basis"]["event_seq"] == 1
    assert body["latest_event_seq"] == 1

    pv = body["player_view"]
    # 己方全透明，敌军条目结构性不存在
    assert [u["unit_key"] for u in pv["units"]] == ["red_3_corps"]
    assert pv["enemy_estimates"] == []
    assert pv["signal_capacity"] == {"turn_capacity": 10, "used": 0,
                                     "overloaded": False, "delay_chance": 0.0}
    assert pv["crossing_assets"]["sites"][0]["location_key"] == "hunxikou"
    assert pv["council"]["active"] is False

    # 递归扫描：无 engine/私有键、无敌军真值 10000（工程铁律 h）
    hits = _scan_forbidden(body)
    assert hits == [], f"玩家侧响应泄漏：{hits}"


async def test_session_quota_incremented(client, auth_headers, mini_scenario):
    await _create_session(client, auth_headers)
    me = await client.get("/api/me", headers=auth_headers)
    assert me.json()["quotas"]["daily_sessions_used"] == 1


async def test_create_session_idempotency_replay(client, auth_headers, mini_scenario):
    headers = {**auth_headers, "Idempotency-Key": "idem-create-001"}
    first = await client.post(
        "/api/sessions", json={"scenario_code": "yidu_chishui"}, headers=headers
    )
    assert first.status_code == 201
    second = await client.post(
        "/api/sessions", json={"scenario_code": "yidu_chishui"}, headers=headers
    )
    assert second.status_code == 201
    assert second.headers.get("Idempotency-Replayed") == "true"
    assert first.json()["session"]["id"] == second.json()["session"]["id"]


async def test_unknown_scenario_404(client, auth_headers, mini_scenario):
    resp = await client.post(
        "/api/sessions", json={"scenario_code": "no_such_code"}, headers=auth_headers
    )
    assert resp.status_code == 404
    assert resp.json()["error"]["code"] == "SESSION_SCENARIO_NOT_FOUND"


async def test_research_mode_requires_confirmation(client, auth_headers, mini_scenario):
    resp = await client.post(
        "/api/sessions",
        json={"scenario_code": "yidu_chishui", "mode": "RESEARCH"},
        headers=auth_headers,
    )
    assert resp.status_code == 428
    assert resp.json()["error"]["code"] == "SAFETY_RESEARCH_CONFIRM_REQUIRED"


# ---------------------------------------------------------------- 归属校验

async def test_ownership_cross_user_404(client, auth_headers, mini_scenario):
    session = await _create_session(client, auth_headers)

    other = await client.post(
        "/api/auth/guest", json={"device_fingerprint": "fp_other_9876543210fedcba"}
    )
    other_headers = {"Authorization": f"Bearer {other.json()['token']}"}

    for suffix in ("", "/snapshot", "/events", "/telegrams"):
        resp = await client.get(
            f"/api/sessions/{session['id']}{suffix}", headers=other_headers
        )
        assert resp.status_code == 404, suffix
        assert resp.json()["error"]["code"] == "SESSION_NOT_FOUND"


# ---------------------------------------------------------------- events 增量与 visibility

async def test_events_after_seq_incremental(client, auth_headers, mini_scenario):
    session = await _create_session(client, auth_headers)
    sid = session["id"]

    page = await client.get(f"/api/sessions/{sid}/events?after_seq=0", headers=auth_headers)
    assert page.status_code == 200
    body = page.json()
    assert [e["seq"] for e in body["items"]] == [1]
    assert body["items"][0]["event_type"] == "SESSION_CREATED"
    assert body["latest_seq"] == 1
    assert body["has_more"] is False
    # 注：SESSION_CREATED 的 payload 按 data-model §4.5-1 契约含 rng_seed（PLAYER 可见），
    # 不适用快照的私有键扫描；mvp-build-spec 铁律 h 的禁出网标识是 rng_state（引擎随机流游标）。

    tail = await client.get(f"/api/sessions/{sid}/events?after_seq=1", headers=auth_headers)
    assert tail.json()["items"] == []
    assert tail.json()["has_more"] is False

    bad = await client.get(f"/api/sessions/{sid}/events?after_seq=-1", headers=auth_headers)
    assert bad.status_code == 422
    assert bad.json()["error"]["code"] == "VALIDATION_PAGINATION"


async def test_server_events_occupy_seq_but_never_returned(
    client, auth_headers, mini_scenario, db
):
    """SERVER 事件占号不返回（seq 有空洞，客户端只认 latest_seq/has_more）。"""
    import uuid as _uuid

    session = await _create_session(client, auth_headers)
    sid = _uuid.UUID(session["id"])

    await append_events(
        db, sid,
        [
            {"event_type": et.INTEL_MISTRANSLATED, "actor": "RULE_ENGINE",
             "visibility": "SERVER",
             "payload": {"intel_report_id": "r1", "real_troop": ENEMY_REAL_TROOP,
                         "displayed_low": 5000, "displayed_high": 6500,
                         "multiplier": 0.6, "confidence_inflation": 15,
                         "rule_ref": "test"}},
            {"event_type": et.INTEL_RECEIVED, "actor": "RULE_ENGINE",
             "visibility": "PLAYER",
             "payload": {"intel_report_id": "r1", "source": "RADIO_INTERCEPT",
                         "headline": "川军追兵约四个团",
                         "estimate": {"scale_text": "约4个团", "troop_low": 5000,
                                      "troop_high": 6500},
                         "confidence": 82}},
        ],
        turn=1,
    )
    await db.commit()

    page = await client.get(
        f"/api/sessions/{session['id']}/events?after_seq=1", headers=auth_headers
    )
    body = page.json()
    # seq=2 是 SERVER 事件：占号但不可见；只回 seq=3
    assert [e["seq"] for e in body["items"]] == [3]
    assert body["items"][0]["event_type"] == "INTEL_RECEIVED"
    assert body["latest_seq"] == 3
    hits = _scan_forbidden(body)
    assert hits == [], f"事件接口泄漏：{hits}"


# ---------------------------------------------------------------- telegrams

async def test_telegrams_empty_page(client, auth_headers, mini_scenario):
    session = await _create_session(client, auth_headers)
    resp = await client.get(
        f"/api/sessions/{session['id']}/telegrams", headers=auth_headers
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body == {"items": [], "latest_id": 0, "has_more": False}

    conflict = await client.get(
        f"/api/sessions/{session['id']}/telegrams?after_id=1&before_id=2",
        headers=auth_headers,
    )
    assert conflict.status_code == 422
    assert conflict.json()["error"]["code"] == "VALIDATION_PAGINATION"


# ---------------------------------------------------------------- 迁移 × 模型 枚举对齐

def test_migration_enums_match_models():
    """0001 迁移的 _ENUMS 与 app.models.enums.PG_ENUMS 一字不差（34 个，值序一致）。"""
    from app.models.enums import PG_ENUMS

    path = BACKEND_DIR / "alembic" / "versions" / "0001_initial.py"
    spec = importlib.util.spec_from_file_location("migration_0001", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    migration_enums: dict[str, list[str]] = module._ENUMS
    assert set(migration_enums) == set(PG_ENUMS), "枚举类型名集合不一致"
    assert len(migration_enums) == 34
    for name, py_enum in PG_ENUMS.items():
        expected = [member.value for member in py_enum]
        assert migration_enums[name] == expected, f"{name} 值/顺序不一致"
        # 三恒等纪律：name == value 且全大写（A/B/C 单字母同样大写）
        for member in py_enum:
            assert member.name == member.value
            assert member.value == member.value.upper()
