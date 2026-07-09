"""情报复核端点（api-contract §2.3.10）。"""
from __future__ import annotations

import uuid

from fastapi import APIRouter

from app.api.deps import CurrentUser, Db, OwnedSession
from app.schemas.common import IntelVerifyIn, IntelVerifyOut
from app.services.game.intel_service import request_verify

router = APIRouter(tags=["intel"])


@router.post(
    "/api/sessions/{session_id}/intel/{intel_report_id}/verify",
    response_model=IntelVerifyOut,
    status_code=202,
)
async def verify_intel(
    intel_report_id: uuid.UUID,
    body: IntelVerifyIn,
    session: OwnedSession,
    user: CurrentUser,
    db: Db,
) -> IntelVerifyOut:
    result = await request_verify(db, session, intel_report_id, body.method)
    await db.commit()
    return IntelVerifyOut(**result)
