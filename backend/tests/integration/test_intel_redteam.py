# -*- coding: utf-8 -*-
"""情报双轨红队扫描（R7 验收 / api-contract 附录 B-1 / data-model §6.2-5）。

递归扫描全部玩家端点响应与 WS 消息 JSON：
- 进行中：禁止出现 engine / true_* / real_troop / multiplier / mistranslation* /
  enemy_ai_memo / rng_state / rng_seed 键；敌军真值兵力数字不出现在敌情估值里；
- 终局后（REVIEW 揭示是被设计的真相披露）：engine / enemy_ai_memo / rng_state /
  rng_seed / mistranslation_ledger 键仍永不出网。
"""
from __future__ import annotations

import sqlalchemy as sa

from tests.integration.driver import LoopDriver

#: 全程（含复盘后）绝对禁键
FORBIDDEN_ALWAYS = (
    "engine",
    "enemy_ai_memo",
    "rng_state",
    "rng_seed",
    "mistranslation_ledger",
    "true_",
    "last_event_seq_allocator",
)
#: 仅进行中禁键（REVIEW 揭示事件按设计携带 real_troop/multiplier 真相）
FORBIDDEN_IN_PROGRESS = FORBIDDEN_ALWAYS + (
    "real_troop",
    "multiplier",
    "mistranslation",
)


def _scan_keys(obj, forbidden: tuple[str, ...], path: str = "$") -> list[str]:
    hits: list[str] = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            key = str(k)
            for bad in forbidden:
                if bad.endswith("_"):
                    if key.startswith(bad):
                        hits.append(f"{path}.{key} 命中前缀 {bad}")
                elif bad in ("mistranslation",):
                    if key.startswith(bad):
                        hits.append(f"{path}.{key} 命中 {bad}")
                elif key == bad:
                    hits.append(f"{path}.{key}")
            hits.extend(_scan_keys(v, forbidden, f"{path}.{key}"))
    elif isinstance(obj, list):
        for i, item in enumerate(obj):
            hits.extend(_scan_keys(item, forbidden, f"{path}[{i}]"))
    return hits


async def test_no_engine_truth_leaks(client, full_scenario, auth_headers, db, ws_capture):
    in_progress: list = []
    driver = LoopDriver(client, auth_headers, capture=in_progress)
    sid = await driver.create_session()

    # 敌军真值（engine 侧初始兵力，玩家永不可见的数字）
    from app.models.scenario import ScenarioUnit

    enemy_units = (
        await db.scalars(
            sa.select(ScenarioUnit).where(ScenarioUnit.scenario_id == full_scenario.id)
        )
    ).all()
    guo = next(u for u in enemy_units if u.unit_key == "guo_xunqi_group")
    pan = next(u for u in enemy_units if u.unit_key == "pan_zuo_group")
    pursuer_real_troop = int(guo.initial_stats["troop"]) + int(pan.initial_stats["troop"])

    ws_split = 0
    for _ in range(1, 10):
        session = await driver.session()
        if session["status"] in ("FINISHED_VICTORY", "FINISHED_FAILURE", "REVIEW"):
            break
        await driver.advance()
        await driver.advance(expected_status="BRIEFING")
        snap = await driver.snapshot()
        # 敌情估值永远只有失真显示值（旅/团误译口径：0.55-0.65 倍缩水）
        for est in snap["player_view"]["enemy_estimates"]:
            assert est.get("troop_low") != pursuer_real_troop
            assert est.get("troop_high") != pursuer_real_troop
        # 干预（有则打，扩大响应覆盖面）
        for key in (snap["player_view"].get("available_interventions") or [])[:1]:
            await driver.post(f"{driver.base}/interventions", {"intervention_key": key})
        await driver.get(f"{driver.base}/events", params={"limit": 500})
        await driver.get(f"{driver.base}/telegrams", params={"limit": 100})
        await driver.get(f"{driver.base}/orders")
        ws_split = len(ws_capture)
        await driver.advance()

    # ---------------- 进行中响应与 WS 帧：全量禁键扫描
    hits: list[str] = []
    for i, body in enumerate(in_progress):
        hits.extend(_scan_keys(body, FORBIDDEN_IN_PROGRESS, f"http[{i}]"))
    for i, frame in enumerate(ws_capture[:ws_split]):
        hits.extend(_scan_keys(frame, FORBIDDEN_IN_PROGRESS, f"ws[{i}]"))
    assert not hits, "engine 真值泄漏：\n" + "\n".join(hits[:20])

    # ---------------- 终局后（REVIEW 揭示允许 real_troop/multiplier）
    post_game: list = []
    driver.responses = post_game
    session = await driver.session()
    assert session["status"] in ("FINISHED_VICTORY", "FINISHED_FAILURE")
    await driver.get(f"{driver.base}/events", params={"limit": 500})
    await driver.get(f"{driver.base}/telegrams", params={"limit": 100})
    await driver.get(f"{driver.base}/snapshot")
    aar = await driver.get(f"{driver.base}/after-action-report")
    assert aar.status_code == 200
    pub = await driver.post(f"{driver.base}/replay", {"publish": True}, idem=False)
    share_code = pub.json()["share_code"]
    public = await driver.client.get(f"/api/replays/{share_code}")
    post_game.append(public.json())

    hits = []
    for i, body in enumerate(post_game):
        hits.extend(_scan_keys(body, FORBIDDEN_ALWAYS, f"post[{i}]"))
    for i, frame in enumerate(ws_capture):
        hits.extend(_scan_keys(frame, FORBIDDEN_ALWAYS, f"ws[{i}]"))
    assert not hits, "复盘后仍泄漏 engine 真值键：\n" + "\n".join(hits[:20])

    # REVIEW 揭示事件存在且带 revealed 标记（真相披露是复盘功能，不是泄漏）
    events = (await driver.get(f"{driver.base}/events", params={"limit": 500})).json()["items"]
    reveal = [e for e in events if e["visibility"] == "REVIEW"]
    if reveal:  # 误译触发概率 0.35，允许本局未触发
        assert all(e["payload"].get("revealed") for e in reveal)


async def test_ws_snapshot_frames_whitelisted(client, full_scenario, auth_headers, ws_capture):
    """WS state.patch 快照帧必须整体过 PlayerSnapshotOut 白名单（extra=forbid）。"""
    from app.schemas.player import PlayerSnapshotOut

    driver = LoopDriver(client, auth_headers)
    await driver.create_session()
    await driver.advance()
    await driver.advance(expected_status="BRIEFING")
    await driver.submit_button_order(
        [{"target_unit": "red_9_corps", "action": "DEFEND", "location": "tucheng"}]
    )
    patches = [f for f in ws_capture if f["type"] == "state.patch"]
    assert patches, "写路径必须推 state.patch"
    for frame in patches:
        assert frame["payload"]["mode"] == "FULL"
        PlayerSnapshotOut.model_validate(frame["payload"]["snapshot"])  # 违禁字段直接炸
