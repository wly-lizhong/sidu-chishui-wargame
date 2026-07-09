# -*- coding: utf-8 -*-
"""Provider 协议 + MockProvider + OpenAICompatProvider。

- Provider 协议：async complete(request: dict) -> dict。
  request：{"prompt_key", "model", "prompt", "params", "scenario_tag", "commander_key"}
  返回：{"text": str, "tokens_in": int, "tokens_out": int, "model": str}
- MockProvider：按 <prompt_key>::<scenario_tag> 返回 agent-prompts §9 的 13 条样本，
  同一输入稳定返回；模板 agent 返回其 §8.2 fallback，研究模式返回 §10.1 research
  fallback（agent-prompts §9 mock 模式约定）。
- OpenAICompatProvider：openai>=1.55 AsyncOpenAI；base_url/api_key 从参数注入，
  本层不读环境变量。
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Protocol

logger = logging.getLogger(__name__)

_PROMPTSDATA_DIR = Path(__file__).resolve().parents[2] / "promptsdata"

__all__ = [
    "MockProvider",
    "OpenAICompatProvider",
    "Provider",
    "ProviderError",
    "load_fallback_data",
    "load_mock_responses",
]


class ProviderError(RuntimeError):
    """provider 调用失败（网络/超时/无样本）。"""


class Provider(Protocol):
    """LLM provider 协议：输入 dict，输出 dict。"""

    name: str

    async def complete(self, request: dict) -> dict:  # pragma: no cover - protocol
        ...


def load_mock_responses() -> dict:
    with open(_PROMPTSDATA_DIR / "mock_responses.json", encoding="utf-8") as fh:
        data = json.load(fh)
    data.pop("_comment", None)
    return data


def load_fallback_data() -> dict:
    with open(_PROMPTSDATA_DIR / "fallback_telegrams.json", encoding="utf-8") as fh:
        data = json.load(fh)
    data.pop("_comment", None)
    return data


def _estimate_tokens(text: str) -> int:
    """1 汉字≈0.7 token 的粗折算（§10.2），mock 计量用。"""
    return max(1, int(len(text) * 0.7))


class MockProvider:
    """mock 模式 provider（LLM_MODE=mock / LLM_MOCK=1）。

    查找顺序（确定性）：
      1. <prompt_key>::<scenario_tag>
      2. <prompt_key>::assault_qinggangpo（§9 默认场景）
      3. <prompt_key>::sample
      4. 按字典序第一个 <prompt_key>:: 前缀样本
    template.* → §8.2 fallback 电文；research.* → §10.1 research fallback。
    """

    name = "mock"

    def __init__(self, mock_responses: dict | None = None, fallback_data: dict | None = None) -> None:
        self._responses = mock_responses if mock_responses is not None else load_mock_responses()
        self._fallbacks = fallback_data if fallback_data is not None else load_fallback_data()

    def _lookup(self, prompt_key: str, scenario_tag: str | None) -> dict | None:
        candidates = []
        if scenario_tag:
            candidates.append(prompt_key + "::" + scenario_tag)
        candidates.append(prompt_key + "::assault_qinggangpo")
        candidates.append(prompt_key + "::sample")
        for key in candidates:
            if key in self._responses:
                return self._responses[key]
        prefix = prompt_key + "::"
        for key in sorted(self._responses):
            if key.startswith(prefix):
                return self._responses[key]
        return None

    async def complete(self, request: dict) -> dict:
        prompt_key = request["prompt_key"]
        payload: dict | None
        if prompt_key.startswith("template."):
            fallback_key = prompt_key.replace(".system.", ".fallback.")
            entry = self._fallbacks["behavior"].get(fallback_key)
            payload = entry["first"] if entry else None
        elif prompt_key.startswith("research."):
            payload = self._fallbacks["research_fallback"]
        else:
            payload = self._lookup(prompt_key, request.get("scenario_tag"))
        if payload is None:
            raise ProviderError("mock 样本缺失: " + prompt_key)
        text = json.dumps(payload, ensure_ascii=False)
        return {
            "text": text,
            "tokens_in": _estimate_tokens(request.get("prompt", "")),
            "tokens_out": _estimate_tokens(text),
            "model": "mock",
        }


class OpenAICompatProvider:
    """OpenAI 兼容端点 provider（DeepSeek / 千问 DashScope 均走此类）。

    base_url / api_key 由上层（配置层）注入；本层结构性不读 env。
    统一附加参数（§10.1）：response_format=json_object，top_p=0.9。
    """

    name = "openai_compat"

    def __init__(
        self,
        base_url: str,
        api_key: str,
        name: str = "openai_compat",
        max_retries: int | None = None,
    ) -> None:
        from openai import AsyncOpenAI  # openai>=1.55

        self.name = name
        kwargs: dict = {}
        if max_retries is not None:  # 缺省沿用 SDK 默认（2）；冒烟脚本传 0 提速
            kwargs["max_retries"] = max_retries
        self._client = AsyncOpenAI(base_url=base_url, api_key=api_key, **kwargs)

    async def complete(self, request: dict) -> dict:
        params = request.get("params") or {}
        try:
            resp = await self._client.chat.completions.create(
                model=request["model"],
                messages=[
                    {"role": "system", "content": request["prompt"]},
                    {"role": "user", "content": "请严格按输出契约，只输出一个合法 JSON 对象。"},
                ],
                temperature=params.get("temperature", 0.7),
                max_tokens=params.get("max_tokens", 600),
                top_p=0.9,
                response_format={"type": "json_object"},
                timeout=params.get("timeout", 30),
            )
        except Exception as exc:  # SDK 异常统一包为 ProviderError，上层走降级链
            # 排错纪律（全局 CLAUDE.md）：三方 API 失败必须打 response body，
            # 否则只剩 "400 Bad Request for url ..." 这种没有内容的字符串无法定位。
            body = ""
            try:
                response = getattr(exc, "response", None)
                if response is not None:
                    body = str(getattr(response, "text", "") or "")[:500]
                if not body and getattr(exc, "body", None) is not None:
                    body = str(exc.body)[:500]
            except Exception:  # noqa: BLE001 —— body 提取失败不影响主异常链
                body = "(response body 提取失败)"
            logger.error(
                "%s LLM 调用失败 model=%s %s: %s | response body: %s",
                self.name, request.get("model"), type(exc).__name__,
                str(exc)[:200], body or "(空)",
            )
            raise ProviderError(self.name + " 调用失败: " + type(exc).__name__ + ": " + str(exc)[:200]) from exc
        text = (resp.choices[0].message.content or "") if resp.choices else ""
        usage = getattr(resp, "usage", None)
        return {
            "text": text,
            "tokens_in": getattr(usage, "prompt_tokens", 0) or 0,
            "tokens_out": getattr(usage, "completion_tokens", 0) or 0,
            "model": getattr(resp, "model", None) or request["model"],
        }
