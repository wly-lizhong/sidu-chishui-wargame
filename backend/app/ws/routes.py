"""/ws/sessions/{session_id}（api-contract §4）。

- 首帧 auth（5s 超时；token 不进 URL）→ auth.ok(latest_event_seq)；
- 立即推 state.patch(FULL) → 按 last_event_seq 补发 event.replay（visibility
  过滤同 REST events 端点；SERVER 行不存在返回路径）→ event.replay.done；
- 客户端合法帧只有 auth/ping/pong；心跳服务端 30s ping，2 次未回关 4408。
"""
from __future__ import annotations

import asyncio
import json
import uuid

import sqlalchemy as sa
from fastapi import APIRouter, Depends, WebSocket, WebSocketDisconnect
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.security import TOKEN_PREFIX, hash_token
from app.models.events import GameEvent
from app.models.session import GameSession
from app.models.user import GuestIdentity
from app.services.events.state_machine import REVIEW_VISIBLE_STATUSES
from app.ws.manager import envelope, manager

router = APIRouter()

AUTH_TIMEOUT_S = 5
PING_INTERVAL_S = 30
REPLAY_LIMIT = 500
MAX_CONN_PER_SESSION = 2


async def _authenticate(db, token: str, session_id: uuid.UUID) -> GameSession | None:
    if not token or not token.startswith(TOKEN_PREFIX):
        return None
    identity = await db.scalar(
        sa.select(GuestIdentity).where(GuestIdentity.guest_token_hash == hash_token(token))
    )
    if identity is None:
        return None
    return await db.scalar(
        sa.select(GameSession).where(
            GameSession.id == session_id, GameSession.user_id == identity.user_id
        )
    )


@router.websocket("/ws/sessions/{session_id}")
async def ws_session(
    websocket: WebSocket,
    session_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
) -> None:
    await websocket.accept()

    # 首帧 auth（失败关闭，不回错误帧——防探测）
    try:
        raw = await asyncio.wait_for(websocket.receive_text(), timeout=AUTH_TIMEOUT_S)
        frame = json.loads(raw)
    except (asyncio.TimeoutError, json.JSONDecodeError, WebSocketDisconnect):
        await websocket.close(code=4401)
        return
    if frame.get("type") != "auth":
        await websocket.close(code=4400)
        return
    last_event_seq = int(frame.get("last_event_seq") or 0)

    session = await _authenticate(db, str(frame.get("token") or ""), session_id)
    if session is None:
        await websocket.close(code=4404)
        return
    if manager.connection_count(str(session.id)) >= MAX_CONN_PER_SESSION:
        await websocket.close(code=4409)
        return

    try:

        replay_needed = session.last_event_seq - last_event_seq
        await websocket.send_text(json.dumps({
            "type": "auth.ok",
            "session_id": str(session.id),
            "latest_event_seq": session.last_event_seq,
            "server_time": envelope("x", "x", {})["ts"],
            **({"resync": True} if replay_needed > REPLAY_LIMIT else {}),
        }, ensure_ascii=False))

        # 全量 state.patch
        from app.services.game.player_view import get_player_view

        snapshot = await get_player_view(db, session)
        await websocket.send_text(json.dumps(
            envelope(
                "state.patch", str(session.id),
                {"mode": "FULL", "snapshot": snapshot.model_dump(mode="json"), "delta": None},
                event_seq=session.last_event_seq,
            ),
            ensure_ascii=False, default=str,
        ))

        # 增量补发（≤500 条；超限已在 auth.ok 标记 resync，客户端走全量重拉）
        if 0 < replay_needed <= REPLAY_LIMIT and last_event_seq >= 0:
            allowed_vis = (
                ("PLAYER", "REVIEW")
                if session.status in REVIEW_VISIBLE_STATUSES
                else ("PLAYER",)
            )
            rows = (
                await db.scalars(
                    sa.select(GameEvent)
                    .where(
                        GameEvent.session_id == session.id,
                        GameEvent.seq > last_event_seq,
                        GameEvent.visibility.in_(allowed_vis),
                    )
                    .order_by(GameEvent.seq)
                    .limit(REPLAY_LIMIT)
                )
            ).all()
            for r in rows:
                await websocket.send_text(json.dumps(
                    envelope(
                        "event.replay", str(session.id),
                        {
                            "seq": r.seq,
                            "turn": r.turn,
                            "event_type": r.event_type,
                            "actor": r.actor.value,
                            "visibility": r.visibility.value,
                            "payload": r.payload,
                            "caused_by_seq": None,  # 保守置 null（补发路径防侧信道）
                            "created_at": r.created_at.isoformat() if r.created_at else None,
                        },
                        event_seq=r.seq,
                    ),
                    ensure_ascii=False, default=str,
                ))
            await websocket.send_text(json.dumps(
                {"type": "event.replay.done", "up_to_seq": session.last_event_seq},
                ensure_ascii=False,
            ))
    except WebSocketDisconnect:
        return

    manager.register(str(session.id), websocket)
    missed_pongs = 0
    try:
        while True:
            try:
                raw = await asyncio.wait_for(
                    websocket.receive_text(), timeout=PING_INTERVAL_S
                )
            except asyncio.TimeoutError:
                missed_pongs += 1
                if missed_pongs >= 2:
                    await websocket.close(code=4408)
                    return
                await websocket.send_text(json.dumps(
                    {"type": "ping", "ts": envelope("x", "x", {})["ts"]}
                ))
                continue
            try:
                frame = json.loads(raw)
            except json.JSONDecodeError:
                await websocket.close(code=4400)
                return
            kind = frame.get("type")
            if kind == "ping":
                await websocket.send_text(json.dumps({"type": "pong"}))
            elif kind == "pong":
                missed_pongs = 0
            else:  # 客户端合法帧只有 auth/ping/pong（§4.5）
                await websocket.close(code=4400)
                return
    except WebSocketDisconnect:
        pass
    finally:
        manager.unregister(str(session.id), websocket)
