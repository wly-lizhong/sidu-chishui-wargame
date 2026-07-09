"""进程内 WS 广播 manager（api-contract §4.2/§4.7）。

M1 拍板：单进程 uvicorn，进程内 dict 广播即可；`publish()` 是唯一入口，
后续水平扩展时在此处切到 Redis pub/sub（channel `ws:session:{session_id}`，
消息体 = 完整消息信封 JSON），调用方零改动。

消息信封（§4.2）：{"type", "session_id", "event_seq", "ts", "payload"}。
纪律：payload 只准携带玩家可见数据（TelegramOut/PlayerSnapshotOut/EventOut 等
已过白名单模型的数据），engine 真值区结构性不进本层。
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any, Protocol


class _SendsJson(Protocol):  # WebSocket 鸭子类型（便于测试注入）
    async def send_text(self, data: str) -> None: ...


def envelope(
    msg_type: str,
    session_id: str,
    payload: dict[str, Any],
    event_seq: int | None = None,
) -> dict[str, Any]:
    return {
        "type": msg_type,
        "session_id": str(session_id),
        "event_seq": event_seq,
        "ts": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "payload": payload,
    }


class WsManager:
    """session_id → 活跃连接集合。publish 失败静默移除（连接已死）。"""

    def __init__(self) -> None:
        self._connections: dict[str, list[_SendsJson]] = {}

    # ------------------------------------------------------------- 连接管理
    def register(self, session_id: str, ws: _SendsJson) -> None:
        self._connections.setdefault(str(session_id), []).append(ws)

    def unregister(self, session_id: str, ws: _SendsJson) -> None:
        conns = self._connections.get(str(session_id))
        if conns and ws in conns:
            conns.remove(ws)
        if conns is not None and not conns:
            self._connections.pop(str(session_id), None)

    def connection_count(self, session_id: str) -> int:
        return len(self._connections.get(str(session_id), []))

    # ------------------------------------------------------------- 广播
    async def publish(
        self,
        session_id: str,
        msg_type: str,
        payload: dict[str, Any],
        event_seq: int | None = None,
    ) -> None:
        """向该 session 全部活跃连接推送一帧；无连接时为 no-op（事实已在 DB，
        重连走 event.replay 补发，见 §4.4）。"""
        message = envelope(msg_type, session_id, payload, event_seq)
        conns = list(self._connections.get(str(session_id), []))
        if not conns:
            return
        data = json.dumps(message, ensure_ascii=False, default=str)
        for ws in conns:
            try:
                await ws.send_text(data)
            except Exception:
                self.unregister(session_id, ws)


#: 进程级单例（services/game 与 api 层共用；测试可 monkeypatch publish 捕获帧）
manager = WsManager()
