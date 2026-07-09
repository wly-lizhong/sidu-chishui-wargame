"""军令端点（api-contract §2.3.8/§2.3.9）。"""
from __future__ import annotations

import sqlalchemy as sa
from fastapi import APIRouter, Header, Response

from app.api.deps import CurrentUser, Db, OwnedSession
from app.core import errors as ec
from app.core.errors import ApiError
from app.models.enums import OrderStatus
from app.models.session import Order
from app.schemas.common import OrderCreateIn, OrderListOut, OrderSubmitOut
from app.services.game.orders_service import order_out, submit_order

router = APIRouter(tags=["orders"])


@router.post("/api/sessions/{session_id}/orders", response_model=OrderSubmitOut)
async def create_order(
    body: OrderCreateIn,
    session: OwnedSession,
    user: CurrentUser,
    db: Db,
    response: Response,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key", max_length=200),
) -> OrderSubmitOut:
    status_code, order, capacity, safety = await submit_order(
        db, session, user, body, idempotency_key
    )
    await db.commit()
    if status_code == 200:
        response.headers["Idempotency-Replayed"] = "true"
        status_code = 201 if order.status != "SUBMITTED" else 202
    response.status_code = status_code
    return OrderSubmitOut(order=order, capacity=capacity, safety=safety)


@router.get("/api/sessions/{session_id}/orders", response_model=OrderListOut)
async def list_orders(
    session: OwnedSession,
    db: Db,
    turn: int | None = None,
    status: str | None = None,
) -> OrderListOut:
    if status is not None and status not in OrderStatus.__members__:
        raise ApiError(ec.VALIDATION_ERROR, "status 取值非法。", 422, {"status": status})
    stmt = sa.select(Order).where(Order.session_id == session.id)
    stmt = stmt.where(Order.turn == (turn if turn is not None else session.current_turn))
    if status is not None:
        stmt = stmt.where(Order.status == OrderStatus(status))
    rows = (await db.scalars(stmt.order_by(Order.created_at))).all()
    return OrderListOut(items=[order_out(r) for r in rows])
