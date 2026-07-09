"""剧本端点（api-contract §2.2.1/§2.2.2）。

`scenarios.config` 与 `scenario_nodes.scripted_events/transition_rules/objectives`
永不出本组 API（防剧透 + 引擎内部参数不出网）。
"""
from __future__ import annotations

import uuid

import sqlalchemy as sa
from fastapi import APIRouter

from app.api.deps import CurrentUser, Db
from app.core import errors as ec
from app.core.errors import ApiError
from app.models.enums import ScenarioStatus
from app.models.scenario import Scenario, ScenarioLocation, ScenarioNode
from app.schemas.common import (
    ScenarioDetail,
    ScenarioDetailOut,
    ScenarioListItem,
    ScenarioListOut,
    ScenarioLocationBrief,
    ScenarioNodeBrief,
)

router = APIRouter(tags=["scenarios"])


def _list_item(s: Scenario) -> ScenarioListItem:
    return ScenarioListItem(
        id=s.id,
        code=s.code,
        version=s.version,
        title=s.title,
        subtitle=s.subtitle,
        start_date=s.start_date.isoformat(),
        end_date=s.end_date.isoformat(),
        total_turns=s.total_turns,
    )


@router.get("/api/scenarios", response_model=ScenarioListOut)
async def list_scenarios(user: CurrentUser, db: Db) -> ScenarioListOut:
    rows = (
        await db.scalars(
            sa.select(Scenario)
            .where(Scenario.status == ScenarioStatus.ACTIVE)
            .order_by(Scenario.code, Scenario.version)
        )
    ).all()
    return ScenarioListOut(items=[_list_item(s) for s in rows])


@router.get("/api/scenarios/{scenario_id}", response_model=ScenarioDetailOut)
async def get_scenario(scenario_id: uuid.UUID, user: CurrentUser, db: Db) -> ScenarioDetailOut:
    scenario = await db.scalar(sa.select(Scenario).where(Scenario.id == scenario_id))
    if scenario is None:
        raise ApiError(
            ec.SESSION_SCENARIO_NOT_FOUND, "剧本不存在。", 404, {"scenario_id": str(scenario_id)}
        )

    nodes = (
        await db.scalars(
            sa.select(ScenarioNode)
            .where(ScenarioNode.scenario_id == scenario.id)
            .order_by(ScenarioNode.turn)
        )
    ).all()
    locations = (
        await db.scalars(
            sa.select(ScenarioLocation)
            .where(ScenarioLocation.scenario_id == scenario.id)
            .order_by(ScenarioLocation.location_key)
        )
    ).all()

    return ScenarioDetailOut(
        scenario=ScenarioDetail(**_list_item(scenario).model_dump(), briefing_md=scenario.briefing_md),
        nodes=[
            ScenarioNodeBrief(
                turn=n.turn,
                node_key=n.node_key,
                title=n.title,
                battle_date_label=n.battle_date_label,
            )
            for n in nodes
        ],
        locations=[
            ScenarioLocationBrief(
                location_key=loc.location_key,
                name_1935=loc.name_1935,
                name_modern=loc.name_modern,
                x=loc.x,
                y=loc.y,
                location_type=loc.location_type.value,
            )
            for loc in locations
        ],
    )
