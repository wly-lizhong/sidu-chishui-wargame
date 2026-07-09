# -*- coding: utf-8 -*-
"""WS manager 单元测试：信封结构 / 注册广播 / 死连接自摘除。"""
from __future__ import annotations

import json

from app.ws.manager import WsManager, envelope


class FakeWs:
    def __init__(self, broken: bool = False):
        self.sent: list[dict] = []
        self.broken = broken

    async def send_text(self, data: str) -> None:
        if self.broken:
            raise RuntimeError("connection closed")
        self.sent.append(json.loads(data))


def test_envelope_shape():
    env = envelope("telegram.new", "sid-1", {"id": 1}, event_seq=42)
    assert env["type"] == "telegram.new"
    assert env["session_id"] == "sid-1"
    assert env["event_seq"] == 42
    assert env["ts"].endswith("Z")
    assert env["payload"] == {"id": 1}


async def test_publish_broadcast_and_dead_removal():
    manager = WsManager()
    ok1, ok2, dead = FakeWs(), FakeWs(), FakeWs(broken=True)
    for ws in (ok1, ok2, dead):
        manager.register("s1", ws)
    assert manager.connection_count("s1") == 3

    await manager.publish("s1", "state.patch", {"mode": "FULL"}, event_seq=7)
    assert len(ok1.sent) == 1 and len(ok2.sent) == 1
    assert ok1.sent[0]["event_seq"] == 7
    assert manager.connection_count("s1") == 2  # 死连接被摘除

    # 无连接 session：publish 为 no-op（事实在 DB，重连补发）
    await manager.publish("nobody", "ping", {})

    manager.unregister("s1", ok1)
    manager.unregister("s1", ok2)
    assert manager.connection_count("s1") == 0
