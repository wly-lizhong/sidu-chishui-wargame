"""军委会议端点（api-contract §2.3.11/§2.3.12）。"""
from __future__ import annotations

import uuid

import sqlalchemy as sa
from fastapi import APIRouter, Header, Response

from app.api.deps import CurrentUser, Db, OwnedSession
from app.core import errors as ec
from app.core.errors import ApiError
from app.models.enums import SessionStatus
from app.models.session import CouncilMeeting
from app.schemas.common import (
    CouncilEnvelope,
    CouncilIn,
    CouncilResolveIn,
    CouncilResolveOut,
)
from app.services.game.council_service import convene, council_out, resolve
from app.services.game.orders_service import order_out

router = APIRouter(tags=["council"])


@router.post(
    "/api/sessions/{session_id}/council", response_model=CouncilEnvelope, status_code=202
)
async def convene_council(
    body: CouncilIn,
    session: OwnedSession,
    user: CurrentUser,
    db: Db,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key", max_length=200),
) -> CouncilEnvelope:
    council = await convene(db, session, user, body, idempotency_key)
    await db.commit()
    await db.refresh(council)
    return CouncilEnvelope(council=council_out(council))


@router.post(
    "/api/sessions/{session_id}/council/{council_meeting_id}/resolve",
    response_model=CouncilResolveOut,
)
async def resolve_council(
    council_meeting_id: uuid.UUID,
    body: CouncilResolveIn,
    session: OwnedSession,
    user: CurrentUser,
    db: Db,
    response: Response,
) -> CouncilResolveOut:
    council = await db.scalar(
        sa.select(CouncilMeeting).where(
            CouncilMeeting.id == council_meeting_id,
            CouncilMeeting.session_id == session.id,
        )
    )
    if council is None:
        raise ApiError(ec.SESSION_COUNCIL_NOT_FOUND, "会议不存在。", 404)
    if session.status != SessionStatus.AI_CONSULTING:
        raise ApiError(
            ec.SESSION_INVALID_STATE, "当前阶段不能拍板会议。", 409,
            {"current_status": session.status.value, "allowed_statuses": ["AI_CONSULTING"]},
        )
    council, order = await resolve(db, session, user, council, body)
    await db.commit()
    await db.refresh(council)
    if order is not None:
        await db.refresh(order)
    response.status_code = 200
    return CouncilResolveOut(
        council=council_out(council),
        order=order_out(order) if order is not None else None,
    )
