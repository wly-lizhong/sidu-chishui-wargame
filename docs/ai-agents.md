# 《四渡赤水：统帅席》AI 智能体规划 v1

## 1. 总原则

LLM 负责人物智能、语言表达、建议、争论和命令意图。规则引擎负责真实世界状态。

禁止 LLM 直接修改兵力、位置、伤亡、士气、胜负。所有 LLM 输出必须先进入结构化 JSON，经 schema 校验和规则引擎裁判后才能影响战局。

## 2. 模块清单

- `ModelRouter`：DeepSeek/千问路由、重试、降级、成本统计。
- `AgentRuntime`：统一调度将领 agent、会议 agent、下级 agent。
- `PromptRegistry`：管理 system prompt、人物卡、战役阶段 prompt。
- `CommandParser`：解析玩家自然语言、电报、地图点击、按钮命令。
- `OrderEngine`：把 LLM 输出转为规则引擎可执行命令。
- `DebateRoom`：军委会议、多将领争论、投票、建议汇总。
- `MemoryService`：长期记忆，默认关闭。
- `SafetyGateway`：输入输出审核、改写、拦截、回退史实电文。
- `CacheStore`：人格回复、史实问答、同状态建议缓存。
- `AuditLog`：全链路日志、成本、prompt hash、回放追踪。

## 3. Agent 层级

第一版做到三级：

- 统帅席玩家：上帝视角，不看真实敌军，只看情报推测。
- 军委/参谋层 agent：刘伯承、朱德、周恩来等。公开版领袖实时 LLM 默认关闭，研究模式确认后开启。
- 军团长 agent：林彪、彭德怀、董振堂、罗炳辉等。
- 师长/团长 agent：红二师、干部团、关键团级单位。
- 士兵/小队：不用 LLM，用规则 AI 表现士气、疲劳、火力、阵地压力。
- 敌方：郭勋祺、潘文华、刘湘、薛岳等参与敌方决策模拟，不开放玩家扮演。

## 4. Persona Schema

每个人物卡使用固定结构，便于批量制作和测试。

```json
{
  "commander_id": "peng_dehuai",
  "name": "彭德怀",
  "side": "red_army",
  "rank_role": "红三军团军团长",
  "authority_level": 80,
  "historical_period": "1935-01 土城战役",
  "personality": ["刚烈", "直言", "爱兵", "敢啃硬仗"],
  "strategic_bias": ["正面突击", "重视士气", "反感无谓伤亡"],
  "speech_style": "半白话、电报感、短句、有压迫感",
  "red_lines": ["不戏说", "不现代政治表态", "不编造史实原话"],
  "known_facts": ["土城主攻青杠坡", "红三军团参战"],
  "agent_tools": ["analyze_order", "propose_plan", "dispatch_suborders", "request_meeting"]
}
```

Prompt 必须包含：人物身份、当前日期、战役阶段、已知情报、未知情报、上级命令、部队状态、允许输出字段、禁止事项。

非史实原话必须标注为“剧情化回电”。

## 5. LLM 调用时机

只在关键节点调用模型：

- 玩家提交自然语言军令时。
- 新情报到达时。
- 回合结算前，各军团长提出执行方案。
- 命令明显危险时，触发劝阻/异议。
- 玩家召开军委会议时。
- 战斗关键节点：投入干部团、撤退、红二师回援、是否西渡。
- 局末复盘生成时。
- 玩家自由聊天时，但必须经过范围判定。

普通行军、战损、士气变化全部由规则引擎结算。

## 6. JSON Schema 输出

> **【过时声明】** 本节结构已由 agent-prompts-v1.md §7 的成品 schema 取代（intent/action/priority 枚举以 conventions §6 全大写为准；PlayerIntent 以 func.command_parser.v1 输出为准）。本节仅保留为设计思路记录，施工以 agent-prompts-v1.md 为准。

所有 agent 输出统一为结构化 JSON，失败则重试一次，再降级。

```json
{
  "intent": "accept|advise|object|delay|request_meeting|dispatch",
  "summary": "一句话意图",
  "dialogue": "半白话电报文本",
  "orders": [
    {
      "target_unit": "red_3_corps",
      "action": "march|attack|defend|recon|withdraw|prepare_crossing|reserve",
      "location": "qinggangpo",
      "priority": "low|normal|high|urgent"
    }
  ],
  "risk": ["伤亡可能扩大", "敌情可信度不足"],
  "confidence": 0.72,
  "historical_note": "剧情化回电，非史实原话"
}
```

## 7. 命令解析

> **【过时声明】** 本节结构已由 agent-prompts-v1.md §7 的成品 schema 取代（intent/action/priority 枚举以 conventions §6 全大写为准；PlayerIntent 以 func.command_parser.v1 输出为准）。本节仅保留为设计思路记录，施工以 agent-prompts-v1.md 为准。

玩家输入来源三合一：自然语言、电报面板、地图操作。

`CommandParser` 先生成 `PlayerIntent`：

```json
{
  "raw_text": "命令彭德怀继续压住青杠坡，干部团准备投入",
  "map_refs": ["qinggangpo", "cadre_regiment"],
  "intent": "attack_with_reserve",
  "constraints": ["avoid_high_casualties"],
  "urgency": "high"
}
```

随后交给相关将领评估。若命令超出职权、地点不存在、情报不足、代价过高，agent 先回电提醒；公开版默认“提醒后仍执行”，除非触发安全红线或剧情失败阈值。

## 8. 军委会议机制

军委会议是核心玩法之一。

流程：

1. 玩家发起会议，选择议题：强攻、撤退、西渡、调兵。
2. 系统锁定当前战局快照。
3. 参谋层给出事实摘要。
4. 各将领并行输出立场 JSON。
5. `DebateRoom` 汇总冲突点、风险、推荐方案。
6. 玩家拍板。
7. 决议生成正式电文，进入 `OrderEngine`。

会议不追求所有 agent 同意，要制造真实分歧：林彪偏谨慎，彭德怀偏硬打，刘伯承强调敌情和地形，朱德强调士气和大局。

## 9. 记忆系统

长期记忆默认关闭。开启后分三层：

- `session_memory`：本局内有效，记录玩家命令、将领态度变化。
- `commander_memory`：某将领对玩家风格的印象，如“多次强攻”“善于止损”。
- `player_profile`：跨局偏好，用于复盘和推荐难度。

记忆入库前必须摘要化，不存完整长对话。研究模式与公开模式分开存。

## 10. 成本控制与缓存

策略：

- 入门模式优先 DeepSeek Flash 类便宜模型。
- 军委会议、局末复盘、研究模式可走千问高阶模型。
- 同一战局状态 hash + 同一人物 + 同一议题命中缓存。
- 每回合设置 LLM budget，超过后改用规则建议。
- 每日免费局数，高级复盘、长期记忆、研究模式可消耗额度。

缓存 key：

```text
scenario_id + turn_id + state_hash + commander_id + prompt_version + model_id
```

## 11. 内容安全

`SafetyGateway` 双向审核：

输入越界：现代政治、侮辱领袖、反共反党、色情暴力戏谑、与战役无关私人问题。  
输出越界：编造史实原话、丑化历史人物、现代政治表态、突破研究模式限制。

处理级别：

- L1：提醒玩家回到战役语境。
- L2：改写为合规问法。
- L3：回退史实电文/旁白。
- L4：严重恶意触发“解除指挥权”，本局进入复盘。

## 12. 失败降级

- 模型超时：返回规则引擎建议。
- JSON 不合法：自动修复一次，失败回退固定模板。
- 安全不通过：替换为史实电文。
- 模型不可用：DeepSeek 与千问互备。
- 会议失败：只保留参谋部摘要和 3 个按钮方案。
- 记忆服务失败：继续游戏，不阻断主流程。

## 13. 测试集

必须建立自动测试：

- 人物一致性：同一战局下不同将领给出不同风格建议。
- JSON 合规率：目标大于 97%。
- 安全红队：越界聊天、诱导现代政治、侮辱人物。
- 史实边界：非史实台词必须标注“剧情化”。
- 成本回归：一局平均 token 和费用不超预算。
- 缓存命中：相同状态不重复烧模型。
- 降级演练：断 DeepSeek、断千问、JSON 错误、超时。
- 回放确定性：同一规则输入能复现同一战斗结果。

## 14. 审计日志

`llm_call_logs` 记录：用户 ID、战局 ID、agent ID、prompt_version、model、输入摘要、输出 JSON、token、费用、延迟、安全动作、schema 错误、state_hash。

敏感原文做脱敏存储。所有最终命令进入 `game_events` 表，保证战局可回放、可追责、可复盘。
