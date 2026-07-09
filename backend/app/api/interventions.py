"""战术剧场干预端点（api-contract §2.3.13）。"""
from __future__ import annotations

from fastapi import APIRouter, Header

from app.api.deps import CurrentUser, Db, OwnedSession
from app.schemas.common import InterventionIn, InterventionOut
from app.services.game.intervention_service import play_intervention

router = APIRouter(tags=["interventions"])


@router.post("/api/sessions/{session_id}/interventions", response_model=InterventionOut)
async def post_intervention(
    body: InterventionIn,
    session: OwnedSession,
    user: CurrentUser,
    db: Db,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key", max_length=200),
) -> InterventionOut:
    result = await play_intervention(
        db, session, body.intervention_key, body.params, idempotency_key
    )
    await db.commit()
    return InterventionOut(**result)
