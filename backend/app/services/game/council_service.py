"""军委会议（api-contract §2.3.11/§2.3.12，M1 简版）。

流程：锁快照(COUNCIL_LOCK) → COUNCIL_CONVENED+CAPACITY_CONSUMED →
各将领实时立场（mock；领袖走 SCRIPTED_PUBLIC 文案库，无实时 LLM 分支）→
llm.run_council 汇总 → council.status=IN_PROGRESS（待拍板）→ 玩家 resolve →
COUNCIL_RESOLVED（reducer 回 ORDERING）+ 决议单（source=COUNCIL_RESOLUTION）。
"""
from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession

from app.core import errors as ec
from app.core.errors import ApiError
from app.models.enums import (
    CouncilStatus,
    CouncilTopic,
    OrderPriority,
    OrderSource,
    OrderStatus,
    SessionStatus,
    SnapshotKind,
    TelegramKind,
)
from app.models.session import CouncilMeeting, GameSession, Order
from app.models.user import User
from app.schemas.common import CouncilOut
from app.services.events import event_types as et
from app.services.game import llm_log
from app.services.game import state as state_mod
from app.services.game.orders_service import (
    _accept_order,
    _ensure_item_ids,
    _validate_items,
    structured_parsed_event,
)
from app.services.game.player_view import push_state_patch
from app.services.game.safety_service import gate_input
from app.services.game.telegrams import send_telegram
from app.services.llm import runtime as llm
from app.services.llm import scripted
from app.services.llm.runtime import COUNCIL_NOTE
from app.services.rules import capacity as capacity_mod
from app.ws.manager import manager

DEFAULT_ATTENDEES = ["zhu_de", "liu_bocheng", "peng_dehuai", "lin_biao", "dong_zhentang"]

#: 领袖公开版无实时 LLM——scripted 无命中时的固定会议台词（预写文案，非 LLM）
_LEADER_COUNCIL_LINES = {
    "mao_zedong": {
        "stance": "打得赢就打，打不赢就走",
        "dialogue": "仗要一仗一仗地打，路要一步一步地走。打得赢就打，打不赢就走，"
                    "不能同敌人拼消耗。（剧情化回电，非史实原话）",
    },
    "zhou_enlai": {
        "stance": "统筹渡河与后卫，务求周密",
        "dialogue": "各军团意见都摆在桌上了。渡河序列、后卫掩护、伤员安置，"
                    "三件事要一并定下，缺一不可。（剧情化回电，非史实原话）",
    },
}


def council_out(row: CouncilMeeting) -> CouncilOut:
    return CouncilOut(
        id=row.id,
        turn=row.turn,
        topic=row.topic.value,
        topic_detail=row.topic_detail,
        status=row.status.value,
        attendee_keys=row.attendee_keys or [],
        staff_summary_md=row.staff_summary_md,
        synthesis=row.synthesis or {},
        resolution=row.resolution,
        capacity_cost=row.capacity_cost,
        fallback_applied=row.fallback_applied,
        convened_at=row.convened_at,
        resolved_at=row.resolved_at,
    )


async def _active_council(db: AsyncSession, session: GameSession) -> CouncilMeeting | None:
    import sqlalchemy as sa

    return await db.scalar(
        sa.select(CouncilMeeting).where(
            CouncilMeeting.session_id == session.id,
            CouncilMeeting.status.in_((CouncilStatus.CONVENED, CouncilStatus.IN_PROGRESS)),
        )
    )


async def convene(
    db: AsyncSession,
    session: GameSession,
    user: User,
    body,
    idempotency_key: str | None,
) -> CouncilMeeting:
    if session.status not in (SessionStatus.ORDERING, SessionStatus.AI_CONSULTING):
        raise ApiError(
            ec.SESSION_INVALID_STATE, "当前阶段不能召开军委会议。", 409,
            {"current_status": session.status.value,
             "allowed_statuses": ["ORDERING", "AI_CONSULTING"]},
        )
    active = await _active_council(db, session)
    if active is not None:
        raise ApiError(
            ec.SESSION_COUNCIL_ACTIVE, "已有会议未拍板。", 409,
            {"council_meeting_id": str(active.id)},
        )

    # 幂等重放
    idem_key = f"api:council:{session.id}:{idempotency_key}" if idempotency_key else None
    if idem_key:
        from app.services.events.append import find_by_idempotency_key

        head = await find_by_idempotency_key(db, idem_key)
        if head is not None:
            import sqlalchemy as sa
            import uuid as _uuid

            row = await db.scalar(
                sa.select(CouncilMeeting).where(
                    CouncilMeeting.id
                    == _uuid.UUID((head.payload or {})["council_meeting_id"])
                )
            )
            return row

    attendees = list(body.attendee_keys or DEFAULT_ATTENDEES)
    unknown = [k for k in attendees if k not in llm.COMMANDERS]
    if unknown:
        raise ApiError(ec.VALIDATION_ERROR, "与会人不在人物注册表。", 422, {"unknown": unknown})
    topic = CouncilTopic(body.topic)
    if topic == CouncilTopic.OTHER and not (body.topic_detail and body.topic_detail.strip()):
        raise ApiError(ec.VALIDATION_ERROR, "topic=OTHER 必须给出议题描述。", 422)

    await gate_input(db, session, user, body.topic_detail)

    scenario = await state_mod.get_scenario(db, session)
    config = state_mod.scenario_config(scenario)
    state = await state_mod.load_state(db, session)
    used = int(state["player_view"]["signal_capacity"].get("used", 0))
    cap = int(state["player_view"]["signal_capacity"].get("turn_capacity", 10))
    cost = capacity_mod.council_cost(config)
    if used + cost > cap:
        raise ApiError(
            ec.ORDER_CAPACITY_EXCEEDED,
            f"机要科容量不足（{used}/{cap}），无法召集会议。",
            422,
            {"capacity": cap, "used": used, "requested_cost": cost},
        )

    turn = int(state["turn"])
    snap = state_mod.write_snapshot(db, session, state, SnapshotKind.COUNCIL_LOCK, turn=turn)
    await db.flush()

    council = CouncilMeeting(
        session_id=session.id,
        turn=turn,
        topic=topic,
        topic_detail=body.topic_detail,
        status=CouncilStatus.CONVENED,
        locked_snapshot_id=snap.id,
        attendee_keys=attendees,
        capacity_cost=cost,
    )
    db.add(council)
    await db.flush()

    result = await state_mod.append_tracked(
        db,
        session,
        [
            {
                "event_type": et.COUNCIL_CONVENED,
                "actor": "PLAYER",
                "visibility": "PLAYER",
                "payload": {
                    "council_meeting_id": str(council.id),
                    "topic": topic.value,
                    "attendee_keys": attendees,
                    "capacity_cost": cost,
                },
            },
            {
                "event_type": et.CAPACITY_CONSUMED,
                "actor": "RULE_ENGINE",
                "visibility": "PLAYER",
                "payload": capacity_mod.capacity_consumed_payload(None, 0, used + cost, cap, config)
                | {"reason": "COUNCIL"},
            },
        ],
        turn=turn,
        idempotency_key=idem_key,
    )
    # 注意：COUNCIL_CONVENED 的 reducer 已把 capacity_cost 计入 used，
    # CAPACITY_CONSUMED 事件此处 cost=0 只做对账锚点（避免双扣，data-model §5.2）。
    new_state = await state_mod.load_state(db, session)
    await state_mod.sync_projections(db, session, new_state, result.events)
    await manager.publish(
        str(session.id),
        "session.status",
        {
            "old_status": "ORDERING",
            "new_status": session.status.value,
            "turn": turn,
            "node_key": session.current_node_key,
            "reason": "COUNCIL_CONVENED",
        },
        event_seq=session.last_event_seq,
    )
    await push_state_patch(db, session)

    from app.workers.dispatch import dispatch_run_council_meeting

    await dispatch_run_council_meeting(db, session, council)
    return council


async def run_council_meeting(
    db: AsyncSession, session: GameSession, council: CouncilMeeting
) -> None:
    """参谋摘要 → 各将领立场 → DebateRoom 汇总 → IN_PROGRESS（待拍板）。"""
    state = await state_mod.load_state(db, session)
    pv = state["player_view"]
    estimates = pv.get("enemy_estimates") or []
    est_text = "；".join(
        f"{e.get('subject_unit_key')}：{e.get('scale_text')}（可信度 {e.get('confidence')}）"
        for e in estimates[:3]
    ) or "当面敌情不明"
    staff_summary = (
        f"参谋部汇总：回合 {state['turn']}（{state['node_key']}）。敌情：{est_text}。"
        f"统帅部威胁 {pv.get('hq_threat', 0)}，机要容量 "
        f"{pv['signal_capacity']['used']}/{pv['signal_capacity']['turn_capacity']}。"
        f"（剧情化会议纪要，非史实记录）"
    )
    council.staff_summary_md = staff_summary
    await manager.publish(
        str(session.id),
        "council.message",
        {"council_meeting_id": str(council.id), "phase": "STAFF_SUMMARY",
         "staff_summary_md": staff_summary, "fallback_applied": False},
    )

    statements: list[dict] = []
    fallback_any = False
    for key in council.attendee_keys or []:
        info = llm.COMMANDERS.get(key)
        if info is None or info["audience"] != "commander":
            continue
        if info["kind"] == "leader":
            # SCRIPTED_PUBLIC：预写文案查表，结构性无 LLM 分支
            picks = scripted.pick(
                key, state["node_key"],
                {"turn": state["turn"], "hq_threat": pv.get("hq_threat", 0)},
            )
            if picks:
                dialogue = picks[0]["text"] if "text" in picks[0] else picks[0].get("dialogue", "")
                stance = picks[0].get("stance", "预写发言")
            else:
                canned = _LEADER_COUNCIL_LINES[key]
                dialogue, stance = canned["dialogue"], canned["stance"]
            output = {"intent": "ADVISE", "stance": stance, "dialogue": dialogue,
                      "confidence": 0.8, "tone": "CALM"}
        else:
            result = await llm.run_commander(
                key,
                {"turn": state["turn"],
                 "player_order": f"军委会议议题：{council.topic.value}",
                 "turn_context": council.staff_summary_md},
                mode="public",
            )
            output = result["output"]
            if result["meta"].get("fallback"):
                fallback_any = True
            try:  # 调用日志旁路（失败只 log 不断业务）
                await llm_log.record_llm_call(
                    db, session=session, commander_key=key,
                    task_name="run_council_meeting", result=result,
                )
            except Exception:  # noqa: BLE001
                pass

        telegram = await send_telegram(
            db,
            session,
            kind=TelegramKind.COUNCIL_STATEMENT,
            sender_commander_key=key if info["kind"] != "leader" else None,
            sender_label=info["name"],
            body_md=output["dialogue"],
            turn=council.turn,
            payload={"intent": output["intent"], "summary": output["stance"],
                     "confidence": output.get("confidence"),
                     "tone": output.get("tone", "CALM")},
            historical_note=COUNCIL_NOTE,
            council_meeting_id=council.id,
        )
        result_evt = await state_mod.append_tracked(
            db,
            session,
            [{
                "event_type": et.COUNCIL_STATEMENT,
                "actor": "AGENT",
                "visibility": "PLAYER",
                "payload": {
                    "council_meeting_id": str(council.id),
                    "commander_key": key,
                    "intent": output["intent"],
                    "stance": output["stance"],
                    "telegram_id": telegram.id,
                },
            }],
            turn=council.turn,
        )
        await manager.publish(
            str(session.id),
            "council.message",
            {"council_meeting_id": str(council.id), "phase": "STATEMENT",
             "statement": {"commander_key": key, "stance": output["stance"],
                           "intent": output["intent"], "telegram_id": telegram.id},
             "fallback_applied": False},
            event_seq=result_evt.last_seq,
        )
        statements.append({
            "commander_key": key,
            "intent": output["intent"],
            "stance": output["stance"],
            "dialogue": output["dialogue"],
        })

    synth_result = await llm.run_council(
        statements,
        {"council_topic": council.topic.value,
         "game_state_brief": council.staff_summary_md},
    )
    try:  # DebateRoom 汇总调用日志（旁路）
        await llm_log.record_llm_call(
            db, session=session, task_name="run_council_meeting", result=synth_result
        )
    except Exception:  # noqa: BLE001
        pass
    synthesis = synth_result["output"]
    if synth_result["meta"].get("fallback"):
        fallback_any = True
    council.synthesis = synthesis
    council.fallback_applied = fallback_any
    council.status = CouncilStatus.IN_PROGRESS  # 待玩家拍板态（api-contract 附录 A-7）
    state = await state_mod.load_state(db, session)
    await state_mod.sync_projections(db, session, state, [])
    await manager.publish(
        str(session.id),
        "council.message",
        {"council_meeting_id": str(council.id), "phase": "SYNTHESIS",
         "synthesis": synthesis, "fallback_applied": fallback_any},
    )


async def resolve(
    db: AsyncSession,
    session: GameSession,
    user: User,
    council: CouncilMeeting,
    body,
) -> tuple[CouncilMeeting, Order | None]:
    if council.status != CouncilStatus.IN_PROGRESS:
        raise ApiError(
            ec.SESSION_COUNCIL_NOT_READY, "会议尚未形成方案或已拍板。", 409,
            {"council_status": council.status.value},
        )
    if body.dismiss and body.chosen_option_id:
        raise ApiError(ec.VALIDATION_ERROR, "chosen_option_id 与 dismiss 二选一。", 422)
    if not body.dismiss and not body.chosen_option_id:
        raise ApiError(ec.VALIDATION_ERROR, "必须给出 chosen_option_id 或 dismiss。", 422)

    await gate_input(db, session, user, body.decree_text)

    scenario = await state_mod.get_scenario(db, session)
    config = state_mod.scenario_config(scenario)
    state = await state_mod.load_state(db, session)
    order_row: Order | None = None
    options = (council.synthesis or {}).get("options") or []

    if body.dismiss:
        resolution = {"dismissed": True, "decree_text": body.decree_text, "order_id": None}
    else:
        option = next(
            (o for o in options if o.get("option_id") == body.chosen_option_id), None
        )
        if option is None:
            raise ApiError(
                ec.VALIDATION_ERROR, "所选方案不存在。", 422,
                {"chosen_option_id": body.chosen_option_id,
                 "available": [o.get("option_id") for o in options]},
            )
        items = _ensure_item_ids(list(option.get("orders") or option.get("order_items") or []))
        problem = _validate_items(items, state, config)
        if problem is not None:
            code, _reason, detail = problem
            raise ApiError(code, "决议单校验未通过。", 422, detail)
        order_row = Order(
            session_id=session.id,
            turn=council.turn,
            source=OrderSource.COUNCIL_RESOLUTION,
            raw_text=body.decree_text,
            items=items,
            status=OrderStatus.SUBMITTED,
            priority=OrderPriority.HIGH,
            council_meeting_id=council.id,
        )
        db.add(order_row)
        await db.flush()
        submitted = {
            "event_type": et.ORDER_SUBMITTED,
            "actor": "PLAYER",
            "visibility": "PLAYER",
            "payload": {"order_id": str(order_row.id), "source": "COUNCIL_RESOLUTION",
                        "priority": "HIGH"},
        }
        await _accept_order(
            db, session, order_row, items, state, config,
            extra_head_events=[submitted, structured_parsed_event(order_row, items)],
        )
        resolution = {
            "dismissed": False,
            "chosen_option_id": body.chosen_option_id,
            "decree_text": body.decree_text,
            "order_id": str(order_row.id),
        }

    result = await state_mod.append_tracked(
        db,
        session,
        [{
            "event_type": et.COUNCIL_RESOLVED,
            "actor": "PLAYER",
            "visibility": "PLAYER",
            "payload": {
                "council_meeting_id": str(council.id),
                "chosen_option_id": None if body.dismiss else body.chosen_option_id,
                "dismissed": bool(body.dismiss),
                "order_id": resolution.get("order_id"),
                "options": [
                    {"option_id": o.get("option_id"), "title": o.get("title") or o.get("label")}
                    for o in options
                ],
            },
        }],
        turn=council.turn,
    )
    council.status = CouncilStatus.RESOLVED
    council.resolution = resolution
    council.resolved_at = state_mod.utcnow()

    new_state = await state_mod.load_state(db, session)
    await state_mod.sync_projections(db, session, new_state, result.events)

    decree_body = body.decree_text or (
        f"军委决议：采纳方案 {body.chosen_option_id}。" if not body.dismiss
        else "军委决议：本议题搁置，各部维持既定部署。"
    )
    await send_telegram(
        db,
        session,
        kind=TelegramKind.SYSTEM_BULLETIN,
        sender_label="中革军委",
        body_md=f"{decree_body}（剧情化会议纪要，非史实记录）",
        turn=council.turn,
        historical_note=COUNCIL_NOTE,
        council_meeting_id=council.id,
        order_id=order_row.id if order_row is not None else None,
    )
    await manager.publish(
        str(session.id),
        "council.message",
        {"council_meeting_id": str(council.id), "phase": "RESOLVED",
         "resolution": resolution, "fallback_applied": council.fallback_applied},
        event_seq=session.last_event_seq,
    )
    await push_state_patch(db, session)
    return council, order_row
