"""情报复核（api-contract §2.3.10）：INTEL_VERIFY_REQUESTED + 扣容量，
下一回合 resolve_turn 内按成功率产生 INTEL_VERIFIED（rules/intel.py 承载）。"""
from __future__ import annotations

import uuid

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import errors as ec
from app.core.errors import ApiError
from app.models.enums import SessionStatus
from app.models.session import GameSession, IntelReport
from app.services.events import event_types as et
from app.services.game import state as state_mod
from app.services.game.player_view import push_state_patch
from app.services.rules import capacity as capacity_mod

VERIFY_METHODS = ("SCOUT", "PRISONER", "RADIO_INTERCEPT")


async def request_verify(
    db: AsyncSession,
    session: GameSession,
    intel_report_id: uuid.UUID,
    method: str,
) -> dict:
    if session.status not in (SessionStatus.ORDERING, SessionStatus.AI_CONSULTING):
        raise ApiError(
            ec.SESSION_INVALID_STATE, "当前阶段不能派出复核。", 409,
            {"current_status": session.status.value,
             "allowed_statuses": ["ORDERING", "AI_CONSULTING"]},
        )
    # 玩家可见 id → 行主键映射（uuid5 加 session 命名空间，state.intel_row_id）
    report = await db.scalar(
        sa.select(IntelReport).where(
            IntelReport.id == state_mod.intel_row_id(session.id, str(intel_report_id)),
            IntelReport.session_id == session.id,
        )
    )
    if report is None:
        raise ApiError(ec.SESSION_INTEL_NOT_FOUND, "情报不存在。", 404)
    if not report.verifiable or report.verified or report.superseded_by is not None:
        raise ApiError(
            ec.ORDER_VERIFY_NOT_VERIFIABLE, "该情报不可复核或已复核。", 422,
            {"intel_report_id": str(intel_report_id)},
        )

    state = await state_mod.load_state(db, session)
    pending = state["engine"].get("pending_verifications") or []
    if any(p.get("intel_report_id") == str(intel_report_id) for p in pending):
        raise ApiError(
            ec.ORDER_VERIFY_NOT_VERIFIABLE, "该情报已有未决复核。", 422,
            {"intel_report_id": str(intel_report_id), "reason": "pending"},
        )

    scenario = await state_mod.get_scenario(db, session)
    config = state_mod.scenario_config(scenario)
    cost = capacity_mod.verification_cost(method, config)
    sc = state["player_view"]["signal_capacity"]
    used, cap = int(sc.get("used", 0)), int(sc.get("turn_capacity", 10))
    if used + cost > cap:
        raise ApiError(
            ec.ORDER_CAPACITY_EXCEEDED,
            f"本回合机要科容量已用尽（{used}/{cap}），复核请求未能发出。",
            422,
            {"capacity": cap, "used": used, "requested_cost": cost},
        )

    turn = int(state["turn"])
    delay = int(((config.get("intel") or {}).get("verification") or {}).get("turns_delay", 1))
    result_turn = turn + delay
    result = await state_mod.append_tracked(
        db,
        session,
        [
            {
                "event_type": et.INTEL_VERIFY_REQUESTED,
                "actor": "PLAYER",
                "visibility": "PLAYER",
                "payload": {
                    "intel_report_id": str(intel_report_id),
                    "method": method,
                    "capacity_cost": cost,
                    "result_turn": result_turn,
                },
            },
            {
                "event_type": et.CAPACITY_CONSUMED,
                "actor": "RULE_ENGINE",
                "visibility": "PLAYER",
                "payload": capacity_mod.capacity_consumed_payload(None, cost, used + cost, cap, config)
                | {"reason": "INTEL_VERIFY"},
            },
        ],
        turn=turn,
    )
    report.verification_cost = cost
    new_state = await state_mod.load_state(db, session)
    await state_mod.sync_projections(db, session, new_state, result.events)
    await push_state_patch(db, session)
    return {
        "intel_report_id": str(intel_report_id),
        "method": method,
        "capacity_cost": cost,
        "result_expected_turn": result_turn,
    }
