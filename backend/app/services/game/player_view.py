"""玩家视图唯一出口（data-model §6.2-1 / api-contract §1.9 PlayerSnapshotOut）。

get_player_view() 是 PlayerSnapshotOut 的唯一产出函数：最近快照 + 其后事件
reduce 出即时一致视图，再过 PlayerView 白名单模型（extra="forbid"）——
engine 分支在本函数内存中即被丢弃，任何未声明字段出不了网。
"""
from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession

from app.models.session import GameSession
from app.schemas.player import PlayerSnapshotOut, PlayerView, SnapshotBasis
from app.services.game.state import latest_snapshot, load_state


async def get_player_view(db: AsyncSession, session: GameSession) -> PlayerSnapshotOut:
    snap = await latest_snapshot(db, session.id)
    if snap is None:
        raise LookupError(f"session {session.id} 无任何快照")
    state = await load_state(db, session)
    return PlayerSnapshotOut(
        session_id=session.id,
        turn=int(state["turn"]),
        node_key=state["node_key"],
        session_status=state["session_status"],
        weather=state.get("weather", "CLEAR"),
        game_time=state.get("game_time"),
        basis=SnapshotBasis(snapshot_id=snap.id, event_seq=snap.event_seq),
        latest_event_seq=session.last_event_seq,
        player_view=PlayerView.model_validate(state["player_view"]),
    )


async def push_state_patch(db: AsyncSession, session: GameSession) -> None:
    """WS state.patch(mode=FULL) —— 契约唯一实现（api-contract §4.3.1）。"""
    from app.ws.manager import manager

    snapshot = await get_player_view(db, session)
    await manager.publish(
        str(session.id),
        "state.patch",
        {"mode": "FULL", "snapshot": snapshot.model_dump(mode="json"), "delta": None},
        event_seq=session.last_event_seq,
    )
