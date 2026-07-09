# -*- coding: utf-8 -*-
"""seed 数据结构校验器（seed-data 线交付物，M1-3 支撑）。

用法：
    cd backend && .venv/Scripts/python.exe scripts/validate_seeds.py

对 backend/app/data/ 五个 seed 文件做结构与交叉校验：
  1. locations.json      —— 14 地点：ID/坐标/类型逐点对照 conventions §2，邻接表闭合且对称
  2. units.json          —— 13 单位：阵营/层级/主官对照 conventions §3，外键闭合
  3. commanders.json     —— 16 人物：agent_mode 对照 conventions §4，behavior_weights 对照 agent-prompts §3/§4
  4. scenario_yidu.json  —— 8 节点对照 conventions §5；config 全参数对照 data-model §7；
                            historical_script 结构化命令集（R3 史实基线数据源）引用闭合
  5. historical_claims.json —— ≥24 条；来源分级（compliance §9：gameable 必须 A/B）；
                            其余四文件引用的 claim_key 全部存在

校验基准（conventions.md 注册表）全部硬编码于本文件，seed 与注册表一字不差方可通过。
退出码 0 = 全过；非 0 = 有错误（逐条打印）。
"""
from __future__ import annotations

import json
import math
import re
import sys
from pathlib import Path

# Windows 控制台缺省 GBK，打印中文前统一切 UTF-8
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")

DATA_DIR = Path(__file__).resolve().parents[1] / "app" / "data"

# ---------------------------------------------------------------------------
# conventions.md 注册表硬编码（唯一 ID 真理源的断言基准）
# ---------------------------------------------------------------------------

# §2 地点注册表：location_key -> (x, y, location_type)
LOCATIONS_REGISTRY: dict[str, tuple[int, int, str]] = {
    "tucheng": (412, 700, "TOWN"),
    "qinggangpo": (462, 667, "BATTLEFIELD"),
    "yingpengding": (475, 675, "HIGHGROUND"),
    "yongansi": (456, 650, "STRONGPOINT"),
    "loufengya": (481, 692, "PASS"),
    "hunxikou": (395, 690, "FERRY"),
    "caijiatuo": (375, 583, "FERRY"),
    "yuanhou": (312, 467, "FERRY"),
    "bingan": (225, 300, "TOWN"),
    "fuxingchang": (187, 250, "TOWN"),
    "huangpidong": (275, 333, "PASS"),
    "chishuicheng": (250, 183, "CITY"),
    "gulin_exit": (62, 750, "EXIT"),
    "xishui_donghuang": (850, 617, "TOWN"),
}

# §3 单位注册表：unit_key -> (side, echelon, commander_key|None)
UNITS_REGISTRY: dict[str, tuple[str, str, str | None]] = {
    "red_1_corps": ("RED", "CORPS", "lin_biao"),
    "red_2_division": ("RED", "DIVISION", None),
    "red_3_corps": ("RED", "CORPS", "peng_dehuai"),
    "red_5_corps": ("RED", "CORPS", "dong_zhentang"),
    "red_9_corps": ("RED", "CORPS", "luo_binghui"),
    "junwei_column": ("RED", "HQ", "liu_bocheng"),
    "cadre_regiment": ("RED", "REGIMENT", "chen_geng"),
    "guo_xunqi_group": ("CHUAN", "GROUP", "guo_xunqi"),
    "pan_zuo_group": ("CHUAN", "GROUP", None),
    "chishui_garrison": ("CHUAN", "GARRISON", None),
    "qianjun_remnant": ("QIAN", "REMNANT", None),
    "central_pressure": ("CENTRAL", "OFFMAP", "xue_yue"),
    "chuanjun_command": ("CHUAN", "COMMAND", "liu_xiang"),  # 双主官取主，data-model §2.8 裁决
}

# §4 人物注册表：commander_key -> (side, agent_mode, research_agent_mode|None)
COMMANDERS_REGISTRY: dict[str, tuple[str, str, str | None]] = {
    "mao_zedong": ("RED", "SCRIPTED_PUBLIC", "LLM_RESEARCH"),
    "zhou_enlai": ("RED", "SCRIPTED_PUBLIC", "LLM_RESEARCH"),
    "zhu_de": ("RED", "LLM_REALTIME", None),
    "liu_bocheng": ("RED", "LLM_REALTIME", None),
    "peng_dehuai": ("RED", "LLM_REALTIME", None),
    "lin_biao": ("RED", "LLM_REALTIME", None),
    "nie_rongzhen": ("RED", "LLM_TEMPLATE", None),
    "dong_zhentang": ("RED", "LLM_REALTIME", None),
    "luo_binghui": ("RED", "LLM_TEMPLATE", None),
    "chen_geng": ("RED", "LLM_REALTIME", None),
    "guo_xunqi": ("CHUAN", "LLM_REALTIME", None),
    "liu_xiang": ("CHUAN", "LLM_REALTIME", None),
    "pan_wenhua": ("CHUAN", "LLM_REALTIME", None),
    "xue_yue": ("CENTRAL", "RULE_CLOCK", None),
    "jiang_jieshi": ("CENTRAL", "EVENT_SOURCE", None),
    "wang_jialie": ("QIAN", "RULE_WEAK", None),
}

# agent-prompts §3/§4 + data-model §8.3（mao 示例）拍板的 behavior_weights / command_scope 真值
# commander_key -> (weights6, obedience_style, command_scope)
BEHAVIOR_REGISTRY: dict[str, tuple[tuple[float, float, float, float, float, float], str, list[str]]] = {
    # (risk_tolerance, casualty_sensitivity, intel_skepticism, mobility_preference, defense_preference, frontline_presence)
    "peng_dehuai": ((0.78, 0.85, 0.55, 0.45, 0.40, 0.90), "argue", ["red_3_corps"]),
    "liu_bocheng": ((0.35, 0.76, 0.92, 0.72, 0.55, 0.45), "advise", ["junwei_column"]),
    "zhu_de": ((0.45, 0.80, 0.60, 0.50, 0.70, 0.85), "advise",
               ["red_1_corps", "red_2_division", "red_3_corps", "red_5_corps", "red_9_corps", "junwei_column", "cadre_regiment"]),
    "lin_biao": ((0.30, 0.70, 0.88, 0.90, 0.45, 0.35), "delay", ["red_1_corps", "red_2_division"]),
    "dong_zhentang": ((0.55, 0.60, 0.45, 0.30, 0.95, 0.80), "resist_when_redline", ["red_5_corps"]),
    "chen_geng": ((0.70, 0.65, 0.50, 0.75, 0.35, 0.85), "advise", ["cadre_regiment"]),
    "guo_xunqi": ((0.65, 0.55, 0.60, 0.60, 0.60, 0.75), "accept", ["guo_xunqi_group", "pan_zuo_group"]),
    "liu_xiang": ((0.40, 0.75, 0.70, 0.30, 0.80, 0.05), "advise",
                  ["chuanjun_command", "guo_xunqi_group", "pan_zuo_group", "chishui_garrison"]),
    "pan_wenhua": ((0.25, 0.65, 0.65, 0.20, 0.92, 0.15), "accept", ["chishui_garrison"]),
    "nie_rongzhen": ((0.40, 0.78, 0.60, 0.65, 0.55, 0.60), "advise", ["red_1_corps", "red_2_division"]),
    "luo_binghui": ((0.60, 0.62, 0.55, 0.92, 0.35, 0.70), "advise", ["red_9_corps"]),
    "mao_zedong": ((0.65, 0.70, 0.80, 0.90, 0.30, 0.20), "advise", []),  # data-model §8.3 示例条目 3
}
WEIGHT_FIELDS = ("risk_tolerance", "casualty_sensitivity", "intel_skepticism",
                 "mobility_preference", "defense_preference", "frontline_presence")

# 未在文档表中定死数值的人物：只做区间/scope 断言
SCOPE_ONLY_REGISTRY: dict[str, list[str]] = {
    "zhou_enlai": [],
    "xue_yue": ["central_pressure"],
    "jiang_jieshi": [],
    "wang_jialie": ["qianjun_remnant"],
}

# §5 回合节点注册表：turn -> (node_key, title, battle_date_label)
NODES_REGISTRY: dict[int, tuple[str, str, str]] = {
    1: ("occupy_tucheng", "占土城", "1935-01-24"),
    2: ("north_setback", "北取赤水受挫", "1935-01-25"),
    3: ("assess_pursuers", "判断川军追兵", "1935-01-26"),
    4: ("ambush_qinggangpo", "青杠坡设伏", "1935-01-27"),
    5: ("tucheng_bloody_morning", "土城血战上午", "1935-01-28 上午"),
    6: ("crisis_intervention", "危机干预", "1935-01-28 午后"),
    7: ("westward_decision", "是否止损西渡", "1935-01-28 夜"),
    8: ("cross_chishui", "架桥渡河·一渡赤水", "1935-01-29"),
}

# §6 核心枚举（全大写）
SIDES = {"RED", "CHUAN", "QIAN", "CENTRAL"}
ECHELONS = {"HQ", "CORPS", "DIVISION", "REGIMENT", "GROUP", "GARRISON", "REMNANT", "OFFMAP", "COMMAND"}
AGENT_MODES = {"LLM_REALTIME", "LLM_TEMPLATE", "SCRIPTED_PUBLIC", "LLM_RESEARCH", "RULE_CLOCK", "RULE_WEAK", "EVENT_SOURCE"}
LOCATION_TYPES = {"TOWN", "BATTLEFIELD", "HIGHGROUND", "STRONGPOINT", "PASS", "FERRY", "CITY", "EXIT"}
ORDER_ACTIONS = {"MARCH", "ATTACK", "DEFEND", "RECON", "WITHDRAW", "PREPARE_CROSSING", "RESERVE", "FEINT", "REST"}
ORDER_PRIORITIES = {"LOW", "NORMAL", "HIGH", "URGENT"}
INTEL_SOURCES = {"RADIO_INTERCEPT", "SCOUT", "PRISONER", "LOCAL_REPORT", "FRONTLINE_CONTACT"}
WEATHERS = {"CLEAR", "LIGHT_RAIN", "RAIN", "FOG"}
CLAIM_CATEGORIES = {"EVENT", "DATE", "LOCATION", "PERSON", "STRENGTH", "CASUALTY", "QUOTE", "ARTIFACT"}
SOURCE_LEVELS = {"A", "B", "C"}
CLAIM_STATUSES = {"DRAFT", "REVIEWED", "FROZEN"}
OBEDIENCE_STYLES = {"accept", "advise", "argue", "delay", "resist_when_redline"}
INTERVENTION_KEYS = {"COMMIT_CADRE_REGIMENT", "ZHU_DE_FRONTLINE", "RECALL_RED_2_DIVISION",
                     "CONTINUE_ASSAULT", "PARTIAL_WITHDRAW", "PREPARE_WEST_CROSSING"}
COUNCIL_TOPICS = {"NORTH_PLAN", "CONTINUE_ASSAULT", "WITHDRAW", "CROSS_WEST", "REDEPLOY", "INTEL_REVIEW", "OTHER"}
ROAD_TYPES = {"road", "mountain_path", "ridge", "riverbank", "river_crossing"}
AT_PHASES = {"TURN_START", "MID_TURN", "TURN_END"}
THEATER_NODES = ["qinggangpo", "yingpengding", "yongansi", "loufengya", "red5_line", "hq_position", "ferry_road"]

EVENT_TYPES = {
    # conventions §6 基础集
    "SESSION_CREATED", "TURN_STARTED", "BRIEFING_SHOWN", "INTEL_RECEIVED", "INTEL_MISTRANSLATED",
    "INTEL_VERIFIED", "ORDER_SUBMITTED", "ORDER_PARSED", "ORDER_ACCEPTED", "ORDER_REJECTED",
    "CAPACITY_CONSUMED", "COMMANDER_ADVICE", "COMMANDER_OBJECTION", "SUBORDER_DISPATCHED",
    "COUNCIL_CONVENED", "COUNCIL_STATEMENT", "COUNCIL_RESOLVED", "TELEGRAM_SENT", "UNIT_MOVED",
    "UNIT_ENGAGED", "BATTLE_TICK", "INTERVENTION_PLAYED", "HQ_THREAT_CHANGED", "CASUALTIES_APPLIED",
    "RESOURCE_CHANGED", "MORALE_CHANGED", "BATTLE_RESOLVED", "CROSSING_STARTED", "CROSSING_COMPLETED",
    "TURN_RESOLVED", "SAFETY_TRIGGERED", "PLAYER_RELIEVED", "SESSION_FINISHED",
    # 增补集
    "ORDER_DELAYED", "ORDER_GARBLED", "ORDER_LOST", "WEATHER_CHANGED", "REPLAY_GENERATED",
    "LLM_FALLBACK_APPLIED", "SESSION_SURRENDERED", "INTEL_VERIFY_REQUESTED",
}

# data-model §7：weather_schedule 拍板值
WEATHER_SCHEDULE = {"1": "CLEAR", "2": "LIGHT_RAIN", "3": "FOG", "4": "LIGHT_RAIN",
                    "5": "FOG", "6": "CLEAR", "7": "RAIN", "8": "FOG"}

CLAIM_REF_RE = re.compile(r"claim:\s*([a-z0-9_,\s]+)")

errors: list[str] = []
warnings: list[str] = []


def err(msg: str) -> None:
    errors.append(msg)


def load(name: str):
    path = DATA_DIR / name
    if not path.exists():
        err(f"[{name}] 文件不存在: {path}")
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        err(f"[{name}] JSON 解析失败: {exc}")
        return None


def extract_inline_claim_refs(text: str) -> list[str]:
    """从 notes/bio 里提取『锚定 claim: a, b』式引用。"""
    refs: list[str] = []
    for m in CLAIM_REF_RE.finditer(text or ""):
        refs.extend(k.strip() for k in m.group(1).split(",") if k.strip())
    return refs


def near(a: float, b: float, eps: float = 1e-9) -> bool:
    return math.isclose(a, b, abs_tol=eps)


# ---------------------------------------------------------------------------
# 1. locations.json
# ---------------------------------------------------------------------------

def check_locations(data: dict) -> dict[str, dict]:
    tag = "locations.json"
    by_key: dict[str, dict] = {}
    if data.get("scenario_code") != "yidu_chishui":
        err(f"[{tag}] scenario_code 必须为 yidu_chishui")
    if not isinstance(data.get("seed_version"), str):
        err(f"[{tag}] 缺 seed_version 字符串")
    entries = data.get("entries", [])
    if len(entries) != 14:
        err(f"[{tag}] 必须恰好 14 条地点，实际 {len(entries)}")
    for e in entries:
        key = e.get("location_key")
        if key not in LOCATIONS_REGISTRY:
            err(f"[{tag}] 未注册地点 ID: {key!r}（conventions §2）")
            continue
        if key in by_key:
            err(f"[{tag}] 地点 ID 重复: {key}")
        by_key[key] = e
        x, y, ltype = LOCATIONS_REGISTRY[key]
        if e.get("x") != x or e.get("y") != y:
            err(f"[{tag}] {key} 坐标 ({e.get('x')},{e.get('y')}) 与 conventions §2 ({x},{y}) 不一致")
        if e.get("location_type") != ltype:
            err(f"[{tag}] {key} location_type={e.get('location_type')!r} 应为 {ltype!r}")
        if not e.get("name_1935"):
            err(f"[{tag}] {key} 缺 name_1935（双名制，compliance §10）")
        if "name_modern" not in e:
            err(f"[{tag}] {key} 缺 name_modern 字段（双名制，可为 null 但字段必须在）")
        terrain = e.get("terrain") or {}
        if terrain.get("terrain_type") not in ROAD_TYPES:
            err(f"[{tag}] {key} terrain.terrain_type={terrain.get('terrain_type')!r} 非法")
        # 渡口属性：FERRY 必有、非 FERRY 必空
        if ltype == "FERRY":
            fp = e.get("ferry_props")
            if not isinstance(fp, dict) or not {"initial_boats", "boat_capacity_per_hour", "pontoon_allowed"} <= set(fp):
                err(f"[{tag}] {key} 为 FERRY，ferry_props 必须含 initial_boats/boat_capacity_per_hour/pontoon_allowed")
        elif e.get("ferry_props") is not None:
            err(f"[{tag}] {key} 非 FERRY 不应有 ferry_props")
        # 邻接表
        adj = e.get("adjacency")
        if not isinstance(adj, list) or not adj:
            err(f"[{tag}] {key} adjacency 缺失或为空")
            continue
        for edge in adj:
            to = edge.get("to_location_key")
            if to not in LOCATIONS_REGISTRY:
                err(f"[{tag}] {key} 邻接指向未注册地点 {to!r}")
            if to == key:
                err(f"[{tag}] {key} 邻接指向自身")
            if edge.get("road_type") not in ROAD_TYPES:
                err(f"[{tag}] {key}->{to} road_type={edge.get('road_type')!r} 非法")
            d = edge.get("distance_km")
            if not isinstance(d, (int, float)) or d <= 0:
                err(f"[{tag}] {key}->{to} distance_km 必须为正数")
    missing = set(LOCATIONS_REGISTRY) - set(by_key)
    if missing:
        err(f"[{tag}] 缺少注册地点: {sorted(missing)}")
    # 对称性（data-model §2.7：有向边，双向各写一条）
    edge_map: dict[str, dict[str, dict]] = {
        k: {a["to_location_key"]: a for a in v.get("adjacency", []) if a.get("to_location_key")}
        for k, v in by_key.items()
    }
    for src, outs in edge_map.items():
        for dst, edge in outs.items():
            back = edge_map.get(dst, {}).get(src)
            if back is None:
                err(f"[{tag}] 邻接不对称: {src}->{dst} 存在但 {dst}->{src} 缺失")
            else:
                if not near(float(edge["distance_km"]), float(back["distance_km"])):
                    err(f"[{tag}] {src}<->{dst} 双向 distance_km 不一致")
                if edge.get("road_type") != back.get("road_type"):
                    err(f"[{tag}] {src}<->{dst} 双向 road_type 不一致")
    return by_key


# ---------------------------------------------------------------------------
# 2. units.json
# ---------------------------------------------------------------------------

STAT_FIELDS = ("troop", "ammo", "food", "fatigue", "morale", "wounded", "training", "equipment")


def check_units(data: dict, locations: dict[str, dict]) -> dict[str, dict]:
    tag = "units.json"
    by_key: dict[str, dict] = {}
    if data.get("scenario_code") != "yidu_chishui":
        err(f"[{tag}] scenario_code 必须为 yidu_chishui")
    entries = data.get("entries", [])
    if len(entries) != 13:
        err(f"[{tag}] 必须恰好 13 条单位，实际 {len(entries)}")
    for e in entries:
        key = e.get("unit_key")
        if key not in UNITS_REGISTRY:
            err(f"[{tag}] 未注册单位 ID: {key!r}（conventions §3）")
            continue
        if key in by_key:
            err(f"[{tag}] 单位 ID 重复: {key}")
        by_key[key] = e
        side, echelon, commander = UNITS_REGISTRY[key]
        if e.get("side") != side:
            err(f"[{tag}] {key} side={e.get('side')!r} 应为 {side!r}")
        if e.get("echelon") != echelon:
            err(f"[{tag}] {key} echelon={e.get('echelon')!r} 应为 {echelon!r}")
        if e.get("commander_key") != commander:
            err(f"[{tag}] {key} commander_key={e.get('commander_key')!r} 应为 {commander!r}（conventions §3）")
        ck = e.get("commander_key")
        if ck is not None and ck not in COMMANDERS_REGISTRY:
            err(f"[{tag}] {key} commander_key={ck!r} 不在人物注册表")
        pk = e.get("parent_unit_key")
        if pk is not None and pk not in UNITS_REGISTRY:
            err(f"[{tag}] {key} parent_unit_key={pk!r} 不在单位注册表")
        if key == "red_2_division" and pk != "red_1_corps":
            err(f"[{tag}] red_2_division 必须隶属 red_1_corps（conventions §3）")
        is_offmap = bool(e.get("is_offmap"))
        loc = e.get("initial_location_key")
        if is_offmap:
            if loc is not None:
                err(f"[{tag}] {key} 场外单位 initial_location_key 应为 null")
        else:
            if loc not in locations and loc not in LOCATIONS_REGISTRY:
                err(f"[{tag}] {key} initial_location_key={loc!r} 不在地点注册表")
        if echelon in ("OFFMAP", "COMMAND") and not is_offmap:
            err(f"[{tag}] {key} echelon={echelon} 必须 is_offmap=true")
        expected_pc = (side == "RED" and not is_offmap)
        if bool(e.get("player_controllable")) != expected_pc:
            err(f"[{tag}] {key} player_controllable 应为 {expected_pc}（RED 且非场外）")
        stats = e.get("initial_stats") or {}
        for f in STAT_FIELDS:
            if f not in stats:
                err(f"[{tag}] {key} initial_stats 缺 {f}")
        if isinstance(stats.get("troop"), int) and stats["troop"] <= 0:
            err(f"[{tag}] {key} troop 必须为正")
        for pct in ("ammo", "food", "fatigue", "morale"):
            v = stats.get(pct)
            if isinstance(v, (int, float)) and not (0 <= v <= 100):
                err(f"[{tag}] {key} initial_stats.{pct}={v} 应在 0-100")
        note = e.get("notes") or ""
        if not extract_inline_claim_refs(note):
            err(f"[{tag}] {key} notes 必须以『锚定 claim: <claim_key>』标注兵力数值来源（艺术化基线纪律）")
    missing = set(UNITS_REGISTRY) - set(by_key)
    if missing:
        err(f"[{tag}] 缺少注册单位: {sorted(missing)}")
    # 敌情真值断言：郭勋祺部真实强于回合3情报所报「约4个团/5000-6500」（engine 侧真值，不出网）
    guo = by_key.get("guo_xunqi_group", {}).get("initial_stats", {})
    pan = by_key.get("pan_zuo_group", {}).get("initial_stats", {})
    if guo and pan:
        if guo.get("troop", 0) <= 6500:
            err(f"[units.json] guo_xunqi_group troop={guo.get('troop')} 必须 > 6500（真实敌情强于情报显示上限）")
        if guo.get("troop", 0) + pan.get("troop", 0) < 10000:
            err(f"[units.json] 郭部+潘佐部合计 {guo.get('troop', 0) + pan.get('troop', 0)} 应 >= 10000（『合计逾万』claim 锚定）")
    return by_key


# ---------------------------------------------------------------------------
# 3. commanders.json
# ---------------------------------------------------------------------------

COMMANDER_REQUIRED = ("commander_key", "name", "side", "role_1935", "agent_mode", "authority_level",
                      "command_scope", "behavior_weights", "persona", "speech_style", "mechanics",
                      "prompt_key", "prompt_version", "source_level")


def check_commanders(data: dict) -> dict[str, dict]:
    tag = "commanders.json"
    by_key: dict[str, dict] = {}
    entries = data.get("entries", [])
    if len(entries) != 16:
        err(f"[{tag}] 必须恰好 16 条人物，实际 {len(entries)}")
    for e in entries:
        key = e.get("commander_key")
        if key not in COMMANDERS_REGISTRY:
            err(f"[{tag}] 未注册人物 ID: {key!r}（conventions §4）")
            continue
        if key in by_key:
            err(f"[{tag}] 人物 ID 重复: {key}")
        by_key[key] = e
        for f in COMMANDER_REQUIRED:
            if f not in e:
                err(f"[{tag}] {key} 缺必填字段 {f}")
        side, mode, research_mode = COMMANDERS_REGISTRY[key]
        if e.get("side") != side:
            err(f"[{tag}] {key} side={e.get('side')!r} 应为 {side!r}")
        if e.get("agent_mode") != mode:
            err(f"[{tag}] {key} agent_mode={e.get('agent_mode')!r} 应为 {mode!r}（conventions §4）")
        if e.get("research_agent_mode") != research_mode:
            err(f"[{tag}] {key} research_agent_mode={e.get('research_agent_mode')!r} 应为 {research_mode!r}")
        if e.get("agent_mode") not in AGENT_MODES:
            err(f"[{tag}] {key} agent_mode 非法")
        al = e.get("authority_level")
        if not isinstance(al, int) or not (0 <= al <= 100):
            err(f"[{tag}] {key} authority_level={al!r} 应为 0-100 整数")
        # behavior_weights
        bw = e.get("behavior_weights") or {}
        for f in WEIGHT_FIELDS:
            v = bw.get(f)
            if not isinstance(v, (int, float)) or not (0 <= v <= 1):
                err(f"[{tag}] {key} behavior_weights.{f}={v!r} 应为 0-1 浮点")
        if bw.get("obedience_style") not in OBEDIENCE_STYLES:
            err(f"[{tag}] {key} obedience_style={bw.get('obedience_style')!r} 非法")
        scope = e.get("command_scope")
        if not isinstance(scope, list):
            err(f"[{tag}] {key} command_scope 必须为数组")
            scope = []
        for u in scope:
            if u not in UNITS_REGISTRY:
                err(f"[{tag}] {key} command_scope 含未注册单位 {u!r}")
        # 文档拍板真值对照
        if key in BEHAVIOR_REGISTRY:
            weights, style, expected_scope = BEHAVIOR_REGISTRY[key]
            for f, expected in zip(WEIGHT_FIELDS, weights):
                actual = bw.get(f)
                if not isinstance(actual, (int, float)) or not near(float(actual), expected, 1e-6):
                    err(f"[{tag}] {key} behavior_weights.{f}={actual!r} 应为 {expected}（agent-prompts §3/§4 拍板值）")
            if bw.get("obedience_style") != style:
                err(f"[{tag}] {key} obedience_style={bw.get('obedience_style')!r} 应为 {style!r}")
            if scope != expected_scope:
                err(f"[{tag}] {key} command_scope={scope!r} 应为 {expected_scope!r}（agent-prompts §3/§4）")
        elif key in SCOPE_ONLY_REGISTRY:
            if scope != SCOPE_ONLY_REGISTRY[key]:
                err(f"[{tag}] {key} command_scope={scope!r} 应为 {SCOPE_ONLY_REGISTRY[key]!r}")
        # prompt_key 与 agent_mode 的结构性对应（领袖公开版无实时 LLM 路径）
        pkey = e.get("prompt_key") or ""
        if mode == "LLM_REALTIME" and pkey != f"persona.{key}.system.v1":
            err(f"[{tag}] {key} prompt_key={pkey!r} 应为 persona.{key}.system.v1")
        if mode == "LLM_TEMPLATE" and pkey != f"template.{key}.system.v1":
            err(f"[{tag}] {key} prompt_key={pkey!r} 应为 template.{key}.system.v1")
        if mode == "SCRIPTED_PUBLIC":
            if pkey != f"research.{key}.system.v1":
                err(f"[{tag}] {key} prompt_key={pkey!r} 应为 research.{key}.system.v1（仅研究模式加载；公开版走 scripted 文案库）")
            if scope:
                err(f"[{tag}] {key} SCRIPTED_PUBLIC 领袖 command_scope 必须为空（不直辖部队）")
        if mode in ("RULE_CLOCK", "RULE_WEAK", "EVENT_SOURCE"):
            if pkey.startswith(("persona.", "template.", "research.", "scripted.")):
                err(f"[{tag}] {key} 规则化角色 prompt_key={pkey!r} 不得指向 LLM prompt 命名空间（无 LLM 代码路径）")
        # persona 卡与合规字段
        persona = e.get("persona") or {}
        for f in ("soul", "core_tension", "war_objectives", "decision_bias", "strengths", "blind_spots"):
            if f not in persona:
                err(f"[{tag}] {key} persona 缺 {f}（persona-schema）")
        never = (e.get("speech_style") or {}).get("never_say") or []
        if not any("现代政治" in s for s in never):
            err(f"[{tag}] {key} speech_style.never_say 必须含『现代政治评价』类红线（compliance §5）")
        bio = e.get("public_bio_md")
        if not bio or not isinstance(bio, str):
            err(f"[{tag}] {key} public_bio_md 必填（档案馆图鉴传记）")
        elif not extract_inline_claim_refs(bio):
            err(f"[{tag}] {key} public_bio_md 必须标注史实锚点（『史实锚点 claim: <claim_key>』）")
    missing = set(COMMANDERS_REGISTRY) - set(by_key)
    if missing:
        err(f"[{tag}] 缺少注册人物: {sorted(missing)}")
    return by_key


# ---------------------------------------------------------------------------
# 4. scenario_yidu.json
# ---------------------------------------------------------------------------

def check_config(cfg: dict, locations: dict[str, dict]) -> None:
    tag = "scenario_yidu.json(config)"
    top_required = ["config_version", "movement", "combat", "signal_capacity", "hq_threat", "battle_theater",
                    "intel", "crossing", "pressure_clock", "weather_schedule", "failure", "endings",
                    "scoring", "supply", "llm"]
    for k in top_required:
        if k not in cfg:
            err(f"[{tag}] 缺顶层键 {k}（data-model §7）")
    if errors and any(k not in cfg for k in top_required):
        return

    mv = cfg["movement"]
    for ech in ("HQ", "CORPS", "DIVISION", "REGIMENT", "GROUP", "GARRISON", "REMNANT"):
        if ech not in mv.get("base_speed_kmh", {}):
            err(f"[{tag}] movement.base_speed_kmh 缺 {ech}")
    if set(mv.get("terrain_cost", {})) != ROAD_TYPES:
        err(f"[{tag}] movement.terrain_cost 必须覆盖五种 road_type")
    if set(mv.get("weather_cost", {})) != WEATHERS:
        err(f"[{tag}] movement.weather_cost 必须覆盖四种天气")
    if set(mv.get("command_delay", {})) != ORDER_PRIORITIES:
        err(f"[{tag}] movement.command_delay 必须覆盖四档优先级")

    cb = cfg["combat"]
    if set(cb.get("posture_factor", {})) != ORDER_ACTIONS:
        err(f"[{tag}] combat.posture_factor 必须覆盖 order_action_enum 九值")
    if set(cb.get("terrain_factor", {})) != LOCATION_TYPES:
        err(f"[{tag}] combat.terrain_factor 必须覆盖 location_type_enum 八值")
    if set(cb.get("terrain_lethality", {})) != LOCATION_TYPES:
        err(f"[{tag}] combat.terrain_lethality 必须覆盖 location_type_enum 八值")
    if cb.get("tick_minutes") != 30:
        err(f"[{tag}] combat.tick_minutes 应为 30")

    sc = cfg["signal_capacity"]
    expect_sc = {"per_turn_base": 10, "cost_corps_order": 2, "cost_division_order": 3, "cost_regiment_order": 4,
                 "urgent_surcharge": 2, "council_cost": 3}
    for k, v in expect_sc.items():
        if sc.get(k) != v:
            err(f"[{tag}] signal_capacity.{k}={sc.get(k)!r} 应为 {v}（机要科容量表 10/2/3/4/+2/3）")
    if sc.get("vague_surcharge_range") != [1, 3]:
        err(f"[{tag}] signal_capacity.vague_surcharge_range 应为 [1,3]")
    if not near(sc.get("overload_delay_chance_per_point", -1), 0.08):
        err(f"[{tag}] signal_capacity.overload_delay_chance_per_point 应为 0.08（过载 8%/点）")
    if sc.get("verification_cost") != {"SCOUT": 2, "RADIO_INTERCEPT": 1, "PRISONER": 2}:
        err(f"[{tag}] signal_capacity.verification_cost 应为 SCOUT:2/RADIO_INTERCEPT:1/PRISONER:2")
    if sc.get("interventions_free") is not True:
        err(f"[{tag}] signal_capacity.interventions_free 必须为 true（data-model §7 拍板）")

    ht = cfg["hq_threat"]
    if ht.get("warning_threshold") != 80 or ht.get("breach_threshold") != 100:
        err(f"[{tag}] hq_threat 阈值应为 80/100（scenario-mvp §6）")
    hw = ht.get("weights", {})
    if set(hw) != {"enemy_position_progress", "red_line_break", "morale_drop", "reserve_depleted"}:
        err(f"[{tag}] hq_threat.weights 四分量键不符")
    elif not near(sum(hw.values()), 1.0, 1e-6):
        err(f"[{tag}] hq_threat.weights 之和应为 1.0，实际 {sum(hw.values())}")

    bt = cfg["battle_theater"]
    if bt.get("front_nodes") != THEATER_NODES:
        err(f"[{tag}] battle_theater.front_nodes 必须为七节点顺序表 {THEATER_NODES}（conventions §6.3）")
    if bt.get("min_interventions_supported") != 5:
        err(f"[{tag}] battle_theater.min_interventions_supported 应为 5")

    mt = cfg["intel"].get("mistranslation", {})
    expect_mt = {"trigger_source": "RADIO_INTERCEPT", "trigger_event": "tucheng_enemy_strength",
                 "probability": 0.35, "scale_low": 0.55, "scale_high": 0.65, "confidence_inflation": 15}
    for k, v in expect_mt.items():
        actual = mt.get(k)
        ok = near(actual, v, 1e-9) if isinstance(v, float) else actual == v
        if not ok:
            err(f"[{tag}] intel.mistranslation.{k}={actual!r} 应为 {v!r}（误译 35%/0.55-0.65/置信度虚高+15 即 0-1 口径 +0.15）")

    cr = cfg["crossing"]
    sites = cr.get("sites", {})
    if set(sites) != {"hunxikou", "caijiatuo", "yuanhou"}:
        err(f"[{tag}] crossing.sites 必须为三渡口 hunxikou/caijiatuo/yuanhou")
    # 双源一致性：config.crossing.sites 为唯一真理源，locations.ferry_props 必须逐项一致（data-model §7 注）
    for site, props in sites.items():
        loc = locations.get(site)
        if not loc:
            continue
        fp = loc.get("ferry_props") or {}
        for f in ("initial_boats", "boat_capacity_per_hour", "pontoon_allowed"):
            if fp.get(f) != props.get(f):
                err(f"[{tag}] 渡口 {site} 的 {f}: locations.ferry_props={fp.get(f)!r} 与 config.crossing.sites={props.get(f)!r} 不一致")

    if cfg["weather_schedule"] != WEATHER_SCHEDULE:
        err(f"[{tag}] weather_schedule 与 data-model §7 拍板值不一致")

    fl = cfg["failure"]
    if not near(fl.get("troop_ratio_floor", -1), 0.60):
        err(f"[{tag}] failure.troop_ratio_floor 应为 0.60")
    if fl.get("morale_floor") != 25 or fl.get("morale_floor_turns") != 2:
        err(f"[{tag}] failure.morale_floor/morale_floor_turns 应为 25/2")
    if fl.get("morale_floor_units") != ["red_1_corps", "red_3_corps", "red_5_corps"]:
        err(f"[{tag}] failure.morale_floor_units 不符")
    if fl.get("escape_deadline_turn") != 8 or fl.get("ferry_blocked_defeat") is not True:
        err(f"[{tag}] failure.escape_deadline_turn/ferry_blocked_defeat 应为 8/true")

    en = cfg["endings"]
    bench = en.get("historical_casualty_benchmark", {})
    if bench.get("low") != 3000 or bench.get("high") != 4000:
        err(f"[{tag}] endings.historical_casualty_benchmark 应为 3000-4000")
    if "口径存差异" not in str(bench.get("presentation", "")):
        err(f"[{tag}] endings.historical_casualty_benchmark.presentation 必须含『口径存差异』（compliance §8）")
    if en.get("excellent_casualty_max") != 3000 or en.get("pyrrhic_casualty_min") != 5000:
        err(f"[{tag}] endings.excellent_casualty_max/pyrrhic_casualty_min 应为 3000/5000")
    ms = en.get("masterstroke_requires", {})
    if ms.get("zone_max") != "YELLOW" or ms.get("score_min") != 70 or ms.get("crossed") is not True:
        err(f"[{tag}] endings.masterstroke_requires 不符（crossed/zone_max=YELLOW/score_min=70）")

    sw = cfg["scoring"].get("weights", {})
    expect_sw = {"survival": 0.30, "casualty": 0.20, "timing": 0.15, "intel_handling": 0.15,
                 "command_quality": 0.10, "historical_insight": 0.10}
    if set(sw) != set(expect_sw):
        err(f"[{tag}] scoring.weights 六项键不符")
    else:
        for k, v in expect_sw.items():
            if not near(sw[k], v, 1e-9):
                err(f"[{tag}] scoring.weights.{k}={sw[k]} 应为 {v}（scenario-mvp §9）")
        if not near(sum(sw.values()), 1.0, 1e-9):
            err(f"[{tag}] scoring.weights 之和应为 1.0")
    anchors = cfg["scoring"].get("anchors", [])
    expect_anchors = ["identified_north_infeasible", "underestimated_guo", "timely_stop_loss",
                      "cadre_regiment_usage", "completed_crossing", "avoided_attrition"]
    if anchors != expect_anchors:
        err(f"[{tag}] scoring.anchors 应为 {expect_anchors}")

    pc = cfg["pressure_clock"]
    if pc.get("xue_yue_per_turn") != 8 or pc.get("jiang_escalation_turns") != [3, 6]:
        err(f"[{tag}] pressure_clock 参数不符（8/加压回合 [3,6]）")


def check_scenario(data: dict, locations: dict[str, dict], units: dict[str, dict],
                   commanders: dict[str, dict]) -> list[str]:
    """返回本文件引用的全部 claim_key。"""
    tag = "scenario_yidu.json"
    claim_refs: list[str] = []
    sc = data.get("scenario") or {}
    for f in ("code", "version", "title", "start_date", "end_date", "total_turns", "briefing_md", "config"):
        if f not in sc:
            err(f"[{tag}] scenario 缺必填字段 {f}")
    if sc.get("code") != "yidu_chishui":
        err(f"[{tag}] scenario.code 应为 yidu_chishui")
    if sc.get("start_date") != "1935-01-24" or sc.get("end_date") != "1935-01-29":
        err(f"[{tag}] 战役日期锚定必须为 1935-01-24 至 1935-01-29（conventions §1）")
    if sc.get("total_turns") != 8:
        err(f"[{tag}] total_turns 应为 8")
    briefing = sc.get("briefing_md") or ""
    if "艺术化沙盘" not in briefing or "非测绘导航地图" not in briefing:
        err(f"[{tag}] scenario.briefing_md 必须含『历史战役艺术化沙盘，非测绘导航地图』声明（compliance §10）")
    if "剧情化" not in briefing:
        err(f"[{tag}] scenario.briefing_md 必须含剧情化标注")
    if isinstance(sc.get("config"), dict):
        check_config(sc["config"], locations)

    nodes = data.get("nodes") or []
    if len(nodes) != 8:
        err(f"[{tag}] 必须恰好 8 个 scenario_nodes，实际 {len(nodes)}")
    node_by_turn: dict[int, dict] = {}
    all_interventions: set[str] = set()
    for n in nodes:
        turn = n.get("turn")
        if turn not in NODES_REGISTRY:
            err(f"[{tag}] 非法回合号 {turn!r}")
            continue
        if turn in node_by_turn:
            err(f"[{tag}] 回合 {turn} 重复")
        node_by_turn[turn] = n
        node_key, title, date_label = NODES_REGISTRY[turn]
        if n.get("node_key") != node_key:
            err(f"[{tag}] 回合 {turn} node_key={n.get('node_key')!r} 应为 {node_key!r}（conventions §5）")
        if n.get("title") != title:
            err(f"[{tag}] 回合 {turn} title={n.get('title')!r} 应为 {title!r}")
        if n.get("battle_date_label") != date_label:
            err(f"[{tag}] 回合 {turn} battle_date_label={n.get('battle_date_label')!r} 应为 {date_label!r}")
        bmd = n.get("briefing_md") or ""
        if not bmd:
            err(f"[{tag}] 回合 {turn} briefing_md 缺失")
        elif "剧情化" not in bmd:
            err(f"[{tag}] 回合 {turn} briefing_md 必须含『剧情化简报，非史实原文』类标注")
        objectives = n.get("objectives")
        if not isinstance(objectives, list) or not objectives:
            err(f"[{tag}] 回合 {turn} objectives 缺失")
        else:
            for ob in objectives:
                if "key" not in ob or "text" not in ob:
                    err(f"[{tag}] 回合 {turn} objective 缺 key/text")
            weights = [ob.get("weight") for ob in objectives if isinstance(ob.get("weight"), (int, float))]
            if len(weights) == len(objectives) and not near(sum(weights), 1.0, 1e-6):
                err(f"[{tag}] 回合 {turn} objectives.weight 之和应为 1.0，实际 {sum(weights)}")
        for iv in n.get("interventions", []):
            if iv not in INTERVENTION_KEYS:
                err(f"[{tag}] 回合 {turn} 非法干预 key {iv!r}（conventions §6.2 六键全大写）")
            all_interventions.add(iv)
        for se in n.get("scripted_events", []):
            if se.get("at_phase") not in AT_PHASES:
                err(f"[{tag}] 回合 {turn} scripted_event at_phase={se.get('at_phase')!r} 非法")
            et = se.get("event_type")
            if et not in EVENT_TYPES:
                err(f"[{tag}] 回合 {turn} scripted_event event_type={et!r} 不在 conventions §6 事件类型全集")
            payload = se.get("payload")
            if not isinstance(payload, dict):
                err(f"[{tag}] 回合 {turn} scripted_event 缺 payload")
                continue
            if et == "INTEL_RECEIVED":
                if payload.get("source") not in INTEL_SOURCES:
                    err(f"[{tag}] 回合 {turn} INTEL_RECEIVED source={payload.get('source')!r} 非法")
                if payload.get("subject_unit_key") is not None and "subject_unit_key" in payload \
                        and payload["subject_unit_key"] not in UNITS_REGISTRY:
                    err(f"[{tag}] 回合 {turn} INTEL_RECEIVED subject_unit_key={payload.get('subject_unit_key')!r} 未注册")
                if payload.get("location_key") is not None and "location_key" in payload \
                        and payload["location_key"] not in LOCATIONS_REGISTRY:
                    err(f"[{tag}] 回合 {turn} INTEL_RECEIVED location_key={payload.get('location_key')!r} 未注册")
                conf = payload.get("confidence")
                if not isinstance(conf, int) or not (0 <= conf <= 100):
                    err(f"[{tag}] 回合 {turn} INTEL_RECEIVED confidence={conf!r} 应为 0-100 整数")
            if et == "WEATHER_CHANGED":
                if payload.get("old") not in WEATHERS or payload.get("new") not in WEATHERS:
                    err(f"[{tag}] 回合 {turn} WEATHER_CHANGED old/new 非法")
                # 与 config.weather_schedule 一致性
                if payload.get("turn") != turn:
                    err(f"[{tag}] 回合 {turn} WEATHER_CHANGED payload.turn 不符")
                if payload.get("new") != WEATHER_SCHEDULE[str(turn)]:
                    err(f"[{tag}] 回合 {turn} WEATHER_CHANGED new={payload.get('new')!r} 与 weather_schedule 不一致")
                if turn > 1 and payload.get("old") != WEATHER_SCHEDULE[str(turn - 1)]:
                    err(f"[{tag}] 回合 {turn} WEATHER_CHANGED old={payload.get('old')!r} 与上回合 schedule 不一致")
            # 剧情文案字段必须带标注
            if "headline" in payload and "剧情化" not in str(payload.get("fiction_note", "")):
                err(f"[{tag}] 回合 {turn} scripted_event({et}) 含 headline 剧情文案，必须带 fiction_note 剧情化标注")
        tr = n.get("transition_rules")
        if not isinstance(tr, dict) or not tr:
            err(f"[{tag}] 回合 {turn} transition_rules 缺失")
        elif turn < 8:
            expect_next = NODES_REGISTRY[turn + 1][0]
            if tr.get("next_node_key") != expect_next:
                err(f"[{tag}] 回合 {turn} transition_rules.next_node_key={tr.get('next_node_key')!r} 应为 {expect_next!r}")
        else:
            if tr.get("ending_evaluation") is not True:
                err(f"[{tag}] 回合 8 transition_rules 必须 ending_evaluation=true")
        claim_refs.extend(n.get("claim_refs", []))
    missing_turns = set(NODES_REGISTRY) - set(node_by_turn)
    if missing_turns:
        err(f"[{tag}] 缺回合节点: {sorted(missing_turns)}")
    if len(all_interventions) < 5:
        err(f"[{tag}] 各回合可用干预并集需 >=5 个（scenario-mvp §11），实际 {len(all_interventions)}")
    if node_by_turn.get(6, {}).get("interventions") is not None:
        t6 = set(node_by_turn[6].get("interventions", []))
        if not {"COMMIT_CADRE_REGIMENT", "ZHU_DE_FRONTLINE", "RECALL_RED_2_DIVISION", "CONTINUE_ASSAULT"} <= t6:
            err(f"[{tag}] 回合 6 危机干预必须至少含投干部团/朱德上前线/回援红二师/继续强攻四项（scenario-mvp §2 回合6）")

    # ------ historical_script（R3 史实基线数据源） ------
    hs = data.get("historical_script")
    if not isinstance(hs, dict):
        err(f"[{tag}] 缺 historical_script（R3 史实基线数据源）")
        return claim_refs
    if "剧情化" not in str(hs.get("note", "")):
        err(f"[{tag}] historical_script.note 必须含剧情化标注（结构化命令非史实电文原文）")
    turns = hs.get("turns") or []
    if len(turns) != 8:
        err(f"[{tag}] historical_script.turns 必须 8 回合，实际 {len(turns)}")
    seen_turns: set[int] = set()
    crossing_sites_used: set[str] = set()
    for t in turns:
        tn = t.get("turn")
        if tn not in NODES_REGISTRY:
            err(f"[{tag}] historical_script 非法回合 {tn!r}")
            continue
        if tn in seen_turns:
            err(f"[{tag}] historical_script 回合 {tn} 重复")
        seen_turns.add(tn)
        if t.get("node_key") != NODES_REGISTRY[tn][0]:
            err(f"[{tag}] historical_script 回合 {tn} node_key 不符")
        orders = t.get("orders")
        if not isinstance(orders, list) or not orders:
            err(f"[{tag}] historical_script 回合 {tn} orders 缺失（每回合必须有史实命令集）")
            continue
        order_keys: set[str] = set()
        for o in orders:
            ok = o.get("order_key")
            if not ok or ok in order_keys:
                err(f"[{tag}] historical_script 回合 {tn} order_key 缺失或重复: {ok!r}")
            order_keys.add(ok)
            tu = o.get("target_unit")
            if tu not in UNITS_REGISTRY:
                err(f"[{tag}] historical_script 回合 {tn} {ok} target_unit={tu!r} 未注册")
            elif UNITS_REGISTRY[tu][0] != "RED":
                err(f"[{tag}] historical_script 回合 {tn} {ok} 只能对红军单位下令（统帅席视角），实际 {tu}")
            if o.get("action") not in ORDER_ACTIONS:
                err(f"[{tag}] historical_script 回合 {tn} {ok} action={o.get('action')!r} 非法（order_action_enum 全大写）")
            if o.get("location") not in LOCATIONS_REGISTRY:
                err(f"[{tag}] historical_script 回合 {tn} {ok} location={o.get('location')!r} 未注册")
            if o.get("priority") not in ORDER_PRIORITIES:
                err(f"[{tag}] historical_script 回合 {tn} {ok} priority={o.get('priority')!r} 非法")
            if o.get("at_phase", "TURN_START") not in AT_PHASES:
                err(f"[{tag}] historical_script 回合 {tn} {ok} at_phase 非法")
            if o.get("action") == "PREPARE_CROSSING":
                if LOCATIONS_REGISTRY.get(o.get("location"), (0, 0, ""))[2] != "FERRY":
                    err(f"[{tag}] historical_script 回合 {tn} {ok} PREPARE_CROSSING 目标必须是 FERRY 渡口")
                crossing_sites_used.add(o.get("location"))
        for iv in t.get("interventions", []):
            ivk = iv.get("intervention_key") if isinstance(iv, dict) else iv
            if ivk not in INTERVENTION_KEYS:
                err(f"[{tag}] historical_script 回合 {tn} 非法干预 {ivk!r}")
            if isinstance(iv, dict) and iv.get("claim_ref"):
                claim_refs.append(iv["claim_ref"])
        council = t.get("council")
        if council is not None:
            if council.get("topic") not in COUNCIL_TOPICS:
                err(f"[{tag}] historical_script 回合 {tn} council.topic={council.get('topic')!r} 非法")
            for att in council.get("attendees", []):
                if att not in COMMANDERS_REGISTRY:
                    err(f"[{tag}] historical_script 回合 {tn} council 出席人 {att!r} 未注册")
            if "剧情化" not in str(council.get("note", "")):
                err(f"[{tag}] historical_script 回合 {tn} council.note 必须含剧情化标注")
            if council.get("claim_ref"):
                claim_refs.append(council["claim_ref"])
        claim_refs.extend(t.get("claim_refs", []))
    # 史实主线关键锚点断言
    if seen_turns == set(range(1, 9)):
        t6 = next(t for t in turns if t.get("turn") == 6)
        ivs6 = {iv.get("intervention_key") if isinstance(iv, dict) else iv for iv in t6.get("interventions", [])}
        if not {"COMMIT_CADRE_REGIMENT", "ZHU_DE_FRONTLINE", "RECALL_RED_2_DIVISION"} <= ivs6:
            err(f"[{tag}] historical_script 回合 6 必须打出干部团投入/朱德上前线/红二师回援三项史实干预")
        t7 = next(t for t in turns if t.get("turn") == 7)
        c7 = t7.get("council") or {}
        if c7.get("topic") != "CROSS_WEST" or c7.get("resolution") != "prepare_crossing":
            err(f"[{tag}] historical_script 回合 7 必须有 CROSS_WEST 会议且决议 prepare_crossing（决定西渡）")
        if crossing_sites_used != {"hunxikou", "caijiatuo", "yuanhou"}:
            err(f"[{tag}] historical_script 渡河命令必须覆盖三渡口 hunxikou/caijiatuo/yuanhou，实际 {sorted(crossing_sites_used)}")
        t2 = next(t for t in turns if t.get("turn") == 2)
        acts2 = {(o.get("target_unit"), o.get("action")) for o in t2.get("orders", [])}
        if ("red_1_corps", "ATTACK") not in acts2 and ("red_2_division", "ATTACK") not in acts2:
            err(f"[{tag}] historical_script 回合 2 必须含北线攻击命令（北进受挫主线）")
        t5 = next(t for t in turns if t.get("turn") == 5)
        if ("red_3_corps", "ATTACK") not in {(o.get("target_unit"), o.get("action")) for o in t5.get("orders", [])}:
            err(f"[{tag}] historical_script 回合 5 必须含红三军团青杠坡攻击命令（血战主线）")
    return claim_refs


# ---------------------------------------------------------------------------
# 5. historical_claims.json
# ---------------------------------------------------------------------------

CLAIM_KEY_RE = re.compile(r"^[a-z0-9_]+$")
CLAIM_REQUIRED = ("claim_key", "category", "statement", "sources", "source_level_best", "confidence", "gameable")
LEVEL_ORDER = {"A": 3, "B": 2, "C": 1}


def check_claims(data: dict, units: dict[str, dict], commanders: dict[str, dict]) -> dict[str, dict]:
    tag = "historical_claims.json"
    by_key: dict[str, dict] = {}
    entries = data.get("entries", [])
    if len(entries) < 24:
        err(f"[{tag}] 至少 24 条 claim（覆盖 8 回合关键事实），实际 {len(entries)}")
    for e in entries:
        key = e.get("claim_key")
        if not key or not CLAIM_KEY_RE.match(key):
            err(f"[{tag}] claim_key {key!r} 不符合 ^[a-z0-9_]+$")
            continue
        if key in by_key:
            err(f"[{tag}] claim_key 重复: {key}")
        by_key[key] = e
        for f in CLAIM_REQUIRED:
            if f not in e:
                err(f"[{tag}] {key} 缺必填字段 {f}")
        if e.get("category") not in CLAIM_CATEGORIES:
            err(f"[{tag}] {key} category={e.get('category')!r} 非法")
        lk = e.get("location_key")
        if lk is not None and lk not in LOCATIONS_REGISTRY:
            err(f"[{tag}] {key} location_key={lk!r} 未注册")
        for s in e.get("subjects", []):
            if s not in UNITS_REGISTRY and s not in COMMANDERS_REGISTRY:
                err(f"[{tag}] {key} subjects 含未注册主体 {s!r}")
        sources = e.get("sources") or []
        if not sources:
            err(f"[{tag}] {key} sources 不得为空")
        best = None
        for s in sources:
            lv = s.get("level")
            if lv not in SOURCE_LEVELS:
                err(f"[{tag}] {key} 来源 level={lv!r} 非法")
                continue
            if not s.get("title"):
                err(f"[{tag}] {key} 来源缺 title")
            if best is None or LEVEL_ORDER[lv] > LEVEL_ORDER[best]:
                best = lv
        slb = e.get("source_level_best")
        if slb not in SOURCE_LEVELS:
            err(f"[{tag}] {key} source_level_best={slb!r} 非法")
        elif best is not None and slb != best:
            err(f"[{tag}] {key} source_level_best={slb} 与 sources 最高级 {best} 不一致")
        if e.get("gameable") and slb == "C":
            err(f"[{tag}] {key} gameable=true 但最高来源仅 C 级（compliance §9：C 级不作最终锚点）")
        conf = e.get("confidence")
        if not isinstance(conf, int) or not (0 <= conf <= 100):
            err(f"[{tag}] {key} confidence={conf!r} 应为 0-100 整数")
        if e.get("review_status") not in CLAIM_STATUSES:
            err(f"[{tag}] {key} review_status={e.get('review_status')!r} 非法")
        # 伤亡口径纪律：约数 + 区间 + 口径存差异（compliance §8）
        if e.get("category") == "CASUALTY":
            val = e.get("value") or {}
            if not (isinstance(val.get("low"), int) and isinstance(val.get("high"), int) and val["low"] <= val["high"]):
                err(f"[{tag}] {key} CASUALTY 必须给出 value.low<=value.high 区间")
            if "口径存差异" not in str(val.get("presentation", "")):
                err(f"[{tag}] {key} CASUALTY value.presentation 必须含『口径存差异』")
            stm = e.get("statement", "")
            if "约" not in stm or "口径存差异" not in stm:
                err(f"[{tag}] {key} CASUALTY statement 必须为『约数+区间+口径存差异』表述")
    return by_key


# ---------------------------------------------------------------------------
# 交叉引用闭合
# ---------------------------------------------------------------------------

def check_claim_closure(claims: dict[str, dict], locations: dict[str, dict], units: dict[str, dict],
                        commanders: dict[str, dict], scenario_refs: list[str]) -> None:
    referenced: dict[str, str] = {}
    for key, e in locations.items():
        for ref in extract_inline_claim_refs(e.get("notes") or ""):
            referenced[ref] = f"locations.json:{key}"
    for key, e in units.items():
        for ref in extract_inline_claim_refs(e.get("notes") or ""):
            referenced[ref] = f"units.json:{key}"
    for key, e in commanders.items():
        for ref in extract_inline_claim_refs(e.get("public_bio_md") or ""):
            referenced[ref] = f"commanders.json:{key}"
        for ref in extract_inline_claim_refs((e.get("notes") or "") if isinstance(e.get("notes"), str) else ""):
            referenced[ref] = f"commanders.json:{key}"
    for ref in scenario_refs:
        referenced[ref] = "scenario_yidu.json"
    for ref, where in sorted(referenced.items()):
        if ref not in claims:
            err(f"[交叉校验] {where} 引用的 claim_key {ref!r} 不存在于 historical_claims.json")


# ---------------------------------------------------------------------------
# main
# ---------------------------------------------------------------------------

def main() -> int:
    print(f"seed 校验目录: {DATA_DIR}")
    loc_data = load("locations.json")
    unit_data = load("units.json")
    cmd_data = load("commanders.json")
    scen_data = load("scenario_yidu.json")
    claim_data = load("historical_claims.json")
    if errors:
        for e in errors:
            print(f"  ERROR {e}")
        print(f"\n校验失败：{len(errors)} 个错误")
        return 1

    locations = check_locations(loc_data)
    units = check_units(unit_data, locations)
    commanders = check_commanders(cmd_data)
    scenario_refs = check_scenario(scen_data, locations, units, commanders)
    claims = check_claims(claim_data, units, commanders)
    check_claim_closure(claims, locations, units, commanders, scenario_refs)

    print(f"  locations.json          : {len(locations)}/14 地点（坐标/类型/邻接对称 全对照 conventions §2）")
    print(f"  units.json              : {len(units)}/13 单位（阵营/层级/主官/外键/敌真值断言）")
    print(f"  commanders.json         : {len(commanders)}/16 人物（agent_mode/behavior_weights/command_scope/prompt_key）")
    n_nodes = len((scen_data or {}).get('nodes', []))
    n_hist = len(((scen_data or {}).get('historical_script') or {}).get('turns', []))
    print(f"  scenario_yidu.json      : {n_nodes}/8 节点 + config 全参数 + historical_script {n_hist}/8 回合")
    print(f"  historical_claims.json  : {len(claims)} 条 claim（>=24，来源分级/伤亡口径合规）")

    if warnings:
        for w in warnings:
            print(f"  WARN  {w}")
    if errors:
        print()
        for e in errors:
            print(f"  ERROR {e}")
        print(f"\n校验失败：{len(errors)} 个错误")
        return 1
    print("\n全部校验通过（退出码 0）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
