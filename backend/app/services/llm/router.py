# -*- coding: utf-8 -*-
"""ModelRouter：tier 路由 + 超时/校验降级链 + 双供应商互备（agent-prompts §8/§10）。

tier 表（conventions §7）：
- persona 回电 / 命令解析 / 争论 → deepseek-chat
- 会议汇总 / 复盘 → qwen-plus
- 安全分类 → qwen-turbo（+ 本地词表并行，见 safety.py）

降级链（ai-agents §12 落地）：
  模型调用（超时/HTTP 错 → 同 provider 重试 retry 次 → 互备 provider）
  → JSON 解析/schema 校验失败 → func.json_repair.v1 修复一次
  → 仍失败 → 固定 fallback 模板（§8.2/§8.3/§8.4，非 LLM）

调用结果统一返回：
  {"output": dict, "meta": {"model","tokens_in","tokens_out","latency_ms","fallback",...}}
meta 供上层写 llm_call_logs；本层不落库（禁止 import ORM）。
"""

from __future__ import annotations

import asyncio
import copy
import json
import time

from app.services.llm.providers import (
    MockProvider,
    Provider,
    ProviderError,
    load_fallback_data,
)
from app.services.llm.registry import PromptRegistry
from app.services.llm.schemas import parse_and_validate, validate

__all__ = ["ModelRouter", "TIER_TABLE", "build_fallback"]

#: tier 表（文档化真理；实际模型取 registry.model_params，两者一致）
TIER_TABLE = {
    "persona.*": "deepseek-chat",
    "template.*": "deepseek-chat",
    "func.command_parser.v1": "deepseek-chat",
    "func.json_repair.v1": "deepseek-chat",
    "func.debate_room.v1": "qwen-plus",
    "func.review_generator.v1": "qwen-plus",
    "research.*": "qwen-plus",
    "func.safety_classifier.v1": "qwen-turbo",
}

_SCORE_WEIGHTS = {
    "survival_score": 0.30,
    "casualty_score": 0.20,
    "timing_score": 0.15,
    "intel_handling_score": 0.15,
    "command_quality_score": 0.10,
    "historical_insight_score": 0.10,
}

_BATTLE_TITLE_BY_ENDING = {
    "HISTORICAL": "一渡赤水",
    "EXCELLENT": "轻装过河",
    "MASTERSTROKE": "出敌不意",
    "PYRRHIC": "血渡赤水",
    "DEFEAT": "困守土城",
    "RELIEVED": "临阵易帅",
}

_GENERIC_BEHAVIOR_FALLBACK = {
    "intent": "ADVISE",
    "stance": "通信不畅，维持既定部署",
    "dialogue": "电讯不畅，电文未能收全。各部维持既定部署，情况随后详报。",
    "orders": [],
    "risks": ["通信不畅"],
    "asks": [],
    "confidence": 0.5,
    "safety_label": "battle_context_only",
    "historical_note": "剧情化回电，非史实原话",
}


def _provider_family(model: str) -> str:
    """模型名 → provider 家族：deepseek-* → deepseek，qwen-* → qwen。"""
    if model.startswith("deepseek"):
        return "deepseek"
    return "qwen"


def build_fallback(
    prompt_key: str,
    schema_name: str,
    commander_key: str | None = None,
    context: dict | None = None,
    fallback_data: dict | None = None,
) -> dict:
    """固定 fallback 模板（规则触发，非 LLM）。返回值必须过对应 schema 校验。"""
    context = context or {}
    data = fallback_data if fallback_data is not None else load_fallback_data()

    if schema_name == "agent_behavior_output.v1":
        if prompt_key.startswith("research."):
            return copy.deepcopy(data["research_fallback"])
        candidates = []
        if prompt_key.endswith(".system.v1"):
            candidates.append(prompt_key.replace(".system.", ".fallback."))
        if commander_key:
            candidates.append("persona." + commander_key + ".fallback.v1")
            candidates.append("template." + commander_key + ".fallback.v1")
        for key in candidates:
            entry = data["behavior"].get(key)
            if entry:
                out = copy.deepcopy(entry["first"])
                # 同回合二次触发防复读：仅替换 dialogue（§8.2）
                if int(context.get("fallback_count", 0) or 0) >= 1:
                    out["dialogue"] = entry["second_dialogue"]
                return out
        return copy.deepcopy(_GENERIC_BEHAVIOR_FALLBACK)

    if schema_name == "player_intent.v1":
        raw = str(context.get("raw_text", ""))[:500]
        return {
            "meta_intent": "INVALID",
            "raw_text": raw,
            "input_channels": ["natural_language"],
            "map_refs": [],
            "orders": [],
            "constraints": [],
            "urgency": "NORMAL",
            "ambiguities": [],
            "violations": [],
            "requires_confirmation": True,
            "confidence": 0.0,
        }

    if schema_name == "council_summary.v1":
        return copy.deepcopy(data["council_fallback"])

    if schema_name == "review_report.v1":
        ending = str(context.get("ending_type", "HISTORICAL"))
        if ending not in _BATTLE_TITLE_BY_ENDING:
            ending = "HISTORICAL"
        score_inputs = context.get("score_inputs") or {}
        if not isinstance(score_inputs, dict):
            score_inputs = {}
        breakdown = []
        total = 0.0
        for component, weight in _SCORE_WEIGHTS.items():
            value = score_inputs.get(component, 0)
            try:
                value = max(0.0, min(100.0, float(value)))
            except (TypeError, ValueError):
                value = 0.0
            total += weight * value
            breakdown.append({
                "component": component,
                "weight": weight,
                "value": value,
                "explanation": "规则模板复盘：数值由规则引擎给定，叙事生成不可用，本条从简。",
            })
        total_score = context.get("total_score")
        try:
            total_score = max(0.0, min(100.0, float(total_score)))
        except (TypeError, ValueError):
            total_score = round(total, 1)
        return {
            "ending_type": ending,
            "battle_title": _BATTLE_TITLE_BY_ENDING[ending],
            "total_score": total_score,
            "score_breakdown": breakdown,
            "player_line": [{"turn": 1, "summary": "复盘叙事生成不可用，玩家线记录从简。"}],
            "historical_line": [
                {"turn": 7, "summary": "史实中 1935-01-28 夜放弃北渡，决议西渡。"},
                {"turn": 8, "summary": "1935-01-29 一渡赤水完成战略脱离。"},
            ],
            "divergences": [
                {"turn": 3, "player_choice": "记录不全", "historical_choice": "史实线见锚点",
                 "consequence": "复盘记录不全，本条从简", "counterfactual_zone": "GREEN"},
                {"turn": 5, "player_choice": "记录不全", "historical_choice": "史实线见锚点",
                 "consequence": "复盘记录不全，本条从简", "counterfactual_zone": "GREEN"},
                {"turn": 7, "player_choice": "记录不全", "historical_choice": "史实线见锚点",
                 "consequence": "复盘记录不全，本条从简", "counterfactual_zone": "GREEN"},
            ],
            "insights": ["复盘叙事生成不可用，请以战报数值表与史实锚点为准。"],
            "historical_note": "复盘为推演性内容，非历史评价",
        }

    if schema_name == "safety_verdict.v1":
        # 词表单独裁决（词表始终并行先跑，§10.1 安全降级链）
        from app.services.llm.safety import classify

        verdict = classify(str(context.get("text", "")))["verdict"]
        return verdict

    raise KeyError("无 fallback 模板的 schema: " + schema_name)


class ModelRouter:
    """按 tier 选 provider；mock 模式全部走 MockProvider。

    providers：{"deepseek": Provider, "qwen": Provider}（real 模式必填，从配置层注入）。
    retry_interval：同 provider 重试间隔秒（§10.1 为 2s；测试可传 0）。
    """

    def __init__(
        self,
        registry: PromptRegistry,
        mode: str = "mock",
        providers: dict[str, Provider] | None = None,
        mock_provider: Provider | None = None,
        retry_interval: float = 2.0,
    ) -> None:
        if mode not in ("mock", "real"):
            raise ValueError("mode 只能是 mock / real: " + mode)
        self.registry = registry
        self.mode = mode
        self.providers = providers or {}
        self.mock_provider = mock_provider or MockProvider()
        self.retry_interval = retry_interval
        self._fallback_data = load_fallback_data()
        if mode == "real" and not self.providers:
            raise ValueError("real 模式必须注入 providers（deepseek/qwen 双供应商互备）")

    # ------------------------------------------------------------------ #
    def _attempt_chain(self, params: dict) -> list[tuple[Provider, str]]:
        """(provider, model) 尝试链：mock 单跳；real=主 provider → 互备 provider。"""
        if self.mode == "mock":
            return [(self.mock_provider, "mock")]
        chain: list[tuple[Provider, str]] = []
        primary_model = params["model"]
        primary = self.providers.get(_provider_family(primary_model))
        if primary is not None:
            chain.append((primary, primary_model))
        backup_model = params.get("backup_model")
        if backup_model:
            backup = self.providers.get(_provider_family(backup_model))
            if backup is not None:
                chain.append((backup, backup_model))
        return chain

    async def _complete_once(
        self, provider: Provider, model: str, prompt_key: str, prompt: str,
        params: dict, scenario_tag: str | None, commander_key: str | None,
    ) -> dict:
        request = {
            "prompt_key": prompt_key,
            "model": model,
            "prompt": prompt,
            "params": params,
            "scenario_tag": scenario_tag,
            "commander_key": commander_key,
        }
        timeout = float(params.get("timeout", 30)) + 1.0  # SDK 内部超时之外的兜底
        return await asyncio.wait_for(provider.complete(request), timeout=timeout)

    async def _try_repair(
        self, provider: Provider, model: str, schema_name: str,
        errors: list[str], raw_output: str, scenario_tag: str | None,
        commander_key: str | None,
    ) -> dict | None:
        """JSON 修复一次（func.json_repair.v1）。成功返回合法 dict，失败返回 None。"""
        repair_params = self.registry.model_params("func.json_repair.v1")
        repair_prompt = self.registry.render(
            "func.json_repair.v1",
            {
                "schema_name": schema_name,
                "validation_errors": "\n".join(errors[:8]),
                "raw_output": raw_output[:4000],
            },
        )
        try:
            result = await self._complete_once(
                provider, model if self.mode == "real" else "mock",
                "func.json_repair.v1", repair_prompt, repair_params,
                scenario_tag, commander_key,
            )
        except (ProviderError, asyncio.TimeoutError):
            return None
        data, repair_errors = parse_and_validate(schema_name, result.get("text", ""))
        if data is not None and not repair_errors:
            return data
        return None

    # ------------------------------------------------------------------ #
    async def call(
        self,
        prompt_key: str,
        rendered_prompt: str,
        schema_name: str,
        scenario_tag: str | None = None,
        commander_key: str | None = None,
        context: dict | None = None,
    ) -> dict:
        """执行一次带完整降级链的 LLM 调用。

        返回 {"output": dict（已过 schema）, "meta": {...}}，meta 供上层写 llm_call_logs。
        """
        params = self.registry.model_params(prompt_key)
        allow_repair = bool(params.get("repair", False))
        retry = int(params.get("retry", 0))
        started = time.perf_counter()
        tokens_in = 0
        tokens_out = 0
        attempts_log: list[str] = []

        def _meta(model: str, fallback: bool, repair_used: bool = False) -> dict:
            return {
                "model": model,
                "tokens_in": tokens_in,
                "tokens_out": tokens_out,
                "latency_ms": int((time.perf_counter() - started) * 1000),
                "fallback": fallback,
                "repair_used": repair_used,
                "attempts": list(attempts_log),
                "prompt_key": prompt_key,
                "prompt_hash": self.registry.sha256(prompt_key),
            }

        for provider, model in self._attempt_chain(params):
            result = None
            for attempt in range(1 + max(0, retry)):
                try:
                    result = await self._complete_once(
                        provider, model, prompt_key, rendered_prompt,
                        params, scenario_tag, commander_key,
                    )
                    break
                except (ProviderError, asyncio.TimeoutError) as exc:
                    attempts_log.append(model + "#" + str(attempt) + ":" + type(exc).__name__)
                    if attempt < retry and self.retry_interval > 0:
                        await asyncio.sleep(self.retry_interval)
            if result is None:
                continue  # 该 provider 耗尽重试 → 互备
            tokens_in += int(result.get("tokens_in", 0))
            tokens_out += int(result.get("tokens_out", 0))
            raw_text = result.get("text", "")
            data, errors = parse_and_validate(schema_name, raw_text)
            if data is not None and not errors:
                return {"output": data, "meta": _meta(result.get("model", model), False)}
            attempts_log.append(model + ":SCHEMA_FAIL")
            if allow_repair:
                repaired = await self._try_repair(
                    provider, model, schema_name, errors, raw_text,
                    scenario_tag, commander_key,
                )
                if repaired is not None:
                    return {"output": repaired, "meta": _meta(result.get("model", model), False, True)}
                attempts_log.append(model + ":REPAIR_FAIL")

        # 全链失败 → 固定 fallback 模板（非 LLM）
        output = build_fallback(
            prompt_key, schema_name, commander_key, context, self._fallback_data
        )
        errors = validate(schema_name, output)
        if errors:  # fallback 自身必须合法——此处失败属数据文件损坏，直接抛
            raise RuntimeError("fallback 模板不合法 " + prompt_key + ": " + json.dumps(errors[:3], ensure_ascii=False))
        meta = _meta("fallback", True)
        if schema_name == "player_intent.v1":
            meta["fallback_text"] = self._fallback_data["parser_fallback_text"]
        return {"output": output, "meta": meta}
