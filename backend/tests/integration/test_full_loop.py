# -*- coding: utf-8 -*-
"""端到端闭环（mvp-build-spec §1 十步，ASGITransport 全内存 + mock LLM + eager）。

guest → create → 8 回合（下令/回电/干预/会议/情报复核/战术剧场）→ 终局 →
AAR（评分 + 史实对照 divergences≥3）→ 发布分享 → 未登录读公开回放。
"""
from __future__ import annotations

import uuid

import pytest

from tests.integration.driver import LoopDriver


@pytest.fixture
async def driver(client, full_scenario, auth_headers):
    return LoopDriver(client, auth_headers)


async def test_full_loop_eight_turns(driver):
    sid = await driver.create_session()

    # ---- 进场断言（闭环步骤 1）
    snap = await driver.snapshot()
    assert snap["session_status"] == "CREATED"
    assert snap["player_view"]["units"], "开局必须有红军单位"
    assert all(u["side"] == "RED" for u in snap["player_view"]["units"])

    verified_requested = False
    council_done = False
    interventions_played: list[str] = []

    for loop_turn in range(1, 9):
        session = await driver.session()
        if session["status"] in ("REVIEW", "FINISHED_VICTORY", "FINISHED_FAILURE"):
            break
        adv = await driver.advance()
        assert adv["phase"] == "START_TURN"
        turn = adv["turn"]
        adv = await driver.advance(expected_status="BRIEFING")
        assert adv["phase"] == "SHOW_BRIEFING"

        snap = await driver.snapshot()
        pv = snap["player_view"]

        # ---- 每回合 1-2 条命令（史实基线口径）
        if turn == 1:
            r = await driver.submit_button_order(
                [{"target_unit": "red_9_corps", "action": "DEFEND", "location": "tucheng"}]
            )
            assert r.status_code == 201, r.text
            body = r.json()
            assert body["capacity"]["cost"] > 0
            assert body["order"]["status"] == "ACCEPTED"
            # 回归：结构化令必须走 SUBMITTED→PARSED→ACCEPTED 使 posture 生效
            #（漏发 ORDER_PARSED 时 pending.items 为空，姿态永不改变 → 全局战力失衡）
            snap_after = await driver.snapshot()
            red9 = next(u for u in snap_after["player_view"]["units"]
                        if u["unit_key"] == "red_9_corps")
            assert red9["posture"] == "DEFEND", red9
        elif turn == 2:
            r = await driver.submit_button_order(
                [{"target_unit": "red_1_corps", "action": "ATTACK",
                  "location": "huangpidong", "priority": "HIGH"}],
                priority="HIGH",
            )
            assert r.status_code == 201, r.text
        elif turn == 3:
            for unit in ("red_3_corps", "red_5_corps"):
                r = await driver.submit_button_order(
                    [{"target_unit": unit, "action": "DEFEND", "location": "qinggangpo"}]
                )
                assert r.status_code == 201, r.text
        elif turn == 4:
            # 自然语言路径（mock 解析 → player_intent.v1 → 裁决回电链）
            r = await driver.post(
                f"{driver.base}/orders",
                {"source": "NATURAL_LANGUAGE",
                 "raw_text": "命令彭德怀继续压住青杠坡，干部团准备投入"},
            )
            assert r.status_code in (201, 202), r.text
            order = r.json()["order"]
            assert order["status"] in ("ACCEPTED", "PARSED", "SUBMITTED"), order
            # 情报复核（土城敌情，回合 3 生成）
            if pv["intel_reports"] and not verified_requested:
                report = next(
                    (i for i in pv["intel_reports"] if not i["verified"]), None
                )
                if report is not None:
                    rv = await driver.post(
                        f"{driver.base}/intel/{report['intel_report_id']}/verify",
                        {"method": "PRISONER"},
                        idem=False,
                    )
                    assert rv.status_code == 202, rv.text
                    assert rv.json()["result_expected_turn"] == turn + 1
                    verified_requested = True
        elif turn in (5, 6):
            # 战术剧场干预（免容量、一回合一次；从当前开放集选）
            for key in (pv.get("available_interventions") or [])[:2]:
                ri = await driver.post(
                    f"{driver.base}/interventions", {"intervention_key": key}
                )
                assert ri.status_code == 200, ri.text
                assert ri.json()["accepted"] is True
                interventions_played.append(key)
                # 同 key 本回合再打 → 422 already_played
                dup = await driver.post(
                    f"{driver.base}/interventions", {"intervention_key": key}
                )
                assert dup.status_code == 422
                assert dup.json()["error"]["code"] == "ORDER_INTERVENTION_UNAVAILABLE"
        elif turn == 7 and not council_done:
            # 军委会议：CROSS_WEST → 各将领立场（mock）→ synthesis → 拍板
            rc = await driver.post(f"{driver.base}/council", {"topic": "CROSS_WEST"})
            assert rc.status_code == 202, rc.text
            council = rc.json()["council"]
            assert council["status"] == "IN_PROGRESS", "eager 模式会议应已就绪待拍板"
            options = council["synthesis"].get("options") or []
            assert options, council["synthesis"]
            chosen = options[0]["option_id"]
            rr = await driver.post(
                f"{driver.base}/council/{council['id']}/resolve",
                {"chosen_option_id": chosen},
                idem=False,
            )
            assert rr.status_code == 200, rr.text
            resolved = rr.json()
            assert resolved["council"]["status"] == "RESOLVED"
            assert resolved["order"] is not None
            assert resolved["order"]["source"] == "COUNCIL_RESOLUTION"
            council_done = True
            # 止损西渡准备
            for unit, site in (("red_1_corps", "yuanhou"), ("red_5_corps", "caijiatuo")):
                await driver.submit_button_order(
                    [{"target_unit": unit, "action": "PREPARE_CROSSING", "location": site}]
                )
        elif turn == 8:
            for unit, site in (
                ("red_3_corps", "hunxikou"),
                ("junwei_column", "hunxikou"),
                ("cadre_regiment", "hunxikou"),
            ):
                await driver.submit_button_order(
                    [{"target_unit": unit, "action": "PREPARE_CROSSING", "location": site}]
                )

        adv = await driver.advance()
        assert adv["phase"] == "RESOLVE_TURN"

    # ---- 终局
    session = await driver.session()
    assert session["status"] in ("FINISHED_VICTORY", "FINISHED_FAILURE"), session
    assert session["ending_type"] is not None
    assert interventions_played, "回合 5/6 至少应打出一张干预卡"

    # 事件流永无 SERVER 行；终局后允许 REVIEW 揭示
    r = await driver.get(f"{driver.base}/events", params={"limit": 500})
    assert r.status_code == 200
    events = r.json()["items"]
    assert events and all(e["visibility"] in ("PLAYER", "REVIEW") for e in events)
    types = {e["event_type"] for e in events}
    assert "TURN_RESOLVED" in types
    assert "UNIT_ENGAGED" in types, "回合 5/6 应进入青杠坡战术剧场"
    assert "BATTLE_TICK" in types
    assert "SESSION_FINISHED" in types

    # 电文全部带剧情化标注（conventions §8.1）
    r = await driver.get(f"{driver.base}/telegrams", params={"limit": 100})
    telegrams = r.json()["items"]
    assert telegrams
    assert all(t["historical_note"] for t in telegrams)
    commander_replies = [t for t in telegrams if t["kind"] == "COMMANDER_REPLY"]
    assert commander_replies, "将领回电链路必须产出电文"

    # ---- AAR（评分六维 + 史实对照）
    r = await driver.get(f"{driver.base}/after-action-report")
    assert r.status_code == 200, r.text
    aar = r.json()
    assert aar["score"]["total"] > 0
    for dim in ("survival", "casualty", "timing", "intel_handling",
                "command_quality", "historical_insight"):
        assert dim in aar["score"], aar["score"]
    assert len(aar["report"]["divergences"]) >= 3
    assert aar["report"]["historical_note"] == "复盘为推演性内容，非历史评价"
    assert aar["timeline"]

    # ---- 发布分享 → 未登录公开读
    r = await driver.post(f"{driver.base}/replay", {"publish": True}, idem=False)
    assert r.status_code == 200, r.text
    share_code = r.json()["share_code"]
    assert len(share_code) == 10

    public = await driver.client.get(f"/api/replays/{share_code}")  # 无 token
    assert public.status_code == 200, public.text
    body = public.json()
    assert body["ending_type"] == session["ending_type"]
    assert body["report"]["divergences"]
    driver.responses.append(body)

    # 未发布/不存在 code 一律 404（防探测）
    missing = await driver.client.get("/api/replays/AAAAAAAAAA")
    assert missing.status_code == 404


async def test_advance_optimistic_lock_and_idempotency(driver):
    await driver.create_session()
    # 乐观锁：期望状态不符 → 409
    r = await driver.post(
        f"{driver.base}/advance", {"expected_status": "ORDERING"}
    )
    assert r.status_code == 409
    assert r.json()["error"]["code"] == "SESSION_INVALID_STATE"

    # 同一 Idempotency-Key 重放：不二次推进
    key = str(uuid.uuid4())
    headers = dict(driver.headers, **{"Idempotency-Key": key})
    r1 = await driver.client.post(f"{driver.base}/advance", json={}, headers=headers)
    assert r1.status_code == 200 and r1.json()["phase"] == "START_TURN"
    r2 = await driver.client.post(f"{driver.base}/advance", json={}, headers=headers)
    assert r2.status_code == 200
    assert r2.headers.get("Idempotency-Replayed") == "true"
    session = await driver.session()
    assert session["status"] == "BRIEFING"  # 只推进了一次


async def test_order_rejections(driver):
    await driver.create_session()
    await driver.advance()
    await driver.advance(expected_status="BRIEFING")

    # 未知单位
    r = await driver.submit_button_order(
        [{"target_unit": "no_such_unit", "action": "DEFEND", "location": "tucheng"}]
    )
    assert r.status_code == 422
    assert r.json()["error"]["code"] == "ORDER_UNKNOWN_UNIT"
    # 越权（向川军下令）
    r = await driver.submit_button_order(
        [{"target_unit": "guo_xunqi_group", "action": "DEFEND", "location": "tucheng"}]
    )
    assert r.status_code == 422
    assert r.json()["error"]["code"] == "ORDER_OUT_OF_SCOPE"
    # 未知地点
    r = await driver.submit_button_order(
        [{"target_unit": "red_9_corps", "action": "MARCH", "location": "no_where"}]
    )
    assert r.status_code == 422
    assert r.json()["error"]["code"] == "ORDER_UNKNOWN_LOCATION"
    # 容量耗尽：连发直至 422 ORDER_CAPACITY_EXCEEDED
    last = None
    for _ in range(8):
        last = await driver.submit_button_order(
            [{"target_unit": "red_9_corps", "action": "DEFEND", "location": "tucheng"}]
        )
        if last.status_code == 422:
            break
    assert last is not None and last.status_code == 422
    assert last.json()["error"]["code"] == "ORDER_CAPACITY_EXCEEDED"
