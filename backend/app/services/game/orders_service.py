"""军令管线（api-contract §2.3.8）：安全审 → 解析(mock) → 裁决/扣容量 → 将领回电。

结构化路径（BUTTON/MAP_ACTION）：同步裁决，201。
自然语言路径（NATURAL_LANGUAGE/TELEGRAM_PANEL）：ORDER_SUBMITTED 后经
llm.parse_player_order 解析（eager 模式内联执行），202。

裁决规则（规则引擎口径，与 rules._settle_orders 同一注册表）：
未知单位/地点、越权（非 RED）、容量不足 → 拒绝；容量在提交时同步扣减
（CAPACITY_CONSUMED），结算时 rules 侧对 pv 中 status=ACCEPTED 的命令直接执行、
不二次扣容量。
"""
from __future__ import annotations

import json
import uuid
from decimal import Decimal

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import errors as ec
from app.core.errors import ApiError
from app.models.enums import (
    OrderPriority,
    OrderSource,
    OrderStatus,
    SessionStatus,
    TelegramKind,
)
from app.models.session import GameSession, Order
from app.models.user import User
from app.schemas.common import OrderOut
from app.services.events import event_types as et
from app.services.game import llm_log
from app.services.game import state as state_mod
from app.services.game.player_view import push_state_patch
from app.services.game.safety_service import gate_input
from app.services.game.telegrams import send_telegram
from app.services.llm import runtime as llm
from app.services.rules import capacity as capacity_mod
from app.services.rules.movement import normalize_locations
from app.ws.manager import manager

ORDERABLE_STATUSES = frozenset({SessionStatus.ORDERING, SessionStatus.AI_CONSULTING})


def order_out(row: Order) -> OrderOut:
    return OrderOut(
        id=row.id,
        turn=row.turn,
        source=row.source.value,
        raw_text=row.raw_text,
        map_refs=row.map_refs or [],
        player_intent=row.player_intent,
        items=row.items or [],
        status=row.status.value,
        priority=row.priority.value,
        capacity_cost=row.capacity_cost,
        council_meeting_id=row.council_meeting_id,
        reject_reason=row.reject_reason,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


def _ensure_item_ids(items: list[dict]) -> list[dict]:
    out = []
    for i, it in enumerate(items, start=1):
        entry = dict(it)
        entry.setdefault("item_id", f"i{i}")
        out.append(entry)
    return out


def _validate_items(
    items: list[dict], state: dict, config: dict
) -> tuple[str, str, dict] | None:
    """→ None（合法）或 (error_code, reason_code, detail)。"""
    units = {u["unit_key"]: u for u in state["engine"]["units"]}
    locations = normalize_locations(config, state)
    for it in items:
        target = units.get(it.get("target_unit"))
        if target is None:
            return ec.ORDER_UNKNOWN_UNIT, "UNKNOWN_UNIT", {"unit_key": it.get("target_unit")}
        if target.get("side") != "RED":
            return ec.ORDER_OUT_OF_SCOPE, "OUT_OF_SCOPE", {"unit_key": it.get("target_unit")}
        loc = it.get("location")
        if loc is not None and loc not in locations:
            return ec.ORDER_UNKNOWN_LOCATION, "UNKNOWN_LOCATION", {"location_key": loc}
    return None


def _capacity_state(state: dict) -> tuple[int, int]:
    sc = state["player_view"]["signal_capacity"]
    return int(sc.get("used", 0)), int(sc.get("turn_capacity", 10))


def structured_parsed_event(row: Order, items: list[dict]) -> dict:
    """结构化命令（BUTTON/MAP_ACTION/COUNCIL_RESOLUTION）的 ORDER_PARSED 事件。

    结构化路径无 LLM 解析，置信度恒 1.0；items 必须进事件，
    reducer 靠它填充 pending_orders.items，ORDER_ACCEPTED 才能设 posture。
    """
    return {
        "event_type": et.ORDER_PARSED,
        "actor": "RULE_ENGINE",
        "visibility": "PLAYER",
        "payload": {
            "order_id": str(row.id),
            "player_intent": {"intent": "ISSUE_ORDER",
                              "urgency": row.priority.value},
            "items": items,
            "parse_confidence": 1.0,
            "fallback_level": 0,
        },
    }


async def _accept_order(
    db: AsyncSession,
    session: GameSession,
    row: Order,
    items: list[dict],
    state: dict,
    config: dict,
    *,
    idempotency_key: str | None = None,
    extra_head_events: list[dict] | None = None,
) -> dict:
    """ORDER_ACCEPTED + CAPACITY_CONSUMED 批次；返回 capacity 块。"""
    used, cap = _capacity_state(state)
    units = {u["unit_key"]: u for u in state["engine"]["units"]}
    cost = capacity_mod.order_cost(
        {"priority": row.priority.value, "items": items}, units, config
    )
    used_after = used + cost
    events = list(extra_head_events or [])
    events.append({
        "event_type": et.ORDER_ACCEPTED,
        "actor": "RULE_ENGINE",
        "visibility": "PLAYER",
        "payload": {
            "order_id": str(row.id),
            "item_ids": [it["item_id"] for it in items],
            "capacity_cost": cost,
            "effective_turn": row.turn,
        },
    })
    events.append({
        "event_type": et.CAPACITY_CONSUMED,
        "actor": "RULE_ENGINE",
        "visibility": "PLAYER",
        "payload": capacity_mod.capacity_consumed_payload(str(row.id), cost, used_after, cap, config),
    })
    await state_mod.append_tracked(
        db, session, events, turn=row.turn, idempotency_key=idempotency_key
    )
    row.status = OrderStatus.ACCEPTED
    row.items = items
    row.capacity_cost = cost
    return {"cost": cost, "used": used_after, "capacity": cap, "overloaded": used_after > cap}


async def run_commander_agents(
    db: AsyncSession,
    session: GameSession,
    row: Order,
    state: dict,
    *,
    limit: int = 2,
) -> None:
    """相关将领回电（mock/real 同链路）：typing → 电文 → ADVICE/OBJECTION 事件。

    领袖（mao_zedong/zhou_enlai）不在任何单位 commander_key 上，天然不进本函数；
    即便被显式传入，llm.run_commander(public) 第一行即抛（结构性不可达）。
    """
    units = {u["unit_key"]: u for u in state["engine"]["units"]}
    commanders: list[str] = []
    for it in row.items or []:
        unit = units.get(it.get("target_unit"))
        key = unit.get("commander_key") if unit else None
        if key and key not in commanders and key in llm.COMMANDERS:
            info = llm.COMMANDERS[key]
            if info["kind"] == "leader" or info["audience"] != "commander":
                continue  # 领袖走 scripted；敌方旁白不进玩家电报流
            commanders.append(key)
    batch_logs: list = []  # 本次回电批的 llm_call_logs 行（cost.update 聚合用）
    for key in commanders[:limit]:
        info = llm.COMMANDERS[key]
        await manager.publish(
            str(session.id),
            "commander.typing",
            {
                "commander_key": key,
                "sender_label": info["name"],
                "state": "START",
                "order_id": str(row.id),
                "council_meeting_id": None,
                "expected_seconds": 3,
            },
        )
        unit_brief = [
            {k: u.get(k) for k in ("unit_key", "troop_current", "morale", "ammo", "posture")}
            for u in state["engine"]["units"]
            if u.get("commander_key") == key
        ]
        used, cap = _capacity_state(state)
        result = await llm.run_commander(
            key,
            {
                "turn": state["turn"],
                "player_order": row.raw_text or json.dumps(row.items, ensure_ascii=False),
                "unit_state": unit_brief,
                "capacity_state": f"本回合电报容量 {max(0, cap - used)}/{cap}",
            },
            mode="public",
        )
        try:  # 调用日志旁路：落库失败只 log 不断业务（record_llm_call 内部亦自吞）
            log_row = await llm_log.record_llm_call(
                db, session=session, commander_key=key,
                task_name="run_commander_agents", result=result,
            )
            if log_row is not None:
                batch_logs.append(log_row)
        except Exception:  # noqa: BLE001
            pass
        output = result["output"]
        telegram = await send_telegram(
            db,
            session,
            kind=TelegramKind.COMMANDER_REPLY,
            sender_commander_key=key,
            sender_label=info["name"],
            body_md=output["dialogue"],
            turn=row.turn,
            payload={
                "intent": output["intent"],
                "summary": output["stance"],
                "confidence": output.get("confidence"),
                "tone": output.get("tone", "CALM"),
            },
            order_id=row.id,
        )
        advice_type = (
            et.COMMANDER_OBJECTION if output["intent"] in ("OBJECT", "REFUSE")
            else et.COMMANDER_ADVICE
        )
        await state_mod.append_tracked(
            db,
            session,
            [{
                "event_type": advice_type,
                "actor": "AGENT",
                "visibility": "PLAYER",
                "payload": {
                    "order_id": str(row.id),
                    "commander_key": key,
                    "intent": output["intent"],
                    "stance": output["stance"],
                    "confidence": output.get("confidence"),
                    "telegram_id": telegram.id,
                },
            }],
            turn=row.turn,
        )
        await manager.publish(
            str(session.id),
            "commander.typing",
            {
                "commander_key": key,
                "sender_label": info["name"],
                "state": "STOP",
                "order_id": str(row.id),
                "council_meeting_id": None,
                "expected_seconds": None,
            },
        )
    # cost.update：聚合本 session llm_call_logs 真实成本（mock 档恒 0 但口径一致）
    session_total, calls_count = await llm_log.session_cost_totals(db, session.id)
    turn_yuan = sum((r.cost_yuan or Decimal("0") for r in batch_logs), Decimal("0"))
    await manager.publish(
        str(session.id),
        "cost.update",
        {
            "session_yuan_total": llm_log.format_yuan(session_total),
            "turn_yuan": llm_log.format_yuan(turn_yuan),
            "degraded": any((r.fallback_level or 0) >= 2 for r in batch_logs),
            "calls_count": calls_count,
            "cache_hit_rate": None,
        },
    )


async def submit_order(
    db: AsyncSession,
    session: GameSession,
    user: User,
    body,
    idempotency_key: str | None,
) -> tuple[int, OrderOut, dict | None, dict | None]:
    """→ (http_status, OrderOut, capacity_block|None, safety_block|None)。"""
    if session.status not in ORDERABLE_STATUSES:
        raise ApiError(
            ec.SESSION_INVALID_STATE,
            "当前阶段不能下达军令。",
            409,
            {
                "current_status": session.status.value,
                "allowed_statuses": sorted(s.value for s in ORDERABLE_STATUSES),
            },
        )

    source = OrderSource(body.source)
    nl_path = source in (OrderSource.NATURAL_LANGUAGE, OrderSource.TELEGRAM_PANEL)
    if nl_path and not (body.raw_text and body.raw_text.strip()):
        raise ApiError(ec.ORDER_EMPTY, "电文内容为空，命令未受理。", 422)
    if not nl_path and not body.items:
        raise ApiError(ec.ORDER_EMPTY, "结构化命令缺少条目。", 422)

    # 幂等重放（事件层兜底键）
    event_idem_key = (
        f"api:orders:{session.id}:{idempotency_key}" if idempotency_key else None
    )
    if event_idem_key:
        from app.services.events.append import find_by_idempotency_key

        head = await find_by_idempotency_key(db, event_idem_key)
        if head is not None:
            order_id = (head.payload or {}).get("order_id")
            row = await db.scalar(
                sa.select(Order).where(Order.id == uuid.UUID(order_id))
            )
            state = await state_mod.load_state(db, session)
            used, cap = _capacity_state(state)
            capacity = None
            if row.capacity_cost is not None:
                capacity = {
                    "cost": row.capacity_cost, "used": used, "capacity": cap,
                    "overloaded": used > cap,
                }
            return (200, order_out(row), capacity, None)

    scenario = await state_mod.get_scenario(db, session)
    config = state_mod.scenario_config(scenario)
    state = await state_mod.load_state(db, session)

    # SafetyGateway 输入审（L3/L4 在内部落库+commit 后抛 ApiError）
    safety_block = await gate_input(db, session, user, body.raw_text)
    effective_text = body.raw_text
    if safety_block and safety_block.get("rewritten_text"):
        effective_text = safety_block["rewritten_text"]

    turn = int(state["turn"])
    priority = OrderPriority(body.priority or "NORMAL")

    # ---------------------------------------------------------------- 结构化路径
    if not nl_path:
        items = _ensure_item_ids([it.model_dump(exclude_none=True) for it in body.items])
        problem = _validate_items(items, state, config)
        if problem is not None:
            code, _reason, detail = problem
            raise ApiError(code, "命令校验未通过。", 422, detail)
        used, cap = _capacity_state(state)
        units = {u["unit_key"]: u for u in state["engine"]["units"]}
        cost = capacity_mod.order_cost({"priority": priority.value, "items": items}, units, config)
        if used + cost > cap:
            raise ApiError(
                ec.ORDER_CAPACITY_EXCEEDED,
                f"本回合机要科容量已用尽（{used}/{cap}），命令未能发出。",
                422,
                {"capacity": cap, "used": used, "requested_cost": cost},
            )

        row = Order(
            session_id=session.id, turn=turn, source=source, raw_text=effective_text,
            map_refs=body.map_refs or [], items=items, status=OrderStatus.SUBMITTED,
            priority=priority,
        )
        db.add(row)
        await db.flush()

        submitted = {
            "event_type": et.ORDER_SUBMITTED,
            "actor": "PLAYER",
            "visibility": "PLAYER",
            "payload": {"order_id": str(row.id), "source": source.value, "priority": priority.value},
        }
        # 结构化命令也必须走 SUBMITTED→PARSED→ACCEPTED 三段：
        # reducer 的 pending_orders.items 由 ORDER_PARSED 填充，
        # ORDER_ACCEPTED 才据此设 unit.posture（漏发 = 姿态永不生效）
        parsed = structured_parsed_event(row, items)
        capacity_block = await _accept_order(
            db, session, row, items, state, config,
            idempotency_key=event_idem_key, extra_head_events=[submitted, parsed],
        )
        state = await state_mod.load_state(db, session)
        await state_mod.sync_projections(db, session, state, [])
        await send_telegram(
            db, session,
            kind=TelegramKind.ORDER_CONFIRM,
            sender_label="机要科",
            body_md="军委电令已译发各部，静候各军团回电。（剧情化回电，非史实原话）",
            turn=turn, order_id=row.id,
        )
        await run_commander_agents(db, session, row, state)
        await push_state_patch(db, session)
        await db.refresh(row)
        return (201, order_out(row), capacity_block, safety_block)

    # ---------------------------------------------------------------- 自然语言路径
    row = Order(
        session_id=session.id, turn=turn, source=source, raw_text=effective_text,
        map_refs=body.map_refs or [], items=[], status=OrderStatus.SUBMITTED,
        priority=priority,
    )
    db.add(row)
    await db.flush()
    await state_mod.append_tracked(
        db,
        session,
        [{
            "event_type": et.ORDER_SUBMITTED,
            "actor": "PLAYER",
            "visibility": "PLAYER",
            "payload": {"order_id": str(row.id), "source": source.value, "priority": priority.value},
        }],
        turn=turn,
        idempotency_key=event_idem_key,
    )
    # 解析链（eager 内联；生产模式由 Celery parse_player_order 包装同一函数）
    await parse_and_adjudicate(db, session, row, state, config)
    state = await state_mod.load_state(db, session)
    await state_mod.sync_projections(db, session, state, [])
    if row.status == OrderStatus.ACCEPTED:
        await run_commander_agents(db, session, row, state)
    await push_state_patch(db, session)
    await db.refresh(row)
    return (202, order_out(row), None, safety_block)


async def parse_and_adjudicate(
    db: AsyncSession,
    session: GameSession,
    row: Order,
    state: dict,
    config: dict,
) -> None:
    """NL 解析 → OrderEngine 裁决（parse_player_order 任务的本体）。"""
    used, cap = _capacity_state(state)
    result = await llm.parse_player_order(
        row.raw_text or "",
        {
            "map_refs": row.map_refs,
            "game_state_brief": f"回合{state['turn']} {state['node_key']}",
            "capacity_state": f"本回合电报容量 {max(0, cap - used)}/{cap}",
        },
    )
    try:  # NL 解析调用日志（旁路，失败不断业务）
        await llm_log.record_llm_call(
            db, session=session, task_name="parse_player_order", result=result
        )
    except Exception:  # noqa: BLE001
        pass
    intent = result["output"]
    items = _ensure_item_ids(list(intent.get("orders") or []))
    player_intent = {
        "intent": intent.get("meta_intent", "ISSUE_ORDER"),
        "constraints": intent.get("constraints", []),
        "urgency": intent.get("urgency", "NORMAL"),
    }
    await state_mod.append_tracked(
        db,
        session,
        [{
            "event_type": et.ORDER_PARSED,
            "actor": "AGENT",
            "visibility": "PLAYER",
            "payload": {
                "order_id": str(row.id),
                "player_intent": player_intent,
                "items": items,
                "parse_confidence": intent.get("confidence", 0.0),
                "fallback_level": 1 if result["meta"].get("fallback") else 0,
            },
        }],
        turn=row.turn,
    )
    row.player_intent = player_intent
    row.items = items
    row.status = OrderStatus.PARSED

    async def _reject(reason_code: str, detail: str) -> None:
        await state_mod.append_tracked(
            db,
            session,
            [{
                "event_type": et.ORDER_REJECTED,
                "actor": "RULE_ENGINE",
                "visibility": "PLAYER",
                "payload": {"order_id": str(row.id), "reason_code": reason_code, "detail": detail},
            }],
            turn=row.turn,
        )
        row.status = OrderStatus.REJECTED
        row.reject_reason = reason_code
        await send_telegram(
            db, session,
            kind=TelegramKind.ORDER_CONFIRM,
            sender_label="机要科",
            body_md="统帅，来电所示命令机要科未能核准拍发，请重述明确的部队与行止。（剧情化回电，非史实原话）",
            turn=row.turn, order_id=row.id,
        )

    if intent.get("meta_intent") == "INVALID" or not items:
        await _reject("INVALID_STATE", "解析未产出可执行命令")
        return
    problem = _validate_items(items, state, config)
    if problem is not None:
        _code, reason_code, detail = problem
        await _reject(reason_code, json.dumps(detail, ensure_ascii=False))
        return
    units = {u["unit_key"]: u for u in state["engine"]["units"]}
    cost = capacity_mod.order_cost({"priority": row.priority.value, "items": items}, units, config)
    if used + cost > cap:
        await _reject("CAPACITY_EXCEEDED", f"容量不足：需 {cost}，剩 {max(0, cap - used)}")
        return
    await _accept_order(db, session, row, items, state, config)
