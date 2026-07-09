# -*- coding: utf-8 -*-
"""Seed 加载器：读 backend/app/data/*.json 幂等入库（data-model §8）。

用法（backend 目录下）：
    .venv/Scripts/python scripts/load_seeds.py            # 默认读 app/data/
    .venv/Scripts/python scripts/load_seeds.py --data-dir 其他目录

行为：
- 按自然键 upsert（scenario: code+version / node: node_key / location: location_key /
  unit: unit_key / commander: commander_key / claim: claim_key），可重复执行。
- 文件缺失 → 清晰报错并 exit 1（seed 文件由并行 agent 生成，缺哪个说哪个）。
- 加载前做全量交叉校验（data-model §8 通用规则）：
  units.commander_key ⊆ commanders、units.initial_location_key ⊆ locations、
  locations.adjacency.to_location_key ⊆ locations、claims.location_key ⊆ locations、
  nodes.interventions ⊆ conventions §6.2 干预 key；枚举字面量必须全大写合法值。
  校验失败 → 打印全部问题并 exit 1，不写库。
- scenario 行 upsert 后置为 ACTIVE（MVP 单剧本；同 code 其他版本降为 ARCHIVED，
  维持「ACTIVE 同 code 至多一行」的部分唯一索引不变式）。
- prompts.json 属 prompt 域（PromptRegistry，app/promptsdata），不由本脚本入库。
"""
from __future__ import annotations

import argparse
import asyncio
import json
import sys
from datetime import date
from pathlib import Path
from typing import Any

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import sqlalchemy as sa  # noqa: E402

from app.models.claim import HistoricalClaim  # noqa: E402
from app.models.enums import (  # noqa: E402
    AgentMode,
    ClaimCategory,
    ClaimStatus,
    Echelon,
    IntelSource,
    LocationType,
    ScenarioStatus,
    Side,
    SourceLevel,
)
from app.models.scenario import (  # noqa: E402
    Commander,
    Scenario,
    ScenarioLocation,
    ScenarioNode,
    ScenarioUnit,
)
from app.services.events.event_types import INTERVENTION_KEYS  # noqa: E402

DEFAULT_DATA_DIR = BACKEND_DIR / "app" / "data"

# 文件名候选（首个存在者生效）
FILE_CANDIDATES: dict[str, tuple[str, ...]] = {
    "scenario": ("scenario_yidu.json", "scenario.json", "scenarios.json"),
    "locations": ("locations.json",),
    "units": ("units.json",),
    "commanders": ("commanders.json",),
    "claims": ("historical_claims.json", "claims.json"),
}
REQUIRED = ("scenario", "locations", "units", "commanders")  # claims 可后补（warn）


class SeedError(SystemExit):
    def __init__(self, message: str) -> None:
        print(f"[load_seeds] 错误：{message}", file=sys.stderr)
        super().__init__(1)


def _find_file(data_dir: Path, kind: str) -> Path | None:
    for name in FILE_CANDIDATES[kind]:
        p = data_dir / name
        if p.is_file():
            return p
    return None


def _load_json(path: Path) -> dict:
    try:
        with path.open("r", encoding="utf-8") as f:
            return json.load(f)
    except json.JSONDecodeError as e:
        raise SeedError(f"{path} 不是合法 JSON：{e}") from e


def _collect_files(data_dir: Path) -> dict[str, Path]:
    if not data_dir.is_dir():
        raise SeedError(f"seed 目录不存在：{data_dir}")
    files: dict[str, Path] = {}
    missing: list[str] = []
    for kind in FILE_CANDIDATES:
        p = _find_file(data_dir, kind)
        if p is not None:
            files[kind] = p
        elif kind in REQUIRED:
            missing.append(f"{kind}（候选文件名：{' / '.join(FILE_CANDIDATES[kind])}）")
    if missing:
        raise SeedError(
            "缺少必需 seed 文件（由并行 seed agent 生成，先补齐再执行）：\n  - "
            + "\n  - ".join(missing)
            + f"\n  查找目录：{data_dir}"
        )
    return files


# ---------------------------------------------------------------- 交叉校验

def _enum_check(problems: list[str], where: str, enum_cls, value: Any) -> None:
    try:
        enum_cls(value)
    except ValueError:
        problems.append(
            f"{where}: 枚举值非法 {value!r}（合法值：{[e.value for e in enum_cls]}，须全大写）"
        )


def validate(docs: dict[str, dict]) -> None:
    problems: list[str] = []

    commanders = {e["commander_key"] for e in docs["commanders"].get("entries", [])}
    locations = {e["location_key"] for e in docs["locations"].get("entries", [])}
    units = docs["units"].get("entries", [])
    nodes = docs["scenario"].get("nodes", [])
    claims = docs.get("claims", {}).get("entries", []) if "claims" in docs else []

    if not commanders:
        problems.append("commanders.json entries 为空")
    if not locations:
        problems.append("locations.json entries 为空")

    for e in docs["commanders"].get("entries", []):
        where = f"commanders[{e.get('commander_key')}]"
        _enum_check(problems, where, Side, e.get("side"))
        _enum_check(problems, where, AgentMode, e.get("agent_mode"))
        if e.get("research_agent_mode") is not None:
            _enum_check(problems, where, AgentMode, e.get("research_agent_mode"))

    for e in docs["locations"].get("entries", []):
        where = f"locations[{e.get('location_key')}]"
        _enum_check(problems, where, LocationType, e.get("location_type"))
        for adj in e.get("adjacency", []) or []:
            to_key = adj.get("to_location_key")
            if to_key not in locations:
                problems.append(f"{where}: adjacency 引用未注册地点 {to_key!r}")

    unit_keys = set()
    for e in units:
        key = e.get("unit_key")
        unit_keys.add(key)
        where = f"units[{key}]"
        _enum_check(problems, where, Side, e.get("side"))
        _enum_check(problems, where, Echelon, e.get("echelon"))
        ck = e.get("commander_key")
        if ck is not None and ck not in commanders:
            problems.append(f"{where}: commander_key {ck!r} 不在 commanders.json")
        loc = e.get("initial_location_key")
        if loc is not None and loc not in locations:
            problems.append(f"{where}: initial_location_key {loc!r} 不在 locations.json")
        parent = e.get("parent_unit_key")
        if parent is not None and parent not in {u.get("unit_key") for u in units}:
            problems.append(f"{where}: parent_unit_key {parent!r} 不在 units.json")

    for n in nodes:
        where = f"scenario.nodes[{n.get('node_key')}]"
        for ik in n.get("interventions", []) or []:
            if ik not in INTERVENTION_KEYS:
                problems.append(f"{where}: 干预 key {ik!r} 不在 conventions §6.2 注册表")

    for c in claims:
        where = f"claims[{c.get('claim_key')}]"
        _enum_check(problems, where, ClaimCategory, c.get("category"))
        _enum_check(problems, where, SourceLevel, c.get("source_level_best"))
        if c.get("review_status") is not None:
            _enum_check(problems, where, ClaimStatus, c.get("review_status"))
        loc = c.get("location_key")
        if loc is not None and loc not in locations:
            problems.append(f"{where}: location_key {loc!r} 不在 locations.json")
        for s in c.get("subjects", []) or []:
            if s not in unit_keys and s not in commanders:
                problems.append(f"{where}: subject {s!r} 既不是 unit_key 也不是 commander_key")

    if problems:
        raise SeedError("交叉校验失败（共 %d 处），未写库：\n  - %s" % (
            len(problems), "\n  - ".join(problems)
        ))


# ---------------------------------------------------------------- upsert

def _apply(obj: Any, fields: dict[str, Any]) -> None:
    for k, v in fields.items():
        setattr(obj, k, v)


async def upsert_commanders(db, entries: list[dict]) -> int:
    n = 0
    for e in entries:
        fields = dict(
            name=e["name"],
            side=Side(e["side"]),
            role_1935=e["role_1935"],
            agent_mode=AgentMode(e["agent_mode"]),
            research_agent_mode=(
                AgentMode(e["research_agent_mode"]) if e.get("research_agent_mode") else None
            ),
            authority_level=int(e["authority_level"]),
            command_scope=e.get("command_scope", []),
            persona=e["persona"],
            behavior_weights=e["behavior_weights"],
            speech_style=e.get("speech_style", {}),
            mechanics=e.get("mechanics", []),
            prompt_key=e["prompt_key"],
            prompt_version=e["prompt_version"],
            source_level=e.get("source_level", "A/B"),
            public_bio_md=e.get("public_bio_md"),
            portrait_asset=e.get("portrait_asset"),
        )
        row = await db.scalar(
            sa.select(Commander).where(Commander.commander_key == e["commander_key"])
        )
        if row is None:
            db.add(Commander(commander_key=e["commander_key"], **fields))
        else:
            _apply(row, fields)
        n += 1
    return n


async def upsert_scenario(db, doc: dict) -> tuple[Any, int]:
    s = doc["scenario"]
    fields = dict(
        title=s["title"],
        subtitle=s.get("subtitle"),
        start_date=date.fromisoformat(s["start_date"]),
        end_date=date.fromisoformat(s["end_date"]),
        total_turns=int(s["total_turns"]),
        briefing_md=s["briefing_md"],
        config=s["config"],
    )
    row = await db.scalar(
        sa.select(Scenario).where(Scenario.code == s["code"], Scenario.version == s["version"])
    )
    if row is None:
        row = Scenario(code=s["code"], version=s["version"], **fields)
        db.add(row)
        await db.flush()
    else:
        _apply(row, fields)

    # MVP：seed 剧本置 ACTIVE；同 code 其他版本降 ARCHIVED（保部分唯一索引不变式）
    await db.execute(
        sa.update(Scenario)
        .where(
            Scenario.code == s["code"],
            Scenario.id != row.id,
            Scenario.status == ScenarioStatus.ACTIVE,
        )
        .values(status=ScenarioStatus.ARCHIVED)
    )
    row.status = ScenarioStatus.ACTIVE

    n = 0
    for node in doc.get("nodes", []):
        fields = dict(
            turn=int(node["turn"]),
            title=node["title"],
            battle_date_label=node["battle_date_label"],
            briefing_md=node["briefing_md"],
            objectives=node.get("objectives", []),
            interventions=node.get("interventions", []),
            scripted_events=node.get("scripted_events", []),
            transition_rules=node.get("transition_rules", {}),
        )
        existing = await db.scalar(
            sa.select(ScenarioNode).where(
                ScenarioNode.scenario_id == row.id,
                ScenarioNode.node_key == node["node_key"],
            )
        )
        if existing is None:
            db.add(ScenarioNode(scenario_id=row.id, node_key=node["node_key"], **fields))
        else:
            _apply(existing, fields)
        n += 1
    return row, n


async def upsert_locations(db, scenario_id, entries: list[dict]) -> int:
    n = 0
    for e in entries:
        fields = dict(
            name_1935=e["name_1935"],
            name_modern=e.get("name_modern"),
            x=int(e["x"]),
            y=int(e["y"]),
            location_type=LocationType(e["location_type"]),
            terrain=e.get("terrain", {}),
            ferry_props=e.get("ferry_props"),
            adjacency=e.get("adjacency", []),
            notes=e.get("notes"),
        )
        row = await db.scalar(
            sa.select(ScenarioLocation).where(
                ScenarioLocation.scenario_id == scenario_id,
                ScenarioLocation.location_key == e["location_key"],
            )
        )
        if row is None:
            db.add(
                ScenarioLocation(
                    scenario_id=scenario_id, location_key=e["location_key"], **fields
                )
            )
        else:
            _apply(row, fields)
        n += 1
    return n


async def upsert_units(db, scenario_id, entries: list[dict]) -> int:
    n = 0
    for e in entries:
        fields = dict(
            name=e["name"],
            side=Side(e["side"]),
            echelon=Echelon(e["echelon"]),
            commander_key=e.get("commander_key"),
            parent_unit_key=e.get("parent_unit_key"),
            initial_location_key=e.get("initial_location_key"),
            initial_stats=e["initial_stats"],
            is_offmap=bool(e.get("is_offmap", False)),
            player_controllable=bool(e.get("player_controllable", False)),
            notes=e.get("notes"),
        )
        row = await db.scalar(
            sa.select(ScenarioUnit).where(
                ScenarioUnit.scenario_id == scenario_id,
                ScenarioUnit.unit_key == e["unit_key"],
            )
        )
        if row is None:
            db.add(ScenarioUnit(scenario_id=scenario_id, unit_key=e["unit_key"], **fields))
        else:
            _apply(row, fields)
        n += 1
    return n


async def upsert_claims(db, entries: list[dict]) -> int:
    n = 0
    for e in entries:
        fields = dict(
            category=ClaimCategory(e["category"]),
            statement=e["statement"],
            event_date=e.get("event_date"),
            location_key=e.get("location_key"),
            subjects=e.get("subjects", []),
            value=e.get("value"),
            sources=e.get("sources", []),
            source_level_best=SourceLevel(e["source_level_best"]),
            confidence=int(e["confidence"]),
            gameable=bool(e.get("gameable", True)),
            review_status=ClaimStatus(e.get("review_status", "DRAFT")),
            notes=e.get("notes"),
        )
        row = await db.scalar(
            sa.select(HistoricalClaim).where(HistoricalClaim.claim_key == e["claim_key"])
        )
        if row is None:
            db.add(HistoricalClaim(claim_key=e["claim_key"], **fields))
        else:
            _apply(row, fields)
        n += 1
    return n


# ---------------------------------------------------------------- main

async def load_all(data_dir: Path, database_url: str | None = None) -> None:
    files = _collect_files(data_dir)
    docs = {kind: _load_json(path) for kind, path in files.items()}

    # scenario_code 一致性
    scen_code = docs["scenario"]["scenario"]["code"]
    for kind in ("locations", "units"):
        sc = docs[kind].get("scenario_code")
        if sc is not None and sc != scen_code:
            raise SeedError(
                f"{files[kind].name} 的 scenario_code={sc!r} 与剧本 code={scen_code!r} 不一致"
            )

    validate(docs)

    # 校验全过才连库；引擎独立创建（不借 app 全局引擎，脚本自管生命周期）
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

    from app.core.config import get_settings

    url = database_url or get_settings().database_url
    engine = create_async_engine(url)
    if engine.dialect.name == "sqlite":
        # sqlite 自测库自动建表；PG 建表走 alembic upgrade head，不在此自动建
        from app.models import Base

        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    session_factory = async_sessionmaker(engine, expire_on_commit=False)
    try:
        async with session_factory() as db:
            n_cmd = await upsert_commanders(db, docs["commanders"]["entries"])
            scenario, n_nodes = await upsert_scenario(db, docs["scenario"])
            n_loc = await upsert_locations(db, scenario.id, docs["locations"]["entries"])
            n_units = await upsert_units(db, scenario.id, docs["units"]["entries"])
            n_claims = 0
            if "claims" in docs:
                n_claims = await upsert_claims(db, docs["claims"]["entries"])
            else:
                print("[load_seeds] 提示：historical_claims.json 尚未提供，本次跳过 claims。")
            await db.commit()
            code, version = scenario.code, scenario.version
    except (ConnectionRefusedError, OSError, sa.exc.OperationalError, sa.exc.InterfaceError) as e:
        raise SeedError(
            f"数据库连接失败（{url}）：{e}\n"
            "  先启动基础设施：docker compose -f infra/docker-compose.yml up -d，"
            "并执行 alembic upgrade head。"
        ) from e
    finally:
        await engine.dispose()

    print(
        f"[load_seeds] 完成：commanders={n_cmd} scenario={code}@{version}"
        f" nodes={n_nodes} locations={n_loc} units={n_units} claims={n_claims}"
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="幂等加载 seed JSON 入库（data-model §8）")
    parser.add_argument(
        "--data-dir", type=Path, default=DEFAULT_DATA_DIR,
        help=f"seed 目录（默认 {DEFAULT_DATA_DIR}）",
    )
    parser.add_argument(
        "--database-url", default=None,
        help="覆盖 DATABASE_URL（默认读 .env；可用 sqlite+aiosqlite:///path 自测）",
    )
    args = parser.parse_args()
    asyncio.run(load_all(args.data_dir, database_url=args.database_url))


if __name__ == "__main__":
    main()
