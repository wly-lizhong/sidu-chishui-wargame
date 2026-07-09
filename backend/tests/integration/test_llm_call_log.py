# -*- coding: utf-8 -*-
"""llm_call_logs 落库闭环（sqlite 夹具 + mock LLM + eager）。

BUTTON 令 → run_commander_agents → 每次将领回电落一行 llm_call_logs：
provider=='mock'、prompt_tokens>0、cost_yuan==0（mock 不计价）、
fallback_level==0、status==OK、prompt_hash 64hex；
cost.update WS 帧从 llm_call_logs 聚合（不再恒 0 假数据——calls_count 必须为真）。
"""
from __future__ import annotations

from decimal import Decimal

import pytest
import sqlalchemy as sa

from app.models.enums import LlmCallStatus
from app.models.logs import LlmCallLog
from tests.integration.driver import LoopDriver


@pytest.fixture
async def driver(client, full_scenario, auth_headers):
    return LoopDriver(client, auth_headers)


async def _drive_button_order(driver: LoopDriver) -> None:
    """开局 → BRIEFING → 对红三军团（彭德怀）下 BUTTON 令（触发将领回电）。"""
    await driver.create_session()
    await driver.advance()
    await driver.advance(expected_status="BRIEFING")
    r = await driver.submit_button_order(
        [{"target_unit": "red_3_corps", "action": "DEFEND", "location": "qinggangpo"}]
    )
    assert r.status_code == 201, r.text


async def test_button_order_writes_llm_call_log(driver, db):
    await _drive_button_order(driver)

    rows = (
        await db.scalars(
            sa.select(LlmCallLog).order_by(LlmCallLog.id)
        )
    ).all()
    assert rows, "BUTTON 令回电后 llm_call_logs 必须出行"

    replies = [r for r in rows if r.task_name == "run_commander_agents"]
    assert replies, f"应有 run_commander_agents 行，实际 task_name={[r.task_name for r in rows]}"
    row = replies[0]
    assert row.provider == "mock"
    assert row.model == "mock"
    assert row.prompt_tokens > 0
    assert row.completion_tokens > 0
    assert Decimal(str(row.cost_yuan)) == Decimal("0"), "mock 不计价"
    assert row.fallback_level == 0
    assert row.retry_count == 0
    assert row.status == LlmCallStatus.OK
    assert row.schema_valid is True
    assert len(row.prompt_hash) == 64
    assert row.prompt_key == "persona.peng_dehuai.system.v1"
    assert row.session_id is not None
    assert row.user_id is not None
    # full_scenario 已灌 commanders 档案 → FK 可写；输出 JSON 附带留档
    assert row.commander_key == "peng_dehuai"
    assert isinstance(row.response_json, dict) and row.response_json.get("dialogue")


async def test_cost_update_frame_aggregates_real_logs(driver, db, ws_capture):
    await _drive_button_order(driver)

    frames = [f for f in ws_capture if f.get("type") == "cost.update"]
    assert frames, "回电批后必须发 cost.update 帧"
    payload = frames[-1]["payload"]
    count = await db.scalar(sa.select(sa.func.count(LlmCallLog.id)))
    assert payload["calls_count"] == count and count >= 1, payload
    # mock 档聚合成本恒 0，但必须是聚合口径（六位小数字符串）而非硬编码假数据
    assert payload["session_yuan_total"] == "0.000000"
    assert payload["turn_yuan"] == "0.000000"
    assert payload["degraded"] is False


async def test_nl_order_writes_parse_log(driver, db):
    await driver.create_session()
    await driver.advance()
    await driver.advance(expected_status="BRIEFING")
    r = await driver.post(
        f"{driver.base}/orders",
        {"source": "NATURAL_LANGUAGE", "raw_text": "命令彭德怀红三军团在青杠坡设防"},
    )
    assert r.status_code in (201, 202), r.text

    task_names = set(
        (await db.scalars(sa.select(LlmCallLog.task_name))).all()
    )
    assert "parse_player_order" in task_names, task_names
