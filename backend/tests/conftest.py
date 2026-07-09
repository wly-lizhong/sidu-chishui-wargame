# -*- coding: utf-8 -*-
"""后端基础测试夹具：aiosqlite 内存库 + httpx ASGITransport 客户端 + 最小剧本 fixture。

- 无 PG/Redis 也能全绿（sqlite 走 metadata.create_all，不走 alembic）。
- 最小剧本：2 回合 / 3 地点 / 2 单位（不依赖并行 agent 的真实 seed 文件）。
"""
from __future__ import annotations

import os
import sys
from datetime import date
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

# 测试套件强制 mock LLM：环境变量优先级高于 .env（pydantic-settings），
# 防止本地 .env 切到 LLM_MODE=real 时测试真调外部 API（慢 + 花钱 + 断言漂移）。
# live_llm 真调档由 tests/llm/test_live_smoke.py 自行读 .env 原值判定 skip。
os.environ["LLM_MODE"] = "mock"

import pytest  # noqa: E402
from httpx import ASGITransport, AsyncClient  # noqa: E402
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine  # noqa: E402
from sqlalchemy.pool import StaticPool  # noqa: E402

from app.core.database import get_db  # noqa: E402
from app.main import create_app  # noqa: E402
from app.models import Base  # noqa: E402
from app.models.enums import Echelon, LocationType, ScenarioStatus, Side  # noqa: E402
from app.models.scenario import Scenario, ScenarioLocation, ScenarioNode, ScenarioUnit  # noqa: E402

# ---------------------------------------------------------------- 最小剧本数据

MINI_CONFIG = {
    "config_version": 1,
    "signal_capacity": {"per_turn_base": 10},
    "crossing": {
        "sites": {"hunxikou": {"initial_boats": 10, "boat_capacity_per_hour": 40, "pontoon_allowed": True}}
    },
    "weather_schedule": {"1": "CLEAR", "2": "LIGHT_RAIN"},
}

MINI_NODES = [
    {
        "turn": 1,
        "node_key": "occupy_tucheng",
        "title": "占土城",
        "battle_date_label": "1935-01-24",
        "objectives": [{"key": "hold_tucheng", "text": "占领并控制土城", "weight": 1.0}],
        "interventions": [],
    },
    {
        "turn": 2,
        "node_key": "north_setback",
        "title": "北取赤水受挫",
        "battle_date_label": "1935-01-25",
        "objectives": [],
        "interventions": [],
    },
]

MINI_LOCATIONS = [
    {"location_key": "tucheng", "name_1935": "土城", "name_modern": "习水县土城镇",
     "x": 412, "y": 700, "location_type": LocationType.TOWN},
    {"location_key": "qinggangpo", "name_1935": "青杠坡", "name_modern": "土城东北约3km",
     "x": 462, "y": 667, "location_type": LocationType.BATTLEFIELD},
    {"location_key": "hunxikou", "name_1935": "浑溪口", "name_modern": "土城渡口",
     "x": 395, "y": 690, "location_type": LocationType.FERRY},
]

MINI_UNITS = [
    {
        "unit_key": "red_3_corps", "name": "红三军团", "side": Side.RED, "echelon": Echelon.CORPS,
        "commander_key": None, "parent_unit_key": None, "initial_location_key": "qinggangpo",
        "initial_stats": {"troop": 13000, "ammo": 55, "food": 60, "fatigue": 35,
                          "morale": 78, "wounded": 300, "training": 1.05, "equipment": 0.85},
        "is_offmap": False, "player_controllable": True,
    },
    {
        "unit_key": "guo_xunqi_group", "name": "郭勋祺部", "side": Side.CHUAN, "echelon": Echelon.GROUP,
        "commander_key": None, "parent_unit_key": None, "initial_location_key": "tucheng",
        "initial_stats": {"troop": 10000, "ammo": 75, "food": 70, "fatigue": 20,
                          "morale": 72, "wounded": 0, "training": 1.0, "equipment": 1.1},
        "is_offmap": False, "player_controllable": False,
    },
]


# ---------------------------------------------------------------- DB / app / client

@pytest.fixture
async def db_engine():
    engine = create_async_engine(
        "sqlite+aiosqlite://",
        poolclass=StaticPool,
        connect_args={"check_same_thread": False},
    )
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    yield engine
    await engine.dispose()


@pytest.fixture
async def db_sessionmaker(db_engine):
    return async_sessionmaker(db_engine, class_=AsyncSession, expire_on_commit=False)


@pytest.fixture
async def db(db_sessionmaker):
    async with db_sessionmaker() as session:
        yield session


@pytest.fixture
async def app(db_sessionmaker):
    application = create_app()

    async def _test_get_db():
        async with db_sessionmaker() as session:
            yield session

    application.dependency_overrides[get_db] = _test_get_db
    return application


@pytest.fixture
async def client(app):
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as c:
        yield c


# ---------------------------------------------------------------- 最小剧本 fixture

@pytest.fixture
async def mini_scenario(db_sessionmaker):
    """最小可开局剧本：2 回合 / 3 地点 / 2 单位。返回 scenario 行。"""
    async with db_sessionmaker() as session:
        scenario = Scenario(
            code="yidu_chishui",
            version="1.0.0",
            title="一渡赤水·统帅席",
            subtitle="测试最小剧本",
            status=ScenarioStatus.ACTIVE,
            start_date=date(1935, 1, 24),
            end_date=date(1935, 1, 29),
            total_turns=2,
            briefing_md="测试简报。历史战役艺术化沙盘，非测绘导航地图。",
            config=MINI_CONFIG,
        )
        session.add(scenario)
        await session.flush()

        for n in MINI_NODES:
            session.add(
                ScenarioNode(
                    scenario_id=scenario.id,
                    turn=n["turn"],
                    node_key=n["node_key"],
                    title=n["title"],
                    battle_date_label=n["battle_date_label"],
                    briefing_md=f"回合 {n['turn']} 简报（剧情化，非史实原文）",
                    objectives=n["objectives"],
                    interventions=n["interventions"],
                )
            )
        for loc in MINI_LOCATIONS:
            session.add(ScenarioLocation(scenario_id=scenario.id, terrain={"terrain_type": "road"}, **loc))
        for u in MINI_UNITS:
            session.add(ScenarioUnit(scenario_id=scenario.id, **u))

        await session.commit()
        await session.refresh(scenario)
        return scenario


# ---------------------------------------------------------------- API 辅助

@pytest.fixture
async def guest_token(client):
    """签发一个游客 token。"""
    resp = await client.post(
        "/api/auth/guest",
        json={"device_fingerprint": "fp_test_0123456789abcdef"},
    )
    assert resp.status_code == 201, resp.text
    return resp.json()["token"]


@pytest.fixture
def auth_headers(guest_token):
    return {"Authorization": f"Bearer {guest_token}"}
