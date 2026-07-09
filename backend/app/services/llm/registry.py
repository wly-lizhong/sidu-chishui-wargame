# -*- coding: utf-8 -*-
"""PromptRegistry：prompt 成品加载、拼装、渲染（agent-prompts-v1 §1/§2）。

- 加载 app/promptsdata/prompts_seed.py 中的成品：base 骨架、9 个实时 persona、
  2 个 template、2 个 research、5 个功能 prompt。
- persona/template/research 的 system prompt 在加载时由 base 骨架替换
  {persona_block} 预拼装，并计算 sha256（写 llm_call_logs.prompt_hash 用）。
- 渲染纪律（§1.4）：模板含大量 JSON 示例大括号，禁止 str-format 渲染；
  一律循环 .replace("{key}", value)；渲染后断言无残留占位符。
- 领袖门闩：persona.mao_zedong.* / persona.zhou_enlai.* 的实时 prompt
  **不存在也不可请求**，请求即抛 LeaderRealtimeForbidden（结构性不可达）；
  research.* 存放在独立字典，必须显式 research=True 才可取到。
"""

from __future__ import annotations

import hashlib
import re

from app.promptsdata import prompts_seed

__all__ = [
    "LeaderRealtimeForbidden",
    "PromptNotFound",
    "PromptRenderError",
    "PromptRegistry",
    "sanitize_player_value",
]

#: 领袖 commander_key（公开模式无实时 LLM 代码路径，conventions §8.2）
LEADER_KEYS = ("mao_zedong", "zhou_enlai")

#: 渲染后残留占位符断言（比规格 §1.4 的 [a-z_]+ 更严：兼容 {role_1935} 这类带数字占位符）。
#: JSON 示例的 {"key": 因引号不会误报。
_PLACEHOLDER_RE = re.compile(r"\{[a-z][a-z0-9_]*\}")


class PromptNotFound(KeyError):
    """prompt_key 未注册。"""


class PromptRenderError(ValueError):
    """渲染失败：变量缺失 / 残留占位符。"""


class LeaderRealtimeForbidden(RuntimeError):
    """公开模式请求领袖（毛/周）实时 prompt——合规红线，结构性禁止。"""

    def __init__(self, prompt_key: str, detail: str = "") -> None:
        msg = (
            "公开模式下 mao_zedong/zhou_enlai 无实时 LLM 调用路径"
            "（conventions §8.2 / compliance §4）：" + prompt_key
        )
        if detail:
            msg = msg + "；" + detail
        super().__init__(msg)
        self.prompt_key = prompt_key


def sanitize_player_value(text: str) -> str:
    """玩家可控值填充前的注入防御（§1.4）：半角大括号替换为全角。"""
    return text.replace("{", "｛").replace("}", "｝")


def _is_leader_realtime_key(prompt_key: str) -> bool:
    for leader in LEADER_KEYS:
        if prompt_key.startswith("persona." + leader + ".") or prompt_key.startswith(
            "template." + leader + "."
        ):
            return True
    return False


class PromptRegistry:
    """内存 prompt 注册表。启动时全量加载，运行期只读。"""

    def __init__(self) -> None:
        base = prompts_seed.BASE_SKELETON
        self._prompts: dict[str, str] = {}
        self._research: dict[str, str] = {}
        self._hashes: dict[str, str] = {}
        self._params: dict[str, dict] = {
            key: dict(value) for key, value in prompts_seed.MODEL_PARAMS.items()
        }

        # persona / template：加载时替换 {persona_block} 预拼装
        for key, block in prompts_seed.PERSONA_BLOCKS.items():
            self._prompts[key] = base.replace("{persona_block}", block)
        for key, block in prompts_seed.TEMPLATE_BLOCKS.items():
            self._prompts[key] = base.replace("{persona_block}", block)

        # research：独立字典——公开路径查不到（结构性不可达），
        # 仅 get/render 显式传 research=True 时可达。
        for key, block in prompts_seed.RESEARCH_BLOCKS.items():
            self._research[key] = base.replace("{persona_block}", block)

        # 功能 prompt（无 persona_block）
        for key, body in prompts_seed.FUNC_PROMPTS.items():
            self._prompts[key] = body

        for key, body in self._prompts.items():
            self._hashes[key] = hashlib.sha256(body.encode("utf-8")).hexdigest()
        for key, body in self._research.items():
            self._hashes[key] = hashlib.sha256(body.encode("utf-8")).hexdigest()

    # ------------------------------------------------------------------ #
    # 取模板
    # ------------------------------------------------------------------ #
    def get(self, prompt_key: str, research: bool = False) -> str:
        """取 prompt 成品正文。

        - persona/template 下的领袖 key：一律 LeaderRealtimeForbidden（该 key 根本不入库）。
        - research.* key：必须显式 research=True，否则 LeaderRealtimeForbidden。
        """
        if _is_leader_realtime_key(prompt_key):
            raise LeaderRealtimeForbidden(
                prompt_key, "领袖公开版只有 scripted 文案库（app.services.llm.scripted）"
            )
        if prompt_key.startswith("research."):
            if not research:
                raise LeaderRealtimeForbidden(
                    prompt_key, "研究模式 prompt 需显式 research=True（经 compliance §6 确认流）"
                )
            if prompt_key not in self._research:
                raise PromptNotFound(prompt_key)
            return self._research[prompt_key]
        if prompt_key not in self._prompts:
            raise PromptNotFound(prompt_key)
        return self._prompts[prompt_key]

    def has(self, prompt_key: str, research: bool = False) -> bool:
        if _is_leader_realtime_key(prompt_key):
            return False
        if prompt_key.startswith("research."):
            return research and prompt_key in self._research
        return prompt_key in self._prompts

    def keys(self) -> list[str]:
        """公开可达 key 清单（不含 research.*）。"""
        return sorted(self._prompts)

    def sha256(self, prompt_key: str) -> str:
        if prompt_key not in self._hashes:
            raise PromptNotFound(prompt_key)
        return self._hashes[prompt_key]

    def model_params(self, prompt_key: str) -> dict:
        if prompt_key not in self._params:
            raise PromptNotFound(prompt_key)
        return dict(self._params[prompt_key])

    # ------------------------------------------------------------------ #
    # 渲染（§1.4：只用 .replace，禁 str-format）
    # ------------------------------------------------------------------ #
    def render(self, prompt_key: str, variables: dict, research: bool = False) -> str:
        template = self.get(prompt_key, research=research)
        return render_template(template, variables)


def render_template(template: str, variables: dict) -> str:
    """循环 .replace() 渲染；渲染后断言残留占位符为零。

    variables 值一律转为字符串（对象请调用方先 json.dumps(ensure_ascii=False)）。
    """
    out = template
    for key, value in variables.items():
        if not isinstance(value, str):
            value = str(value)
        out = out.replace("{" + key + "}", value)
    leftover = _PLACEHOLDER_RE.findall(out)
    if leftover:
        raise PromptRenderError("未填充占位符: " + repr(sorted(set(leftover))))
    return out
