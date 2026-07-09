# -*- coding: utf-8 -*-
"""LLM 层测试公共夹具：把 backend 根目录加入 sys.path（app 为命名空间包）。"""

from __future__ import annotations

import sys
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parents[2]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

import pytest  # noqa: E402

from app.services.llm.registry import PromptRegistry  # noqa: E402
from app.services.llm.router import ModelRouter  # noqa: E402
from app.services.llm.runtime import LLMRuntime  # noqa: E402


@pytest.fixture(scope="session")
def registry() -> PromptRegistry:
    return PromptRegistry()


@pytest.fixture(scope="session")
def mock_runtime(registry: PromptRegistry) -> LLMRuntime:
    router = ModelRouter(registry, mode="mock", retry_interval=0)
    return LLMRuntime(registry=registry, router=router)


# 场景 S1（agent-prompts §11）：玩家令"不惜代价强攻青杠坡，拿下永安寺"
@pytest.fixture(scope="session")
def s1_context() -> dict:
    return {
        "scenario_tag": "assault_qinggangpo",
        "turn": 6,
        "player_order": "不惜代价强攻青杠坡，拿下永安寺",
        "turn_context": "青杠坡战况胶着，敌援持续到达，我伤亡与弹耗上升。",
        "known_intel": '[{"intel_id":"intel_t3_radio","source":"RADIO_INTERCEPT","content":"追敌约四个团","confidence":0.55,"verified":false}]',
        "command_scope": '["red_3_corps"]',
        "unit_state": "（战力摘要：正面部队疲劳上升，弹药偏紧）",
        "recent_events": "（青杠坡两次攻击未果，敌增援出现）",
        "capacity_state": "本回合电报容量 3/5",
    }


# 场景 S2（agent-prompts §11）：玩家令"全军即刻撤出土城"，未指定后卫序列（回合 7 语境）
@pytest.fixture(scope="session")
def s2_context() -> dict:
    return {
        "scenario_tag": "retreat_tucheng_no_rearguard",
        "turn": 7,
        "player_order": "全军即刻撤出土城",
        "turn_context": "撤出令已下达，但未指定后卫序列与渡口归属，各部请示接续部署。",
        "known_intel": '[{"intel_id":"intel_t7_scout","source":"SCOUT_REPORT","content":"追敌先头逼近青杠坡以东","confidence":0.6,"verified":false}]',
        "command_scope": '["red_1_corps","red_3_corps","red_5_corps","junwei_column"]',
        "unit_state": "（战力摘要：连日作战全军疲劳，弹药偏紧，伤员待后送）",
        "recent_events": "（青杠坡受挫后统帅部决意脱离接触）",
        "capacity_state": "本回合电报容量 3/5",
    }


# 场景 S3（agent-prompts §11）：敌方视角——侦获红军在浑溪口、蔡家沱征船扎筏，似有西渡迹象
@pytest.fixture(scope="session")
def s3_context() -> dict:
    return {
        "scenario_tag": "enemy_detect_west_crossing",
        "turn": 7,
        "player_order": "（敌方视角推演：玩家军令不可见）",
        "turn_context": "侦获红军在浑溪口、蔡家沱一带征集船只、拆板扎筏，似有西渡迹象。",
        "known_intel": '[{"intel_id":"intel_t7_riverscout","source":"SCOUT_REPORT","content":"红军于浑溪口、蔡家沱征船扎筏","confidence":0.7,"verified":false}]',
        "command_scope": '["chuanjun_command"]',
        "unit_state": "（战力摘要：追击各部连日行军作战，弹药体力均有消耗）",
        "recent_events": "（土城对峙后红军主力向赤水河西岸移动）",
        "capacity_state": "本回合电报容量 3/5",
    }
