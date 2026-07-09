# -*- coding: utf-8 -*-
"""真 LLM 通路九段冒烟（B2）：无 key 自动降 mock/SKIP，结构照跑；有 key 打真模型。

用法：
    .venv/Scripts/python.exe scripts/llm_smoke.py                 # 全部可跑 stage
    .venv/Scripts/python.exe scripts/llm_smoke.py --stages s7     # 只跑 s7（逗号/空格分隔均可）
    .venv/Scripts/python.exe scripts/llm_smoke.py --primary qwen  # 强制单 provider 档（只用 QWEN key）
    .venv/Scripts/python.exe scripts/llm_smoke.py --http          # 附加 s9 全栈档（需 uvicorn:8000 + PG:5433）

stage 一览（自动按可用 key 适配；无 key 时 s1-s5 落 mock 档做结构验证）：
  s1 将领回电（fallback==False / tokens>0 / latency / historical_note 逐字）
  s2 敌军旁白（guo_xunqi → audience=narration，不入玩家电报流）
  s3 会议汇总（council_summary.v1 + COUNCIL_NOTE 逐字）
  s4 复盘生成（review_report.v1 + REVIEW_NOTE 逐字 + divergences≥3）
  s5 命令解析（player_intent.v1）
  s6 坏 key 互备（双 key：断言切换到第二 provider；单 key：断言落模板 fallback；无 key SKIP）
  s7 全死降级（base_url=127.0.0.1:9 → fallback==True 且 dialogue==fallback_telegrams 首条；永远可跑）
  s8 截断 JSON → func.json_repair.v1 修复链（本地 CorruptingProvider；永远可跑）
  s9 --http 全栈（D 驱动器开局下令 → 非 fallback COMMANDER_REPLY → 直连 DB 验 llm_call_logs）
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
import uuid

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from scripts.e2e_rounds import Check, D  # noqa: E402

from app.core.config import Settings, get_settings  # noqa: E402
from app.core.llm_setup import alias_fill  # noqa: E402
from app.services.llm.providers import (  # noqa: E402
    OpenAICompatProvider,
    load_fallback_data,
    load_mock_responses,
)
from app.services.llm.registry import PromptRegistry  # noqa: E402
from app.services.llm.router import ModelRouter  # noqa: E402
from app.services.llm.runtime import (  # noqa: E402
    COUNCIL_NOTE,
    REVIEW_NOTE,
    TELEGRAM_NOTE,
    LLMRuntime,
)

#: 场景 S1（agent-prompts §11）：强攻青杠坡（mock 档有同名样本，真模型走同一 prompt）
S1_CONTEXT = {
    "scenario_tag": "assault_qinggangpo",
    "turn": 6,
    "player_order": "不惜代价强攻青杠坡，拿下永安寺",
    "turn_context": "青杠坡战况胶着，敌援持续到达，我伤亡与弹耗上升。",
    "known_intel": '[{"intel_id":"intel_t3_radio","source":"RADIO_INTERCEPT",'
                   '"content":"追敌约四个团","confidence":0.55,"verified":false}]',
    "command_scope": '["red_3_corps"]',
    "unit_state": "（战力摘要：正面部队疲劳上升，弹药偏紧）",
    "recent_events": "（青杠坡两次攻击未果，敌增援出现）",
    "capacity_state": "本回合电报容量 3/5",
}


class Env:
    """stage 共享环境：settings + 可用 key + 被测 runtime。"""

    def __init__(self, args) -> None:
        self.args = args
        self.settings: Settings = get_settings()
        self.keys = self._pick_keys(self.settings, args.primary)
        self.real = bool(self.keys)
        self.runtime = self._build_runtime()

    @staticmethod
    def _pick_keys(settings: Settings, primary: str) -> dict[str, str]:
        keys: dict[str, str] = {}
        if settings.deepseek_api_key:
            keys["deepseek"] = settings.deepseek_api_key
        if settings.qwen_api_key:
            keys["qwen"] = settings.qwen_api_key
        if primary == "mock":
            return {}
        if primary in ("deepseek", "qwen"):
            return {primary: keys[primary]} if primary in keys else {}
        return keys

    def make_provider(self, family: str, api_key: str) -> OpenAICompatProvider:
        base_url = (
            self.settings.deepseek_base_url if family == "deepseek"
            else self.settings.qwen_base_url
        )
        return OpenAICompatProvider(base_url, api_key, name=family)

    def _build_runtime(self) -> LLMRuntime:
        registry = PromptRegistry()
        if not self.keys:
            router = ModelRouter(registry, mode="mock", retry_interval=0)
            return LLMRuntime(registry=registry, router=router)
        providers = {fam: self.make_provider(fam, key) for fam, key in self.keys.items()}
        router = ModelRouter(
            registry, mode="real", providers=alias_fill(providers), retry_interval=0
        )
        return LLMRuntime(registry=registry, router=router)

    def tag(self) -> str:
        return "real:" + "+".join(sorted(self.keys)) if self.keys else "mock"


def _fallback_first_dialogue(commander_key: str = "peng_dehuai") -> str:
    data = load_fallback_data()
    return data["behavior"][f"persona.{commander_key}.fallback.v1"]["first"]["dialogue"]


def _meta_note(meta: dict) -> str:
    return (f"model={meta.get('model')} tokens={meta.get('tokens_in')}/"
            f"{meta.get('tokens_out')} latency={meta.get('latency_ms')}ms "
            f"attempts={meta.get('attempts')}")


# ---------------------------------------------------------------- s1-s5：主链路
async def s1(env: Env) -> Check:
    """将领回电：fallback==False、tokens>0、latency、historical_note 逐字。"""
    ck = Check()
    result = await env.runtime.run_commander("peng_dehuai", dict(S1_CONTEXT), mode="public")
    meta = result["meta"]
    ck.ok(meta["fallback"] is False, "fallback == False", _meta_note(meta))
    ck.ok(meta["tokens_in"] > 0 and meta["tokens_out"] > 0, "tokens > 0", _meta_note(meta))
    if env.real:
        ck.ok(meta["latency_ms"] > 0, "latency_ms > 0", str(meta["latency_ms"]))
    else:
        ck.ok(meta["latency_ms"] >= 0, "latency_ms >= 0（mock 档不强求 >0）")
    ck.ok(result["output"]["historical_note"] == TELEGRAM_NOTE,
          "historical_note 逐字 == 三 const 之一", result["output"].get("historical_note", ""))
    ck.ok(result["audience"] == "commander", "audience == commander")
    ck.note(f"[{env.tag()}] {_meta_note(meta)}")
    return ck


async def s2(env: Env) -> Check:
    """敌军旁白：guo_xunqi → audience=narration（不入玩家电报流的工程元数据）。"""
    ck = Check()
    result = await env.runtime.run_commander(
        "guo_xunqi",
        {"scenario_tag": "assault_qinggangpo", "turn": 5,
         "player_order": "（红军动向：青杠坡方向战斗持续）",
         "command_scope": '["guo_xunqi_group"]'},
        mode="public",
    )
    ck.ok(result["audience"] == "narration", "audience == narration", result["audience"])
    ck.ok(result["meta"]["fallback"] is False, "fallback == False",
          _meta_note(result["meta"]))
    ck.ok(result["output"]["historical_note"] == TELEGRAM_NOTE, "historical_note 逐字")
    ck.note(f"[{env.tag()}] {_meta_note(result['meta'])}")
    return ck


async def s3(env: Env) -> Check:
    """会议汇总：council_summary.v1 + COUNCIL_NOTE 逐字 + options 非空。"""
    ck = Check()
    statements = [
        {"commander_key": "peng_dehuai", "intent": "OBJECT",
         "stance": "强攻减员太重，主张西渡", "dialogue": "再攻下去部队要打空，建议乘夜西渡脱离。"},
        {"commander_key": "lin_biao", "intent": "ADVISE",
         "stance": "以机动摆脱当面之敌", "dialogue": "敌援已到，正面不可再攻，宜以机动求生。"},
    ]
    result = await env.runtime.run_council(
        statements,
        {"council_topic": "CROSS_WEST", "game_state_brief": "青杠坡胶着，敌援将至，容量 3/10"},
    )
    ck.ok(result["output"]["historical_note"] == COUNCIL_NOTE, "COUNCIL_NOTE 逐字")
    ck.ok(bool(result["output"].get("options")), "synthesis 有 options")
    ck.ok(result["meta"]["fallback"] is False, "fallback == False", _meta_note(result["meta"]))
    ck.note(f"[{env.tag()}] options={len(result['output'].get('options') or [])} "
            f"{_meta_note(result['meta'])}")
    return ck


async def s4(env: Env) -> Check:
    """复盘生成：review_report.v1 + REVIEW_NOTE 逐字 + divergences>=3。"""
    ck = Check()
    result = await env.runtime.generate_review({
        "ending_type": "HISTORICAL",
        "battle_summary": "回合 8 终局，一渡赤水完成战略脱离。",
        "historical_anchors": '["1935-01-28 夜放弃北渡", "1935-01-29 一渡赤水"]',
        "score_inputs": {"survival_score": 82, "casualty_score": 61, "timing_score": 74,
                          "intel_handling_score": 55, "command_quality_score": 70,
                          "historical_insight_score": 66},
        "total_score": 70.3,
    })
    out = result["output"]
    ck.ok(out["historical_note"] == REVIEW_NOTE, "REVIEW_NOTE 逐字")
    ck.ok(len(out.get("divergences") or []) >= 3, "divergences >= 3",
          str(len(out.get("divergences") or [])))
    ck.ok(result["meta"]["fallback"] is False, "fallback == False", _meta_note(result["meta"]))
    ck.note(f"[{env.tag()}] title={out.get('battle_title')} {_meta_note(result['meta'])}")
    return ck


async def s5(env: Env) -> Check:
    """命令解析：player_intent.v1（三合一输入 → 结构化意图）。"""
    ck = Check()
    result = await env.runtime.parse_player_order(
        "命令红三军团在青杠坡设防，红五军团掩护侧翼",
        {"scenario_tag": "assault_qinggangpo",
         "game_state_brief": "回合3 assess_pursuers",
         "capacity_state": "本回合电报容量 5/5"},
    )
    out = result["output"]
    ck.ok(result["meta"]["fallback"] is False, "fallback == False", _meta_note(result["meta"]))
    ck.ok("meta_intent" in out and "orders" in out, "player_intent.v1 结构字段就位")
    ck.note(f"[{env.tag()}] meta_intent={out.get('meta_intent')} "
            f"orders={len(out.get('orders') or [])} {_meta_note(result['meta'])}")
    return ck


# ---------------------------------------------------------------- s6-s8：降级链
async def s6(env: Env):
    """坏 key：双 key 断言互备切换；单 key 断言落模板 fallback；无 key SKIP。"""
    if not env.keys:
        return ("SKIP", "无任何真 key：互备切换/坏 key 降级无从验证（离线降级见 s7）")
    ck = Check()
    registry = PromptRegistry()
    if len(env.keys) >= 2:
        # 主 provider（deepseek 档位）坏 key，qwen 真 key 做互备
        providers = {
            "deepseek": env.make_provider("deepseek", "sk-invalid-smoke-key"),
            "qwen": env.make_provider("qwen", env.keys["qwen"]),
        }
        router = ModelRouter(registry, mode="real", providers=providers, retry_interval=0)
        rt = LLMRuntime(registry=registry, router=router)
        result = await rt.run_commander("peng_dehuai", dict(S1_CONTEXT), mode="public")
        meta = result["meta"]
        ck.ok(meta["fallback"] is False, "坏主 key → 互备 provider 接管（fallback False）",
              _meta_note(meta))
        ck.ok(str(meta["model"]).startswith("qwen"), "落到 qwen 互备档", str(meta["model"]))
        ck.note(f"[双 key 互备] {_meta_note(meta)}")
    else:
        # 单 provider 档：唯一 provider 坏 key → 全链失败 → 模板 fallback
        fam = next(iter(env.keys))
        providers = alias_fill({fam: env.make_provider(fam, "sk-invalid-smoke-key")})
        router = ModelRouter(registry, mode="real", providers=providers, retry_interval=0)
        rt = LLMRuntime(registry=registry, router=router)
        result = await rt.run_commander("peng_dehuai", dict(S1_CONTEXT), mode="public")
        meta = result["meta"]
        ck.ok(meta["fallback"] is True, "单 provider 坏 key → 模板 fallback", _meta_note(meta))
        ck.ok(result["output"]["dialogue"] == _fallback_first_dialogue(),
              "dialogue == fallback_telegrams 首条", result["output"]["dialogue"][:80])
        ck.note(f"[单 key={fam}] {_meta_note(meta)}")
    return ck


async def s7(env: Env) -> Check:
    """全死降级：providers 指向 127.0.0.1:9 → fallback==True 且 dialogue==模板首条。"""
    ck = Check()
    registry = PromptRegistry()
    providers = {
        "deepseek": OpenAICompatProvider("http://127.0.0.1:9", "sk-dead",
                                         name="deepseek", max_retries=0),
        "qwen": OpenAICompatProvider("http://127.0.0.1:9", "sk-dead",
                                     name="qwen", max_retries=0),
    }
    router = ModelRouter(registry, mode="real", providers=providers, retry_interval=0)
    rt = LLMRuntime(registry=registry, router=router)
    result = await rt.run_commander("peng_dehuai", dict(S1_CONTEXT), mode="public")
    meta = result["meta"]
    ck.ok(meta["fallback"] is True, "fallback == True", _meta_note(meta))
    ck.ok(meta["model"] == "fallback", "meta.model == fallback", str(meta["model"]))
    ck.ok(result["output"]["dialogue"] == _fallback_first_dialogue(),
          "dialogue == fallback_telegrams 首条（逐字）", result["output"]["dialogue"][:80])
    ck.ok(result["output"]["historical_note"] == TELEGRAM_NOTE, "historical_note 逐字")
    ck.ok(len(meta.get("attempts") or []) >= 2, "尝试链 ≥2（主/互备均失败）",
          str(meta.get("attempts")))
    ck.note(_meta_note(meta))
    return ck


class CorruptingProvider:
    """主调返回截断 JSON、修复调（func.json_repair.v1）返回合法 JSON 的本地 provider。"""

    name = "corrupting"

    def __init__(self) -> None:
        self._good = load_mock_responses()["persona.peng_dehuai.system.v1::assault_qinggangpo"]

    async def complete(self, request: dict) -> dict:
        good_text = json.dumps(self._good, ensure_ascii=False)
        if request["prompt_key"] == "func.json_repair.v1":
            text = good_text  # 修复调：产出合法 JSON
        else:
            text = good_text[: len(good_text) - 25]  # 截断 JSON → 解析失败
        return {"text": text, "tokens_in": 120, "tokens_out": 90, "model": request["model"]}


async def s8(env: Env) -> Check:
    """截断 JSON → SCHEMA_FAIL → func.json_repair.v1 修复成功（repair_used=True）。"""
    ck = Check()
    registry = PromptRegistry()
    cp = CorruptingProvider()
    router = ModelRouter(
        registry, mode="real", providers={"deepseek": cp, "qwen": cp}, retry_interval=0
    )
    rt = LLMRuntime(registry=registry, router=router)
    result = await rt.run_commander("peng_dehuai", dict(S1_CONTEXT), mode="public")
    meta = result["meta"]
    ck.ok(meta["repair_used"] is True, "repair_used == True（json_repair 链生效）",
          _meta_note(meta))
    ck.ok(meta["fallback"] is False, "fallback == False（修复成功不降模板）", _meta_note(meta))
    ck.ok(any(str(a).endswith(":SCHEMA_FAIL") for a in meta.get("attempts") or []),
          "attempts 含 SCHEMA_FAIL 记录", str(meta.get("attempts")))
    ck.ok(result["output"]["historical_note"] == TELEGRAM_NOTE, "historical_note 逐字")
    ck.note(_meta_note(meta))
    return ck


# ---------------------------------------------------------------- s9：--http 全栈档
async def s9(env: Env):
    """全栈：真实 HTTP 下令 → 非 fallback COMMANDER_REPLY → 直连 DB 验 llm_call_logs。"""
    if not env.args.http:
        return ("SKIP", "未指定 --http（需 uvicorn 127.0.0.1:8000 + PG 5433 全栈运行）")
    import httpx
    import sqlalchemy as sa

    from app.core.database import AsyncSessionLocal
    from app.models.logs import LlmCallLog

    ck = Check()
    async with httpx.AsyncClient(base_url="http://127.0.0.1:8000",
                                 timeout=120, trust_env=False) as client:
        d = await D.guest(client)
        await d.create()
        await d.advance()
        await d.advance(expected_status="BRIEFING")
        r = await d.order_btn([{"target_unit": "red_3_corps", "action": "DEFEND",
                                "location": "qinggangpo"}])
        ck.ok(r.status_code == 201, "BUTTON 下令 201", f"{r.status_code} {r.text[:200]}")
        replies = [t for t in await d.telegrams() if t["kind"] == "COMMANDER_REPLY"]
        ck.ok(bool(replies), "COMMANDER_REPLY 产出", str(len(replies)))
        fb = load_fallback_data()
        fallback_texts = set()
        for entry in fb["behavior"].values():
            fallback_texts.add(entry["first"]["dialogue"])
            fallback_texts.add(entry["second_dialogue"])
        ck.ok(any(t["body_md"] not in fallback_texts for t in replies),
              "存在非 fallback 的 COMMANDER_REPLY",
              (replies[0]["body_md"][:80] if replies else ""))

    async with AsyncSessionLocal() as db:
        rows = (
            await db.scalars(
                sa.select(LlmCallLog).where(LlmCallLog.session_id == uuid.UUID(d.sid))
            )
        ).all()
        if ck.ok(len(rows) >= 1, "llm_call_logs 有落库行", f"count={len(rows)}"):
            live = [row for row in rows if row.fallback_level == 0]
            ck.ok(bool(live), "存在非降级（fallback_level=0）调用行")
            for row in rows:
                label = f"log#{row.id}({row.task_name}/{row.provider})"
                ck.ok(row.prompt_tokens > 0 and row.completion_tokens > 0,
                      f"{label} tokens>0",
                      f"{row.prompt_tokens}/{row.completion_tokens}")
                ck.ok(row.latency_ms is not None and row.latency_ms >= 0,
                      f"{label} latency_ms 已记录", str(row.latency_ms))
                ck.ok(len(row.prompt_hash or "") == 64, f"{label} prompt_hash 64hex")
                ck.ok(row.cost_yuan is not None and row.cost_yuan >= 0,
                      f"{label} cost_yuan 已记录", str(row.cost_yuan))
            total = sum(row.cost_yuan for row in rows)
            ck.note(f"rows={len(rows)} providers={sorted({row.provider for row in rows})} "
                    f"cost_total={total}")
    return ck


STAGES = {
    "s1": ("将领回电", s1),
    "s2": ("敌军旁白", s2),
    "s3": ("会议汇总", s3),
    "s4": ("复盘生成", s4),
    "s5": ("命令解析", s5),
    "s6": ("坏key互备", s6),
    "s7": ("全死降级", s7),
    "s8": ("修复链", s8),
    "s9": ("HTTP全栈", s9),
}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="真 LLM 通路九段冒烟")
    parser.add_argument("--stages", nargs="*", default=None,
                        help="要跑的 stage（如 s1 s7 或 s1,s7）；缺省全部")
    parser.add_argument("--primary", choices=["auto", "deepseek", "qwen", "mock"],
                        default="auto", help="强制主 provider（单 provider 档/mock 档模拟）")
    parser.add_argument("--http", action="store_true",
                        help="附加 s9 全栈档（需 uvicorn:8000 + PG:5433 运行中）")
    args = parser.parse_args()
    if args.stages:
        wanted = []
        for token in args.stages:
            wanted.extend(x.strip().lower() for x in token.split(",") if x.strip())
        unknown = [x for x in wanted if x not in STAGES]
        if unknown:
            parser.error(f"未知 stage: {unknown}（可选 {sorted(STAGES)}）")
        args.stages = wanted
    else:
        args.stages = sorted(STAGES)
    return args


async def main() -> int:
    args = parse_args()
    env = Env(args)
    print(f"== llm_smoke 档位: {env.tag()} "
          f"(llm_mode={env.settings.llm_mode}, keys={sorted(env.keys) or '无'}) ==")
    failed: list[str] = []
    for name in args.stages:
        title, fn = STAGES[name]
        try:
            out = await fn(env)
        except Exception as exc:  # 驱动自身异常也算失败
            ck = Check()
            ck.failures.append(f"stage 异常 {type(exc).__name__}: {exc}")
            out = ck
        if isinstance(out, tuple) and out and out[0] == "SKIP":
            print(f"[{name.upper()} {title}] SKIP  ({out[1]})")
            continue
        state = "PASS" if not out.failures else "FAIL"
        notes = f"  ({'; '.join(out.notes)})" if out.notes else ""
        print(f"[{name.upper()} {title}] {state}{notes}")
        for f in out.failures:
            print(f"       ✗ {f}")
        if out.failures:
            failed.append(name)
    print(f"\n== 汇总: {len(args.stages) - len(failed)}/{len(args.stages)} stage 通过"
          + (f"，失败: {failed}" if failed else "，全绿 =="))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
