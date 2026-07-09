# -*- coding: utf-8 -*-
"""LLM 运行时门面：将领回电 / 命令解析 / 军委会议 / 复盘生成。

本层输入 dict 输出 dict，异步接口；不 import ORM/FastAPI，不写任何战局状态。
LLM 输出只是 JSON 意图，由规则引擎裁判（上层职责）。

合规硬约束（conventions §8 / compliance §4）：
- mao_zedong / zhou_enlai 公开模式无实时 LLM 代码路径：run_commander 对领袖
  公开调用第一行即抛 LeaderRealtimeForbidden，之后不存在任何构造 prompt/model
  的分支（结构性不可达）；公开版文案走 app.services.llm.scripted。
- 所有回电 historical_note 强制为三 const 之一；tone 缺省 CALM。
- 敌方将领输出仅作旁白（audience="narration"），不入玩家电报对话流——该属性
  为工程侧元数据，不在 LLM 输出 JSON 内（agent-prompts §7.1 附注）。
"""

from __future__ import annotations

import json

from app.services.llm.registry import (
    LeaderRealtimeForbidden,
    PromptRegistry,
    sanitize_player_value,
)
from app.services.llm.router import ModelRouter
from app.services.llm.schemas import assert_valid

__all__ = [
    "COMMANDERS",
    "LLMRuntime",
    "TELEGRAM_NOTE",
    "COUNCIL_NOTE",
    "REVIEW_NOTE",
    "configure",
    "generate_review",
    "get_default_runtime",
    "parse_player_order",
    "run_commander",
    "run_council",
]

#: 三个 historical_note 固定 const（conventions §8.1，逐字）
TELEGRAM_NOTE = "剧情化回电，非史实原话"
COUNCIL_NOTE = "剧情化会议纪要，非史实记录"
REVIEW_NOTE = "复盘为推演性内容，非历史评价"

#: 领袖：公开模式结构性无实时 LLM 路径
LEADERS = ("mao_zedong", "zhou_enlai")

#: 人物注册表（conventions §4；prompt_kind/阵营→audience）
COMMANDERS: dict[str, dict] = {
    "peng_dehuai": {"name": "彭德怀", "role_1935": "红三军团军团长", "kind": "persona", "audience": "commander"},
    "liu_bocheng": {"name": "刘伯承", "role_1935": "总参谋长兼军委纵队司令员", "kind": "persona", "audience": "commander"},
    "zhu_de": {"name": "朱德", "role_1935": "红军总司令", "kind": "persona", "audience": "commander"},
    "lin_biao": {"name": "林彪", "role_1935": "红一军团军团长", "kind": "persona", "audience": "commander"},
    "dong_zhentang": {"name": "董振堂", "role_1935": "红五军团军团长", "kind": "persona", "audience": "commander"},
    "chen_geng": {"name": "陈赓", "role_1935": "干部团团长", "kind": "persona", "audience": "commander"},
    "guo_xunqi": {"name": "郭勋祺", "role_1935": "川军追击部队指挥官", "kind": "persona", "audience": "narration"},
    "liu_xiang": {"name": "刘湘", "role_1935": "四川省主席、川军统帅", "kind": "persona", "audience": "narration"},
    "pan_wenhua": {"name": "潘文华", "role_1935": "川南剿总指挥", "kind": "persona", "audience": "narration"},
    "nie_rongzhen": {"name": "聂荣臻", "role_1935": "红一军团政治委员", "kind": "template", "audience": "commander"},
    "luo_binghui": {"name": "罗炳辉", "role_1935": "红九军团军团长", "kind": "template", "audience": "commander"},
    # 领袖：无 kind=persona/template——公开版只有 scripted 文案库；研究模式另行装载
    "mao_zedong": {"name": "毛泽东", "role_1935": "战略决策者", "kind": "leader", "audience": "commander"},
    "zhou_enlai": {"name": "周恩来", "role_1935": "军委协调者", "kind": "leader", "audience": "commander"},
}

#: 回合节点注册表（conventions §5），用于 date/node_name 缺省
TURN_NODES = {
    1: ("occupy_tucheng", "占土城", "1935-01-24"),
    2: ("north_setback", "北取赤水受挫", "1935-01-25"),
    3: ("assess_pursuers", "判断川军追兵", "1935-01-26"),
    4: ("ambush_qinggangpo", "青杠坡设伏", "1935-01-27"),
    5: ("tucheng_bloody_morning", "土城血战上午", "1935-01-28 上午"),
    6: ("crisis_intervention", "危机干预", "1935-01-28 午后"),
    7: ("westward_decision", "是否止损西渡", "1935-01-28 夜"),
    8: ("cross_chishui", "架桥渡河·一渡赤水", "1935-01-29"),
}


def _as_text(value, default: str = "") -> str:
    """context 值 → 字符串（对象走 json.dumps ensure_ascii=False，§1.3）。"""
    if value is None:
        return default
    if isinstance(value, str):
        return value
    return json.dumps(value, ensure_ascii=False)


class LLMRuntime:
    """LLM 层门面。registry/router 依赖注入；缺省 mock 模式（LLM_MODE=mock）。"""

    def __init__(
        self,
        registry: PromptRegistry | None = None,
        router: ModelRouter | None = None,
        mode: str = "mock",
        providers: dict | None = None,
    ) -> None:
        self.registry = registry or PromptRegistry()
        self.router = router or ModelRouter(self.registry, mode=mode, providers=providers)

    # ------------------------------------------------------------------ #
    # 将领回电
    # ------------------------------------------------------------------ #
    def _prompt_key_for(self, commander_key: str) -> tuple[str, bool]:
        """(prompt_key, research 标志)。领袖公开调用在此之前已被拒绝。"""
        info = COMMANDERS[commander_key]
        if info["kind"] == "leader":
            # 仅研究模式可达（run_commander 已把 public 挡在门外）
            return "research." + commander_key + ".system.v1", True
        if info["kind"] == "template":
            return "template." + commander_key + ".system.v1", False
        return "persona." + commander_key + ".system.v1", False

    def _persona_vars(self, commander_key: str, context: dict) -> dict:
        info = COMMANDERS[commander_key]
        turn = context.get("turn", 6)
        try:
            turn_int = int(turn)
        except (TypeError, ValueError):
            turn_int = 6
        node_key, node_name, date = TURN_NODES.get(turn_int, TURN_NODES[6])
        return {
            "name": info["name"],
            "commander_id": commander_key,
            "role_1935": _as_text(context.get("role_1935"), info["role_1935"]),
            "date": _as_text(context.get("date"), date),
            "turn": str(turn_int),
            "node_name": _as_text(context.get("node_name"), node_name),
            "turn_context": _as_text(context.get("turn_context"), "战局摘要暂缺，按最近事件判断。"),
            "known_intel": _as_text(context.get("known_intel"), "[]"),
            "unknown_intel": _as_text(context.get("unknown_intel"), "情报盲区未列明，超出已知情报的判断一律按推测处理。"),
            "command_scope": _as_text(context.get("command_scope"), "[]"),
            "unit_state": _as_text(context.get("unit_state"), "（部队状态摘要暂缺）"),
            # 玩家军令是玩家可控值：填充前做大括号全角替换（§1.4 注入防御）
            "player_order": sanitize_player_value(_as_text(context.get("player_order"), "（本回合暂无新命令）")),
            "recent_events": _as_text(context.get("recent_events"), "（无）"),
            "capacity_state": _as_text(context.get("capacity_state"), "本回合电报容量 5/5"),
        }

    async def run_commander(self, commander_key: str, context: dict, mode: str = "public") -> dict:
        """将领回电。返回 {"output": agent_behavior_output.v1, "meta": {...},
        "commander_key", "prompt_key", "audience"}。

        mode="public"：领袖（毛/周）请求即抛 LeaderRealtimeForbidden——公开版
        只有 scripted 文案库（app.services.llm.scripted），此处无任何 LLM 分支。
        mode="research"：领袖走 research.* 独立 prompt_key（需上层已过 428 确认流）。
        """
        if commander_key not in COMMANDERS:
            raise KeyError("未注册的 commander_key: " + commander_key)
        if mode not in ("public", "research"):
            raise ValueError("mode 只能是 public / research: " + mode)
        if commander_key in LEADERS and mode != "research":
            raise LeaderRealtimeForbidden(
                "persona." + commander_key + ".system.v1",
                "公开版请走 scripted 文案库（run_commander 无领袖实时分支）",
            )

        prompt_key, research = self._prompt_key_for(commander_key)
        rendered = self.registry.render(prompt_key, self._persona_vars(commander_key, context), research=research)
        result = await self.router.call(
            prompt_key,
            rendered,
            "agent_behavior_output.v1",
            scenario_tag=context.get("scenario_tag"),
            commander_key=commander_key,
            context=context,
        )
        output = result["output"]
        # 合规护栏：historical_note 强制 const；tone 缺省 CALM；数组字段补缺省
        output["historical_note"] = TELEGRAM_NOTE
        output.setdefault("tone", "CALM")
        output.setdefault("orders", [])
        output.setdefault("risks", [])
        output.setdefault("asks", [])
        assert_valid("agent_behavior_output.v1", output)
        result["commander_key"] = commander_key
        result["prompt_key"] = prompt_key
        # 工程侧元数据：敌方旁白不进玩家电报对话流（§7.1 附注）
        result["audience"] = COMMANDERS[commander_key]["audience"]
        return result

    # ------------------------------------------------------------------ #
    # 玩家命令解析
    # ------------------------------------------------------------------ #
    async def parse_player_order(self, raw: str, context: dict) -> dict:
        """玩家三合一输入 → player_intent.v1。返回 {"output","meta"}。"""
        context = context or {}
        raw = str(raw or "")
        variables = {
            "raw_text": sanitize_player_value(raw)[:500],
            "button_action": _as_text(context.get("button_action"), ""),
            "map_refs": _as_text(context.get("map_refs"), "[]"),
            "game_state_brief": _as_text(context.get("game_state_brief"), "（局面摘要暂缺）"),
            "capacity_state": _as_text(context.get("capacity_state"), "本回合电报容量 5/5"),
        }
        rendered = self.registry.render("func.command_parser.v1", variables)
        fallback_ctx = dict(context)
        fallback_ctx["raw_text"] = raw
        result = await self.router.call(
            "func.command_parser.v1",
            rendered,
            "player_intent.v1",
            scenario_tag=context.get("scenario_tag"),
            context=fallback_ctx,
        )
        assert_valid("player_intent.v1", result["output"])
        return result

    # ------------------------------------------------------------------ #
    # 军委会议汇总
    # ------------------------------------------------------------------ #
    async def run_council(self, statements: list[dict], context: dict) -> dict:
        """各将领立场（agent_behavior_output JSON 数组）→ council_summary.v1。"""
        context = context or {}
        variables = {
            "council_topic": _as_text(context.get("council_topic"), "军委会议"),
            "game_state_brief": _as_text(context.get("game_state_brief"), "（局面摘要暂缺）"),
            "stance_array": json.dumps(statements or [], ensure_ascii=False),
        }
        rendered = self.registry.render("func.debate_room.v1", variables)
        result = await self.router.call(
            "func.debate_room.v1",
            rendered,
            "council_summary.v1",
            scenario_tag=context.get("scenario_tag"),
            context=context,
        )
        output = result["output"]
        output["historical_note"] = COUNCIL_NOTE
        assert_valid("council_summary.v1", output)
        return result

    # ------------------------------------------------------------------ #
    # 复盘生成
    # ------------------------------------------------------------------ #
    async def generate_review(self, summary_ctx: dict) -> dict:
        """事件摘要 + 史实锚点 + 规则引擎评分 → review_report.v1。"""
        summary_ctx = summary_ctx or {}
        variables = {
            "battle_summary": _as_text(summary_ctx.get("battle_summary"), "（事件摘要暂缺）"),
            "historical_anchors": _as_text(summary_ctx.get("historical_anchors"), "[]"),
            "score_inputs": _as_text(summary_ctx.get("score_inputs"), "{}"),
            "ending_type": _as_text(summary_ctx.get("ending_type"), "HISTORICAL"),
        }
        rendered = self.registry.render("func.review_generator.v1", variables)
        result = await self.router.call(
            "func.review_generator.v1",
            rendered,
            "review_report.v1",
            scenario_tag=summary_ctx.get("scenario_tag"),
            context=summary_ctx,
        )
        output = result["output"]
        output["historical_note"] = REVIEW_NOTE
        assert_valid("review_report.v1", output)
        return result


# --------------------------------------------------------------------------- #
# 模块级门面（缺省 mock 运行时；上层可 configure 注入 real 运行时）
# --------------------------------------------------------------------------- #

_default_runtime: LLMRuntime | None = None


def get_default_runtime() -> LLMRuntime:
    global _default_runtime
    if _default_runtime is None:
        _default_runtime = LLMRuntime()
    return _default_runtime


def configure(runtime: LLMRuntime) -> None:
    """由配置层注入 real 模式运行时（本层不读 env）。"""
    global _default_runtime
    _default_runtime = runtime


async def run_commander(commander_key: str, context: dict, mode: str = "public") -> dict:
    return await get_default_runtime().run_commander(commander_key, context, mode=mode)


async def parse_player_order(raw: str, context: dict) -> dict:
    return await get_default_runtime().parse_player_order(raw, context)


async def run_council(statements: list[dict], context: dict) -> dict:
    return await get_default_runtime().run_council(statements, context)


async def generate_review(summary_ctx: dict) -> dict:
    return await get_default_runtime().generate_review(summary_ctx)
