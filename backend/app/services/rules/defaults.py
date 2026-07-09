# -*- coding: utf-8 -*-
"""规则引擎内置缺省数据（fallback，不依赖 seed 文件即可跑史实基线）。

- DEFAULT_CONFIG：data-model §7 全量参数（scenarios.config JSONB 结构照录）。
- DEFAULT_LOCATIONS：conventions §2 的 14 地点 + 邻接（与 app/data/locations.json 同源）。
- DEFAULT_SCENARIO_UNITS：conventions §3 的 13 单位（与 app/data/units.json 同源）。
- DEFAULT_NODES：conventions §5 的 8 回合节点。
- DEFAULT_HISTORICAL_SCRIPT：scenario-mvp §2 的 8 回合史实命令集（plan_turn 在
  orders 为空且 config.historical_script 缺失时采用；R3 验收=自动跑完 8 回合达成 HISTORICAL）。

本模块只有常量与纯函数，无 IO、无随机。
"""
from __future__ import annotations

import copy

# ---------------------------------------------------------------- config（data-model §7）

DEFAULT_CONFIG: dict = {
    "config_version": 1,
    "movement": {
        "base_speed_kmh": {"HQ": 3.5, "CORPS": 4.0, "DIVISION": 4.5, "REGIMENT": 5.0,
                           "GROUP": 4.0, "GARRISON": 3.0, "REMNANT": 3.0},
        "terrain_cost": {"road": 1.0, "mountain_path": 1.5, "ridge": 1.9,
                         "riverbank": 1.3, "river_crossing": 2.5},
        "weather_cost": {"CLEAR": 1.0, "LIGHT_RAIN": 1.15, "RAIN": 1.35, "FOG": 1.2},
        "fatigue_cost_bands": [[0, 1.0], [50, 1.15], [75, 1.35], [90, 1.6]],
        "command_delay": {"LOW": 1.1, "NORMAL": 1.0, "HIGH": 0.95, "URGENT": 0.9},
        "night_march_factor": 1.25,
        "forced_march": {"speed_factor": 1.3, "fatigue_per_hour": 4},
        "wounded_drag_factor_per_1000": 0.06,
    },
    "combat": {
        "tick_minutes": 30,
        "base_casualty_rate_per_tick": 0.008,
        "ammo_factor_bands": [[0, 0.5], [30, 0.8], [60, 1.0]],
        "morale_factor_bands": [[0, 0.6], [25, 0.8], [50, 1.0], [80, 1.1]],
        "fatigue_factor_bands": [[0, 1.0], [50, 0.9], [75, 0.75], [90, 0.6]],
        "posture_factor": {"ATTACK": 1.0, "DEFEND": 1.35, "FEINT": 0.6, "WITHDRAW": 0.7,
                           "RESERVE": 0.0, "MARCH": 0.5, "RECON": 0.4,
                           "PREPARE_CROSSING": 0.5, "REST": 0.3},
        "terrain_factor": {"HIGHGROUND": 1.3, "STRONGPOINT": 1.2, "CITY": 1.2, "PASS": 1.15,
                           "TOWN": 1.1, "FERRY": 1.05, "BATTLEFIELD": 1.0, "EXIT": 1.0},
        "terrain_lethality": {"STRONGPOINT": 1.25, "HIGHGROUND": 1.2, "PASS": 1.15, "CITY": 1.1,
                              "FERRY": 1.1, "BATTLEFIELD": 1.0, "TOWN": 0.9, "EXIT": 0.9},
        "exposure": {"ATTACK": 1.2, "DEFEND": 0.8, "WITHDRAW": 1.1, "FEINT": 0.9},
        "commander_factor_range": [0.9, 1.15],
        "wounded_ratio_of_casualties": 0.7,
    },
    "signal_capacity": {
        "per_turn_base": 10,
        "cost_corps_order": 2, "cost_division_order": 3, "cost_regiment_order": 4,
        "urgent_surcharge": 2, "vague_surcharge_range": [1, 3], "council_cost": 3,
        "verification_cost": {"SCOUT": 2, "RADIO_INTERCEPT": 1, "PRISONER": 2},
        "overload_delay_chance_per_point": 0.08,
        "overload_garble_chance_per_point": 0.03,
        "overload_loss_chance_per_point": 0.01,
        "interventions_free": True,
    },
    "hq_threat": {
        "warning_threshold": 80, "breach_threshold": 100,
        "weights": {"enemy_position_progress": 0.40, "red_line_break": 0.25,
                    "morale_drop": 0.20, "reserve_depleted": 0.15},
    },
    "battle_theater": {
        "front_nodes": ["qinggangpo", "yingpengding", "yongansi", "loufengya",
                        "red5_line", "hq_position", "ferry_road"],
        "min_interventions_supported": 5,
    },
    "intel": {
        "mistranslation": {
            "trigger_source": "RADIO_INTERCEPT", "trigger_event": "tucheng_enemy_strength",
            "probability": 0.35, "scale_low": 0.55, "scale_high": 0.65,
            "confidence_inflation": 15,
        },
        "generic_noise": {"troop_error_pct": 0.15, "confidence_decay_per_turn": 5},
        "verification": {"success_rate": {"SCOUT": 0.6, "PRISONER": 0.7, "RADIO_INTERCEPT": 0.5},
                         "turns_delay": 1},
    },
    "crossing": {
        "sites": {
            "hunxikou": {"initial_boats": 10, "boat_capacity_per_hour": 40, "pontoon_allowed": True},
            "caijiatuo": {"initial_boats": 6, "boat_capacity_per_hour": 40, "pontoon_allowed": True},
            "yuanhou": {"initial_boats": 8, "boat_capacity_per_hour": 40, "pontoon_allowed": True},
        },
        "pontoon_build_hours": 6, "pontoon_capacity_per_hour": 2000,
        "wounded_slowdown_factor": 1.3, "night_crossing_factor": 0.8,
    },
    "pressure_clock": {"xue_yue_per_turn": 8, "extra_per_turn_after": {"turn": 6, "amount": 6},
                       "jiang_escalation_turns": [3, 6]},
    "weather_schedule": {"1": "CLEAR", "2": "LIGHT_RAIN", "3": "FOG", "4": "LIGHT_RAIN",
                         "5": "FOG", "6": "CLEAR", "7": "RAIN", "8": "FOG"},
    "failure": {
        "troop_ratio_floor": 0.60,
        "morale_floor": 25, "morale_floor_turns": 2,
        "morale_floor_units": ["red_1_corps", "red_3_corps", "red_5_corps"],
        "escape_deadline_turn": 8,
        "ferry_blocked_defeat": True,
    },
    "endings": {
        "historical_casualty_benchmark": {"low": 3000, "high": 4000,
                                          "presentation": "约数+区间+口径存差异"},
        "excellent_casualty_max": 3000,
        "pyrrhic_casualty_min": 5000, "pyrrhic_morale_avg_max": 40,
        "masterstroke_requires": {"crossed": True, "non_historical_route": True,
                                  "zone_max": "YELLOW", "score_min": 70},
    },
    "scoring": {
        "weights": {"survival": 0.30, "casualty": 0.20, "timing": 0.15, "intel_handling": 0.15,
                    "command_quality": 0.10, "historical_insight": 0.10},
        "anchors": ["identified_north_infeasible", "underestimated_guo", "timely_stop_loss",
                    "cadre_regiment_usage", "completed_crossing", "avoided_attrition"],
    },
    "supply": {"food_consumption_per_turn": 8, "ammo_resupply_in_town": 5},
}


# ---------------------------------------------------------------- 地点（conventions §2 + 邻接）

def _loc(key: str, location_type: str, terrain_type: str, adjacency: list[tuple[str, float, str]],
         x: int, y: int, name_1935: str) -> dict:
    return {
        "location_key": key, "name_1935": name_1935, "x": x, "y": y,
        "location_type": location_type,
        "terrain": {"terrain_type": terrain_type},
        "adjacency": [
            {"to_location_key": to, "distance_km": km, "road_type": road}
            for to, km, road in adjacency
        ],
    }


DEFAULT_LOCATIONS: list[dict] = [
    _loc("tucheng", "TOWN", "road",
         [("qinggangpo", 3.0, "mountain_path"), ("hunxikou", 2.0, "riverbank"),
          ("caijiatuo", 14.0, "riverbank"), ("yuanhou", 28.0, "mountain_path")],
         412, 700, "土城"),
    _loc("qinggangpo", "BATTLEFIELD", "mountain_path",
         [("tucheng", 3.0, "mountain_path"), ("yingpengding", 1.5, "ridge"),
          ("yongansi", 2.0, "mountain_path"), ("loufengya", 2.5, "mountain_path"),
          ("xishui_donghuang", 30.0, "mountain_path")],
         462, 667, "青杠坡"),
    _loc("yingpengding", "HIGHGROUND", "ridge",
         [("qinggangpo", 1.5, "ridge"), ("loufengya", 2.0, "ridge"), ("yongansi", 2.5, "ridge")],
         475, 675, "营棚顶"),
    _loc("yongansi", "STRONGPOINT", "mountain_path",
         [("qinggangpo", 2.0, "mountain_path"), ("yingpengding", 2.5, "ridge")],
         456, 650, "永安寺"),
    _loc("loufengya", "PASS", "mountain_path",
         [("qinggangpo", 2.5, "mountain_path"), ("yingpengding", 2.0, "ridge"),
          ("xishui_donghuang", 28.0, "mountain_path")],
         481, 692, "漏风垭"),
    _loc("hunxikou", "FERRY", "river_crossing",
         [("tucheng", 2.0, "riverbank"), ("caijiatuo", 12.0, "riverbank"),
          ("gulin_exit", 40.0, "mountain_path")],
         395, 690, "浑溪口"),
    _loc("caijiatuo", "FERRY", "river_crossing",
         [("tucheng", 14.0, "riverbank"), ("hunxikou", 12.0, "riverbank"),
          ("yuanhou", 16.0, "riverbank"), ("gulin_exit", 42.0, "mountain_path")],
         375, 583, "蔡家沱"),
    _loc("yuanhou", "FERRY", "river_crossing",
         [("caijiatuo", 16.0, "riverbank"), ("bingan", 22.0, "riverbank"),
          ("tucheng", 28.0, "mountain_path"), ("gulin_exit", 50.0, "mountain_path")],
         312, 467, "猿猴场"),
    _loc("bingan", "TOWN", "riverbank",
         [("yuanhou", 22.0, "riverbank"), ("huangpidong", 8.0, "mountain_path"),
          ("fuxingchang", 10.0, "mountain_path"), ("chishuicheng", 15.0, "riverbank")],
         225, 300, "丙安"),
    _loc("fuxingchang", "TOWN", "mountain_path",
         [("bingan", 10.0, "mountain_path"), ("huangpidong", 11.0, "mountain_path"),
          ("chishuicheng", 12.0, "road")],
         187, 250, "复兴场"),
    _loc("huangpidong", "PASS", "mountain_path",
         [("bingan", 8.0, "mountain_path"), ("fuxingchang", 11.0, "mountain_path"),
          ("chishuicheng", 10.0, "mountain_path")],
         275, 333, "黄陂洞"),
    _loc("chishuicheng", "CITY", "road",
         [("huangpidong", 10.0, "mountain_path"), ("fuxingchang", 12.0, "road"),
          ("bingan", 15.0, "riverbank")],
         250, 183, "赤水城"),
    _loc("gulin_exit", "EXIT", "mountain_path",
         [("hunxikou", 40.0, "mountain_path"), ("caijiatuo", 42.0, "mountain_path"),
          ("yuanhou", 50.0, "mountain_path")],
         62, 750, "古蔺方向"),
    _loc("xishui_donghuang", "TOWN", "road",
         [("qinggangpo", 30.0, "mountain_path"), ("loufengya", 28.0, "mountain_path")],
         850, 617, "习水/东皇"),
]


# ---------------------------------------------------------------- 单位（conventions §3 / units.json 同源）

def _unit(unit_key: str, name: str, side: str, echelon: str, commander_key: str | None,
          parent: str | None, loc: str | None, stats: dict, is_offmap: bool = False) -> dict:
    return {
        "unit_key": unit_key, "name": name, "side": side, "echelon": echelon,
        "commander_key": commander_key, "parent_unit_key": parent,
        "initial_location_key": loc, "initial_stats": stats, "is_offmap": is_offmap,
    }


DEFAULT_SCENARIO_UNITS: list[dict] = [
    _unit("red_1_corps", "红一军团", "RED", "CORPS", "lin_biao", None, "bingan",
          {"troop": 6000, "ammo": 55, "food": 60, "fatigue": 35, "morale": 80,
           "wounded": 200, "training": 1.05, "equipment": 0.85}),
    _unit("red_2_division", "红二师", "RED", "DIVISION", None, "red_1_corps", "bingan",
          {"troop": 4500, "ammo": 55, "food": 60, "fatigue": 38, "morale": 82,
           "wounded": 150, "training": 1.10, "equipment": 0.85}),
    _unit("red_3_corps", "红三军团", "RED", "CORPS", "peng_dehuai", None, "qinggangpo",
          {"troop": 13000, "ammo": 55, "food": 60, "fatigue": 35, "morale": 78,
           "wounded": 300, "training": 1.05, "equipment": 0.85}),
    _unit("red_5_corps", "红五军团", "RED", "CORPS", "dong_zhentang", None, "qinggangpo",
          {"troop": 5000, "ammo": 50, "food": 55, "fatigue": 40, "morale": 72,
           "wounded": 250, "training": 0.95, "equipment": 0.80}),
    _unit("red_9_corps", "红九军团", "RED", "CORPS", "luo_binghui", None, "tucheng",
          {"troop": 4000, "ammo": 50, "food": 55, "fatigue": 35, "morale": 74,
           "wounded": 150, "training": 0.95, "equipment": 0.80}),
    _unit("junwei_column", "军委纵队", "RED", "HQ", "liu_bocheng", None, "tucheng",
          {"troop": 4000, "ammo": 40, "food": 65, "fatigue": 30, "morale": 85,
           "wounded": 100, "training": 0.90, "equipment": 0.75}),
    _unit("cadre_regiment", "干部团", "RED", "REGIMENT", "chen_geng", None, "tucheng",
          {"troop": 1000, "ammo": 70, "food": 65, "fatigue": 25, "morale": 92,
           "wounded": 0, "training": 1.30, "equipment": 1.00}),
    _unit("guo_xunqi_group", "郭勋祺部", "CHUAN", "GROUP", "guo_xunqi", None, "xishui_donghuang",
          {"troop": 8000, "ammo": 75, "food": 70, "fatigue": 20, "morale": 72,
           "wounded": 0, "training": 1.00, "equipment": 1.10}),
    _unit("pan_zuo_group", "潘佐部", "CHUAN", "GROUP", None, None, "xishui_donghuang",
          {"troop": 4000, "ammo": 70, "food": 70, "fatigue": 22, "morale": 68,
           "wounded": 0, "training": 0.95, "equipment": 1.05}),
    _unit("chishui_garrison", "赤水城川军守备", "CHUAN", "GARRISON", None, None, "chishuicheng",
          {"troop": 3000, "ammo": 70, "food": 75, "fatigue": 10, "morale": 65,
           "wounded": 0, "training": 0.90, "equipment": 1.00}),
    _unit("qianjun_remnant", "黔军侯之担残部", "QIAN", "REMNANT", None, None, "xishui_donghuang",
          {"troop": 2000, "ammo": 40, "food": 50, "fatigue": 45, "morale": 35,
           "wounded": 100, "training": 0.70, "equipment": 0.70}),
    _unit("central_pressure", "薛岳/中央军", "CENTRAL", "OFFMAP", "xue_yue", None, None,
          {"troop": 30000, "ammo": 80, "food": 80, "fatigue": 10, "morale": 70,
           "wounded": 0, "training": 1.00, "equipment": 1.20}, is_offmap=True),
    _unit("chuanjun_command", "川军统帅部", "CHUAN", "COMMAND", "liu_xiang", None, None,
          {"troop": 500, "ammo": 50, "food": 80, "fatigue": 5, "morale": 70,
           "wounded": 0, "training": 0.80, "equipment": 1.00}, is_offmap=True),
]


# ---------------------------------------------------------------- 回合节点（conventions §5）

_ALL_INTERVENTIONS = ["COMMIT_CADRE_REGIMENT", "ZHU_DE_FRONTLINE", "RECALL_RED_2_DIVISION",
                      "CONTINUE_ASSAULT", "PARTIAL_WITHDRAW", "PREPARE_WEST_CROSSING"]

DEFAULT_NODES: list[dict] = [
    {"turn": 1, "node_key": "occupy_tucheng", "title": "占土城",
     "game_date_label": "1935-01-24", "game_date": "1935-01-24",
     "objectives": [{"key": "hold_tucheng", "text": "占领并控制土城", "weight": 1.0}],
     "interventions": []},
    {"turn": 2, "node_key": "north_setback", "title": "北取赤水受挫",
     "game_date_label": "1935-01-25", "game_date": "1935-01-25",
     "objectives": [], "interventions": []},
    {"turn": 3, "node_key": "assess_pursuers", "title": "判断川军追兵",
     "game_date_label": "1935-01-26", "game_date": "1935-01-26",
     "objectives": [], "interventions": []},
    {"turn": 4, "node_key": "ambush_qinggangpo", "title": "青杠坡设伏",
     "game_date_label": "1935-01-27", "game_date": "1935-01-27",
     "objectives": [], "interventions": []},
    {"turn": 5, "node_key": "tucheng_bloody_morning", "title": "土城血战上午",
     "game_date_label": "1935-01-28 上午", "game_date": "1935-01-28",
     "objectives": [], "interventions": list(_ALL_INTERVENTIONS)},
    {"turn": 6, "node_key": "crisis_intervention", "title": "危机干预",
     "game_date_label": "1935-01-28 午后", "game_date": "1935-01-28",
     "objectives": [], "interventions": list(_ALL_INTERVENTIONS)},
    {"turn": 7, "node_key": "westward_decision", "title": "是否止损西渡",
     "game_date_label": "1935-01-28 夜", "game_date": "1935-01-28",
     "objectives": [], "interventions": list(_ALL_INTERVENTIONS)},
    {"turn": 8, "node_key": "cross_chishui", "title": "架桥渡河·一渡赤水",
     "game_date_label": "1935-01-29", "game_date": "1935-01-29",
     "objectives": [{"key": "cross_chishui", "text": "主力西渡赤水完成战略脱离", "weight": 1.0}],
     "interventions": []},
]

TURN_DATES: dict[int, str] = {n["turn"]: n["game_date"] for n in DEFAULT_NODES}
NODE_BY_TURN: dict[int, dict] = {n["turn"]: n for n in DEFAULT_NODES}


# ---------------------------------------------------------------- 史实命令集（scenario-mvp §2 → 8 回合）

def _order(items: list[dict], priority: str = "NORMAL") -> dict:
    """order_id 留空由 plan_turn 以确定性 rng 生成。"""
    return {"source": "BUTTON", "priority": priority, "items": items}


def _item(item_id: str, unit: str, action: str, location: str | None = None,
          priority: str = "NORMAL") -> dict:
    it = {"item_id": item_id, "target_unit": unit, "action": action, "priority": priority}
    if location is not None:
        it["location"] = location
    return it


DEFAULT_HISTORICAL_SCRIPT: dict[str, dict] = {
    # 回合 1：占土城——巩固土城，建立北渡意图
    "1": {"orders": [
        _order([_item("i1", "red_9_corps", "DEFEND", "tucheng")]),
        _order([_item("i1", "cadre_regiment", "RESERVE", "tucheng")]),
    ], "interventions": []},
    # 回合 2：北取赤水受挫——红一军团/红二师攻黄陂洞方向，川军先敌布防
    "2": {"orders": [
        _order([_item("i1", "red_1_corps", "ATTACK", "huangpidong")], priority="HIGH"),
        _order([_item("i1", "red_2_division", "ATTACK", "huangpidong")], priority="HIGH"),
    ], "interventions": []},
    # 回合 3：判断川军追兵——转入青杠坡预设阵地（情报误译回合）
    "3": {"orders": [
        _order([_item("i1", "red_3_corps", "DEFEND", "qinggangpo")]),
        _order([_item("i1", "red_5_corps", "DEFEND", "qinggangpo")]),
    ], "interventions": []},
    # 回合 4：青杠坡设伏——伏击部署完成，敌抵近漏风垭
    "4": {"orders": [
        _order([_item("i1", "red_3_corps", "DEFEND", "qinggangpo")]),
        _order([_item("i1", "red_9_corps", "FEINT", "tucheng")]),
    ], "interventions": []},
    # 回合 5：土城血战上午——敌入战场，战斗打响（无干预，压力上升）
    "5": {"orders": [], "interventions": []},
    # 回合 6：危机干预——投入干部团、朱德上前线、调红二师回援
    "6": {"orders": [], "interventions": [
        "COMMIT_CADRE_REGIMENT", "ZHU_DE_FRONTLINE", "RECALL_RED_2_DIVISION",
    ]},
    # 回合 7：止损西渡——部分撤出 + 准备西渡；红一/红五分赴渡口连夜准备
    "7": {"orders": [
        _order([_item("i1", "red_1_corps", "PREPARE_CROSSING", "yuanhou")]),
        _order([_item("i1", "red_5_corps", "PREPARE_CROSSING", "caijiatuo")]),
    ], "interventions": [
        {"intervention_key": "PARTIAL_WITHDRAW",
         "params": {"unit_keys": ["red_3_corps", "red_2_division"]}},
        {"intervention_key": "PREPARE_WEST_CROSSING",
         "params": {"unit_keys": ["junwei_column", "red_9_corps", "cadre_regiment"]}},
    ]},
    # 回合 8：架桥渡河·一渡赤水
    "8": {"orders": [
        _order([_item("i1", "red_3_corps", "PREPARE_CROSSING", "hunxikou")], priority="HIGH"),
        _order([_item("i1", "red_2_division", "PREPARE_CROSSING", "yuanhou")]),
    ], "interventions": []},
}


def default_scenario_ctx(config: dict | None = None) -> dict:
    """构建 reducer.build_initial_state 需要的剧本上下文（SESSION_CREATED ctx）。"""
    return {
        "config": copy.deepcopy(config if config is not None else DEFAULT_CONFIG),
        "units": copy.deepcopy(DEFAULT_SCENARIO_UNITS),
        "nodes": copy.deepcopy(DEFAULT_NODES),
    }
