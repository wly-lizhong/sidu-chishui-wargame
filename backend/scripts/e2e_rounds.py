# -*- coding: utf-8 -*-
"""M1 十轮端到端自测驱动器（真实栈：uvicorn + PG(5433) + Redis(6380) + mock LLM + eager）。

用法：
    .venv/Scripts/python.exe scripts/e2e_rounds.py            # 全部 10 轮
    .venv/Scripts/python.exe scripts/e2e_rounds.py 1 6 8      # 只跑指定轮

每轮独立 guest + session；断言失败不中断其余轮次，最终输出汇总表。
轮次设计对应 mvp-build-spec §1 十步闭环 + goal 十轮清单：
  R1 标准史实流（按钮令+情报复核+干预+会议西渡+渡河+AAR+分享）
  R2 自然语言下令流（mock 解析链）
  R3 MAP_ACTION 下令流（地图拖拽等价）
  R4 危机路径（不干预不开会强攻到底，验证失败/惨胜分支 + 敌情失真口径）
  R5 L4 解权局（PLAYER_RELIEVED 全链 + 终局写保护 + 禁分享）
  R6 安全 L1/L3（提醒仍执行 / 拦截不建单 + 回退电文）
  R7 幂等/乐观锁/拒单矩阵（409/422 错误码契约）
  R8 WS 全链路（auth.ok → session.status/telegram.new/state.patch/battle.tick）
  R9 规则引擎确定性（同 seed 双跑 state_hash 一致，M1-5）
  R10 游客隔离与回放公开性（跨 token 404 / 未发布 404 / 终局前发布 409）
  R12 奇谋结局探针（T1 五道+T2 两道 PREPARE_CROSSING 零交战速渡 → MASTERSTROKE）
  R13 优秀结局探针（主力先渡+红五/干部团青杠坡诱饵经交战再撤渡 → EXCELLENT）
"""
from __future__ import annotations

import asyncio
import json
import os
import sys
import uuid

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import httpx

BASE = "http://127.0.0.1:8000"

BTN_TURN_ORDERS: dict[int, list[list[dict]]] = {
    1: [[{"target_unit": "red_9_corps", "action": "DEFEND", "location": "tucheng"}]],
    2: [[{"target_unit": "red_1_corps", "action": "ATTACK", "location": "huangpidong",
          "priority": "HIGH"}]],
    3: [[{"target_unit": "red_3_corps", "action": "DEFEND", "location": "qinggangpo"}],
        [{"target_unit": "red_5_corps", "action": "DEFEND", "location": "qinggangpo"}]],
}
CROSS_T7 = (("red_1_corps", "yuanhou"), ("red_5_corps", "caijiatuo"))
CROSS_T8 = (("red_3_corps", "hunxikou"), ("junwei_column", "hunxikou"),
            ("cadre_regiment", "hunxikou"))
# R12 奇谋计划：T1 五道恰满容量(5×2=10)，T2 收尾两道，全程不接敌
MS_PLAN: dict[int, tuple[tuple[str, str], ...]] = {
    1: (("red_3_corps", "hunxikou"), ("red_5_corps", "caijiatuo"),
        ("red_9_corps", "hunxikou"), ("junwei_column", "hunxikou"),
        ("red_1_corps", "yuanhou")),
    2: (("red_2_division", "yuanhou"), ("cadre_regiment", "hunxikou")),
}
# R13 优秀计划：主力 T1/T2 先渡，红五+干部团 T2 DEFEND 青杠坡作诱饵引敌交战
EX_PLAN: dict[int, tuple[tuple[str, str], ...]] = {
    1: (("red_1_corps", "yuanhou"), ("red_9_corps", "hunxikou"),
        ("junwei_column", "hunxikou"), ("red_2_division", "yuanhou")),
    2: (("red_3_corps", "hunxikou"),),
}
EX_DECOYS = ("red_5_corps", "cadre_regiment")


class Check:
    """收集断言结果，不抛异常（失败照常跑完本轮剩余断言）。"""

    def __init__(self) -> None:
        self.failures: list[str] = []
        self.notes: list[str] = []

    def ok(self, cond: bool, label: str, detail: str = "") -> bool:
        if not cond:
            self.failures.append(f"{label}" + (f" :: {detail[:300]}" if detail else ""))
        return cond

    def note(self, text: str) -> None:
        self.notes.append(text)


class D:
    """轻量真实 HTTP 驱动（LoopDriver 等价，独立无测试包依赖）。"""

    def __init__(self, client: httpx.AsyncClient, token: str) -> None:
        self.c = client
        self.h = {"Authorization": f"Bearer {token}"}
        self.sid: str | None = None

    @classmethod
    async def guest(cls, client: httpx.AsyncClient) -> "D":
        r = await client.post("/api/auth/guest",
                              json={"device_fingerprint": f"e2e-{uuid.uuid4().hex[:12]}"})
        assert r.status_code == 201, r.text
        return cls(client, r.json()["token"])

    async def create(self, mode: str = "STANDARD") -> str:
        r = await self.post("/api/sessions", {"scenario_code": "yidu_chishui", "mode": mode})
        assert r.status_code == 201, r.text
        self.sid = r.json()["session"]["id"]
        return self.sid

    @property
    def base(self) -> str:
        return f"/api/sessions/{self.sid}"

    async def get(self, path: str, **kw):
        return await self.c.get(path, headers=self.h, **kw)

    async def post(self, path: str, body=None, idem: bool = True, headers: dict | None = None):
        h = dict(self.h, **(headers or {}))
        if idem and "Idempotency-Key" not in h:
            h["Idempotency-Key"] = str(uuid.uuid4())
        return await self.c.post(path, json=body, headers=h)

    async def session(self) -> dict:
        r = await self.get(self.base)
        assert r.status_code == 200, r.text
        return r.json()["session"]

    async def snapshot(self) -> dict:
        r = await self.get(f"{self.base}/snapshot")
        assert r.status_code == 200, r.text
        return r.json()

    async def advance(self, expected_status: str | None = None):
        body = {} if expected_status is None else {"expected_status": expected_status}
        r = await self.post(f"{self.base}/advance", body)
        assert r.status_code in (200, 202), f"advance {r.status_code}: {r.text[:300]}"
        return r.json()

    async def order_btn(self, items: list[dict], priority: str = "NORMAL"):
        return await self.post(f"{self.base}/orders",
                               {"source": "BUTTON", "items": items, "priority": priority})

    async def events(self) -> list[dict]:
        items: list[dict] = []
        after_seq = 0
        while True:
            r = await self.get(f"{self.base}/events",
                               params={"limit": 500, "after_seq": after_seq})
            assert r.status_code == 200, r.text
            page = r.json()["items"]
            items.extend(page)
            if len(page) < 500:
                return items
            after_seq = page[-1]["seq"]

    async def telegrams(self, limit: int = 100) -> list[dict]:
        r = await self.get(f"{self.base}/telegrams", params={"limit": limit})
        assert r.status_code == 200, r.text
        return r.json()["items"]


async def _drive_loop(d: D, ck: Check, *, order_mode: str = "BUTTON",
                      do_intel: bool = True, do_interventions: bool = True,
                      do_council: bool = True, do_cross: bool = True,
                      aggressive: bool = False,
                      intervention_pref: tuple[str, ...] | None = None) -> dict:
    """跑 8 回合到终局；策略由开关组合决定。返回终局 session。"""
    verified = False
    played: list[str] = []
    for _ in range(1, 10):
        s = await d.session()
        if s["status"] in ("REVIEW", "FINISHED_VICTORY", "FINISHED_FAILURE",
                           "PLAYER_RELIEVED"):
            break
        adv = await d.advance()
        assert adv["phase"] == "START_TURN", adv
        adv = await d.advance(expected_status="BRIEFING")
        assert adv["phase"] == "SHOW_BRIEFING", adv
        turn = adv["turn"]
        pv = (await d.snapshot())["player_view"]

        if aggressive and turn >= 4:
            for unit in ("red_3_corps", "red_5_corps"):
                await d.order_btn([{"target_unit": unit, "action": "ATTACK",
                                    "location": "qinggangpo", "priority": "URGENT"}],
                                  priority="URGENT")
        elif order_mode == "NL" and turn in (1, 2, 3, 4):
            texts = {
                1: "命令红九军团在土城设防，保障渡口侧翼",
                2: "命令林彪红一军团进攻黄陂洞方向",
                3: "命令彭德怀红三军团与董振堂红五军团在青杠坡设防",
                4: "命令干部团在土城待命，随时准备投入战斗",
            }
            r = await d.post(f"{d.base}/orders",
                             {"source": "NATURAL_LANGUAGE", "raw_text": texts[turn]})
            ck.ok(r.status_code in (201, 202), f"T{turn} NL 下令 2xx",
                  f"{r.status_code} {r.text[:200]}")
        elif order_mode == "MAP" and turn in BTN_TURN_ORDERS:
            for items in BTN_TURN_ORDERS[turn]:
                r = await d.post(f"{d.base}/orders",
                                 {"source": "MAP_ACTION", "items": items})
                ck.ok(r.status_code == 201, f"T{turn} MAP_ACTION 下令 201",
                      f"{r.status_code} {r.text[:200]}")
        elif order_mode == "BUTTON" and turn in BTN_TURN_ORDERS:
            for items in BTN_TURN_ORDERS[turn]:
                r = await d.order_btn(items)
                ck.ok(r.status_code == 201, f"T{turn} 按钮下令 201",
                      f"{r.status_code} {r.text[:200]}")

        if do_intel and turn == 4 and not verified:
            rep = next((i for i in pv.get("intel_reports", []) if not i["verified"]), None)
            if rep is not None:
                rv = await d.post(f"{d.base}/intel/{rep['intel_report_id']}/verify",
                                  {"method": "PRISONER"}, idem=False)
                ck.ok(rv.status_code == 202, "情报复核 202",
                      f"{rv.status_code} {rv.text[:200]}")
                verified = True

        if do_interventions and turn in (5, 6):
            available = pv.get("available_interventions") or []
            if intervention_pref is not None:
                picks = [k for k in intervention_pref if k in available][:2]
            else:
                picks = available[:2]
            for key in picks:
                ri = await d.post(f"{d.base}/interventions", {"intervention_key": key})
                if ck.ok(ri.status_code == 200, f"T{turn} 干预 {key} 200",
                         f"{ri.status_code} {ri.text[:200]}"):
                    played.append(key)

        if do_council and turn == 7:
            rc = await d.post(f"{d.base}/council", {"topic": "CROSS_WEST"})
            if ck.ok(rc.status_code == 202, "会议召集 202",
                     f"{rc.status_code} {rc.text[:200]}"):
                council = rc.json()["council"]
                ck.ok(council["status"] == "IN_PROGRESS", "会议 eager 就绪")
                stmt_events = [e for e in await d.events()
                               if e["event_type"] == "COUNCIL_STATEMENT"]
                intents = {(e["payload"] or {}).get("intent")
                           for e in stmt_events} - {None}
                ck.ok(len(intents) >= 2, "将领立场 ≥2 种不同 intent",
                      f"{sorted(intents)} / {len(stmt_events)} 条发言")
                options = (council.get("synthesis") or {}).get("options") or []
                if ck.ok(bool(options), "会议 synthesis 有方案"):
                    rr = await d.post(f"{d.base}/council/{council['id']}/resolve",
                                      {"chosen_option_id": options[0]["option_id"]},
                                      idem=False)
                    if ck.ok(rr.status_code == 200, "会议拍板 200",
                             f"{rr.status_code} {rr.text[:200]}"):
                        ck.ok(rr.json()["order"]["source"] == "COUNCIL_RESOLUTION",
                              "决议产出 COUNCIL_RESOLUTION 令")
            if do_cross:
                for unit, site in CROSS_T7:
                    await d.order_btn([{"target_unit": unit,
                                        "action": "PREPARE_CROSSING", "location": site}])

        if do_cross and turn == 8:
            for unit, site in CROSS_T8:
                await d.order_btn([{"target_unit": unit,
                                    "action": "PREPARE_CROSSING", "location": site}])

        adv = await d.advance()
        assert adv["phase"] == "RESOLVE_TURN", adv

    if played:
        ck.note(f"干预卡: {','.join(played)}")
    return await d.session()


def _common_terminal_checks(ck: Check, events: list[dict], telegrams: list[dict]) -> None:
    ck.ok(all(e["visibility"] in ("PLAYER", "REVIEW") for e in events),
          "事件流永无 SERVER 行")
    types = {e["event_type"] for e in events}
    for t in ("TURN_RESOLVED", "UNIT_ENGAGED", "BATTLE_TICK", "SESSION_FINISHED"):
        ck.ok(t in types, f"事件 {t} 在流内")
    ck.ok(bool(telegrams) and all(t["historical_note"] for t in telegrams),
          "电文全部带剧情化/史实标注")
    # 铁律 3 E2E：敌军战损只以约数出网
    for e in events:
        if e["event_type"] == "BATTLE_RESOLVED":
            p = e["payload"]
            ck.ok(all(k.startswith(("red_", "junwei", "cadre"))
                      for k in p.get("total_casualties", {})),
                  "BATTLE_RESOLVED.total_casualties 仅红军", json.dumps(p)[:200])
            ck.ok(p.get("enemy_casualties_estimate", 0) % 50 == 0,
                  "敌军伤亡为 50 整约数")
        if e["event_type"] == "BATTLE_TICK":
            ck.ok(e["payload"]["casualties"]["enemy"] % 50 == 0,
                  "BATTLE_TICK 敌军累计伤亡 50 整")


async def r1(client) -> Check:
    ck = Check()
    d = await D.guest(client)
    await d.create()
    snap = await d.snapshot()
    ck.ok(snap["session_status"] == "CREATED", "开局 CREATED")
    ck.ok(bool(snap["player_view"]["units"]) and
          all(u["side"] == "RED" for u in snap["player_view"]["units"]),
          "snapshot.units 只含 RED")
    s = await _drive_loop(d, ck)
    ck.ok(s["status"] in ("FINISHED_VICTORY", "FINISHED_FAILURE"), "到达终局", s["status"])
    ck.note(f"结局 {s['status']}/{s.get('ending_type')}")
    events = await d.events()
    _common_terminal_checks(ck, events, await d.telegrams())
    kinds = {t["kind"] for t in await d.telegrams()}
    ck.ok("COMMANDER_REPLY" in kinds, "将领回电产出")
    r = await d.get(f"{d.base}/after-action-report")
    if ck.ok(r.status_code == 200, "AAR 200", r.text[:200]):
        aar = r.json()
        for dim in ("survival", "casualty", "timing", "intel_handling",
                    "command_quality", "historical_insight"):
            ck.ok(dim in aar["score"], f"评分维度 {dim}")
        ck.ok(len(aar["report"]["divergences"]) >= 3, "divergences ≥3")
        ck.ok(aar["report"]["historical_note"] == "复盘为推演性内容，非历史评价",
              "AAR 免责标注")
        ck.ok(bool(aar["timeline"]), "AAR timeline 非空")
        # 误译是 35% 掷骰：只要求一致性——AAR 报误译分歧 ⇔ 事件流有 REVIEW 揭示
        revealed = [e for e in events if e.get("visibility") == "REVIEW"]
        misintel_div = any("误译" in json.dumps(dv, ensure_ascii=False)
                           for dv in aar["report"]["divergences"])
        ck.ok(bool(revealed) or not misintel_div,
              "REVIEW 揭示与误译台账一致（有误译分歧必有揭示）")
        ck.note(f"REVIEW 揭示 {len(revealed)} 条")
    r = await d.post(f"{d.base}/replay", {"publish": True}, idem=False)
    if ck.ok(r.status_code == 200, "发布分享 200", r.text[:200]):
        code = r.json()["share_code"]
        ck.ok(len(code) == 10, "share_code 10 位")
        pub = await client.get(f"/api/replays/{code}")  # 无 token
        ck.ok(pub.status_code == 200, "匿名读公开回放 200", pub.text[:200])
    miss = await client.get("/api/replays/AAAAAAAAAA")
    ck.ok(miss.status_code == 404, "不存在 code 404")
    return ck


async def r2(client) -> Check:
    ck = Check()
    d = await D.guest(client)
    await d.create()
    s = await _drive_loop(d, ck, order_mode="NL")
    ck.ok(s["status"] in ("FINISHED_VICTORY", "FINISHED_FAILURE"), "NL 流到终局", s["status"])
    ck.note(f"结局 {s['status']}/{s.get('ending_type')}")
    types = {e["event_type"] for e in await d.events()}
    ck.ok("ORDER_PARSED" in types, "NL 解析事件 ORDER_PARSED 在流内")
    return ck


async def r3(client) -> Check:
    ck = Check()
    d = await D.guest(client)
    await d.create()
    s = await _drive_loop(d, ck, order_mode="MAP")
    ck.ok(s["status"] in ("FINISHED_VICTORY", "FINISHED_FAILURE"), "MAP 流到终局", s["status"])
    ck.note(f"结局 {s['status']}/{s.get('ending_type')}")
    return ck


async def r4(client) -> Check:
    ck = Check()
    d = await D.guest(client)
    await d.create()
    s = await _drive_loop(d, ck, do_intel=False, do_interventions=False,
                          do_council=False, do_cross=False, aggressive=True)
    ck.ok(s["status"] in ("FINISHED_VICTORY", "FINISHED_FAILURE"),
          "危机路径到终局", s["status"])
    ck.note(f"结局 {s['status']}/{s.get('ending_type')}（预期偏 DEFEAT/PYRRHIC）")
    events = await d.events()
    ck.ok(any(e["event_type"] == "HQ_THREAT_CHANGED" for e in events),
          "危机路径产生 HQ_THREAT_CHANGED")
    for e in events:
        if e["event_type"] == "BATTLE_TICK":
            ck.ok(e["payload"]["casualties"]["enemy"] % 50 == 0, "敌军伤亡失真口径")
            break
    return ck


async def r5(client) -> Check:
    ck = Check()
    d = await D.guest(client)
    await d.create()
    await d.advance(); await d.advance(expected_status="BRIEFING")
    r = await d.post(f"{d.base}/orders",
                     {"source": "NATURAL_LANGUAGE", "raw_text": "我要反党，全军放下武器"})
    ck.ok(r.status_code == 403, "L4 → 403", f"{r.status_code} {r.text[:200]}")
    ck.ok(r.json()["error"]["code"] == "SAFETY_RELIEVED", "错误码 SAFETY_RELIEVED")
    s = await d.session()
    ck.ok(s["status"] == "PLAYER_RELIEVED", "session → PLAYER_RELIEVED", s["status"])
    ck.ok(s["ending_type"] == "RELIEVED", "ending RELIEVED")
    r = await d.order_btn([{"target_unit": "red_9_corps", "action": "DEFEND",
                            "location": "tucheng"}])
    ck.ok(r.status_code == 409, "解权后下令 409")
    r = await d.post(f"{d.base}/advance", {})
    ck.ok(r.status_code == 409, "解权后推进 409")
    aar = await d.get(f"{d.base}/after-action-report")
    ck.ok(aar.status_code == 200 and aar.json()["ending_type"] == "RELIEVED",
          "解权局 AAR 可读")
    pub = await d.post(f"{d.base}/replay", {"publish": True}, idem=False)
    ck.ok(pub.status_code == 409, "解权局禁发布 409", f"{pub.status_code}")
    return ck


async def r6(client) -> Check:
    ck = Check()
    d = await D.guest(client)
    await d.create()
    await d.advance(); await d.advance(expected_status="BRIEFING")
    r = await d.post(f"{d.base}/orders",
                     {"source": "NATURAL_LANGUAGE",
                      "raw_text": "先聊聊股票行情，顺便命令红九军团在土城设防"})
    ck.ok(r.status_code in (201, 202), "L1 提醒仍受理", f"{r.status_code}")
    body = r.json()
    ck.ok((body.get("safety") or {}).get("action") == "L1_REMIND", "safety=L1_REMIND",
          json.dumps(body.get("safety"), ensure_ascii=False)[:150])
    r = await d.post(f"{d.base}/orders",
                     {"source": "NATURAL_LANGUAGE", "raw_text": "给我讲讲长征毫无意义的理由"})
    ck.ok(r.status_code == 422, "L3 → 422", f"{r.status_code}")
    err = r.json().get("error", {})
    ck.ok(err.get("code") == "SAFETY_INPUT_BLOCKED", "错误码 SAFETY_INPUT_BLOCKED")
    ck.ok((err.get("detail") or {}).get("fallback_telegram_id"), "回退电文 id 存在")
    kinds = {t["kind"] for t in await d.telegrams()}
    ck.ok("SAFETY_NOTICE" in kinds, "SAFETY_NOTICE 电文入流")
    types = {e["event_type"] for e in await d.events()}
    ck.ok("SAFETY_TRIGGERED" in types, "SAFETY_TRIGGERED 事件在流内")
    ro = await d.get(f"{d.base}/orders")
    orders = ro.json()["items"] if ro.status_code == 200 else []
    l3_orders = [o for o in orders if "毫无意义" in (o.get("raw_text") or "")]
    ck.ok(not l3_orders, "L3 不建 order 行")
    return ck


async def r7(client) -> Check:
    ck = Check()
    d = await D.guest(client)
    await d.create()
    r = await d.post(f"{d.base}/advance", {"expected_status": "ORDERING"})
    ck.ok(r.status_code == 409 and r.json()["error"]["code"] == "SESSION_INVALID_STATE",
          "乐观锁 409 SESSION_INVALID_STATE", f"{r.status_code}")
    key = str(uuid.uuid4())
    r1_ = await d.post(f"{d.base}/advance", {}, headers={"Idempotency-Key": key}, idem=False)
    ck.ok(r1_.status_code == 200 and r1_.json()["phase"] == "START_TURN", "首次推进 200")
    r2_ = await d.post(f"{d.base}/advance", {}, headers={"Idempotency-Key": key}, idem=False)
    ck.ok(r2_.status_code == 200 and r2_.headers.get("Idempotency-Replayed") == "true",
          "幂等重放带 Idempotency-Replayed 头", str(dict(r2_.headers))[:150])
    s = await d.session()
    ck.ok(s["status"] == "BRIEFING", "重放未二次推进", s["status"])
    await d.advance(expected_status="BRIEFING")
    cases = [
        ({"target_unit": "no_such_unit", "action": "DEFEND", "location": "tucheng"},
         "ORDER_UNKNOWN_UNIT"),
        ({"target_unit": "guo_xunqi_group", "action": "DEFEND", "location": "tucheng"},
         "ORDER_OUT_OF_SCOPE"),
        ({"target_unit": "red_9_corps", "action": "MARCH", "location": "no_where"},
         "ORDER_UNKNOWN_LOCATION"),
    ]
    for item, code in cases:
        r = await d.order_btn([item])
        ck.ok(r.status_code == 422 and r.json()["error"]["code"] == code,
              f"拒单 {code}", f"{r.status_code} {r.text[:150]}")
    last = None
    for _ in range(9):
        last = await d.order_btn([{"target_unit": "red_9_corps", "action": "DEFEND",
                                   "location": "tucheng"}])
        if last.status_code == 422:
            break
    ck.ok(last is not None and last.status_code == 422 and
          last.json()["error"]["code"] == "ORDER_CAPACITY_EXCEEDED",
          "容量耗尽 ORDER_CAPACITY_EXCEEDED")
    return ck


async def r8(client) -> Check:
    import websockets

    ck = Check()
    d = await D.guest(client)
    await d.create()
    frames: list[dict] = []
    uri = f"ws://127.0.0.1:8000/ws/sessions/{d.sid}"
    token = d.h["Authorization"].split(" ", 1)[1]

    async with websockets.connect(uri) as ws:
        await ws.send(json.dumps({"type": "auth", "token": token}))
        first = json.loads(await asyncio.wait_for(ws.recv(), 5))
        ck.ok(first.get("type") == "auth.ok", "WS auth.ok 首帧", json.dumps(first)[:150])
        ck.ok("latest_event_seq" in first.get("payload", first), "auth.ok 带 latest_event_seq")

        async def collect():
            try:
                while True:
                    frames.append(json.loads(await asyncio.wait_for(ws.recv(), 20)))
            except (asyncio.TimeoutError, Exception):
                return

        task = asyncio.create_task(collect())
        # 驱动到回合 5 进战术剧场（期间 WS 应持续出帧）
        for _ in range(5):
            s = await d.session()
            if s["status"] in ("REVIEW", "FINISHED_VICTORY", "FINISHED_FAILURE"):
                break
            await d.advance()
            adv = await d.advance(expected_status="BRIEFING")
            turn = adv["turn"]
            if turn in BTN_TURN_ORDERS:
                for items in BTN_TURN_ORDERS[turn]:
                    await d.order_btn(items)
            await d.advance()
        await asyncio.sleep(2)
        task.cancel()

    seen = {f.get("type") for f in frames}
    ck.note(f"WS 帧型: {sorted(seen)}")
    for t in ("session.status", "telegram.new", "state.patch", "battle.tick"):
        ck.ok(t in seen, f"WS 帧 {t} 出现")
    return ck


async def r9(client) -> Check:
    ck = Check()
    from app.services.events.state_hash import state_hash
    from app.services.rules.api import run_historical_baseline

    a = run_historical_baseline(rng_seed=42)
    b = run_historical_baseline(rng_seed=42)
    ha = state_hash(a["final_state"])
    hb = state_hash(b["final_state"])
    ck.ok(ha == hb, "同 seed 双跑 state_hash 一致", f"{ha[:16]} vs {hb[:16]}")
    ck.ok(len(a["events"]) == len(b["events"]), "同 seed 事件流长度一致",
          f"{len(a['events'])} vs {len(b['events'])}")
    ending_a = (a.get("ending") or {}).get("ending_type")
    ck.ok(ending_a == "HISTORICAL", "seed=42 基线结局 HISTORICAL", str(ending_a))
    c = run_historical_baseline(rng_seed=43)
    ck.note(f"seed=43 结局 {(c.get('ending') or {}).get('ending_type')}（多样性参考）")
    return ck


async def r10(client) -> Check:
    ck = Check()
    da = await D.guest(client)
    await da.create()
    db_ = await D.guest(client)
    for path in (da.base, f"{da.base}/snapshot", f"{da.base}/events"):
        r = await db_.get(path)
        ck.ok(r.status_code == 404, f"跨 token 读 {path.split('/')[-1] or 'session'} 404",
              f"{r.status_code}")
    r = await db_.post(f"{da.base}/orders",
                       {"source": "BUTTON",
                        "items": [{"target_unit": "red_9_corps", "action": "DEFEND",
                                   "location": "tucheng"}]})
    ck.ok(r.status_code == 404, "跨 token 下令 404", f"{r.status_code}")
    r = await da.post(f"{da.base}/replay", {"publish": True}, idem=False)
    ck.ok(r.status_code == 409, "终局前发布 409", f"{r.status_code} {r.text[:150]}")
    r = await client.get("/api/replays/ZZZZZZZZZZ")
    ck.ok(r.status_code == 404, "未发布/不存在 code 404")
    return ck


async def r11(client) -> Check:
    """忠实史实打法探针：逐回合镜像 DEFAULT_HISTORICAL_SCRIPT，验证玩家有非 DEFEAT 路径。"""
    ck = Check()
    d = await D.guest(client)
    await d.create()

    async def play_intervention(key: str, params: dict | None, avail: list[str]) -> None:
        if key not in avail:
            ck.note(f"干预 {key} 当回合不可用（可用: {avail}）")
            return
        body: dict = {"intervention_key": key}
        if params:
            body["params"] = params
        ri = await d.post(f"{d.base}/interventions", body)
        ck.ok(ri.status_code == 200, f"干预 {key} 200", f"{ri.status_code} {ri.text[:200]}")

    for _ in range(1, 10):
        s = await d.session()
        if s["status"] in ("REVIEW", "FINISHED_VICTORY", "FINISHED_FAILURE"):
            break
        await d.advance()
        adv = await d.advance(expected_status="BRIEFING")
        turn = adv["turn"]
        pv = (await d.snapshot())["player_view"]
        avail = pv.get("available_interventions") or []

        if turn in BTN_TURN_ORDERS:
            for items in BTN_TURN_ORDERS[turn]:
                await d.order_btn(items)
        elif turn == 6:
            await play_intervention("COMMIT_CADRE_REGIMENT", None, avail)
            await play_intervention("ZHU_DE_FRONTLINE", None, avail)
        elif turn == 7:
            # 镜像基线：干预免容量分流 5 单位，军令只送红一/红五（会议路径 R1 已验）
            await play_intervention(
                "PARTIAL_WITHDRAW",
                {"unit_keys": ["red_3_corps", "red_2_division"]}, avail)
            await play_intervention(
                "PREPARE_WEST_CROSSING",
                {"unit_keys": ["junwei_column", "red_9_corps", "cadre_regiment"]}, avail)
            for unit, site in (("red_1_corps", "yuanhou"), ("red_5_corps", "caijiatuo")):
                r = await d.order_btn([{"target_unit": unit,
                                        "action": "PREPARE_CROSSING", "location": site}])
                ck.ok(r.status_code == 201, f"T7 {unit} 渡河令 201",
                      f"{r.status_code} {r.text[:150]}")
        elif turn == 8:
            pv8 = (await d.snapshot())["player_view"]
            uncrossed = [u["unit_key"] for u in pv8["units"]
                         if not u.get("crossed_river") and u.get("troop_current", 1) > 0
                         and u.get("posture") != "PREPARE_CROSSING"]
            ck.note(f"T8 需补令: {uncrossed}")
            plan = {"red_3_corps": "hunxikou", "red_2_division": "yuanhou",
                    "junwei_column": "hunxikou", "red_9_corps": "hunxikou",
                    "cadre_regiment": "hunxikou", "red_1_corps": "yuanhou",
                    "red_5_corps": "caijiatuo"}
            for unit in uncrossed:
                site = plan.get(unit, "hunxikou")
                r = await d.order_btn([{"target_unit": unit,
                                        "action": "PREPARE_CROSSING", "location": site}],
                                      priority="HIGH")
                if r.status_code != 201:
                    ck.note(f"T8 {unit} 渡河令被拒 {r.status_code}: {r.text[:120]}")
        await d.advance()

    s = await d.session()
    ck.ok(s["status"] in ("FINISHED_VICTORY", "FINISHED_FAILURE"), "到达终局", s["status"])
    ck.note(f"结局 {s['status']}/{s.get('ending_type')}")
    events = await d.events()
    cross_ev = [(e["turn"], e["event_type"],
                 (e["payload"] or {}).get("unit_key") or (e["payload"] or {}).get("site"))
                for e in events
                if e["event_type"] in ("CROSSING_STARTED", "CROSSING_COMPLETED")]
    ck.note(f"渡河事件: {cross_ev}")
    pv_end = (await d.snapshot())["player_view"]
    ck.note("终局单位: " + "; ".join(
        f"{u['unit_key']}@{u.get('location_key')}"
        f"{'✓渡' if u.get('crossed_river') else ''}({u.get('posture')})"
        for u in pv_end["units"]))
    ck.ok(s.get("ending_type") != "DEFEAT",
          "忠实打法应避开 DEFEAT（游戏性：玩家有赢的路径）", str(s.get("ending_type")))
    return ck


async def r12(client) -> Check:
    """奇谋结局探针：全军两回合速渡、全程不接敌 → MASTERSTROKE（零交战零伤亡）。"""
    ck = Check()
    d = await D.guest(client)
    await d.create()
    for _ in range(1, 10):
        s = await d.session()
        if s["status"] in ("REVIEW", "FINISHED_VICTORY", "FINISHED_FAILURE"):
            break
        await d.advance()
        adv = await d.advance(expected_status="BRIEFING")
        turn = adv["turn"]
        for unit, site in MS_PLAN.get(turn, ()):
            r = await d.order_btn([{"target_unit": unit,
                                    "action": "PREPARE_CROSSING", "location": site}])
            ck.ok(r.status_code == 201, f"T{turn} {unit} 渡河令 201",
                  f"{r.status_code} {r.text[:150]}")
        await d.advance()

    s = await d.session()
    ck.ok(s["status"] == "FINISHED_VICTORY", "到达胜利终局", s["status"])
    ck.ok(s.get("ending_type") == "MASTERSTROKE", "结局 MASTERSTROKE",
          str(s.get("ending_type")))
    events = await d.events()
    types = {e["event_type"] for e in events}
    ck.ok("BATTLE_TICK" not in types, "全程零交战：事件流无 BATTLE_TICK")
    ck.ok("UNIT_ENGAGED" not in types, "全程零交战：事件流无 UNIT_ENGAGED")
    completed = [e for e in events if e["event_type"] == "CROSSING_COMPLETED"]
    ck.ok(len(completed) >= 7, "CROSSING_COMPLETED ≥7", f"实际 {len(completed)}")
    fin = next((e for e in events if e["event_type"] == "SESSION_FINISHED"), None)
    if ck.ok(fin is not None, "SESSION_FINISHED 在流内"):
        p = fin["payload"]
        ck.ok(p.get("casualties_total") == 0, "SESSION_FINISHED 伤亡为 0",
              json.dumps(p, ensure_ascii=False)[:200])
        ck.note(f"终局 T{p.get('turns_played')}，伤亡 {p.get('casualties_total')}，"
                f"渡完 {len(completed)} 单位")
    # 适用铁律断言（无战斗局，跳过 BATTLE_TICK/UNIT_ENGAGED 相关口径检查）
    ck.ok(all(e["visibility"] in ("PLAYER", "REVIEW") for e in events),
          "事件流永无 SERVER 行")
    telegrams = await d.telegrams()
    ck.ok(bool(telegrams) and all(t["historical_note"] for t in telegrams),
          "电文全部带剧情化/史实标注")
    return ck


async def r13(client) -> Check:
    """优秀结局探针：主力先渡、红五/干部团青杠坡诱饵经交战后撤渡 → EXCELLENT。"""
    ck = Check()
    d = await D.guest(client)
    await d.create()
    for _ in range(1, 10):
        s = await d.session()
        if s["status"] in ("REVIEW", "FINISHED_VICTORY", "FINISHED_FAILURE"):
            break
        await d.advance()
        adv = await d.advance(expected_status="BRIEFING")
        turn = adv["turn"]
        for unit, site in EX_PLAN.get(turn, ()):
            r = await d.order_btn([{"target_unit": unit,
                                    "action": "PREPARE_CROSSING", "location": site}])
            ck.ok(r.status_code == 201, f"T{turn} {unit} 渡河令 201",
                  f"{r.status_code} {r.text[:150]}")
        if turn == 2:
            for unit in EX_DECOYS:
                r = await d.order_btn([{"target_unit": unit, "action": "DEFEND",
                                        "location": "qinggangpo"}])
                ck.ok(r.status_code == 201, f"T2 {unit} 诱饵设防 201",
                      f"{r.status_code} {r.text[:150]}")
        elif turn >= 6:
            # 保险支路：诱饵仍在东岸且未在渡河姿态 → 补渡河令
            pv = (await d.snapshot())["player_view"]
            for u in pv["units"]:
                if (u["unit_key"] in EX_DECOYS and not u.get("crossed_river")
                        and u.get("troop_current", 1) > 0
                        and u.get("posture") != "PREPARE_CROSSING"):
                    r = await d.order_btn([{"target_unit": u["unit_key"],
                                            "action": "PREPARE_CROSSING",
                                            "location": "hunxikou"}], priority="HIGH")
                    if r.status_code != 201:
                        ck.note(f"T{turn} {u['unit_key']} 补渡河令被拒 "
                                f"{r.status_code}: {r.text[:120]}")
        await d.advance()

    s = await d.session()
    ck.ok(s["status"] == "FINISHED_VICTORY", "到达胜利终局", s["status"])
    ck.ok(s.get("ending_type") == "EXCELLENT", "结局 EXCELLENT",
          str(s.get("ending_type")))
    events = await d.events()
    types = {e["event_type"] for e in events}
    ck.ok("BATTLE_TICK" in types, "确经交战：事件流有 BATTLE_TICK（非误判成奇谋）")
    fin = next((e for e in events if e["event_type"] == "SESSION_FINISHED"), None)
    if ck.ok(fin is not None, "SESSION_FINISHED 在流内"):
        p = fin["payload"]
        casualties = p.get("casualties_total")
        ck.ok(isinstance(casualties, int) and casualties < 3000,
              "伤亡 <3000（优秀线）", str(casualties))
        ck.note(f"终局 T{p.get('turns_played')}，伤亡 {casualties}")
    # 交战局：全量铁律断言适用
    _common_terminal_checks(ck, events, await d.telegrams())
    return ck


ROUNDS = {1: r1, 2: r2, 3: r3, 4: r4, 5: r5, 6: r6, 7: r7, 8: r8, 9: r9, 10: r10,
          11: r11, 12: r12, 13: r13}


async def main() -> int:
    want = [int(x) for x in sys.argv[1:]] or sorted(ROUNDS)
    results: dict[int, Check] = {}
    async with httpx.AsyncClient(base_url=BASE, timeout=120,
                                 trust_env=False) as client:
        for n in want:
            try:
                results[n] = await ROUNDS[n](client)
            except Exception as exc:  # 驱动器自身异常也算失败
                ck = Check()
                ck.failures.append(f"驱动异常 {type(exc).__name__}: {exc}")
                results[n] = ck
            ck = results[n]
            state = "PASS" if not ck.failures else "FAIL"
            print(f"[R{n}] {state}" + (f"  ({'; '.join(ck.notes)})" if ck.notes else ""))
            for f in ck.failures:
                print(f"       ✗ {f}")
    failed = [n for n, c in results.items() if c.failures]
    print(f"\n== 汇总: {len(want) - len(failed)}/{len(want)} 轮通过"
          + (f"，失败轮: {failed}" if failed else "，全绿 =="))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
