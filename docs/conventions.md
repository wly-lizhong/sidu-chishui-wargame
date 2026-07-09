# 全局约定与唯一 ID 注册表（conventions v1）

> 本文件是《四渡赤水：统帅席》全部文档和代码的**唯一 ID 真理源**。
> data-model.md、api-contract.md、agent-prompts-v1.md、sandbox-visual-spec.md、seed 数据、前后端代码引用地点/单位/人物/回合/枚举时，必须与本文一字不差。
> 修改本文件 = 破坏性变更，需同步全部引用方。

## 1. 命名总则

- 所有业务 ID：`snake_case` 小写字符串（如 `red_3_corps`、`qinggangpo`）。
- 所有 PG 枚举值：**全大写**（SQLAlchemy SAEnum 默认存 `.name`，手写 SQL 与 autogenerate 混用时以大写对齐）。
- 表名：复数 `snake_case`；主键 `id`；外键 `<单数表名>_id`；时间戳 `created_at` / `updated_at`（TIMESTAMPTZ）。
- prompt 模板占位符：`{snake_case}`，渲染一律 `.replace()`，**禁止 `.format()`**（模板含 JSON 示例大括号）。
- 日期锚定：战役内时间 1935-01-24 至 1935-01-29；回合编号 1-8。

## 2. 地点注册表（14 个核心地点）

沙盘采用 1000×1000 归一化坐标（x 向东，y 向南，原点左上=西北角）。
坐标为**艺术化沙盘相对位置**（真实地理走势参考，非测绘精度）。底图像素坐标 = 归一化坐标 × (底图边长/1000)，见 sandbox-visual-spec.md。

| location_id | 1935 历史名 | 今名/备注 | x | y | 类型 |
|---|---|---|---|---|---|
| `tucheng` | 土城 | 习水县土城镇 | 412 | 700 | TOWN |
| `qinggangpo` | 青杠坡 | 土城东北约3km | 462 | 667 | BATTLEFIELD |
| `yingpengding` | 营棚顶 | 青杠坡制高点 | 475 | 675 | HIGHGROUND |
| `yongansi` | 永安寺 | 青杠坡战场要点 | 456 | 650 | STRONGPOINT |
| `loufengya` | 漏风垭 | 青杠坡战场要点 | 481 | 692 | PASS |
| `hunxikou` | 浑溪口 | 土城渡口 | 395 | 690 | FERRY |
| `caijiatuo` | 蔡家沱 | 渡口 | 375 | 583 | FERRY |
| `yuanhou` | 猿猴场 | 今元厚镇，渡口 | 312 | 467 | FERRY |
| `bingan` | 丙安 | 丙安古镇 | 225 | 300 | TOWN |
| `fuxingchang` | 复兴场 | 赤水受挫点之一 | 187 | 250 | TOWN |
| `huangpidong` | 黄陂洞 | 赤水受挫点之一 | 275 | 333 | PASS |
| `chishuicheng` | 赤水城 | 赤水县城方向 | 250 | 183 | CITY |
| `gulin_exit` | 古蔺方向 | 西渡后出口（河西） | 62 | 750 | EXIT |
| `xishui_donghuang` | 习水/东皇 | 敌东侧方向 | 850 | 617 | TOWN |

赤水河走向（polyline，自南向北，按坐标 y 递减）：`gulin_exit` 东侧 → `tucheng` 西缘 → `hunxikou` → `caijiatuo` → `yuanhou` → `bingan` → `chishuicheng`（`hunxikou` 即土城西缘渡口，两点相邻，与 sandbox-visual-spec §4.4 绘制口径一致）。河东为红军主活动区，渡河即向河西（x 减小方向）脱离。

## 3. 单位注册表（红军 7 + 敌方 6）

| unit_id | 名称 | 阵营 | 层级 | 指挥官 commander_id | 初始位置 | 备注 |
|---|---|---|---|---|---|---|
| `red_1_corps` | 红一军团 | RED | CORPS | `lin_biao` | `huangpidong` 以北 | 北线，回援主力来源 |
| `red_2_division` | 红二师 | RED | DIVISION | — | 随红一军团 | 隶属红一军团，回援关键 |
| `red_3_corps` | 红三军团 | RED | CORPS | `peng_dehuai` | `qinggangpo` | 青杠坡主攻 |
| `red_5_corps` | 红五军团 | RED | CORPS | `dong_zhentang` | `qinggangpo` 南翼 | 承压/后卫 |
| `red_9_corps` | 红九军团 | RED | CORPS | `luo_binghui` | `tucheng` 外围 | 侧翼/佯动 |
| `junwei_column` | 军委纵队 | RED | HQ | `liu_bocheng`(司令员) | `tucheng` | 统帅部所在 |
| `cadre_regiment` | 干部团 | RED | REGIMENT | `chen_geng` | `tucheng` | 最后预备队 |
| `guo_xunqi_group` | 郭勋祺部 | CHUAN | GROUP | `guo_xunqi` | `xishui_donghuang` 方向 | 主追敌，战力强 |
| `pan_zuo_group` | 潘佐部 | CHUAN | GROUP | — | 随郭部 | 与郭部协同 |
| `chishui_garrison` | 赤水城川军守备 | CHUAN | GARRISON | — | `chishuicheng` | 北线阻敌 |
| `qianjun_remnant` | 黔军侯之担残部 | QIAN | REMNANT | — | 南侧 | 弱、情报噪声源 |
| `central_pressure` | 薛岳/中央军 | CENTRAL | OFFMAP | `xue_yue` | 场外南面 | 压力时钟，不上棋盘 |
| `chuanjun_command` | 川军统帅部 | CHUAN | COMMAND | `liu_xiang`/`pan_wenhua` | 场外 | 敌战略决策源，不上棋盘 |

阵营枚举 `side`：`RED` / `CHUAN` / `QIAN` / `CENTRAL`（NEUTRAL 预留）。
层级枚举 `echelon`：`HQ` / `CORPS` / `DIVISION` / `REGIMENT` / `GROUP` / `GARRISON` / `REMNANT` / `OFFMAP` / `COMMAND`。

## 4. 人物注册表（16 人）

| commander_id | 姓名 | 阵营 | agent 模式 | 说明 |
|---|---|---|---|---|
| `mao_zedong` | 毛泽东 | RED | SCRIPTED_PUBLIC / LLM_RESEARCH | 公开版=预写文案库+规则触发；研究模式实时 LLM |
| `zhou_enlai` | 周恩来 | RED | SCRIPTED_PUBLIC / LLM_RESEARCH | 同上；军委协调 |
| `zhu_de` | 朱德 | RED | LLM_REALTIME | 必做实时 agent |
| `liu_bocheng` | 刘伯承 | RED | LLM_REALTIME | 必做实时 agent |
| `peng_dehuai` | 彭德怀 | RED | LLM_REALTIME | 必做实时 agent |
| `lin_biao` | 林彪 | RED | LLM_REALTIME | 必做实时 agent |
| `nie_rongzhen` | 聂荣臻 | RED | LLM_TEMPLATE | 模板 agent（红一军团政委） |
| `dong_zhentang` | 董振堂 | RED | LLM_REALTIME | 必做实时 agent |
| `luo_binghui` | 罗炳辉 | RED | LLM_TEMPLATE | 模板 agent |
| `chen_geng` | 陈赓 | RED | LLM_REALTIME | 必做实时 agent |
| `guo_xunqi` | 郭勋祺 | CHUAN | LLM_REALTIME | 必做实时 agent（敌） |
| `liu_xiang` | 刘湘 | CHUAN | LLM_REALTIME | 必做实时 agent（敌战略） |
| `pan_wenhua` | 潘文华 | CHUAN | LLM_REALTIME | 必做实时 agent（敌防线） |
| `xue_yue` | 薛岳 | CENTRAL | RULE_CLOCK | 压力时钟，规则化 |
| `jiang_jieshi` | 蒋介石 | CENTRAL | EVENT_SOURCE | 战略事件源，不可对话 |
| `wang_jialie` | 王家烈 | QIAN | RULE_WEAK | 规则化地方军 |

agent 模式枚举 `agent_mode`：`LLM_REALTIME` / `LLM_TEMPLATE` / `SCRIPTED_PUBLIC` / `LLM_RESEARCH` / `RULE_CLOCK` / `RULE_WEAK` / `EVENT_SOURCE`。

## 5. 回合节点注册表（8 回合）

| turn | node_key | 名称 | 战役日期 |
|---|---|---|---|
| 1 | `occupy_tucheng` | 占土城 | 1935-01-24 |
| 2 | `north_setback` | 北取赤水受挫 | 1935-01-25 |
| 3 | `assess_pursuers` | 判断川军追兵 | 1935-01-26 |
| 4 | `ambush_qinggangpo` | 青杠坡设伏 | 1935-01-27 |
| 5 | `tucheng_bloody_morning` | 土城血战上午 | 1935-01-28 上午 |
| 6 | `crisis_intervention` | 危机干预 | 1935-01-28 午后 |
| 7 | `westward_decision` | 是否止损西渡 | 1935-01-28 夜 |
| 8 | `cross_chishui` | 架桥渡河·一渡赤水 | 1935-01-29 |

## 6. 核心枚举（全大写，PG enum 名 = `<字段>_enum`）

- `session_status_enum`：`CREATED` `BRIEFING` `ORDERING` `AI_CONSULTING` `RESOLVING` `BATTLE_THEATER` `WAITING_PLAYER` `REVIEW` `FINISHED_VICTORY` `FINISHED_FAILURE` `PLAYER_RELIEVED`
- `game_mode_enum`：`NOVICE` `STANDARD` `HISTORICAL` `RESEARCH`
- `order_action_enum`：`MARCH` `ATTACK` `DEFEND` `RECON` `WITHDRAW` `PREPARE_CROSSING` `RESERVE` `FEINT` `REST`
- `order_priority_enum`：`LOW` `NORMAL` `HIGH` `URGENT`
- `agent_intent_enum`：`ACCEPT` `ADVISE` `OBJECT` `REQUEST_INTEL` `REQUEST_MEETING` `SPLIT_ORDER` `DELAY` `REFUSE`
- `intel_source_enum`：`RADIO_INTERCEPT` `SCOUT` `PRISONER` `LOCAL_REPORT` `FRONTLINE_CONTACT`
- `safety_action_enum`：`L1_REMIND` `L2_REWRITE` `L3_FALLBACK` `L4_RELIEVE`
- `ending_type_enum`：`HISTORICAL` `EXCELLENT` `MASTERSTROKE` `PYRRHIC` `DEFEAT` `RELIEVED`
- `counterfactual_zone_enum`：`GREEN` `YELLOW` `RED`
- 结局四类对照（scenario-mvp）：历史达成=HISTORICAL、优秀达成=EXCELLENT、奇谋达成=MASTERSTROKE、惨胜=PYRRHIC。

事件类型 `event_type`（game_events，字符串常量非 PG enum，便于扩展）基础集：
`SESSION_CREATED` `TURN_STARTED` `BRIEFING_SHOWN` `INTEL_RECEIVED` `INTEL_MISTRANSLATED` `INTEL_VERIFIED` `ORDER_SUBMITTED` `ORDER_PARSED` `ORDER_ACCEPTED` `ORDER_REJECTED` `CAPACITY_CONSUMED` `COMMANDER_ADVICE` `COMMANDER_OBJECTION` `SUBORDER_DISPATCHED` `COUNCIL_CONVENED` `COUNCIL_STATEMENT` `COUNCIL_RESOLVED` `TELEGRAM_SENT` `UNIT_MOVED` `UNIT_ENGAGED` `BATTLE_TICK` `INTERVENTION_PLAYED` `HQ_THREAT_CHANGED` `CASUALTIES_APPLIED` `RESOURCE_CHANGED` `MORALE_CHANGED` `BATTLE_RESOLVED` `CROSSING_STARTED` `CROSSING_COMPLETED` `TURN_RESOLVED` `SAFETY_TRIGGERED` `PLAYER_RELIEVED` `SESSION_FINISHED`
增补（data-model §4.5 / api-contract 附录 A 已用，回写并入基础集）：
`ORDER_DELAYED` `ORDER_GARBLED` `ORDER_LOST` `WEATHER_CHANGED` `REPLAY_GENERATED` `LLM_FALLBACK_APPLIED` `SESSION_SURRENDERED` `INTEL_VERIFY_REQUESTED`
（data-model.md 可增补，增补后回写本清单。）

### 6.1 data-model §3.2 新增 PG 枚举登记（照录，禁止改名/改值）

下列 22 个 PG 枚举由 data-model §3.2 定义、建表所需，一并纳入唯一真理源（值全大写，`.name`=`.value`=PG 值恒等）：

| PG 枚举类型 | 值 |
|---|---|
| user_kind_enum | GUEST, REGISTERED |
| user_status_enum | ACTIVE, BANNED, DELETED |
| scenario_status_enum | DRAFT, ACTIVE, ARCHIVED |
| location_type_enum | TOWN, BATTLEFIELD, HIGHGROUND, STRONGPOINT, PASS, FERRY, CITY, EXIT |
| unit_posture_enum | MARCH, ATTACK, DEFEND, RECON, WITHDRAW, PREPARE_CROSSING, RESERVE, FEINT, REST |
| order_source_enum | NATURAL_LANGUAGE, TELEGRAM_PANEL, MAP_ACTION, BUTTON, COUNCIL_RESOLUTION |
| order_status_enum | SUBMITTED, PARSING, PARSED, ACCEPTED, REJECTED, DISPATCHED, DELAYED, EXECUTED, CANCELLED |
| telegram_kind_enum | COMMANDER_REPLY, SYSTEM_BULLETIN, INTEL_REPORT, COUNCIL_STATEMENT, NARRATOR, SAFETY_NOTICE, ORDER_CONFIRM |
| council_topic_enum | NORTH_PLAN, CONTINUE_ASSAULT, WITHDRAW, CROSS_WEST, REDEPLOY, INTEL_REVIEW, OTHER |
| council_status_enum | CONVENED, IN_PROGRESS, RESOLVED, FAILED, CANCELLED |
| snapshot_kind_enum | TURN_START, TURN_END, COUNCIL_LOCK, MANUAL, FINAL |
| event_actor_enum | PLAYER, RULE_ENGINE, AGENT, SYSTEM, SAFETY |
| event_visibility_enum | PLAYER, REVIEW, SERVER |
| weather_enum | CLEAR, LIGHT_RAIN, RAIN, FOG |
| memory_scope_enum | SESSION, COMMANDER, PROFILE |
| memory_mode_enum | PUBLIC, RESEARCH |
| claim_category_enum | EVENT, DATE, LOCATION, PERSON, STRENGTH, CASUALTY, QUOTE, ARTIFACT |
| claim_status_enum | DRAFT, REVIEWED, FROZEN |
| source_level_enum | A, B, C |
| safety_direction_enum | INPUT, OUTPUT |
| safety_stage_enum | INPUT_CLASSIFY, OUTPUT_REVIEW, POST_AUDIT |
| llm_call_status_enum | OK, TIMEOUT, HTTP_ERROR, SCHEMA_FAIL, SAFETY_BLOCKED, CANCELLED |

### 6.2 干预 key 注册表（字符串常量，非 PG enum）

战术剧场六项干预（来源 scenario-mvp §6；INTERVENTION_PLAYED.intervention_key 取值域；前端 sandbox 5 卡布局已作废，以此 6 项大写 key 为准）：

`COMMIT_CADRE_REGIMENT`（投入干部团）、`ZHU_DE_FRONTLINE`（朱德上前线）、`RECALL_RED_2_DIVISION`（回援红二师）、`CONTINUE_ASSAULT`（继续强攻）、`PARTIAL_WITHDRAW`（部分撤出）、`PREPARE_WEST_CROSSING`（准备西渡）。

### 6.3 战术剧场节点 key（battle_theater 专用，非 location_id）

七节点 = 四个复用 location_id + 三个剧场专用：
- 复用 location_id：`qinggangpo`、`yingpengding`、`yongansi`、`loufengya`（§2 地点注册表）。
- 剧场专用：`red5_line`（红五军团阵地）、`hq_position`（军委指挥所）、`ferry_road`（赤水河渡口方向）。

BATTLE_TICK v2 的 `nodes[].node_key` 取上述七值。前端另有 `qgp_*` 视觉映射（仅 theaterMap.ts 内部用，不入本真理源），见 sandbox-visual-spec §9.1。

### 6.4 拒单原因码 reason_code（ORDER_REJECTED payload 用）

`OUT_OF_SCOPE`、`UNKNOWN_LOCATION`、`UNKNOWN_UNIT`、`CAPACITY_EXCEEDED`、`SAFETY_BLOCKED`、`INVALID_STATE`。

### 6.5 战术心跳 v2 与电文语气枚举登记

- BATTLE_TICK v2（data-model §4.5-21 / api-contract §4.3.5）`phase` 枚举：`PROBE`、`ASSAULT`、`CRISIS`、`TURNING`。
- BATTLE_TICK v2 `nodes[].holder` 枚举：`RED`、`CHUAN`、`CONTESTED`（`control` 为红方控制度 0-1）。
- HQ_THREAT_CHANGED `threshold_crossed` 三档：`CAUTION_50`、`WARNING_80`、`BREACH_100`。
- telegram（telegrams.payload / telegram.new）`tone` 枚举：`CALM`、`GRAVE`、`INTENSE`，**缺省 `CALM`**；用途=前端立绘表情切换（sandbox-visual-spec §11.3）。

## 7. 技术与端口约定

| 项 | 约定 |
|---|---|
| 后端 | Python 3.11 / FastAPI / SQLAlchemy 2.0 async / alembic / Celery / pydantic v2 |
| 前端 | Node 24 / Vite / React 18 / TS / Zustand / Leaflet(CRS.Simple) / PixiJS |
| LLM SDK | openai>=1.55（DeepSeek 与千问都走 OpenAI 兼容端点） |
| 模型路由 | deepseek-chat=将领回电/命令解析/争论；qwen-plus=会议汇总/复盘；qwen-turbo+词表=安全分类；两家互备 |
| API 端口 | 8000（本机 uvicorn） |
| 前端 dev | 5173（vite） |
| PostgreSQL | 宿主 5433 → 容器 5432（防本机冲突），库名 `siduchishui` |
| Redis | 宿主 6380 → 容器 6379，`--stop-writes-on-bgsave-error no` |
| compose 项目名 | `siduchishui` |
| 目录 | 仓库根 = `filpbook/`：`backend/` `frontend/` `infra/` `docs/` |
| seed 数据 | `backend/app/data/*.json`（六文件：scenario/locations/units/commanders/claims/prompts；prompts.json 见 mvp-build-spec M1-3 裁决） |

## 8. 合规硬约束（引用 compliance.md，代码层必须体现）

1. 所有 AI 生成对话/文书字段 `historical_note` **必填**，且**按文书类型取以下三个固定 const 之一**（逐字，不得改写；全局合规校验按类型比对 const，见 agent-prompts-v1 §7.1/§7.3/§7.4）：
   - 将领回电 / 旁白电文（agent_behavior_output.v1）：`剧情化回电，非史实原话`
   - 会议纪要（council_summary.v1）：`剧情化会议纪要，非史实记录`
   - 复盘报告（review_report.v1）：`复盘为推演性内容，非历史评价`
   - 史实电文/旁白（有来源）另填 `史实电文（有来源）` 并配 claim_refs（data-model §2.16）。
2. `mao_zedong` / `zhou_enlai` 在公开模式下无实时 LLM 调用路径（代码层面不可达，而非仅配置）。
3. 研究模式开启必须经确认弹窗（文案见 compliance.md §6），并落 `user_settings`。
4. LLM 输出不得直接写战局状态；只能产出 JSON 意图，由规则引擎裁判后写 `game_events`。
5. 反事实结局必须标注 `counterfactual_zone`，复盘提供史实线对照。
6. 底图/沙盘标注："历史战役艺术化沙盘，非测绘导航地图"；地名双名制（1935 名 + 今名）。
