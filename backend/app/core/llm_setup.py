# -*- coding: utf-8 -*-
"""LLM 装配层（配置层）：settings → providers → ModelRouter → LLMRuntime。

LLM 层纪律（providers/runtime 模块注释）：providers/router/runtime 结构性不读 env，
base_url/api_key 一律由本模块（配置层）注入——**全仓只有这里允许把 settings 翻译成
LLM runtime**。挂载点：
- API 进程：app.main.create_app() 调 configure_llm_from_settings()（一次）；
- Celery 真 worker：app.workers.celery_app 的 worker_process_init signal
  （eager 模式下任务内联在 API 进程执行，已被 create_app 覆盖）。

档位：
- mock 档（LLM_MODE!=real）：LLMRuntime() 缺省 mock，行为与 M1 完全一致（零变化）。
- real 档：deepseek/qwen 各自 key 非空才装配，允许单 provider 档（另一家族由
  ModelAliasProvider 补位——把缺席家族的模型档位映射到可用 provider 的等档模型，
  ModelRouter 的 模型前缀→provider 路由零改动）；两把 key 都空 → 启动即抛（fail fast）。
"""
from __future__ import annotations

from app.core.config import Settings, get_settings
from app.services.llm import runtime as llm_runtime
from app.services.llm.providers import OpenAICompatProvider, Provider
from app.services.llm.registry import PromptRegistry
from app.services.llm.router import ModelRouter

__all__ = [
    "ModelAliasProvider",
    "alias_fill",
    "build_llm_runtime",
    "build_providers",
    "configure_llm_from_settings",
]

#: 单 provider 档的等档模型映射（tier 语义：会议/复盘档 ↔ qwen-plus、轻量档 ↔ qwen-turbo）
ALIAS_TO_QWEN = {"deepseek-chat": "qwen-plus"}
ALIAS_TO_DEEPSEEK = {"qwen-plus": "deepseek-chat", "qwen-turbo": "deepseek-chat"}


class ModelAliasProvider:
    """把缺席 provider 家族的模型名映射到可用 provider 的等档模型后转发。

    ModelRouter 按模型名前缀选 provider（deepseek-* → providers["deepseek"]），
    单 provider 档下把缺席家族的槽位填成本类实例，deepseek-chat 档位的调用
    即可落到可用 provider（模型名换成等档），router 自身零改动。
    """

    def __init__(self, inner: Provider, model_map: dict[str, str]) -> None:
        self.name = inner.name
        self._inner = inner
        self._model_map = dict(model_map)

    async def complete(self, request: dict) -> dict:
        req = dict(request)
        req["model"] = self._model_map.get(req["model"], req["model"])
        return await self._inner.complete(req)


def alias_fill(providers: dict[str, Provider]) -> dict[str, Provider]:
    """单 provider 档补位：缺席家族 → ModelAliasProvider(可用 provider)。原地返回。"""
    if "deepseek" in providers and "qwen" not in providers:
        providers["qwen"] = ModelAliasProvider(providers["deepseek"], ALIAS_TO_DEEPSEEK)
    elif "qwen" in providers and "deepseek" not in providers:
        providers["deepseek"] = ModelAliasProvider(providers["qwen"], ALIAS_TO_QWEN)
    return providers


def build_providers(settings: Settings, only: str | None = None) -> dict[str, Provider]:
    """real 档 providers 装配。only=deepseek|qwen 可强制单 provider 档（冒烟用）。

    只装配 key 非空的 provider；两者都缺 → RuntimeError（fail fast，宁可启动失败
    也不让 real 档静默跑成全 fallback）。
    """
    providers: dict[str, Provider] = {}
    if settings.deepseek_api_key and only in (None, "deepseek"):
        providers["deepseek"] = OpenAICompatProvider(
            settings.deepseek_base_url, settings.deepseek_api_key, name="deepseek"
        )
    if settings.qwen_api_key and only in (None, "qwen"):
        providers["qwen"] = OpenAICompatProvider(
            settings.qwen_base_url, settings.qwen_api_key, name="qwen"
        )
    if not providers:
        raise RuntimeError(
            "LLM_MODE=real 但 DEEPSEEK_API_KEY / QWEN_API_KEY 均为空——"
            "请在 .env 配置至少一把 key，或改回 LLM_MODE=mock（fail fast）"
        )
    return alias_fill(providers)


def build_llm_runtime(settings: Settings) -> llm_runtime.LLMRuntime:
    """settings → LLMRuntime。mock 档原样（缺省构造，行为与 M1 零变化）。"""
    mode = (settings.llm_mode or "mock").strip().lower()
    if mode != "real":
        return llm_runtime.LLMRuntime()
    registry = PromptRegistry()
    router = ModelRouter(registry, mode="real", providers=build_providers(settings))
    return llm_runtime.LLMRuntime(registry=registry, router=router)


def configure_llm_from_settings(settings: Settings | None = None) -> llm_runtime.LLMRuntime:
    """按 settings 装配并注入模块级缺省 runtime；返回装配好的 runtime。"""
    if settings is None:
        settings = get_settings()
    rt = build_llm_runtime(settings)
    llm_runtime.configure(rt)
    return rt
