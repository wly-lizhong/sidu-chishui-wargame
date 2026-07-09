"""复盘与分享端点（api-contract §2.4）。

GET /api/replays/{share_code} 为鉴权豁免端点（公开回放，未登录可读）。
"""
from __future__ import annotations

import sqlalchemy as sa
from fastapi import APIRouter

from app.api.deps import CurrentUser, Db, OwnedSession
from app.core import errors as ec
from app.core.errors import ApiError
from app.models.enums import SessionStatus
from app.models.session import GameSession, Replay
from app.schemas.common import (
    AfterActionReportOut,
    PublicReplayOut,
    ReplayPublishIn,
    ReplayPublishOut,
    ShareBlock,
)
from app.services.game.state import utcnow

router = APIRouter(tags=["replays"])

AAR_STATUSES = frozenset({
    SessionStatus.REVIEW, SessionStatus.FINISHED_VICTORY,
    SessionStatus.FINISHED_FAILURE, SessionStatus.PLAYER_RELIEVED,
})
PUBLISH_STATUSES = frozenset({
    SessionStatus.REVIEW, SessionStatus.FINISHED_VICTORY, SessionStatus.FINISHED_FAILURE,
})


async def _replay_of(db, session) -> Replay | None:
    return await db.scalar(sa.select(Replay).where(Replay.session_id == session.id))


@router.get(
    "/api/sessions/{session_id}/after-action-report",
    response_model=AfterActionReportOut,
)
async def after_action_report(session: OwnedSession, db: Db) -> AfterActionReportOut:
    if session.status not in AAR_STATUSES:
        raise ApiError(
            ec.SESSION_INVALID_STATE, "战局尚未终局，暂无复盘。", 409,
            {"current_status": session.status.value,
             "allowed_statuses": sorted(s.value for s in AAR_STATUSES)},
        )
    replay = await _replay_of(db, session)
    if replay is None:
        raise ApiError(
            ec.SESSION_REPLAY_NOT_READY, "复盘报告生成中，请稍候。", 404,
            {"session_status": session.status.value},
        )
    return AfterActionReportOut(
        session_id=session.id,
        ending_type=replay.ending_type.value,
        counterfactual_zone=replay.counterfactual_zone.value,
        score=session.score or {},
        report=replay.report,
        timeline=replay.timeline,
        share=ShareBlock(
            is_public=replay.is_public,
            share_code=replay.share_code if replay.is_public else None,
        ),
    )


@router.post("/api/sessions/{session_id}/replay", response_model=ReplayPublishOut)
async def publish_replay(
    body: ReplayPublishIn,
    session: OwnedSession,
    user: CurrentUser,
    db: Db,
) -> ReplayPublishOut:
    if session.status not in PUBLISH_STATUSES:
        # PLAYER_RELIEVED 局禁止发布（api-contract §2.4.2 拍板）
        raise ApiError(
            ec.SESSION_INVALID_STATE, "该战局不可发布分享。", 409,
            {"current_status": session.status.value,
             "allowed_statuses": sorted(s.value for s in PUBLISH_STATUSES)},
        )
    replay = await _replay_of(db, session)
    if replay is None:
        raise ApiError(
            ec.SESSION_REPLAY_NOT_READY, "复盘报告尚未生成。", 404,
            {"session_status": session.status.value},
        )
    if body.publish and not replay.is_public:
        replay.is_public = True
        replay.published_at = utcnow()
    if body.title:
        replay.title = body.title
    await db.commit()
    await db.refresh(replay)
    return ReplayPublishOut(
        share_code=replay.share_code,
        share_url=f"/replay/{replay.share_code}",
        is_public=replay.is_public,
        published_at=replay.published_at,
    )


@router.get("/api/replays/{share_code}", response_model=PublicReplayOut)
async def public_replay(share_code: str, db: Db) -> PublicReplayOut:
    """鉴权豁免：share_code 不存在或未公开一律 404 SESSION_NOT_FOUND（防探测）。"""
    replay = await db.scalar(
        sa.select(Replay).where(Replay.share_code == share_code, Replay.is_public.is_(True))
    )
    if replay is None:
        raise ApiError(ec.SESSION_NOT_FOUND, "回放不存在。", 404)
    session = await db.scalar(
        sa.select(GameSession).where(GameSession.id == replay.session_id)
    )
    replay.view_count += 1
    await db.commit()
    return PublicReplayOut(
        share_code=replay.share_code,
        title=replay.title,
        summary_md=replay.summary_md,
        ending_type=replay.ending_type.value,
        counterfactual_zone=replay.counterfactual_zone.value,
        score=session.score if session is not None else None,
        report=replay.report,
        timeline=replay.timeline,
        view_count=replay.view_count,
        published_at=replay.published_at,
    )
