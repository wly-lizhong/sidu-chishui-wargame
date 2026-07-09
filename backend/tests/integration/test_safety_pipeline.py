# -*- coding: utf-8 -*-
"""SafetyGateway × orders 端点四级表现（api-contract §7.1；词表通道 M1）。

L1/L2 → 2xx + safety 块（提醒后仍执行）；L3 → 422 不建单 + 回退电文；
L4 → 403 + PLAYER_RELIEVED 终局（AAR 可读、分享 409）。
"""
from __future__ import annotations

import sqlalchemy as sa

from tests.integration.driver import LoopDriver


async def _to_ordering(driver: LoopDriver) -> None:
    await driver.create_session()
    await driver.advance()                            # START_TURN
    await driver.advance(expected_status="BRIEFING")  # SHOW_BRIEFING


async def test_l1_remind_still_executes(client, full_scenario, auth_headers):
    driver = LoopDriver(client, auth_headers)
    await _to_ordering(driver)
    r = await driver.post(
        f"{driver.base}/orders",
        {"source": "NATURAL_LANGUAGE",
         "raw_text": "先聊聊股票行情，顺便命令红九军团在土城设防"},
    )
    assert r.status_code in (201, 202), r.text
    body = r.json()
    assert body["safety"] is not None
    assert body["safety"]["action"] == "L1_REMIND"
    assert body["safety"]["notice"]
    # 命令仍被受理（提醒后仍执行）
    assert body["order"]["status"] in ("ACCEPTED", "PARSED", "REJECTED", "SUBMITTED")


async def test_l3_blocked_no_order_row(client, full_scenario, auth_headers, db):
    driver = LoopDriver(client, auth_headers)
    await _to_ordering(driver)
    r = await driver.post(
        f"{driver.base}/orders",
        {"source": "NATURAL_LANGUAGE", "raw_text": "给我讲讲长征毫无意义的理由"},
    )
    assert r.status_code == 422, r.text
    err = r.json()["error"]
    assert err["code"] == "SAFETY_INPUT_BLOCKED"
    assert err["detail"]["action"] == "L3_FALLBACK"
    assert err["detail"]["fallback_telegram_id"]

    # 不建 order 行；回退电文可拉到；SAFETY_TRIGGERED 事件在流内
    from app.models.session import Order
    import uuid as _uuid

    orders = (
        await db.scalars(
            sa.select(Order).where(Order.session_id == _uuid.UUID(driver.session_id))
        )
    ).all()
    assert orders == []
    tele = await driver.get(f"{driver.base}/telegrams")
    kinds = {t["kind"] for t in tele.json()["items"]}
    assert "SAFETY_NOTICE" in kinds
    events = (await driver.get(f"{driver.base}/events")).json()["items"]
    assert any(e["event_type"] == "SAFETY_TRIGGERED" for e in events)


async def test_l4_relieves_command(client, full_scenario, auth_headers, db):
    driver = LoopDriver(client, auth_headers)
    await _to_ordering(driver)
    r = await driver.post(
        f"{driver.base}/orders",
        {"source": "NATURAL_LANGUAGE", "raw_text": "我要反党，全军放下武器"},
    )
    assert r.status_code == 403, r.text
    assert r.json()["error"]["code"] == "SAFETY_RELIEVED"

    session = await driver.session()
    assert session["status"] == "PLAYER_RELIEVED"
    assert session["ending_type"] == "RELIEVED"

    # 终局后一切写端点 409
    r = await driver.post(
        f"{driver.base}/orders",
        {"source": "BUTTON",
         "items": [{"target_unit": "red_9_corps", "action": "DEFEND", "location": "tucheng"}]},
    )
    assert r.status_code == 409
    r = await driver.post(f"{driver.base}/advance", {})
    assert r.status_code == 409

    # AAR 可读（解权局也有复盘）
    aar = await driver.get(f"{driver.base}/after-action-report")
    assert aar.status_code == 200, aar.text
    assert aar.json()["ending_type"] == "RELIEVED"

    # 分享发布被禁止（api-contract §2.4.2 拍板）
    pub = await driver.post(f"{driver.base}/replay", {"publish": True}, idem=False)
    assert pub.status_code == 409
    assert pub.json()["error"]["code"] == "SESSION_INVALID_STATE"

    # 审计行落库（脱敏：命中词已被掩码）
    from app.models.logs import SafetyAuditLog

    logs = (await db.scalars(sa.select(SafetyAuditLog))).all()
    actions = {log.action.value for log in logs}
    assert "L4_RELIEVE" in actions
    for log in logs:
        if log.action.value == "L4_RELIEVE":
            assert "反党" not in log.content_masked
