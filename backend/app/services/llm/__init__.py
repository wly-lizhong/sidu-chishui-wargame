"""LLM 服务层（llm-layer）。

铁律：
- 本层输入 dict 输出 dict，异步接口；禁止 import ORM/FastAPI。
- 规则引擎是唯一裁判，本层只产出 JSON 意图，不写任何战局状态。
- prompt 渲染只用 .replace()，禁止 str-format。
- 领袖（mao_zedong/zhou_enlai）公开版无实时 LLM 代码路径：请求即抛 LeaderRealtimeForbidden。
- 真实敌情不进本层（本层只见 IntelService 过滤后的可见情报）。
"""

from app.services.llm.registry import (
    LeaderRealtimeForbidden,
    PromptNotFound,
    PromptRegistry,
    PromptRenderError,
)
from app.services.llm.schemas import SchemaValidationError, validate

__all__ = [
    "LeaderRealtimeForbidden",
    "PromptNotFound",
    "PromptRegistry",
    "PromptRenderError",
    "SchemaValidationError",
    "validate",
]
