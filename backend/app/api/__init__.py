"""API 路由层。

纪律（mvp-build-spec §4 / data-model §6.2）：本包只准消费 snapshot.state 的
player_view 分支与 visibility 过滤后的事件；禁止 import 任何 engine 真值读写
模块（services/game/engine_state 等，import 即 CI 失败）。
"""
from fastapi import APIRouter

from app.api import (
    auth,
    council,
    health,
    intel,
    interventions,
    me,
    orders,
    replays,
    scenarios,
    sessions,
)

api_router = APIRouter()
api_router.include_router(health.router)
api_router.include_router(auth.router)
api_router.include_router(me.router)
api_router.include_router(scenarios.router)
api_router.include_router(sessions.router)
api_router.include_router(orders.router)
api_router.include_router(intel.router)
api_router.include_router(council.router)
api_router.include_router(interventions.router)
api_router.include_router(replays.router)
