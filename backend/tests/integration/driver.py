# -*- coding: utf-8 -*-
"""全内存闭环驱动器：guest → create → 8 回合 → 终局（test_full_loop 与红队扫描共用）。

capture 钩子：每个 HTTP 响应 JSON 都会追加到 responses 列表（红队递归扫描用）。
"""
from __future__ import annotations

import uuid


class LoopDriver:
    def __init__(self, client, auth_headers: dict, capture: list | None = None):
        self.client = client
        self.headers = dict(auth_headers)
        self.responses: list = capture if capture is not None else []
        self.session_id: str | None = None

    def _record(self, resp):
        try:
            self.responses.append(resp.json())
        except ValueError:
            pass
        return resp

    async def get(self, path: str, **kw):
        return self._record(await self.client.get(path, headers=self.headers, **kw))

    async def post(self, path: str, json_body=None, idem: bool = True, **kw):
        headers = dict(self.headers)
        if idem:
            headers["Idempotency-Key"] = str(uuid.uuid4())
        return self._record(
            await self.client.post(path, json=json_body, headers=headers, **kw)
        )

    # ------------------------------------------------------------- 高层动作
    async def create_session(self, mode: str = "STANDARD") -> str:
        r = await self.post(
            "/api/sessions", {"scenario_code": "yidu_chishui", "mode": mode}
        )
        assert r.status_code == 201, r.text
        self.session_id = r.json()["session"]["id"]
        return self.session_id

    @property
    def base(self) -> str:
        return f"/api/sessions/{self.session_id}"

    async def session(self) -> dict:
        r = await self.get(self.base)
        assert r.status_code == 200, r.text
        return r.json()["session"]

    async def snapshot(self) -> dict:
        r = await self.get(f"{self.base}/snapshot")
        assert r.status_code == 200, r.text
        return r.json()

    async def advance(self, expected_status: str | None = None):
        body = {}
        if expected_status is not None:
            body["expected_status"] = expected_status
        r = await self.post(f"{self.base}/advance", body)
        assert r.status_code in (200, 202), r.text
        return r.json()

    async def submit_button_order(self, items: list[dict], priority: str = "NORMAL"):
        r = await self.post(
            f"{self.base}/orders",
            {"source": "BUTTON", "items": items, "priority": priority},
        )
        return r

    async def run_full_loop(self, orders_by_turn: dict[int, list] | None = None) -> dict:
        """跑到终局。orders_by_turn: {turn: [order_body_items...]}（BUTTON 源）。"""
        assert self.session_id is not None
        orders_by_turn = orders_by_turn or {}
        for _ in range(1, 10):
            session = await self.session()
            if session["status"] in (
                "FINISHED_VICTORY", "FINISHED_FAILURE", "REVIEW", "PLAYER_RELIEVED",
            ):
                break
            adv = await self.advance()  # START_TURN
            assert adv["phase"] == "START_TURN", adv
            adv = await self.advance(expected_status="BRIEFING")  # SHOW_BRIEFING
            assert adv["phase"] == "SHOW_BRIEFING", adv
            turn = adv["turn"]
            for items in orders_by_turn.get(turn, []):
                r = await self.submit_button_order(items)
                assert r.status_code == 201, r.text
            adv = await self.advance()  # RESOLVE_TURN（eager 内联结算）
            assert adv["phase"] == "RESOLVE_TURN", adv
        return await self.session()
