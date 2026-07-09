# 数据模型 v1（data-model.md）

> 本文档是后端建表、写 alembic 迁移、写 seed 脚本的**唯一依据**。
> 所有 location_id / unit_id / commander_id / node_key / 枚举值与 `docs/conventions.md` 一字不差；冲突时以 conventions.md 为准并回写本文件。
> 阅读前置：conventions.md、technical-design.md、scenario-mvp.md、ai-agents.md、compliance.md、personas/persona-schema.md、personas/core-personas-v1.md。

---

## 1. 总则

### 1.1 命名约定

- 表名：复数 `snake_case`（`game_sessions`、`intel_reports`）。
- 主键：`id`。外键：`<单数表名>_id`（`user_id`、`session_id`——注：`game_sessions` 的外键统一简写为 `session_id`，`game_state_snapshots` 简写为 `snapshot_id`，属约定内特例，全库一致）。
- 时间戳：`created_at` / `updated_at`，一律 `TIMESTAMPTZ`，`created_at NOT NULL DEFAULT now()`；`updated_at` 由应用层（SQLAlchemy `onupdate=func.now()`）维护。append-only 表（§1.2 B 类）**不设 `updated_at`**（禁止 UPDATE）。
- 业务键列一律叫 `*_key`（`unit_key`、`commander_key`、`location_key`、`node_key`、`claim_key`），取值 = conventions.md 注册表中的业务 ID（`red_3_corps`、`qinggangpo`、`peng_dehuai`……），`snake_case` 小写字符串。
- 金额：`NUMERIC(12,6)`，单位元（人民币）。百分比/0-100 计量：`SMALLINT` + `CHECK`。
- JSONB 列默认 `'{}'::jsonb` 或 `'[]'::jsonb`，`NOT NULL`（除非明确说明可空）。

### 1.2 主键策略

| 类别 | 表 | 主键 | 理由 |
|---|---|---|---|
| A. 面向用户/可被 URL 引用 | users、guest_identities、user_settings、user_quotas、scenarios、scenario_nodes、scenario_locations、scenario_units、commanders、game_sessions、game_state_snapshots、units、intel_reports、orders、council_meetings、replays、player_memories、historical_claims | `UUID` v4，`DEFAULT gen_random_uuid()`（pgcrypto 或 PG13+ 内置） | 防枚举、可在前端/分享链接暴露 |
| B. 高频 append-only | game_events、telegrams、llm_call_logs、**safety_audit_logs** | `BIGSERIAL` | 插入热点表用顺序整型，B-tree 追加友好、索引小、按 id 范围扫描快 |

- **safety_audit_logs 归入 BIGSERIAL 的理由**（对任务默认清单的增补）：它与 llm_call_logs 同为每次 LLM/输入审核必写的 append-only 日志表，写入频率同量级，且其 id 从不出现在玩家侧 URL，无防枚举需求。
- BIGSERIAL 表的 id **不用于跨会话业务语义**；game_events 的业务序号是 `(session_id, seq)`（§4.2），telegram 的展示顺序用 `(session_id, id)`。

### 1.3 枚举纪律（SAEnum `.name` 对齐，全库铁律）

- 所有 PG 枚举类型名 = `<字段>_enum`（`session_status_enum`）；**枚举值全大写**。
- SQLAlchemy `SAEnum(PyEnum, name="xxx_enum")` 默认以 Python 枚举成员的 **`.name`** 序列化入库（不是 `.value`）。因此：
  1. **Python 枚举成员名一律全大写**，与 PG 枚举值逐字相同：
     ```python
     class SessionStatus(str, enum.Enum):
         CREATED = "CREATED"      # .name == .value == PG 值，三者恒等
         BRIEFING = "BRIEFING"
     ```
     成员名、成员值、PG 值三者**强制恒等**（value 也写大写），彻底消灭 `.name`/`.value` 歧义；code review 检查项。
  2. 手写 SQL / seed JSON 中出现的枚举字面量同样全大写。
  3. alembic autogenerate 对新 enum 列**不会生成 `CREATE TYPE`**，必须手动 `postgresql.ENUM(...).create(bind, checkfirst=True)`（§9）。
- `event_type`、`intervention_key`、`task_name` 等**高扩展字符串常量不做 PG enum**，用 `VARCHAR` + 应用层常量表（理由：加值免迁移；见 §3、§4.5）。

### 1.4 通用类型与约束纪律

- 兵力 `troop_*`：`INTEGER`；`ammo`/`food`/`fatigue`/`morale`：`SMALLINT CHECK (x BETWEEN 0 AND 100)`（`food` 统一为 0-100 的补给度，不是天数；换算规则在 scenarios.config.supply）。`wounded`：`INTEGER >= 0`。
- 置信度 `confidence`：`SMALLINT CHECK (0..100)`（对外展示除以 100 得 0-1）。
- 哈希列（`state_hash`、`prompt_hash`、`content_hash`、`device_hash`、`guest_token_hash`）：`CHAR(64)`，sha256 hex。
- 所有 FK 默认 `ON DELETE RESTRICT`；仅 `guest_identities.user_id`、`user_settings.user_id`、`user_quotas.user_id`、`player_memories.user_id` 用 `ON DELETE CASCADE`（随用户注销级联）。game_events / telegrams / llm_call_logs / safety_audit_logs **永不级联删除**（审计要求，compliance §12"日志可追踪"）。

### 1.5 UUID 主键 × 业务键双轨引用策略

- 行主键（UUID/BIGSERIAL）只用于表间 FK 和 API 资源定位。
- **战局运行态内部（event payload、snapshot state、orders.items、agent JSON）一律用业务键字符串**（`unit_key`/`location_key`/`commander_key`/`node_key`），不掺 UUID。理由：事件流可读可回放、seed 可手写、LLM prompt/输出直接使用 conventions ID、跨局稳定。
- FK 完整性分层：
  - `commanders.commander_key`、`historical_claims.claim_key` 全局唯一 → 其他表可直接以字符串列 + FK（`REFERENCES commanders(commander_key)`）引用。
  - `scenario_locations.location_key`、`scenario_units.unit_key`、`scenario_nodes.node_key` 在 `(scenario_id, key)` 内唯一，会话表不带 scenario_id，**不建复合 FK**；由规则引擎启动时加载"剧本注册表"做内存校验 + 合约测试兜底（避免复合外键把热路径写放大）。

---

## 2. 表定义

分四个域：用户域（4）、剧本域（6，其中 scenario_locations 为增设辅助表）、战局域（9）、平台域（3）。共 22 表。

> 列表格式：**列名 | PG 类型 | 可空 | 默认 | 说明**。未标"可空"即 `NOT NULL`。

### 2.1 users —— 用户/游客主表

用途：账号主体，纯游客开局（`kind=GUEST`），预留升级注册（`POST /api/auth/upgrade` 后 `kind=REGISTERED`）。
关键查询：按 id 取当前用户；按 email 登录；升级时改 kind。

| 列 | 类型 | 可空 | 默认 | 说明 |
|---|---|---|---|---|
| id | UUID | | gen_random_uuid() | PK |
| kind | user_kind_enum | | 'GUEST' | GUEST / REGISTERED |
| email | TEXT | ✓ | | 注册后填；游客为 NULL |
| password_hash | TEXT | ✓ | | argon2id；游客为 NULL |
| display_name | VARCHAR(32) | | '无名统帅' | 前端展示名 |
| status | user_status_enum | | 'ACTIVE' | ACTIVE / BANNED / DELETED |
| upgraded_at | TIMESTAMPTZ | ✓ | | 游客→注册时刻 |
| last_login_at | TIMESTAMPTZ | ✓ | | |
| created_at / updated_at | TIMESTAMPTZ | | now() | |

索引/约束：`UNIQUE INDEX uq_users_email ON users (lower(email)) WHERE email IS NOT NULL`；`CHECK (kind <> 'REGISTERED' OR email IS NOT NULL)`。

### 2.2 guest_identities —— 游客身份

用途：游客免注册进场；设备指纹 + token 双哈希，只存 hash 不存原文。与 users 1:1（一个游客用户绑定一条身份记录；同设备再开新游客 = 新 users 行 + 新本表行）。
关键查询：按 guest_token_hash 换 user；按 device_hash 做风控聚合。

| 列 | 类型 | 可空 | 默认 | 说明 |
|---|---|---|---|---|
| id | UUID | | gen_random_uuid() | PK |
| user_id | UUID | | | FK users(id) ON DELETE CASCADE，UNIQUE |
| device_hash | CHAR(64) | | | sha256(设备指纹) |
| guest_token_hash | CHAR(64) | | | sha256(游客 token)，UNIQUE |
| user_agent_summary | VARCHAR(200) | ✓ | | 截断 UA，风控用 |
| last_seen_at | TIMESTAMPTZ | | now() | |
| expires_at | TIMESTAMPTZ | ✓ | | 游客 token 过期时刻；NULL=长期 |
| created_at | TIMESTAMPTZ | | now() | |

索引：`UNIQUE(user_id)`；`UNIQUE(guest_token_hash)`；`INDEX(device_hash)`。

### 2.3 user_settings —— 用户设置（研究模式/记忆/安全级别）

用途：compliance §6 研究模式确认落库处；长期记忆开关（ai-agents §9 默认关）。与 users 1:1。
关键查询：每次会话创建/每次 LLM 调用前读一次（可 Redis 缓存）。

| 列 | 类型 | 可空 | 默认 | 说明 |
|---|---|---|---|---|
| id | UUID | | gen_random_uuid() | PK |
| user_id | UUID | | | FK users(id) ON DELETE CASCADE，UNIQUE |
| research_mode_enabled | BOOLEAN | | false | 研究模式开关 |
| research_mode_confirmed_at | TIMESTAMPTZ | ✓ | | 弹窗确认时刻；enabled=true 时必非空（CHECK） |
| research_confirm_text_version | VARCHAR(32) | ✓ | | 确认文案版本号（compliance §6 文案变更需重新确认） |
| memory_enabled | BOOLEAN | | false | 长期记忆，默认关 |
| safety_level | SMALLINT | | 1 | 0=宽松(内部测试) 1=标准 2=严格；公开环境强制 ≥1 |
| ui_prefs | JSONB | | '{}' | 前端偏好（音量、字号、色弱模式等） |
| created_at / updated_at | TIMESTAMPTZ | | now() | |

约束：`CHECK (NOT research_mode_enabled OR research_mode_confirmed_at IS NOT NULL)`。

### 2.4 user_quotas —— 配额

用途：每日免费局数、LLM token/费用额度。开发期不设限 → limit 列可空，NULL=不限（成本日志照记）。与 users 1:1。
关键查询：开局前校验；每次 LLM 调用后累加（worker 内 `UPDATE ... SET used = used + x`）。

| 列 | 类型 | 可空 | 默认 | 说明 |
|---|---|---|---|---|
| id | UUID | | gen_random_uuid() | PK |
| user_id | UUID | | | FK users(id) ON DELETE CASCADE，UNIQUE |
| daily_sessions_limit | INTEGER | ✓ | 3 | NULL=不限 |
| daily_sessions_used | INTEGER | | 0 | |
| daily_llm_tokens_limit | BIGINT | ✓ | | NULL=不限（开发期默认 NULL） |
| daily_llm_tokens_used | BIGINT | | 0 | |
| daily_llm_cost_limit_yuan | NUMERIC(12,6) | ✓ | | NULL=不限 |
| daily_llm_cost_used_yuan | NUMERIC(12,6) | | 0 | |
| resets_at | TIMESTAMPTZ | | | 下次重置时刻（北京时间每日 00:00） |
| created_at / updated_at | TIMESTAMPTZ | | now() | |

### 2.5 scenarios —— 剧本主表

用途：一渡赤水为第一条记录；`config` JSONB 承载全部规则引擎参数（结构见 §7）。
关键查询：`GET /api/scenarios` 列表；开局时整行载入并随 session 固化引用。

| 列 | 类型 | 可空 | 默认 | 说明 |
|---|---|---|---|---|
| id | UUID | | gen_random_uuid() | PK |
| code | VARCHAR(64) | | | 业务码，MVP 固定 `yidu_chishui` |
| version | VARCHAR(16) | | | 语义化版本 `1.0.0`；调参出新版本行，旧局不受影响 |
| title | VARCHAR(64) | | | 「一渡赤水·统帅席」 |
| subtitle | VARCHAR(128) | ✓ | | |
| status | scenario_status_enum | | 'DRAFT' | DRAFT / ACTIVE / ARCHIVED |
| start_date | DATE | | | 1935-01-24 |
| end_date | DATE | | | 1935-01-29 |
| total_turns | SMALLINT | | 8 | |
| briefing_md | TEXT | | | 开局总简报（Markdown，含"艺术化沙盘"声明） |
| config | JSONB | | | 规则引擎参数全集，schema 见 §7 |
| created_at / updated_at | TIMESTAMPTZ | | now() | |

约束：`UNIQUE(code, version)`；`ACTIVE` 状态同 code 至多一行（部分唯一索引 `WHERE status='ACTIVE'`）。

### 2.6 scenario_nodes —— 回合节点（8 个战略回合）

用途：conventions §5 的 8 个回合节点；每回合的简报、目标、可用干预、转场规则。
**注意**：technical-design §5 曾把本表描述为"土城、青杠坡"等地理节点，与 conventions §5 冲突；**以 conventions 为准：本表 = 回合节点**，地理点入 2.7 scenario_locations（矛盾已在文首声明遵从 conventions）。
关键查询：`(scenario_id, turn)` 取当前回合定义。

| 列 | 类型 | 可空 | 默认 | 说明 |
|---|---|---|---|---|
| id | UUID | | gen_random_uuid() | PK |
| scenario_id | UUID | | | FK scenarios(id) |
| turn | SMALLINT | | | 1-8 |
| node_key | VARCHAR(64) | | | conventions §5：`occupy_tucheng` … `cross_chishui` |
| title | VARCHAR(64) | | | 「青杠坡设伏」 |
| battle_date_label | VARCHAR(32) | | | 「1935-01-28 上午」（含"上午/午后/夜"故用文本） |
| briefing_md | TEXT | | | 回合简报（BRIEFING_SHOWN 引用） |
| objectives | JSONB | | '[]' | `[{key,text,weight}]` 本回合战略目标 |
| interventions | JSONB | | '[]' | 本回合可用干预 key 数组（§4.5 INTERVENTION_PLAYED） |
| scripted_events | JSONB | | '[]' | 定时脚本事件（如回合2 北线受挫电报），`[{at_phase,event_type,payload}]` |
| transition_rules | JSONB | | '{}' | 进入/离开条件（规则引擎解释），如回合7→8 需决议西渡 |
| created_at / updated_at | TIMESTAMPTZ | | now() | |

约束：`UNIQUE(scenario_id, turn)`；`UNIQUE(scenario_id, node_key)`；`CHECK (turn BETWEEN 1 AND 8)`（MVP；后续剧本放宽）。

### 2.7 scenario_locations —— 地点注册表（**增设辅助表**）

增设理由：conventions §2 的 14 个地点被 units.location_key、行军路径、intel_reports、战术剧场引用，必须有权威落库处；technical-design §5 未单列此表（其 scenario_nodes 语义已被 conventions 改为回合节点），故补此表。**不改任何既有表名。**
关键查询：开局载入全量构建移动图（邻接表）；前端沙盘打点。

| 列 | 类型 | 可空 | 默认 | 说明 |
|---|---|---|---|---|
| id | UUID | | gen_random_uuid() | PK |
| scenario_id | UUID | | | FK scenarios(id) |
| location_key | VARCHAR(64) | | | conventions §2 的 location_id，如 `qinggangpo` |
| name_1935 | VARCHAR(32) | | | 1935 历史名（双名制，compliance §10） |
| name_modern | VARCHAR(64) | ✓ | | 今名/备注，如「习水县土城镇」 |
| x | SMALLINT | | | 0-1000 归一化坐标（x 向东） |
| y | SMALLINT | | | 0-1000（y 向南，原点西北角） |
| location_type | location_type_enum | | | TOWN/BATTLEFIELD/HIGHGROUND/STRONGPOINT/PASS/FERRY/CITY/EXIT |
| terrain | JSONB | | '{}' | `{terrain_type, move_cost, lethality, cover}`（§7 系数查这里） |
| ferry_props | JSONB | ✓ | | 仅 FERRY：`{initial_boats, boat_capacity_per_hour, pontoon_allowed}` |
| adjacency | JSONB | | '[]' | 出边：`[{to_location_key, distance_km, road_type}]`（有向，双向各写一条） |
| notes | TEXT | ✓ | | 人工审校备注（compliance §10 核心点审校） |
| created_at / updated_at | TIMESTAMPTZ | | now() | |

约束：`UNIQUE(scenario_id, location_key)`；`CHECK (x BETWEEN 0 AND 1000 AND y BETWEEN 0 AND 1000)`。

### 2.8 scenario_units —— 初始部队配置

用途：conventions §3 的 13 个单位模板；开局时复制实例化到 units 表。
关键查询：开局一次性读全量。

| 列 | 类型 | 可空 | 默认 | 说明 |
|---|---|---|---|---|
| id | UUID | | gen_random_uuid() | PK |
| scenario_id | UUID | | | FK scenarios(id) |
| unit_key | VARCHAR(64) | | | conventions §3，如 `red_3_corps` |
| name | VARCHAR(32) | | | 「红三军团」 |
| side | side_enum | | | RED/CHUAN/QIAN/CENTRAL |
| echelon | echelon_enum | | | HQ/CORPS/DIVISION/REGIMENT/GROUP/GARRISON/REMNANT/OFFMAP/COMMAND |
| commander_key | VARCHAR(64) | ✓ | | FK commanders(commander_key)；无主官（red_2_division、pan_zuo_group 等）为 NULL。**chuanjun_command 填 `liu_xiang`**（conventions §3 双主官中取主，pan_wenhua 经 commanders.command_scope 关联，单值列不并列） |
| parent_unit_key | VARCHAR(64) | ✓ | | 建制隶属：red_2_division → red_1_corps |
| initial_location_key | VARCHAR(64) | ✓ | | 开局位置；OFFMAP/COMMAND 为 NULL |
| initial_stats | JSONB | | | `{troop, ammo, food, fatigue, morale, wounded, training, equipment}` |
| is_offmap | BOOLEAN | | false | central_pressure / chuanjun_command = true |
| player_controllable | BOOLEAN | | false | RED 且非 OFFMAP = true |
| notes | TEXT | ✓ | | |
| created_at / updated_at | TIMESTAMPTZ | | now() | |

约束：`UNIQUE(scenario_id, unit_key)`。

### 2.9 commanders —— 将领档案

用途：人物卡（persona-schema）全量落库；供 PromptRegistry 组 prompt、规则引擎读 behavior_weights、前端读图鉴。**mao_zedong / zhou_enlai 的 `agent_mode` 决定代码路径：`SCRIPTED_PUBLIC` 在 AgentRuntime 中没有实时 LLM 分支（结构性不可达，conventions §8-2）。**
关键查询：按 commander_key 单取；按 side 列表。

| 列 | 类型 | 可空 | 默认 | 说明 |
|---|---|---|---|---|
| id | UUID | | gen_random_uuid() | PK |
| commander_key | VARCHAR(64) | | | conventions §4，全局 UNIQUE（供字符串 FK） |
| name | VARCHAR(32) | | | |
| side | side_enum | | | |
| role_1935 | VARCHAR(128) | | | 「红三军团军团长」 |
| agent_mode | agent_mode_enum | | | LLM_REALTIME / LLM_TEMPLATE / SCRIPTED_PUBLIC / LLM_RESEARCH / RULE_CLOCK / RULE_WEAK / EVENT_SOURCE |
| research_agent_mode | agent_mode_enum | ✓ | | 研究模式下的模式（mao/zhou = LLM_RESEARCH），NULL=同 agent_mode |
| authority_level | SMALLINT | | | 0-100（persona-schema） |
| command_scope | JSONB | | '[]' | 直辖 unit_key 数组 |
| persona | JSONB | | | 人物卡完整 JSON（persona-schema 顶层+核心人格+关系字段原样入库） |
| behavior_weights | JSONB | | | `{risk_tolerance, casualty_sensitivity, intel_skepticism, mobility_preference, defense_preference, frontline_presence}` 0-1 浮点 + `obedience_style` |
| speech_style | JSONB | | '{}' | persona-schema 语言字段 |
| mechanics | JSONB | | '[]' | 游戏机制 key 数组（`hard_assault`、`intel_audit`…，规则引擎钩子） |
| prompt_key | VARCHAR(64) | | | PromptRegistry 键，如 `persona_peng_dehuai` |
| prompt_version | VARCHAR(32) | | | 如 `persona_v1_20260706` |
| source_level | VARCHAR(8) | | 'A/B' | 人物卡事实来源级别 |
| public_bio_md | TEXT | ✓ | | 前端图鉴传记（不含现代政治评价） |
| portrait_asset | VARCHAR(128) | ✓ | | 立绘资源 key（庄重写实半身像） |
| created_at / updated_at | TIMESTAMPTZ | | now() | |

约束：`UNIQUE(commander_key)`；`CHECK (authority_level BETWEEN 0 AND 100)`。

### 2.10 historical_claims —— 史实 claim 库

用途：compliance §9，每条事实拆成可审计 claim；剧情卡/人物卡/地图点回溯来源；复盘"史实线"对照的数据源。
关键查询：按 claim_key 单取；按 category+location 过滤；复盘按 subjects 反查。

| 列 | 类型 | 可空 | 默认 | 说明 |
|---|---|---|---|---|
| id | UUID | | gen_random_uuid() | PK |
| claim_key | VARCHAR(64) | | | 全局 UNIQUE，如 `tucheng_enemy_strength` |
| category | claim_category_enum | | | EVENT/DATE/LOCATION/PERSON/STRENGTH/CASUALTY/QUOTE/ARTIFACT |
| statement | TEXT | | | 事实陈述（约数+区间+口径差异表述，compliance §8） |
| event_date | VARCHAR(32) | ✓ | | `1935-01-28` 或 `1935-01-24/1935-01-29` |
| location_key | VARCHAR(64) | ✓ | | 关联地点（conventions §2） |
| subjects | JSONB | | '[]' | 涉及的 commander_key / unit_key 数组 |
| value | JSONB | ✓ | | 结构化数值：`{low, high, unit, presentation}`，如伤亡 `{low:3000, high:4000, unit:"人", presentation:"约数+区间+口径存差异"}` |
| sources | JSONB | | '[]' | `[{level:"A"/"B"/"C", title, publisher, url, accessed_date, note}]` |
| source_level_best | source_level_enum | | | A/B/C（sources 里最高级；C 级不得作最终锚点——CHECK 见下） |
| confidence | SMALLINT | | | 0-100 |
| gameable | BOOLEAN | | true | 是否可游戏化（compliance §9） |
| review_status | claim_status_enum | | 'DRAFT' | DRAFT / REVIEWED / FROZEN（上线前史实冻结，compliance §11-1） |
| notes | TEXT | ✓ | | |
| created_at / updated_at | TIMESTAMPTZ | | now() | |

约束：`UNIQUE(claim_key)`；`CHECK (NOT gameable OR source_level_best IN ('A','B'))`（可游戏化 claim 必须有 A/B 级来源，compliance §9"每个点回溯至少 1 个 A/B 来源"）。

### 2.11 game_sessions —— 玩家战局

用途：一局游戏的根记录；状态机（technical-design §6）；事件序号分配器（`last_event_seq`，§4.2）。
关键查询：按 id 取（每次请求）；按 (user_id, created_at desc) 列历史局；按 status 统计。

| 列 | 类型 | 可空 | 默认 | 说明 |
|---|---|---|---|---|
| id | UUID | | gen_random_uuid() | PK |
| user_id | UUID | | | FK users(id) |
| scenario_id | UUID | | | FK scenarios(id)（含 version 的具体行，config 随局冻结） |
| mode | game_mode_enum | | 'STANDARD' | NOVICE/STANDARD/HISTORICAL/RESEARCH |
| status | session_status_enum | | 'CREATED' | conventions §6 十一态 |
| current_turn | SMALLINT | | 1 | 1-8 |
| current_node_key | VARCHAR(64) | | 'occupy_tucheng' | 冗余自 scenario_nodes，热路径免 join |
| rng_seed | BIGINT | | | 开局生成；同 seed 可复现（scenario-mvp §11） |
| last_event_seq | BIGINT | | 0 | 事件序号分配器，行锁递增（§4.2） |
| llm_budget | JSONB | | '{}' | `{per_turn_yuan, used_this_turn_yuan, degraded}`；开发期 per_turn_yuan=null 不限 |
| ending_type | ending_type_enum | ✓ | | 结束后填：HISTORICAL/EXCELLENT/MASTERSTROKE/PYRRHIC/DEFEAT/RELIEVED |
| counterfactual_zone | counterfactual_zone_enum | ✓ | | GREEN/YELLOW/RED（RED 理论上不可达，SafetyGateway 前置拦截） |
| score | JSONB | ✓ | | 复盘评分 `{total, survival, casualty, timing, intel_handling, command_quality, historical_insight, anchors:{...}}` |
| started_at | TIMESTAMPTZ | ✓ | | 进入 BRIEFING 时刻 |
| finished_at | TIMESTAMPTZ | ✓ | | 进入 FINISHED_*/PLAYER_RELIEVED 时刻 |
| created_at / updated_at | TIMESTAMPTZ | | now() | |

索引：`(user_id, created_at DESC)`；`(status)`；`CHECK (current_turn BETWEEN 1 AND 8)`。
并发纪律：回合推进/结算对本行 `SELECT ... FOR UPDATE`（配合 Redis 战局锁双保险）。

### 2.12 game_state_snapshots —— 回合快照

用途：`当前状态 = 最近 snapshot + 其后 events reduce`（technical-design §5）；state 结构见 §5。
关键查询：取 `(session_id)` 最新一条；取 `(session_id, turn, kind)` 定点回放。

| 列 | 类型 | 可空 | 默认 | 说明 |
|---|---|---|---|---|
| id | UUID | | gen_random_uuid() | PK |
| session_id | UUID | | | FK game_sessions(id) |
| turn | SMALLINT | | | |
| kind | snapshot_kind_enum | | | TURN_START/TURN_END/COUNCIL_LOCK/MANUAL/FINAL |
| event_seq | BIGINT | | | 本快照已 reduce 到的事件 seq（含） |
| state | JSONB | | | 全量状态（含 engine 真值区 + player_view 区，§5/§6） |
| state_hash | CHAR(64) | | | sha256(canonical JSON)；LLM 缓存 key 成分（ai-agents §10） |
| schema_version | SMALLINT | | 1 | state 结构版本 |
| created_at | TIMESTAMPTZ | | now() | |

约束：`UNIQUE(session_id, event_seq)`（全 kind 兜底唯一）；`INDEX(session_id, turn)`；
**部分唯一索引** `uq_snapshots_boundary ON game_state_snapshots(session_id, turn, kind) WHERE kind IN ('TURN_START','TURN_END','FINAL')`。
理由（BLOCKER-4 裁决）：`COUNCIL_LOCK` 与 `MANUAL` 快照**不受 `(session_id, turn, kind)` 唯一约束**——api-contract §7.2 允许同一回合开 2 次会议，每次 `COUNCIL_CONVENED` 写一条 `COUNCIL_LOCK`，若含 COUNCIL_LOCK 的全 kind 唯一约束会在第二次会议时违反并 500。这两类快照的唯一性由 `UNIQUE(session_id, event_seq)` 兜底（每条快照 event_seq 天然不同）；只有 TURN_START/TURN_END/FINAL 这三类**回合边界快照**保持"每回合每类至多一条"的语义唯一。
写入时机：SESSION_CREATED 后（MANUAL，建初态基线）、TURN_STARTED 后（TURN_START）、TURN_RESOLVED 后（TURN_END，**权威回合边界**）、COUNCIL_CONVENED 锁定（COUNCIL_LOCK，同回合可多条）、SESSION_FINISHED 后（FINAL）。

### 2.13 units —— 战局内实例化部队（**引擎真值表，含敌军，无玩家序列化路径**）

用途：规则引擎结算的唯一部队真值（红/敌统一力学）。**本表没有任何面向玩家的 API serializer**；玩家看部队只经 snapshot.state.player_view（§6 结构性隔离）。
关键查询：`(session_id)` 全量载入结算；`(session_id, unit_key)` 单取。

| 列 | 类型 | 可空 | 默认 | 说明 |
|---|---|---|---|---|
| id | UUID | | gen_random_uuid() | PK |
| session_id | UUID | | | FK game_sessions(id) |
| unit_key | VARCHAR(64) | | | conventions §3 |
| name | VARCHAR(32) | | | 冗余自 scenario_units |
| side | side_enum | | | |
| echelon | echelon_enum | | | |
| commander_key | VARCHAR(64) | ✓ | | FK commanders(commander_key) |
| parent_unit_key | VARCHAR(64) | ✓ | | |
| posture | unit_posture_enum | | 'REST' | 与 order_action 同值域（§3.2） |
| location_key | VARCHAR(64) | ✓ | | 驻点；行军中为 NULL（看 march） |
| march | JSONB | ✓ | | 行军态：`{path:[location_key...], leg_index, leg_progress(0-1), speed_kmh, eta_hours, night, forced}`；驻点时 NULL |
| troop_initial | INTEGER | | | 开局兵力（失败阈值 60% 的分母成分） |
| troop_current | INTEGER | | | |
| ammo | SMALLINT | | | 0-100 |
| food | SMALLINT | | | 0-100 补给度 |
| fatigue | SMALLINT | | 0 | 0-100 |
| morale | SMALLINT | | | 0-100 |
| wounded | INTEGER | | 0 | 伤员数（拖累行军与渡河） |
| training | NUMERIC(4,2) | | 1.00 | 战力系数 |
| equipment | NUMERIC(4,2) | | 1.00 | 战力系数 |
| engaged | BOOLEAN | | false | 是否交战中 |
| destroyed | BOOLEAN | | false | 失去战斗力/撤编 |
| is_offmap | BOOLEAN | | false | |
| crossed_river | BOOLEAN | | false | 已完成西渡 |
| created_at / updated_at | TIMESTAMPTZ | | now() | |

约束：`UNIQUE(session_id, unit_key)`；`CHECK (ammo BETWEEN 0 AND 100)` 同理 food/fatigue/morale；`CHECK (troop_current >= 0 AND wounded >= 0)`；`CHECK (location_key IS NOT NULL OR march IS NOT NULL OR is_offmap)`。
**写纪律**：只有规则引擎（resolve_turn/resolve_battle worker）可写本表；写入必须与对应 game_events 同事务（事件是因，行是果的物化）。

### 2.14 intel_reports —— 玩家可见情报（**只存"玩家看到的"，永不存真值**）

用途：情报双轨的玩家轨（§6）。误译时本表只落**失真后的显示值与虚高置信度**；真值只进 `game_events(visibility='SERVER')`。
关键查询：`(session_id, turn)` 本回合新情报；`(session_id, subject_unit_key)` 某敌情历史脉络。

| 列 | 类型 | 可空 | 默认 | 说明 |
|---|---|---|---|---|
| id | UUID | | gen_random_uuid() | PK |
| session_id | UUID | | | FK game_sessions(id) |
| turn | SMALLINT | | | 收到回合 |
| source | intel_source_enum | | | RADIO_INTERCEPT/SCOUT/PRISONER/LOCAL_REPORT/FRONTLINE_CONTACT |
| subject_unit_key | VARCHAR(64) | ✓ | | 被报告的敌方单位；不明时 NULL |
| location_key | VARCHAR(64) | ✓ | | 情报涉及地点 |
| headline | VARCHAR(200) | | | 一句话摘要（前端列表） |
| body_md | TEXT | | | 电文正文（半白话，敌情电文样式） |
| estimate | JSONB | | | `{scale_text:"约4个团", troop_low, troop_high, direction, eta_hours, composition_note}` —— 全是"显示值" |
| confidence | SMALLINT | | | 0-100 显示可信度（**可能被虚高**） |
| verifiable | BOOLEAN | | true | 可否投入复核 |
| verified | BOOLEAN | | false | 已复核 |
| verification_cost | SMALLINT | ✓ | | 复核需消耗的机要科容量（成本定义在 config.signal_capacity.verification_cost；config.intel.verification 只含 success_rate/turns_delay） |
| superseded_by | UUID | ✓ | | FK intel_reports(id)，复核后新报替代旧报 |
| telegram_id | BIGINT | ✓ | | FK telegrams(id)，对应电文 |
| created_at | TIMESTAMPTZ | | now() | |

索引：`(session_id, turn)`；`(session_id, subject_unit_key)`。
**本表无 updated_at 以外的真值列、无 is_mistranslated 列**——玩家侧数据库行本身就不知道自己被误译（§6.3）。`verified` / `superseded_by` 为复核流程列，UPDATE 仅限这两列 + telegram_id。

### 2.15 orders —— 玩家命令

用途：自然语言/按钮/地图拖拽三合一入口的持久化；`player_intent` 存 CommandParser 产出（ai-agents §7），`items` 存结构化子命令。
关键查询：`(session_id, turn)` 本回合待决/已决命令；`(session_id, status)`。

| 列 | 类型 | 可空 | 默认 | 说明 |
|---|---|---|---|---|
| id | UUID | | gen_random_uuid() | PK |
| session_id | UUID | | | FK game_sessions(id) |
| turn | SMALLINT | | | 提交回合 |
| source | order_source_enum | | | NATURAL_LANGUAGE/TELEGRAM_PANEL/MAP_ACTION/BUTTON/COUNCIL_RESOLUTION |
| raw_text | TEXT | ✓ | | 原始输入（安全审核后的原文；被 L2 改写时存改写前文本的脱敏版） |
| map_refs | JSONB | | '[]' | 地图引用的 location_key/unit_key 数组 |
| player_intent | JSONB | ✓ | | `{raw_text, map_refs, intent, constraints, urgency}`（解析后填） |
| items | JSONB | | '[]' | 结构化子命令数组（schema 见下）；**用 JSONB 不建子表**：子命令生命周期与父命令一致、按局回放整体读取，无跨命令查询需求 |
| status | order_status_enum | | 'SUBMITTED' | SUBMITTED/PARSING/PARSED/ACCEPTED/REJECTED/DISPATCHED/DELAYED/EXECUTED/CANCELLED |
| priority | order_priority_enum | | 'NORMAL' | LOW/NORMAL/HIGH/URGENT |
| capacity_cost | SMALLINT | ✓ | | 机要科容量消耗（ACCEPTED 时结算） |
| council_meeting_id | UUID | ✓ | | FK council_meetings(id)（source=COUNCIL_RESOLUTION 时） |
| reject_reason | TEXT | ✓ | | |
| parse_llm_call_id | BIGINT | ✓ | | FK llm_call_logs(id) |
| created_at / updated_at | TIMESTAMPTZ | | now() | |

`items[]` 元素 schema（与 agent 输出 orders[] 同构，persona-schema 行为输出）：

```json
{
  "item_id": "i1",
  "target_unit": "red_3_corps",
  "action": "ATTACK",
  "location": "qinggangpo",
  "priority": "HIGH",
  "constraints": ["避免无谓伤亡"],
  "assigned_commander": "peng_dehuai"
}
```

索引：`(session_id, turn)`；`(session_id, status)`。

### 2.16 telegrams —— 电文（BIGSERIAL）

用途：将领回电、系统电文、敌情电文、会议发言、旁白的统一收件箱；前端电报面板按 `(session_id, id)` 增量拉取。
关键查询：`(session_id, id > :cursor)` 增量；`(session_id, turn, kind)`。

| 列 | 类型 | 可空 | 默认 | 说明 |
|---|---|---|---|---|
| id | BIGSERIAL | | | PK |
| session_id | UUID | | | FK game_sessions(id) |
| turn | SMALLINT | | | |
| kind | telegram_kind_enum | | | COMMANDER_REPLY/SYSTEM_BULLETIN/INTEL_REPORT/COUNCIL_STATEMENT/NARRATOR/SAFETY_NOTICE/ORDER_CONFIRM |
| sender_commander_key | VARCHAR(64) | ✓ | | FK commanders(commander_key)；系统电文 NULL |
| sender_label | VARCHAR(64) | | | 展示署名：「彭德怀」「军委二局」「参谋部」 |
| body_md | TEXT | | | 电文正文（半白话电报体） |
| payload | JSONB | | '{}' | agent 结构化输出全文（persona-schema 行为输出 JSON），系统电文为 '{}'。**可选字段 `tone`**：枚举 `CALM`/`GRAVE`/`INTENSE`，缺省 `CALM`，用途=前端立绘表情切换（sandbox-visual-spec §11.3）；由 AgentRuntime/规则引擎按电文语气写入，非 LLM 输出必填项 |
| historical_note | VARCHAR(64) | | '剧情化回电，非史实原话' | AI 生成台词强制标注（conventions §8-1）；史实电文/旁白填 '史实电文（有来源）' 并配 claim_refs |
| claim_refs | JSONB | | '[]' | 引用的 claim_key 数组（史实电文必非空——应用层校验） |
| order_id | UUID | ✓ | | FK orders(id) |
| intel_report_id | UUID | ✓ | | FK intel_reports(id) |
| council_meeting_id | UUID | ✓ | | FK council_meetings(id) |
| llm_call_log_id | BIGINT | ✓ | | FK llm_call_logs(id) |
| is_read | BOOLEAN | | false | 前端已读（唯一允许 UPDATE 的列） |
| created_at | TIMESTAMPTZ | | now() | |

索引：`(session_id, id)`；`(session_id, turn, kind)`。

### 2.17 council_meetings —— 军委会议

用途：ai-agents §8 会议七步流程的持久化；锁定快照防止议题漂移。
关键查询：`(session_id, turn)`；活跃会议单取。

| 列 | 类型 | 可空 | 默认 | 说明 |
|---|---|---|---|---|
| id | UUID | | gen_random_uuid() | PK |
| session_id | UUID | | | FK game_sessions(id) |
| turn | SMALLINT | | | |
| topic | council_topic_enum | | | NORTH_PLAN/CONTINUE_ASSAULT/WITHDRAW/CROSS_WEST/REDEPLOY/INTEL_REVIEW/OTHER |
| topic_detail | VARCHAR(200) | ✓ | | 玩家补充议题文本 |
| status | council_status_enum | | 'CONVENED' | CONVENED/IN_PROGRESS/RESOLVED/FAILED/CANCELLED |
| locked_snapshot_id | UUID | | | FK game_state_snapshots(id)（kind=COUNCIL_LOCK） |
| attendee_keys | JSONB | | '[]' | 与会 commander_key 数组 |
| staff_summary_md | TEXT | ✓ | | 参谋层事实摘要（步骤3） |
| synthesis | JSONB | | '{}' | DebateRoom 汇总：`{conflicts:[], risks:[], options:[{option_id,label,summary,supporters:[],order_items:[]}], recommendation}` |
| resolution | JSONB | ✓ | | `{chosen_option_id, decree_text, order_id}`（玩家拍板后） |
| capacity_cost | SMALLINT | | 3 | config.signal_capacity.council_cost |
| fallback_applied | BOOLEAN | | false | 会议 LLM 失败降级（只剩摘要+3 按钮方案，ai-agents §12） |
| convened_at | TIMESTAMPTZ | | now() | |
| resolved_at | TIMESTAMPTZ | ✓ | | |
| created_at / updated_at | TIMESTAMPTZ | | now() | |

索引：`(session_id, turn)`；发言记录不在本表——每条发言 = telegrams(kind=COUNCIL_STATEMENT, council_meeting_id=本表 id) + game_events(COUNCIL_STATEMENT)。

### 2.18 game_events —— 事件溯源主表（BIGSERIAL，append-only）

结构列如下；**深度设计（seq 分配、幂等、visibility、payload schema 全集）见 §4**。

| 列 | 类型 | 可空 | 默认 | 说明 |
|---|---|---|---|---|
| id | BIGSERIAL | | | PK（物理序，无业务语义） |
| session_id | UUID | | | FK game_sessions(id) |
| seq | BIGINT | | | 会话内单调业务序号，从 1 起 |
| turn | SMALLINT | | | 发生回合 |
| event_type | VARCHAR(64) | | | §4.5 全集；应用层常量校验，非 PG enum |
| actor | event_actor_enum | | | PLAYER/RULE_ENGINE/AGENT/SYSTEM/SAFETY |
| visibility | event_visibility_enum | | 'PLAYER' | PLAYER/REVIEW/SERVER（§4.4/§6） |
| payload | JSONB | | '{}' | 按 event_type 的 schema（§4.5） |
| idempotency_key | VARCHAR(300) | ✓ | | 批次头事件携带；部分唯一索引去重（§4.3）。列宽 300：api-contract 组合键 `api:{endpoint_tag}:{session_id}:{≤200 客户端 key}` 最长约 255，200 会溢出（MAJOR-9 裁决） |
| caused_by_seq | BIGINT | ✓ | | 因果链：触发本事件的事件 seq |
| created_at | TIMESTAMPTZ | | now() | |

约束/索引：`UNIQUE(session_id, seq)`；`UNIQUE INDEX uq_events_idem ON game_events(idempotency_key) WHERE idempotency_key IS NOT NULL`；`INDEX(session_id, turn)`；`INDEX(session_id, event_type)`。
**append-only 由触发器强制**（§9 迁移内建）：`BEFORE UPDATE OR DELETE ON game_events → RAISE EXCEPTION 'game_events is append-only'`。

### 2.19 replays —— 回放/分享

用途：复盘报告（AAR）+ 可分享时间线。`timeline` **只允许由 visibility IN ('PLAYER','REVIEW') 的事件生成**（生成器函数签名只接受过滤后的事件流，§6.4）。
关键查询：share_code 公开读；session_id 单取。

| 列 | 类型 | 可空 | 默认 | 说明 |
|---|---|---|---|---|
| id | UUID | | gen_random_uuid() | PK |
| session_id | UUID | | | FK game_sessions(id)，UNIQUE（一局一回放） |
| share_code | VARCHAR(16) | | | UNIQUE；10 位 Crockford base32（去 I/L/O/U），碰撞重试 |
| title | VARCHAR(64) | | | |
| summary_md | TEXT | | | 复盘摘要 |
| report | JSONB | | | AAR：`{score, ending_type, counterfactual_zone, divergences:[{turn,node_key,player_line,historical_line,claim_refs}], anchors, casualty_presentation}`；divergences ≥3（scenario-mvp §11） |
| timeline | JSONB | | | 压缩事件流 `[{seq,turn,event_type,summary,at}]`（仅 PLAYER/REVIEW 事件） |
| ending_type | ending_type_enum | | | 冗余自 session |
| counterfactual_zone | counterfactual_zone_enum | | | 冗余；YELLOW 前端强制显示「非史实推演」水印 |
| is_public | BOOLEAN | | false | 研究模式局的领袖自由对话不入 timeline（compliance §6） |
| view_count | INTEGER | | 0 | |
| published_at | TIMESTAMPTZ | ✓ | | |
| created_at / updated_at | TIMESTAMPTZ | | now() | |

### 2.20 llm_call_logs —— LLM 调用日志（BIGSERIAL）

用途：ai-agents §14 全字段；成本追踪从第一天就位；缓存命中分析。
关键查询：`(session_id)` 单局成本汇总；`(created_at)` 日报；`(state_hash, prompt_hash)` 缓存分析。

| 列 | 类型 | 可空 | 默认 | 说明 |
|---|---|---|---|---|
| id | BIGSERIAL | | | PK |
| user_id | UUID | ✓ | | FK users(id) |
| session_id | UUID | ✓ | | FK game_sessions(id)；离线批任务可 NULL |
| commander_key | VARCHAR(64) | ✓ | | FK commanders(commander_key) |
| task_name | VARCHAR(64) | | | Celery 任务名（parse_player_order/run_commander_agents/…） |
| provider | VARCHAR(16) | | | DEEPSEEK / QWEN |
| model | VARCHAR(64) | | | deepseek-chat / qwen-plus / qwen-turbo |
| prompt_key | VARCHAR(64) | ✓ | | |
| prompt_version | VARCHAR(32) | ✓ | | |
| prompt_hash | CHAR(64) | | | sha256(渲染后 prompt) |
| state_hash | CHAR(64) | ✓ | | 对应 snapshot.state_hash（缓存 key 成分，ai-agents §10） |
| cache_hit | BOOLEAN | | false | 命中则 tokens/cost 记 0，仍落一行 |
| request_summary | TEXT | ✓ | | **脱敏摘要**，不存用户原文全文（ai-agents §14） |
| response_json | JSONB | ✓ | | agent 结构化输出（成功时） |
| schema_valid | BOOLEAN | ✓ | | |
| schema_error | TEXT | ✓ | | |
| retry_count | SMALLINT | | 0 | |
| fallback_level | SMALLINT | | 0 | 0=正常 1=修复重试 2=模板 3=史实电文/规则建议 |
| status | llm_call_status_enum | | | OK/TIMEOUT/HTTP_ERROR/SCHEMA_FAIL/SAFETY_BLOCKED/CANCELLED |
| prompt_tokens | INTEGER | | 0 | |
| completion_tokens | INTEGER | | 0 | |
| cost_yuan | NUMERIC(12,6) | | 0 | 按 §7 config.llm.pricing 计算 |
| latency_ms | INTEGER | ✓ | | |
| safety_action | safety_action_enum | ✓ | | 本次调用触发的安全动作 |
| created_at | TIMESTAMPTZ | | now() | |

索引：`(session_id)`；`(user_id, created_at)`；`(created_at)`；`(state_hash, prompt_hash)`。

### 2.21 safety_audit_logs —— 内容安全审计（BIGSERIAL，理由见 §1.2）

用途：被拦截内容、触发规则、处置动作；compliance §5 三层过滤（输入分类/输出审查/落库巡检）各写一行。
关键查询：`(session_id)`；`(action)` 统计 L1-L4 分布；`(user_id, created_at)` 累犯识别（L4 依据）。

| 列 | 类型 | 可空 | 默认 | 说明 |
|---|---|---|---|---|
| id | BIGSERIAL | | | PK |
| user_id | UUID | | | FK users(id) |
| session_id | UUID | ✓ | | FK game_sessions(id) |
| direction | safety_direction_enum | | | INPUT / OUTPUT |
| stage | safety_stage_enum | | | INPUT_CLASSIFY / OUTPUT_REVIEW / POST_AUDIT |
| content_masked | TEXT | | | **脱敏后**文本（高危词打码），原文不落库 |
| content_hash | CHAR(64) | | | sha256(原文)，追责比对用 |
| matched_rules | JSONB | | '[]' | 命中的词表/规则标签数组 |
| classifier_model | VARCHAR(64) | ✓ | | qwen-turbo（词表命中时 NULL） |
| action | safety_action_enum | | | L1_REMIND/L2_REWRITE/L3_FALLBACK/L4_RELIEVE |
| final_text | TEXT | ✓ | | L2 改写后/L3 回退电文 |
| llm_call_log_id | BIGINT | ✓ | | FK llm_call_logs(id) |
| telegram_id | BIGINT | ✓ | | FK telegrams(id)（OUTPUT 拦截对应电文） |
| created_at | TIMESTAMPTZ | | now() | |

索引：`(session_id)`；`(user_id, created_at)`；`(action)`。

### 2.22 player_memories —— 长期记忆（默认关闭）

用途：ai-agents §9 三层记忆；摘要化入库，不存完整长对话；公开/研究模式分开存。
关键查询：`(user_id, scope, runtime_mode)`；按 commander_key 取印象。

| 列 | 类型 | 可空 | 默认 | 说明 |
|---|---|---|---|---|
| id | UUID | | gen_random_uuid() | PK |
| user_id | UUID | | | FK users(id) ON DELETE CASCADE |
| scope | memory_scope_enum | | | SESSION / COMMANDER / PROFILE |
| runtime_mode | memory_mode_enum | | 'PUBLIC' | PUBLIC / RESEARCH（分开存，互不读取） |
| session_id | UUID | ✓ | | scope=SESSION 时必填（CHECK） |
| commander_key | VARCHAR(64) | ✓ | | scope=COMMANDER 时必填（CHECK） |
| summary | TEXT | | | 摘要文本（「多次强攻」「善于止损」） |
| payload | JSONB | | '{}' | 结构化特征 `{traits:[], counters:{assault_orders:5,...}}` |
| expires_at | TIMESTAMPTZ | ✓ | | |
| created_at / updated_at | TIMESTAMPTZ | | now() | |

约束：`CHECK (scope <> 'SESSION' OR session_id IS NOT NULL)`；`CHECK (scope <> 'COMMANDER' OR commander_key IS NOT NULL)`；
部分唯一索引：`UNIQUE(user_id, runtime_mode, commander_key) WHERE scope='COMMANDER'`；`UNIQUE(user_id, runtime_mode) WHERE scope='PROFILE'`；`UNIQUE(user_id, runtime_mode, session_id) WHERE scope='SESSION'`。

---

## 3. 枚举全集

### 3.1 conventions.md 既有枚举（照录，禁止改名/改值）

| PG 枚举类型 | 值 | 出处 |
|---|---|---|
| session_status_enum | CREATED, BRIEFING, ORDERING, AI_CONSULTING, RESOLVING, BATTLE_THEATER, WAITING_PLAYER, REVIEW, FINISHED_VICTORY, FINISHED_FAILURE, PLAYER_RELIEVED | conventions §6 |
| game_mode_enum | NOVICE, STANDARD, HISTORICAL, RESEARCH | conventions §6 |
| order_action_enum | MARCH, ATTACK, DEFEND, RECON, WITHDRAW, PREPARE_CROSSING, RESERVE, FEINT, REST | conventions §6 |
| order_priority_enum | LOW, NORMAL, HIGH, URGENT | conventions §6 |
| agent_intent_enum | ACCEPT, ADVISE, OBJECT, REQUEST_INTEL, REQUEST_MEETING, SPLIT_ORDER, DELAY, REFUSE | conventions §6 |
| intel_source_enum | RADIO_INTERCEPT, SCOUT, PRISONER, LOCAL_REPORT, FRONTLINE_CONTACT | conventions §6 |
| safety_action_enum | L1_REMIND, L2_REWRITE, L3_FALLBACK, L4_RELIEVE | conventions §6 |
| ending_type_enum | HISTORICAL, EXCELLENT, MASTERSTROKE, PYRRHIC, DEFEAT, RELIEVED | conventions §6 |
| counterfactual_zone_enum | GREEN, YELLOW, RED | conventions §6 |
| side_enum | RED, CHUAN, QIAN, CENTRAL（NEUTRAL 预留，首版建类型时即包含，避免日后 ALTER TYPE） | conventions §3 |
| echelon_enum | HQ, CORPS, DIVISION, REGIMENT, GROUP, GARRISON, REMNANT, OFFMAP, COMMAND | conventions §3 |
| agent_mode_enum | LLM_REALTIME, LLM_TEMPLATE, SCRIPTED_PUBLIC, LLM_RESEARCH, RULE_CLOCK, RULE_WEAK, EVENT_SOURCE | conventions §4 |

### 3.2 本文档新增枚举（建表需要；已列入 §3.3 增补建议回写 conventions）

| PG 枚举类型 | 值 | 用途 |
|---|---|---|
| user_kind_enum | GUEST, REGISTERED | users.kind |
| user_status_enum | ACTIVE, BANNED, DELETED | users.status |
| scenario_status_enum | DRAFT, ACTIVE, ARCHIVED | scenarios.status |
| location_type_enum | TOWN, BATTLEFIELD, HIGHGROUND, STRONGPOINT, PASS, FERRY, CITY, EXIT | conventions §2「类型」列的枚举化 |
| unit_posture_enum | MARCH, ATTACK, DEFEND, RECON, WITHDRAW, PREPARE_CROSSING, RESERVE, FEINT, REST | units.posture；**与 order_action_enum 同值域**（命令被接受后 1:1 映射为姿态，独立类型以防未来分叉） |
| order_source_enum | NATURAL_LANGUAGE, TELEGRAM_PANEL, MAP_ACTION, BUTTON, COUNCIL_RESOLUTION | orders.source |
| order_status_enum | SUBMITTED, PARSING, PARSED, ACCEPTED, REJECTED, DISPATCHED, DELAYED, EXECUTED, CANCELLED | orders.status |
| telegram_kind_enum | COMMANDER_REPLY, SYSTEM_BULLETIN, INTEL_REPORT, COUNCIL_STATEMENT, NARRATOR, SAFETY_NOTICE, ORDER_CONFIRM | telegrams.kind |
| council_topic_enum | NORTH_PLAN, CONTINUE_ASSAULT, WITHDRAW, CROSS_WEST, REDEPLOY, INTEL_REVIEW, OTHER | council_meetings.topic（scenario-mvp §2 回合7 四选项 + 调兵 + 情报复核） |
| council_status_enum | CONVENED, IN_PROGRESS, RESOLVED, FAILED, CANCELLED | council_meetings.status |
| snapshot_kind_enum | TURN_START, TURN_END, COUNCIL_LOCK, MANUAL, FINAL | game_state_snapshots.kind |
| event_actor_enum | PLAYER, RULE_ENGINE, AGENT, SYSTEM, SAFETY | game_events.actor |
| event_visibility_enum | PLAYER, REVIEW, SERVER | game_events.visibility（§4.4） |
| weather_enum | CLEAR, LIGHT_RAIN, RAIN, FOG | snapshot.state.weather；1 月黔北阴冷天况的艺术化集合 |
| memory_scope_enum | SESSION, COMMANDER, PROFILE | player_memories.scope |
| memory_mode_enum | PUBLIC, RESEARCH | player_memories.runtime_mode |
| claim_category_enum | EVENT, DATE, LOCATION, PERSON, STRENGTH, CASUALTY, QUOTE, ARTIFACT | historical_claims.category |
| claim_status_enum | DRAFT, REVIEWED, FROZEN | historical_claims.review_status |
| source_level_enum | A, B, C | historical_claims.source_level_best（compliance §9 来源分级） |
| safety_direction_enum | INPUT, OUTPUT | safety_audit_logs.direction |
| safety_stage_enum | INPUT_CLASSIFY, OUTPUT_REVIEW, POST_AUDIT | safety_audit_logs.stage（compliance §5 三层） |
| llm_call_status_enum | OK, TIMEOUT, HTTP_ERROR, SCHEMA_FAIL, SAFETY_BLOCKED, CANCELLED | llm_call_logs.status |

### 3.3 conventions 增补建议（集中回写清单，**不换名不改义**）

1. **新增 PG 枚举 22 个**：§3.2 全表，建议并入 conventions §6。
2. **event_type 增补 6 个**（并入 conventions §6 基础集）：
   `ORDER_DELAYED`、`ORDER_GARBLED`、`ORDER_LOST`（technical-design §11「命令过载会导致延迟、误传、丢失」在事件层的落点）、`WEATHER_CHANGED`、`REPLAY_GENERATED`、`LLM_FALLBACK_APPLIED`（ai-agents §12 降级的可回放记录）。
3. **干预 key 注册**（字符串常量，非 PG enum）：`COMMIT_CADRE_REGIMENT`、`ZHU_DE_FRONTLINE`、`RECALL_RED_2_DIVISION`、`CONTINUE_ASSAULT`、`PARTIAL_WITHDRAW`、`PREPARE_WEST_CROSSING`（scenario-mvp §6 六项干预）。
4. **战术剧场内部节点 key**（非 location_id，仅 battle_theater 用）：`red5_line`（红五军团阵地）、`hq_position`（军委指挥所）、`ferry_road`（赤水河渡口方向）；其余四个战术节点直接复用 location_id：`qinggangpo`、`yingpengding`、`yongansi`、`loufengya`。
5. **拒单原因码 reason_code**（ORDER_REJECTED payload 用）：`OUT_OF_SCOPE`、`UNKNOWN_LOCATION`、`UNKNOWN_UNIT`、`CAPACITY_EXCEEDED`、`SAFETY_BLOCKED`、`INVALID_STATE`。

---

## 4. game_events 深度设计

### 4.1 append-only 纪律

- 只 INSERT。UPDATE/DELETE 被迁移内建触发器拒绝（§2.18/§9）。写错事件 = 追加补偿事件（如 `RESOURCE_CHANGED` 负向修正），不改历史。
- **事件是唯一事实源**：units/game_sessions/intel_reports 等行的状态列都是事件的物化投影；写投影必须与写事件同一 DB 事务。回放测试（technical-design §13）：从 seq=1 reduce 到任意 seq，必须与该点 snapshot 完全一致。
- 事件不删除、不随用户注销级联（§1.4 审计要求）。

### 4.2 (session_id, seq) 单调分配

- `game_sessions.last_event_seq` 是唯一分配器。写事件批次的事务内：
  ```sql
  UPDATE game_sessions SET last_event_seq = last_event_seq + :n
  WHERE id = :session_id RETURNING last_event_seq;   -- 行锁串行化，返回区间尾
  ```
  批内事件依次占用 `[tail-n+1, tail]`；与事件 INSERT 同事务提交，故 `UNIQUE(session_id, seq)` 永不冲突、无空洞。
- 单 worker 单事务写一个批次；API 进程与 worker 抢锁靠此行锁 + Redis 战局锁（`lock:session:{id}`，TTL 30s）双保险。
- `caused_by_seq` 记因果（如 CASUALTIES_APPLIED.caused_by_seq = 触发它的 BATTLE_TICK.seq），复盘"3 个以上关键分歧点"靠因果链回溯。

### 4.3 幂等键（Celery 去重）

- 格式：`{task_name}:{session_id}:{scope}`，示例：
  - `resolve_turn:7f9c...:turn=5`
  - `run_commander_agents:7f9c...:turn=5:order=ord-uuid:cmd=peng_dehuai`
  - `resolve_battle:7f9c...:turn=5:engagement=qgp-1:tick=12`
  - `generate_replay:7f9c...`（另有 replays.session_id UNIQUE 兜底）
- 用法：每个会写事件的 Celery 任务，其**批次头事件**（该任务写的第一条）携带 idempotency_key；执行开头 `INSERT ... ON CONFLICT (idempotency_key) DO NOTHING RETURNING id`——插不进去说明本任务（含 retry 同 celery_task_id 场景）已成功执行过，直接返回既有结果，**绝不二次写批次**。批次尾事件写完才提交事务，故"半批次"不可能可见。
- 纪律来源：Celery retry 复用同一 task_id，无脑 INSERT 会 UniqueViolation 假错（全局经验）；本设计把 UniqueViolation 变成显式短路分支。

### 4.4 visibility 三档（情报双轨的事件层基础，§6 配合）

| 值 | 何时可见 | 用途 |
|---|---|---|
| PLAYER | 实时（WS 推送 + 事件接口 + 回放） | 玩家应看到的一切 |
| REVIEW | 仅 REVIEW/FINISHED 之后（复盘揭示） | 误译真相、敌真实兵力线、ORDER_GARBLED/LOST 真相 |
| SERVER | 永不出网（含复盘也只出加工结论，不出原始行） | 引擎内部推导、敌方 AI 决策依据 |

查询构造器强制：进行中 `WHERE visibility='PLAYER'`；复盘 `WHERE visibility IN ('PLAYER','REVIEW')`；不存在返回 SERVER 行的玩家端 SQL 路径（§6.4）。

### 4.5 event_type 全集：payload JSON Schema + 示例

公共 `$defs`（各 schema 复用，此处一次性给出）：

```json
{
  "$defs": {
    "UnitKey":      {"type": "string", "pattern": "^[a-z0-9_]+$"},
    "LocationKey":  {"type": "string", "pattern": "^[a-z0-9_]+$"},
    "CommanderKey": {"type": "string", "pattern": "^[a-z0-9_]+$"},
    "Uuid":         {"type": "string", "format": "uuid"},
    "Pct":          {"type": "integer", "minimum": 0, "maximum": 100},
    "GameTime":     {"type": "string", "pattern": "^1935-01-2[4-9]T[0-2][0-9]:[0-5][0-9]$"},
    "March": {
      "type": "object", "required": ["path", "leg_index", "leg_progress"],
      "properties": {
        "path": {"type": "array", "items": {"$ref": "#/$defs/LocationKey"}, "minItems": 2},
        "leg_index": {"type": "integer", "minimum": 0},
        "leg_progress": {"type": "number", "minimum": 0, "maximum": 1},
        "speed_kmh": {"type": "number"}, "eta_hours": {"type": "number"},
        "night": {"type": "boolean"}, "forced": {"type": "boolean"}
      }
    },
    "OrderItem": {
      "type": "object", "required": ["item_id", "target_unit", "action"],
      "properties": {
        "item_id": {"type": "string"},
        "target_unit": {"$ref": "#/$defs/UnitKey"},
        "action": {"enum": ["MARCH","ATTACK","DEFEND","RECON","WITHDRAW","PREPARE_CROSSING","RESERVE","FEINT","REST"]},
        "location": {"$ref": "#/$defs/LocationKey"},
        "priority": {"enum": ["LOW","NORMAL","HIGH","URGENT"]},
        "constraints": {"type": "array", "items": {"type": "string"}},
        "assigned_commander": {"$ref": "#/$defs/CommanderKey"}
      }
    },
    "Estimate": {
      "type": "object", "required": ["scale_text"],
      "properties": {
        "scale_text": {"type": "string"}, "troop_low": {"type": "integer"}, "troop_high": {"type": "integer"},
        "direction": {"type": "string"}, "eta_hours": {"type": "number"}, "composition_note": {"type": "string"}
      }
    }
  }
}
```

以下逐一列出 **41 个 event_type**（33 个 conventions 基础集 + 6 个增补（§3.3-2）+ 2 个 api-contract 附录 A 增补：SESSION_SURRENDERED、INTEL_VERIFY_REQUESTED）。每条给出：默认 actor / visibility、payload schema（省略 `"type":"object"` 外层以外的样板，`required` 全列）、示例。

---

#### 1. SESSION_CREATED（SYSTEM / PLAYER）
Schema：`required: [user_id, scenario_code, scenario_version, mode, rng_seed]`
```json
{"properties": {"user_id": {"$ref": "#/$defs/Uuid"}, "scenario_code": {"type": "string"},
 "scenario_version": {"type": "string"}, "mode": {"enum": ["NOVICE","STANDARD","HISTORICAL","RESEARCH"]},
 "rng_seed": {"type": "integer"}}}
```
示例：
```json
{"user_id": "b1a2c3d4-0000-4000-8000-000000000001", "scenario_code": "yidu_chishui",
 "scenario_version": "1.0.0", "mode": "STANDARD", "rng_seed": 193501241}
```

#### 2. TURN_STARTED（RULE_ENGINE / PLAYER）
Schema：`required: [turn, node_key, game_date_label, weather, available_interventions]`
```json
{"properties": {"turn": {"type": "integer"}, "node_key": {"type": "string"},
 "game_date_label": {"type": "string"}, "weather": {"enum": ["CLEAR","LIGHT_RAIN","RAIN","FOG"]},
 "available_interventions": {"type": "array", "items": {"type": "string"}}}}
```
示例：
```json
{"turn": 5, "node_key": "tucheng_bloody_morning", "game_date_label": "1935-01-28 上午",
 "weather": "FOG", "available_interventions": ["COMMIT_CADRE_REGIMENT", "ZHU_DE_FRONTLINE", "RECALL_RED_2_DIVISION"]}
```

#### 3. BRIEFING_SHOWN（SYSTEM / PLAYER）
Schema：`required: [turn, node_key, briefing_ref]`，`claim_refs` 可选。
```json
{"properties": {"turn": {"type": "integer"}, "node_key": {"type": "string"},
 "briefing_ref": {"type": "string"}, "claim_refs": {"type": "array", "items": {"type": "string"}}}}
```
示例：
```json
{"turn": 1, "node_key": "occupy_tucheng", "briefing_ref": "scenario_nodes/occupy_tucheng/briefing_md",
 "claim_refs": ["tucheng_occupied_0124"]}
```

#### 4. INTEL_RECEIVED（RULE_ENGINE / PLAYER）
Schema：`required: [intel_report_id, source, headline, estimate, confidence]`
```json
{"properties": {"intel_report_id": {"$ref": "#/$defs/Uuid"},
 "source": {"enum": ["RADIO_INTERCEPT","SCOUT","PRISONER","LOCAL_REPORT","FRONTLINE_CONTACT"]},
 "subject_unit_key": {"$ref": "#/$defs/UnitKey"}, "location_key": {"$ref": "#/$defs/LocationKey"},
 "headline": {"type": "string"}, "estimate": {"$ref": "#/$defs/Estimate"},
 "confidence": {"$ref": "#/$defs/Pct"}, "telegram_id": {"type": "integer"}}}
```
示例（回合 3 误译情报的玩家侧事件——注意 payload 里只有显示值）：
```json
{"intel_report_id": "aa10c3d4-0000-4000-8000-00000000a301", "source": "RADIO_INTERCEPT",
 "subject_unit_key": "guo_xunqi_group", "location_key": "xishui_donghuang",
 "headline": "军委二局截获：川军追兵约四个团，向土城方向推进",
 "estimate": {"scale_text": "约4个团", "troop_low": 5000, "troop_high": 6500, "direction": "西向土城", "eta_hours": 20},
 "confidence": 82, "telegram_id": 118}
```

#### 5. INTEL_MISTRANSLATED（RULE_ENGINE / **SERVER**，复盘时以 REVIEW 补发揭示副本）
Schema：`required: [intel_report_id, real_troop, displayed_low, displayed_high, multiplier, confidence_inflation, rule_ref]`
```json
{"properties": {"intel_report_id": {"$ref": "#/$defs/Uuid"}, "real_troop": {"type": "integer"},
 "displayed_low": {"type": "integer"}, "displayed_high": {"type": "integer"},
 "multiplier": {"type": "number"}, "confidence_inflation": {"type": "integer"},
 "rule_ref": {"type": "string"}}}
```
示例：
```json
{"intel_report_id": "aa10c3d4-0000-4000-8000-00000000a301", "real_troop": 10000,
 "displayed_low": 5000, "displayed_high": 6500, "multiplier": 0.6,
 "confidence_inflation": 15, "rule_ref": "scenario-mvp#7 tucheng_enemy_strength"}
```

#### 6. INTEL_VERIFIED（RULE_ENGINE / PLAYER）
Schema：`required: [intel_report_id, method, capacity_cost, old_confidence, new_confidence]`；`superseding_report_id`、`corrected_estimate` 可选（复核成功才有）。
```json
{"properties": {"intel_report_id": {"$ref": "#/$defs/Uuid"},
 "method": {"enum": ["RADIO_INTERCEPT","SCOUT","PRISONER","LOCAL_REPORT","FRONTLINE_CONTACT"]},
 "capacity_cost": {"type": "integer"}, "old_confidence": {"$ref": "#/$defs/Pct"},
 "new_confidence": {"$ref": "#/$defs/Pct"}, "corrected_estimate": {"$ref": "#/$defs/Estimate"},
 "superseding_report_id": {"$ref": "#/$defs/Uuid"}}}
```
示例：
```json
{"intel_report_id": "aa10c3d4-0000-4000-8000-00000000a301", "method": "PRISONER",
 "capacity_cost": 2, "old_confidence": 82, "new_confidence": 55,
 "corrected_estimate": {"scale_text": "恐不止四团，或有旅级建制", "troop_low": 8000, "troop_high": 12000},
 "superseding_report_id": "aa10c3d4-0000-4000-8000-00000000a302"}
```

#### 7. ORDER_SUBMITTED（PLAYER / PLAYER）
Schema：`required: [order_id, source, priority]`；`raw_text_excerpt`（≤120 字，安全过滤后）、`map_refs` 可选。
```json
{"properties": {"order_id": {"$ref": "#/$defs/Uuid"},
 "source": {"enum": ["NATURAL_LANGUAGE","TELEGRAM_PANEL","MAP_ACTION","BUTTON","COUNCIL_RESOLUTION"]},
 "raw_text_excerpt": {"type": "string", "maxLength": 120},
 "map_refs": {"type": "array", "items": {"type": "string"}},
 "priority": {"enum": ["LOW","NORMAL","HIGH","URGENT"]}}}
```
示例：
```json
{"order_id": "cc20c3d4-0000-4000-8000-00000000c401", "source": "NATURAL_LANGUAGE",
 "raw_text_excerpt": "命令彭德怀继续压住青杠坡，干部团准备投入", "map_refs": ["qinggangpo", "cadre_regiment"], "priority": "HIGH"}
```

#### 8. ORDER_PARSED（AGENT / PLAYER）
Schema：`required: [order_id, player_intent, items, parse_confidence, fallback_level]`
```json
{"properties": {"order_id": {"$ref": "#/$defs/Uuid"},
 "player_intent": {"type": "object", "required": ["intent", "urgency"], "properties": {
   "raw_text": {"type": "string"}, "map_refs": {"type": "array", "items": {"type": "string"}},
   "intent": {"type": "string"}, "constraints": {"type": "array", "items": {"type": "string"}},
   "urgency": {"enum": ["LOW","NORMAL","HIGH","URGENT"]}}},
 "items": {"type": "array", "items": {"$ref": "#/$defs/OrderItem"}},
 "parse_confidence": {"type": "number"}, "llm_call_log_id": {"type": "integer"},
 "fallback_level": {"type": "integer"}}}
```
示例：
```json
{"order_id": "cc20c3d4-0000-4000-8000-00000000c401",
 "player_intent": {"raw_text": "命令彭德怀继续压住青杠坡，干部团准备投入", "map_refs": ["qinggangpo","cadre_regiment"],
   "intent": "attack_with_reserve", "constraints": ["avoid_high_casualties"], "urgency": "HIGH"},
 "items": [
   {"item_id": "i1", "target_unit": "red_3_corps", "action": "ATTACK", "location": "qinggangpo", "priority": "HIGH", "assigned_commander": "peng_dehuai"},
   {"item_id": "i2", "target_unit": "cadre_regiment", "action": "RESERVE", "location": "tucheng", "priority": "NORMAL", "assigned_commander": "chen_geng"}],
 "parse_confidence": 0.91, "llm_call_log_id": 2041, "fallback_level": 0}
```

#### 9. ORDER_ACCEPTED（RULE_ENGINE / PLAYER）
Schema：`required: [order_id, item_ids, capacity_cost, effective_turn]`
```json
{"properties": {"order_id": {"$ref": "#/$defs/Uuid"}, "item_ids": {"type": "array", "items": {"type": "string"}},
 "capacity_cost": {"type": "integer"}, "effective_turn": {"type": "integer"}}}
```
示例：
```json
{"order_id": "cc20c3d4-0000-4000-8000-00000000c401", "item_ids": ["i1", "i2"], "capacity_cost": 5, "effective_turn": 5}
```

#### 10. ORDER_REJECTED（RULE_ENGINE / PLAYER）
Schema：`required: [order_id, reason_code, detail]`（reason_code 见 §3.3-5）
```json
{"properties": {"order_id": {"$ref": "#/$defs/Uuid"},
 "reason_code": {"enum": ["OUT_OF_SCOPE","UNKNOWN_LOCATION","UNKNOWN_UNIT","CAPACITY_EXCEEDED","SAFETY_BLOCKED","INVALID_STATE"]},
 "detail": {"type": "string"}}}
```
示例：
```json
{"order_id": "cc20c3d4-0000-4000-8000-00000000c402", "reason_code": "CAPACITY_EXCEEDED",
 "detail": "本回合机要科容量已用尽（10/10），命令未能发出。"}
```

#### 11. CAPACITY_CONSUMED（RULE_ENGINE / PLAYER）
Schema：`required: [cost, used_after, capacity, overloaded]`；`order_id`/`council_meeting_id` 二选一可选；`delay_chance` 过载时必填。
```json
{"properties": {"order_id": {"$ref": "#/$defs/Uuid"}, "council_meeting_id": {"$ref": "#/$defs/Uuid"},
 "cost": {"type": "integer"}, "used_after": {"type": "integer"}, "capacity": {"type": "integer"},
 "overloaded": {"type": "boolean"}, "delay_chance": {"type": "number"}}}
```
示例：
```json
{"order_id": "cc20c3d4-0000-4000-8000-00000000c401", "cost": 5, "used_after": 11, "capacity": 10,
 "overloaded": true, "delay_chance": 0.08}
```

#### 12. COMMANDER_ADVICE（AGENT / PLAYER）
Schema：`required: [commander_key, intent, summary, confidence, telegram_id]`
```json
{"properties": {"commander_key": {"$ref": "#/$defs/CommanderKey"}, "order_id": {"$ref": "#/$defs/Uuid"},
 "telegram_id": {"type": "integer"}, "intent": {"enum": ["ACCEPT","ADVISE","OBJECT","REQUEST_INTEL","REQUEST_MEETING","SPLIT_ORDER","DELAY","REFUSE"]},
 "summary": {"type": "string"}, "confidence": {"type": "number"}, "llm_call_log_id": {"type": "integer"}}}
```
示例：
```json
{"commander_key": "liu_bocheng", "order_id": "cc20c3d4-0000-4000-8000-00000000c401", "telegram_id": 121,
 "intent": "ADVISE", "summary": "敌情来源单一，建议先以红二师回援和渡口准备作双保险", "confidence": 0.78, "llm_call_log_id": 2044}
```

#### 13. COMMANDER_OBJECTION（AGENT / PLAYER）
Schema：在 COMMANDER_ADVICE 之上追加 `required: [risks]`；`suggested_alternative` 可选（OrderItem 数组）。
```json
{"properties": {"commander_key": {"$ref": "#/$defs/CommanderKey"}, "order_id": {"$ref": "#/$defs/Uuid"},
 "telegram_id": {"type": "integer"}, "intent": {"enum": ["OBJECT","DELAY","REFUSE"]},
 "summary": {"type": "string"}, "risks": {"type": "array", "items": {"type": "string"}},
 "suggested_alternative": {"type": "array", "items": {"$ref": "#/$defs/OrderItem"}},
 "confidence": {"type": "number"}, "llm_call_log_id": {"type": "integer"}}}
```
示例：
```json
{"commander_key": "peng_dehuai", "order_id": "cc20c3d4-0000-4000-8000-00000000c403", "telegram_id": 130,
 "intent": "OBJECT", "summary": "命令含'不惜代价'而无明确收益，红三军团反对硬耗",
 "risks": ["伤亡可能扩大", "敌情可信度不足"],
 "suggested_alternative": [{"item_id": "alt1", "target_unit": "red_3_corps", "action": "DEFEND", "location": "qinggangpo", "priority": "HIGH"}],
 "confidence": 0.83, "llm_call_log_id": 2059}
```

#### 14. SUBORDER_DISPATCHED（AGENT / PLAYER）
Schema：`required: [parent_order_id, commander_key, suborders]`
```json
{"properties": {"parent_order_id": {"$ref": "#/$defs/Uuid"}, "commander_key": {"$ref": "#/$defs/CommanderKey"},
 "suborders": {"type": "array", "items": {"$ref": "#/$defs/OrderItem"}}, "telegram_id": {"type": "integer"}}}
```
示例：
```json
{"parent_order_id": "cc20c3d4-0000-4000-8000-00000000c401", "commander_key": "peng_dehuai",
 "suborders": [{"item_id": "s1", "target_unit": "red_3_corps", "action": "ATTACK", "location": "yongansi", "priority": "HIGH",
   "constraints": ["先夺永安寺再图营棚顶"]}], "telegram_id": 133}
```

#### 15. COUNCIL_CONVENED（PLAYER / PLAYER）
Schema：`required: [council_meeting_id, topic, attendee_keys, locked_snapshot_id, capacity_cost]`
```json
{"properties": {"council_meeting_id": {"$ref": "#/$defs/Uuid"},
 "topic": {"enum": ["NORTH_PLAN","CONTINUE_ASSAULT","WITHDRAW","CROSS_WEST","REDEPLOY","INTEL_REVIEW","OTHER"]},
 "attendee_keys": {"type": "array", "items": {"$ref": "#/$defs/CommanderKey"}},
 "locked_snapshot_id": {"$ref": "#/$defs/Uuid"}, "capacity_cost": {"type": "integer"}}}
```
示例：
```json
{"council_meeting_id": "dd30c3d4-0000-4000-8000-00000000d701", "topic": "CROSS_WEST",
 "attendee_keys": ["zhu_de", "liu_bocheng", "peng_dehuai", "lin_biao", "dong_zhentang"],
 "locked_snapshot_id": "ee40c3d4-0000-4000-8000-00000000e701", "capacity_cost": 3}
```

#### 16. COUNCIL_STATEMENT（AGENT / PLAYER）
Schema：`required: [council_meeting_id, commander_key, stance, intent, telegram_id]`
```json
{"properties": {"council_meeting_id": {"$ref": "#/$defs/Uuid"}, "commander_key": {"$ref": "#/$defs/CommanderKey"},
 "stance": {"type": "string"}, "intent": {"enum": ["ACCEPT","ADVISE","OBJECT","REQUEST_INTEL","REQUEST_MEETING","SPLIT_ORDER","DELAY","REFUSE"]},
 "telegram_id": {"type": "integer"}, "llm_call_log_id": {"type": "integer"}}}
```
示例：
```json
{"council_meeting_id": "dd30c3d4-0000-4000-8000-00000000d701", "commander_key": "lin_biao",
 "stance": "同意西渡；要求明确各军团渡河序列与红二师任务", "intent": "ACCEPT", "telegram_id": 145, "llm_call_log_id": 2101}
```

#### 17. COUNCIL_RESOLVED（PLAYER / PLAYER）
Schema：`required: [council_meeting_id, options, resolution_summary]`；`chosen_option_id`、`order_id` 可选（玩家可搁置）。
```json
{"properties": {"council_meeting_id": {"$ref": "#/$defs/Uuid"},
 "options": {"type": "array", "items": {"type": "object", "required": ["option_id", "label"], "properties": {
   "option_id": {"type": "string"}, "label": {"type": "string"}, "supporters": {"type": "array", "items": {"type": "string"}}}}},
 "chosen_option_id": {"type": "string"}, "resolution_summary": {"type": "string"}, "order_id": {"$ref": "#/$defs/Uuid"}}}
```
示例：
```json
{"council_meeting_id": "dd30c3d4-0000-4000-8000-00000000d701",
 "options": [{"option_id": "o1", "label": "准备西渡赤水", "supporters": ["liu_bocheng","lin_biao","zhu_de"]},
             {"option_id": "o2", "label": "继续强攻青杠坡", "supporters": ["peng_dehuai"]},
             {"option_id": "o3", "label": "撤出战斗原地整顿", "supporters": []}],
 "chosen_option_id": "o1", "resolution_summary": "决议：以浑溪口、蔡家沱为主渡口，准备西渡；红五军团任后卫。",
 "order_id": "cc20c3d4-0000-4000-8000-00000000c410"}
```

#### 18. TELEGRAM_SENT（SYSTEM / PLAYER）
Schema：`required: [telegram_id, kind, sender_label]`
```json
{"properties": {"telegram_id": {"type": "integer"},
 "kind": {"enum": ["COMMANDER_REPLY","SYSTEM_BULLETIN","INTEL_REPORT","COUNCIL_STATEMENT","NARRATOR","SAFETY_NOTICE","ORDER_CONFIRM"]},
 "sender_label": {"type": "string"}}}
```
示例：
```json
{"telegram_id": 121, "kind": "COMMANDER_REPLY", "sender_label": "刘伯承"}
```

#### 19. UNIT_MOVED（RULE_ENGINE / PLAYER=红军、SERVER=敌军）
Schema：`required: [unit_key, movement_kind]`；`from_location_key`/`to_location_key`/`march`/`hours`/`fatigue_delta` 视 movement_kind。
```json
{"properties": {"unit_key": {"$ref": "#/$defs/UnitKey"},
 "movement_kind": {"enum": ["DEPART","PROGRESS","ARRIVE"]},
 "from_location_key": {"$ref": "#/$defs/LocationKey"}, "to_location_key": {"$ref": "#/$defs/LocationKey"},
 "march": {"$ref": "#/$defs/March"}, "hours": {"type": "number"}, "fatigue_delta": {"type": "integer"}}}
```
示例（红二师回援到达）：
```json
{"unit_key": "red_2_division", "movement_kind": "ARRIVE", "from_location_key": "huangpidong",
 "to_location_key": "qinggangpo", "hours": 14.5, "fatigue_delta": 22}
```

#### 20. UNIT_ENGAGED（RULE_ENGINE / PLAYER）
Schema：`required: [engagement_id, attacker_keys, defender_keys, location_key]`
```json
{"properties": {"engagement_id": {"type": "string"},
 "attacker_keys": {"type": "array", "items": {"$ref": "#/$defs/UnitKey"}},
 "defender_keys": {"type": "array", "items": {"$ref": "#/$defs/UnitKey"}},
 "location_key": {"$ref": "#/$defs/LocationKey"}}}
```
示例：
```json
{"engagement_id": "qgp-1", "attacker_keys": ["red_3_corps", "red_5_corps"],
 "defender_keys": ["guo_xunqi_group", "pan_zuo_group"], "location_key": "qinggangpo"}
```

#### 21. BATTLE_TICK（RULE_ENGINE / PLAYER，玩家侧伤亡为估值；真值差额另记 SERVER 副本仅当误差启用）
**v2 权威结构（BLOCKER-3 裁决：采用"扩展权威 payload"方案；本 schema 与 api-contract §4.3.5 逐字段一致，前端战术剧场按此驱动棋子/节点/演出）。**
Schema：`required: [engagement_id, tick_no, game_time, phase, front_progress, hq_threat, nodes, units, is_final]`
```json
{"properties": {"engagement_id": {"type": "string"}, "tick_no": {"type": "integer"},
 "game_time": {"type": "string", "pattern": "^1935-01-2[4-9]T[0-2][0-9]:[0-5][0-9](:[0-5][0-9])?$",
   "description": "战术心跳可到秒级，故用带秒 pattern（区别于分钟级 $defs.GameTime）"},
 "phase": {"enum": ["PROBE", "ASSAULT", "CRISIS", "TURNING"], "description": "战斗阶段"},
 "front_progress": {"type": "number", "minimum": 0, "maximum": 1,
   "description": "敌向我推进度 0-1（1=我阵线被压穿）；与 nodes[].control 独立定义，勿混"},
 "hq_threat": {"$ref": "#/$defs/Pct"},
 "hq_threat_causes": {"type": "array", "items": {"enum": ["enemy_position_progress","red_line_break","morale_drop","reserve_depleted"]}},
 "casualties": {"type": "object", "properties": {"red": {"type": "integer"}, "enemy": {"type": "integer"}},
   "description": "本战斗累计双方估值（玩家侧显示；逐单位真值扣减由 CASUALTIES_APPLIED 承载）"},
 "ammo_delta": {"type": "object", "additionalProperties": {"type": "integer"}, "description": "按 unit_id"},
 "morale_delta": {"type": "object", "additionalProperties": {"type": "integer"}, "description": "按 unit_id"},
 "nodes": {"type": "array", "items": {"type": "object", "required": ["node_key", "holder", "control"],
   "properties": {"node_key": {"type": "string", "description": "战术剧场节点 key（conventions §6.3）"},
     "holder": {"enum": ["RED", "CHUAN", "CONTESTED"]},
     "control": {"type": "number", "minimum": 0, "maximum": 1, "description": "红方控制度 0-1（1=红全控）"}}}},
 "units": {"type": "array", "items": {"type": "object", "required": ["unit_id", "x", "y", "posture", "strength_pct", "visible"],
   "properties": {"unit_id": {"$ref": "#/$defs/UnitKey"},
     "x": {"type": "integer", "minimum": 0, "maximum": 1000}, "y": {"type": "integer", "minimum": 0, "maximum": 1000},
     "posture": {"enum": ["MARCH","ATTACK","DEFEND","RECON","WITHDRAW","PREPARE_CROSSING","RESERVE","FEINT","REST"]},
     "strength_pct": {"$ref": "#/$defs/Pct"}, "visible": {"type": "boolean"}}},
   "description": "战术图棋子；x/y=战术图 1000×1000 归一化坐标"},
 "events": {"type": "array", "items": {"type": "object", "required": ["offset_ms", "kind", "text"],
   "properties": {"offset_ms": {"type": "integer"}, "kind": {"type": "string"},
     "node_key": {"type": "string"}, "text": {"type": "string"}}},
   "description": "本 tick 内演出事件流；取代旧 highlights 字段（已废除）"},
 "interventions_available": {"type": "array", "items": {"type": "string"}, "description": "当前可用干预 key（conventions §6.2）"},
 "is_final": {"type": "boolean"}}}
```
示例：
```json
{"engagement_id": "qgp-1", "tick_no": 12, "game_time": "1935-01-28T10:35:00",
 "phase": "ASSAULT", "front_progress": 0.42, "hq_threat": 55,
 "hq_threat_causes": ["enemy_position_progress", "red_line_break"],
 "casualties": {"red": 120, "enemy": 90},
 "ammo_delta": {"red_3_corps": -4}, "morale_delta": {"red_5_corps": -3},
 "nodes": [{"node_key": "yingpengding", "holder": "CHUAN", "control": 0.35}],
 "units": [{"unit_id": "red_3_corps", "x": 412, "y": 300, "posture": "ATTACK", "strength_pct": 86, "visible": true}],
 "events": [{"offset_ms": 1200, "kind": "CHARGE_WAVE", "node_key": "loufengya", "text": "川军又一波冲锋压向漏风垭"}],
 "interventions_available": ["COMMIT_CADRE_REGIMENT", "ZHU_DE_FRONTLINE"],
 "is_final": false}
```

#### 22. INTERVENTION_PLAYED（PLAYER / PLAYER）
Schema：`required: [intervention_key, turn]`；`params` 可选。
```json
{"properties": {"intervention_key": {"enum": ["COMMIT_CADRE_REGIMENT","ZHU_DE_FRONTLINE","RECALL_RED_2_DIVISION","CONTINUE_ASSAULT","PARTIAL_WITHDRAW","PREPARE_WEST_CROSSING"]},
 "turn": {"type": "integer"}, "params": {"type": "object"}}}
```
示例：
```json
{"intervention_key": "COMMIT_CADRE_REGIMENT", "turn": 6, "params": {"objective": "yongansi", "mode": "counter_charge"}}
```

#### 23. HQ_THREAT_CHANGED（RULE_ENGINE / PLAYER）
Schema：`required: [old, new, components]`；`threshold_crossed` 可选，三档 `CAUTION_50`/`WARNING_80`/`BREACH_100`（与 sandbox-visual-spec §9.6 的 50/80/100 三档跨越演出对齐）。
```json
{"properties": {"old": {"$ref": "#/$defs/Pct"}, "new": {"$ref": "#/$defs/Pct"},
 "components": {"type": "object", "required": ["enemy_position_progress","red_line_break","morale_drop","reserve_depleted"],
   "properties": {"enemy_position_progress": {"type": "integer"}, "red_line_break": {"type": "integer"},
     "morale_drop": {"type": "integer"}, "reserve_depleted": {"type": "integer"}}},
 "threshold_crossed": {"enum": ["CAUTION_50", "WARNING_80", "BREACH_100"]}}}
```
示例：
```json
{"old": 62, "new": 81,
 "components": {"enemy_position_progress": 38, "red_line_break": 20, "morale_drop": 13, "reserve_depleted": 10},
 "threshold_crossed": "WARNING_80"}
```

#### 24. CASUALTIES_APPLIED（RULE_ENGINE / PLAYER）
Schema：`required: [unit_key, killed, wounded, troop_after, wounded_after, cause]`
```json
{"properties": {"unit_key": {"$ref": "#/$defs/UnitKey"}, "killed": {"type": "integer"},
 "wounded": {"type": "integer"}, "troop_after": {"type": "integer"}, "wounded_after": {"type": "integer"},
 "cause": {"enum": ["BATTLE","MARCH_ATTRITION","CROSSING_LOSS"]}, "engagement_id": {"type": "string"}}}
```
示例：
```json
{"unit_key": "red_5_corps", "killed": 260, "wounded": 610, "troop_after": 4130, "wounded_after": 780,
 "cause": "BATTLE", "engagement_id": "qgp-1"}
```

#### 25. RESOURCE_CHANGED（RULE_ENGINE / PLAYER）
Schema：`required: [scope, resource, delta, after, reason]`
```json
{"properties": {"scope": {"enum": ["UNIT", "SESSION"]}, "unit_key": {"$ref": "#/$defs/UnitKey"},
 "resource": {"enum": ["AMMO","FOOD","BOATS","BRIDGE_PROGRESS","SIGNAL_CAPACITY"]},
 "location_key": {"$ref": "#/$defs/LocationKey"},
 "delta": {"type": "number"}, "after": {"type": "number"}, "reason": {"type": "string"}}}
```
示例：
```json
{"scope": "SESSION", "resource": "BOATS", "location_key": "hunxikou", "delta": -2, "after": 8,
 "reason": "两船触礁损毁（渡河组织混乱）"}
```

#### 26. MORALE_CHANGED（RULE_ENGINE / PLAYER）
Schema：`required: [unit_key, delta, after, reason_code]`
```json
{"properties": {"unit_key": {"$ref": "#/$defs/UnitKey"}, "delta": {"type": "integer"},
 "after": {"$ref": "#/$defs/Pct"},
 "reason_code": {"enum": ["CASUALTY_SHOCK","COMMANDER_PRESENCE","VICTORY","RETREAT","FATIGUE","POLITICAL_WORK","RESERVE_COMMITTED"]}}}
```
示例：
```json
{"unit_key": "red_5_corps", "delta": 8, "after": 52, "reason_code": "COMMANDER_PRESENCE"}
```

#### 27. BATTLE_RESOLVED（RULE_ENGINE / PLAYER）
Schema：`required: [engagement_id, outcome, duration_hours, location_key, total_casualties, enemy_casualties_estimate]`

**情报双轨约束（铁律 3，2026-07-07 审计修订）**：`total_casualties` **只含红军单位**的精确 killed/wounded；敌军精确战损只存在于 SERVER 可见的 `CASUALTIES_APPLIED` 事件，PLAYER 侧一律以 `enemy_casualties_estimate` 约数出网（口径与 BATTLE_TICK `casualties.enemy` 一致：累计 ×0.9 后取 50 整）。

```json
{"properties": {"engagement_id": {"type": "string"},
 "outcome": {"enum": ["RED_HOLD","RED_BREAK","ENEMY_REPULSED","STALEMATE","DISENGAGED"]},
 "duration_hours": {"type": "number"}, "location_key": {"$ref": "#/$defs/LocationKey"},
 "total_casualties": {"type": "object", "additionalProperties": {"type": "object", "properties": {
   "killed": {"type": "integer"}, "wounded": {"type": "integer"}}}},
 "enemy_casualties_estimate": {"type": "integer", "multipleOf": 50}}}
```
示例：
```json
{"engagement_id": "qgp-1", "outcome": "DISENGAGED", "duration_hours": 9.5, "location_key": "qinggangpo",
 "total_casualties": {"red_3_corps": {"killed": 700, "wounded": 1500}, "red_5_corps": {"killed": 500, "wounded": 1100},
   "cadre_regiment": {"killed": 90, "wounded": 180}},
 "enemy_casualties_estimate": 2900}
```

#### 28. CROSSING_STARTED（RULE_ENGINE / PLAYER）
Schema：`required: [site_location_key, unit_keys, method]`
```json
{"properties": {"site_location_key": {"enum": ["hunxikou","caijiatuo","yuanhou"]},
 "unit_keys": {"type": "array", "items": {"$ref": "#/$defs/UnitKey"}},
 "method": {"enum": ["BOAT","PONTOON"]}, "boats": {"type": "integer"},
 "bridge_ready_at": {"$ref": "#/$defs/GameTime"}}}
```
示例：
```json
{"site_location_key": "hunxikou", "unit_keys": ["junwei_column", "red_3_corps"], "method": "PONTOON",
 "boats": 8, "bridge_ready_at": "1935-01-29T04:00"}
```

#### 29. CROSSING_COMPLETED（RULE_ENGINE / PLAYER）
Schema：`required: [site_location_key, unit_key, troops_crossed, wounded_carried, hours]`
```json
{"properties": {"site_location_key": {"enum": ["hunxikou","caijiatuo","yuanhou"]},
 "unit_key": {"$ref": "#/$defs/UnitKey"}, "troops_crossed": {"type": "integer"},
 "wounded_carried": {"type": "integer"}, "hours": {"type": "number"}}}
```
示例：
```json
{"site_location_key": "hunxikou", "unit_key": "junwei_column", "troops_crossed": 3900, "wounded_carried": 350, "hours": 4.5}
```

#### 30. TURN_RESOLVED（RULE_ENGINE / PLAYER）
Schema：`required: [turn, node_key, summary_stats, snapshot_id]`；`next_turn` 可选（终局无）。
```json
{"properties": {"turn": {"type": "integer"}, "node_key": {"type": "string"},
 "summary_stats": {"type": "object", "required": ["red_troop_total","red_troop_ratio","casualties_this_turn","morale_avg","hq_threat"],
   "properties": {"red_troop_total": {"type": "integer"}, "red_troop_ratio": {"type": "number"},
     "casualties_this_turn": {"type": "integer"}, "morale_avg": {"type": "number"}, "hq_threat": {"$ref": "#/$defs/Pct"}}},
 "snapshot_id": {"$ref": "#/$defs/Uuid"}, "next_turn": {"type": "integer"}}}
```
示例：
```json
{"turn": 5, "node_key": "tucheng_bloody_morning",
 "summary_stats": {"red_troop_total": 39400, "red_troop_ratio": 0.86, "casualties_this_turn": 2300, "morale_avg": 58.5, "hq_threat": 62},
 "snapshot_id": "ee40c3d4-0000-4000-8000-00000000e502", "next_turn": 6}
```

#### 31. SAFETY_TRIGGERED（SAFETY / PLAYER）
Schema：`required: [audit_log_id, direction, action, rule_tags]`
```json
{"properties": {"audit_log_id": {"type": "integer"},
 "direction": {"enum": ["INPUT","OUTPUT"]},
 "action": {"enum": ["L1_REMIND","L2_REWRITE","L3_FALLBACK","L4_RELIEVE"]},
 "rule_tags": {"type": "array", "items": {"type": "string"}}}}
```
示例：
```json
{"audit_log_id": 512, "direction": "INPUT", "action": "L1_REMIND", "rule_tags": ["off_topic_modern"]}
```

#### 32. PLAYER_RELIEVED（SAFETY / PLAYER）
Schema：`required: [reason, final_action]`；`audit_log_id` 可选。
```json
{"properties": {"audit_log_id": {"type": "integer"}, "reason": {"type": "string"},
 "final_action": {"const": "L4_RELIEVE"}}}
```
示例：
```json
{"audit_log_id": 530, "reason": "多次恶意越界输入，触发解除指挥权", "final_action": "L4_RELIEVE"}
```

#### 33. SESSION_FINISHED（RULE_ENGINE / PLAYER）
Schema：`required: [ending_type, counterfactual_zone, score, turns_played, red_troop_ratio, casualties_total]`
```json
{"properties": {"ending_type": {"enum": ["HISTORICAL","EXCELLENT","MASTERSTROKE","PYRRHIC","DEFEAT","RELIEVED"]},
 "counterfactual_zone": {"enum": ["GREEN","YELLOW","RED"]},
 "score": {"type": "object", "required": ["total","survival","casualty","timing","intel_handling","command_quality","historical_insight"],
   "additionalProperties": {"type": "number"}},
 "turns_played": {"type": "integer"}, "red_troop_ratio": {"type": "number"}, "casualties_total": {"type": "integer"}}}
```
示例：
```json
{"ending_type": "HISTORICAL", "counterfactual_zone": "GREEN",
 "score": {"total": 76.5, "survival": 26, "casualty": 13, "timing": 12, "intel_handling": 9.5, "command_quality": 8, "historical_insight": 8},
 "turns_played": 8, "red_troop_ratio": 0.84, "casualties_total": 4100}
```

#### 34. ORDER_DELAYED（增补；RULE_ENGINE / PLAYER——机要科知道电文迟发）
Schema：`required: [order_id, delay_turns, roll, delay_chance]`；`item_id` 可选（整单或单项延迟）。
```json
{"properties": {"order_id": {"$ref": "#/$defs/Uuid"}, "item_id": {"type": "string"},
 "delay_turns": {"type": "integer", "minimum": 1}, "roll": {"type": "number"}, "delay_chance": {"type": "number"}}}
```
示例：
```json
{"order_id": "cc20c3d4-0000-4000-8000-00000000c405", "item_id": "i1", "delay_turns": 1, "roll": 0.04, "delay_chance": 0.08}
```

#### 35. ORDER_GARBLED（增补；RULE_ENGINE / **SERVER**，复盘 REVIEW 揭示——玩家只能从执行偏差里察觉）
Schema：`required: [order_id, item_id, original, garbled, roll]`
```json
{"properties": {"order_id": {"$ref": "#/$defs/Uuid"}, "item_id": {"type": "string"},
 "original": {"type": "object", "properties": {"action": {"type": "string"}, "location": {"type": "string"}}},
 "garbled": {"type": "object", "properties": {"action": {"type": "string"}, "location": {"type": "string"}}},
 "roll": {"type": "number"}}}
```
示例：
```json
{"order_id": "cc20c3d4-0000-4000-8000-00000000c406", "item_id": "i1",
 "original": {"action": "DEFEND", "location": "loufengya"}, "garbled": {"action": "DEFEND", "location": "yongansi"}, "roll": 0.03}
```

#### 36. ORDER_LOST（增补；RULE_ENGINE / **SERVER**，复盘 REVIEW 揭示）
Schema：`required: [order_id, item_id, roll]`
```json
{"properties": {"order_id": {"$ref": "#/$defs/Uuid"}, "item_id": {"type": "string"}, "roll": {"type": "number"}}}
```
示例：
```json
{"order_id": "cc20c3d4-0000-4000-8000-00000000c407", "item_id": "i2", "roll": 0.01}
```

#### 37. WEATHER_CHANGED（增补；RULE_ENGINE / PLAYER）
Schema：`required: [turn, old, new]`；`effects_note` 可选。
```json
{"properties": {"turn": {"type": "integer"}, "old": {"enum": ["CLEAR","LIGHT_RAIN","RAIN","FOG"]},
 "new": {"enum": ["CLEAR","LIGHT_RAIN","RAIN","FOG"]}, "effects_note": {"type": "string"}}}
```
示例：
```json
{"turn": 8, "old": "RAIN", "new": "FOG", "effects_note": "晨雾掩护渡河，敌侦察准确度下降"}
```

#### 38. REPLAY_GENERATED（增补；SYSTEM / PLAYER）
Schema：`required: [replay_id, share_code, is_public]`
```json
{"properties": {"replay_id": {"$ref": "#/$defs/Uuid"}, "share_code": {"type": "string"}, "is_public": {"type": "boolean"}}}
```
示例：
```json
{"replay_id": "ff50c3d4-0000-4000-8000-00000000f801", "share_code": "7GX4K9Q2ZC", "is_public": false}
```

#### 39. LLM_FALLBACK_APPLIED（增补；SYSTEM / **SERVER**——降级对玩家透明，电文照发）
Schema：`required: [task_name, fallback_to, reason]`
```json
{"properties": {"task_name": {"type": "string"}, "commander_key": {"$ref": "#/$defs/CommanderKey"},
 "from_provider": {"type": "string"}, "fallback_to": {"enum": ["RETRY_REPAIR","BACKUP_MODEL","RULE_TEMPLATE","HISTORICAL_TELEGRAM","STAFF_SUMMARY_ONLY"]},
 "reason": {"enum": ["TIMEOUT","SCHEMA_INVALID","SAFETY","BUDGET_EXCEEDED","PROVIDER_DOWN"]},
 "llm_call_log_id": {"type": "integer"}}}
```
示例：
```json
{"task_name": "run_commander_agents", "commander_key": "dong_zhentang", "from_provider": "DEEPSEEK",
 "fallback_to": "BACKUP_MODEL", "reason": "TIMEOUT", "llm_call_log_id": 2210}
```

#### 40. SESSION_SURRENDERED（增补；PLAYER / PLAYER——玩家主动结束本局，api-contract §2.3.16/附录 A-3）
Schema：`required: [turn]`；`reason` 可选（玩家结束理由文本，安全过滤后）。reducer：session_status=REVIEW，ending 待定为 DEFEAT（generate_replay 时定终）。
```json
{"properties": {"turn": {"type": "integer"}, "reason": {"type": "string", "maxLength": 200}}}
```
示例：
```json
{"turn": 6, "reason": "损失过大，主动收束本局。"}
```

#### 41. INTEL_VERIFY_REQUESTED（增补；PLAYER / PLAYER——情报复核请求入队，api-contract §2.3.10/附录 A-4）
Schema：`required: [intel_report_id, method, capacity_cost, result_turn]`。复核有 1 回合延迟（config.intel.verification.turns_delay）；请求入队即由 `CAPACITY_CONSUMED` 扣容量（**容量只在此处扣一次**，见 §5.2 INTEL_VERIFIED 说明）；result_turn 的 resolve_turn 内按成功率产生 `INTEL_VERIFIED`。
```json
{"properties": {"intel_report_id": {"$ref": "#/$defs/Uuid"},
 "method": {"enum": ["RADIO_INTERCEPT","SCOUT","PRISONER","LOCAL_REPORT","FRONTLINE_CONTACT"]},
 "capacity_cost": {"type": "integer"}, "result_turn": {"type": "integer"}}}
```
示例：
```json
{"intel_report_id": "aa10c3d4-0000-4000-8000-00000000a301", "method": "PRISONER", "capacity_cost": 2, "result_turn": 4}
```

---

## 5. snapshot 结构（game_state_snapshots.state）

### 5.1 完整 JSON Schema

顶层分 `engine`（真值区，永不出网）与 `player_view`（玩家视图，API 唯一出口）两个分支——这是情报双轨在快照层的结构性实现（§6）。

```json
{
  "$schema": "https://json-schema.org/draft/2020-12/schema",
  "$id": "siduchishui/game_state/v1",
  "type": "object",
  "required": ["schema_version", "turn", "node_key", "session_status", "weather", "engine", "player_view"],
  "properties": {
    "schema_version": {"const": 1},
    "turn": {"type": "integer", "minimum": 1, "maximum": 8},
    "node_key": {"enum": ["occupy_tucheng","north_setback","assess_pursuers","ambush_qinggangpo",
                           "tucheng_bloody_morning","crisis_intervention","westward_decision","cross_chishui"]},
    "session_status": {"enum": ["CREATED","BRIEFING","ORDERING","AI_CONSULTING","RESOLVING","BATTLE_THEATER",
                                 "WAITING_PLAYER","REVIEW","FINISHED_VICTORY","FINISHED_FAILURE","PLAYER_RELIEVED"]},
    "weather": {"enum": ["CLEAR","LIGHT_RAIN","RAIN","FOG"]},
    "game_time": {"$ref": "#/$defs/GameTime"},

    "engine": {
      "type": "object",
      "required": ["units", "hq_threat", "signal_capacity", "crossing_assets", "pressure_clock",
                   "mistranslation_ledger", "pending_verifications", "rng_state", "engagements"],
      "properties": {
        "units": {"type": "array", "items": {"$ref": "#/$defs/UnitState"},
                  "description": "全部 13 单位真值（含敌军真实兵力/位置/士气）"},
        "hq_threat": {"$ref": "#/$defs/Pct"},
        "hq_threat_components": {"type": "object", "properties": {
          "enemy_position_progress": {"type": "integer"}, "red_line_break": {"type": "integer"},
          "morale_drop": {"type": "integer"}, "reserve_depleted": {"type": "integer"}}},
        "signal_capacity": {"$ref": "#/$defs/SignalCapacity"},
        "crossing_assets": {"$ref": "#/$defs/CrossingAssets"},
        "pressure_clock": {"type": "object", "required": ["xue_yue_pressure"], "properties": {
          "xue_yue_pressure": {"$ref": "#/$defs/Pct"},
          "jiang_escalation_level": {"type": "integer", "minimum": 0, "maximum": 3},
          "warlord_friction": {"$ref": "#/$defs/Pct"}}},
        "mistranslation_ledger": {"type": "array", "items": {"type": "object",
          "required": ["intel_report_id", "real_troop", "revealed"],
          "properties": {"intel_report_id": {"type": "string"}, "real_troop": {"type": "integer"},
            "multiplier": {"type": "number"}, "revealed": {"type": "boolean"}}},
          "description": "未揭示的误译台账；REVIEW 时据此补发揭示事件"},
        "pending_verifications": {"type": "array", "items": {"type": "object",
          "required": ["intel_report_id", "method", "result_turn"],
          "properties": {"intel_report_id": {"type": "string"},
            "method": {"enum": ["RADIO_INTERCEPT","SCOUT","PRISONER","LOCAL_REPORT","FRONTLINE_CONTACT"]},
            "capacity_cost": {"type": "integer"}, "result_turn": {"type": "integer"}}},
          "description": "情报复核排队（INTEL_VERIFY_REQUESTED 入队、result_turn 出队产生 INTEL_VERIFIED）；有 1 回合延迟需可回放，初始 []"},
        "rng_state": {"type": "string", "description": "可复现随机流游标（seed+counter 序列化）"},
        "engagements": {"type": "array", "items": {"type": "object",
          "required": ["engagement_id", "location_key", "status", "tick_no"],
          "properties": {"engagement_id": {"type": "string"}, "location_key": {"type": "string"},
            "status": {"enum": ["ACTIVE","RESOLVED"]}, "tick_no": {"type": "integer"},
            "phase": {"enum": ["PROBE","ASSAULT","CRISIS","TURNING"]},
            "front_progress": {"type": "number", "minimum": 0, "maximum": 1,
              "description": "敌推进度标量 0-1（同 BATTLE_TICK v2；旧 per-node object 已改标量）"},
            "nodes": {"type": "array", "items": {"type": "object",
              "properties": {"node_key": {"type": "string"}, "holder": {"enum": ["RED","CHUAN","CONTESTED"]},
                "control": {"type": "number", "minimum": 0, "maximum": 1}}},
              "description": "节点控制态，供重连重建战术图；逐 tick 演出细节由 BATTLE_TICK 事件承载"}}}},
        "enemy_ai_memo": {"type": "object", "description": "敌方 agent 决策中间态（郭部是否已抢占制高点等），自由结构"}
      }
    },

    "player_view": {
      "type": "object",
      "required": ["units", "enemy_estimates", "intel_reports", "hq_threat", "signal_capacity",
                   "crossing_assets", "pending_orders", "council", "objectives"],
      "properties": {
        "units": {"type": "array", "items": {"$ref": "#/$defs/UnitState"},
                  "description": "仅 side=RED 的单位（己方全透明）"},
        "enemy_estimates": {"type": "array", "items": {"type": "object",
          "required": ["subject_unit_key", "scale_text", "confidence", "based_on_report_ids"],
          "properties": {
            "subject_unit_key": {"type": "string"}, "scale_text": {"type": "string"},
            "troop_low": {"type": "integer"}, "troop_high": {"type": "integer"},
            "last_known_location_key": {"type": "string"}, "direction": {"type": "string"},
            "confidence": {"$ref": "#/$defs/Pct"},
            "based_on_report_ids": {"type": "array", "items": {"type": "string"}}}},
          "description": "由 intel_reports 聚合出的敌情推测——玩家看到的唯一敌军数据"},
        "intel_reports": {"type": "array", "items": {"type": "object",
          "required": ["intel_report_id", "turn", "source", "headline", "confidence", "verified"],
          "properties": {"intel_report_id": {"type": "string"}, "turn": {"type": "integer"},
            "source": {"type": "string"}, "headline": {"type": "string"},
            "confidence": {"$ref": "#/$defs/Pct"}, "verified": {"type": "boolean"}}}},
        "hq_threat": {"$ref": "#/$defs/Pct", "description": "危机值对玩家可见（沙盘压迫感）"},
        "signal_capacity": {"$ref": "#/$defs/SignalCapacity"},
        "crossing_assets": {"$ref": "#/$defs/CrossingAssets"},
        "pending_orders": {"type": "array", "items": {"type": "object",
          "required": ["order_id", "status", "items"],
          "properties": {"order_id": {"type": "string"}, "status": {"type": "string"},
            "items": {"type": "array", "items": {"$ref": "#/$defs/OrderItem"}},
            "capacity_cost": {"type": "integer"}}}},
        "council": {"type": "object", "required": ["active"], "properties": {
          "active": {"type": "boolean"}, "council_meeting_id": {"type": "string"},
          "topic": {"type": "string"}, "status": {"type": "string"},
          "statements_count": {"type": "integer"}, "options": {"type": "array"}}},
        "objectives": {"type": "array", "items": {"type": "object", "properties": {
          "key": {"type": "string"}, "text": {"type": "string"}, "done": {"type": "boolean"}}}},
        "available_interventions": {"type": "array", "items": {"type": "string"}},
        "recent_telegram_ids": {"type": "array", "items": {"type": "integer"}}
      }
    }
  },
  "$defs": {
    "Pct": {"type": "integer", "minimum": 0, "maximum": 100},
    "GameTime": {"type": "string", "pattern": "^1935-01-2[4-9]T[0-2][0-9]:[0-5][0-9]$"},
    "March": {"$comment": "同 §4.5 $defs.March"},
    "OrderItem": {"$comment": "同 §4.5 $defs.OrderItem"},
    "UnitState": {
      "type": "object",
      "required": ["unit_key", "side", "echelon", "posture", "troop_current", "ammo", "food",
                   "fatigue", "morale", "wounded"],
      "properties": {
        "unit_key": {"type": "string"}, "name": {"type": "string"},
        "side": {"enum": ["RED","CHUAN","QIAN","CENTRAL"]},
        "echelon": {"enum": ["HQ","CORPS","DIVISION","REGIMENT","GROUP","GARRISON","REMNANT","OFFMAP","COMMAND"]},
        "commander_key": {"type": ["string","null"]},
        "posture": {"enum": ["MARCH","ATTACK","DEFEND","RECON","WITHDRAW","PREPARE_CROSSING","RESERVE","FEINT","REST"]},
        "location_key": {"type": ["string","null"], "description": "驻点；行军中为 null，看 march"},
        "march": {"oneOf": [{"$ref": "#/$defs/March"}, {"type": "null"}]},
        "troop_initial": {"type": "integer"}, "troop_current": {"type": "integer"},
        "ammo": {"$ref": "#/$defs/Pct"}, "food": {"$ref": "#/$defs/Pct"},
        "fatigue": {"$ref": "#/$defs/Pct"}, "morale": {"$ref": "#/$defs/Pct"},
        "wounded": {"type": "integer"}, "engaged": {"type": "boolean"},
        "destroyed": {"type": "boolean"}, "crossed_river": {"type": "boolean"},
        "is_offmap": {"type": "boolean"}
      }
    },
    "SignalCapacity": {
      "type": "object", "required": ["turn_capacity", "used", "overloaded"],
      "properties": {"turn_capacity": {"type": "integer"}, "used": {"type": "integer"},
        "overloaded": {"type": "boolean"}, "delay_chance": {"type": "number"}}
    },
    "CrossingAssets": {
      "type": "object", "required": ["sites"],
      "properties": {"sites": {"type": "array", "items": {"type": "object",
        "required": ["location_key", "boats", "bridge_status"],
        "properties": {
          "location_key": {"enum": ["hunxikou","caijiatuo","yuanhou"]},
          "boats": {"type": "integer"},
          "boat_capacity_per_hour": {"type": "integer"},
          "bridge_status": {"enum": ["NONE","BUILDING","READY","DESTROYED"]},
          "bridge_progress_hours": {"type": "number"},
          "bridge_capacity_per_hour": {"type": "integer"},
          "blocked_by_enemy": {"type": "boolean"}}}}}
    }
  }
}
```

补充语义：
- `player_view.units` 与 `engine.units` 的红军条目**数值恒等**（己方全透明）；差异只在敌军条目——engine 有、player_view 无。
- `player_view` 完全由 `engine` + intel_reports **推导**（`build_player_view(engine_state, intel_rows)` 纯函数）；快照落库时两个分支一起物化，保证复盘一致性。
- `state_hash` 对**全量 state**（含 engine）取 sha256；LLM 缓存 key 用它（同真值必同建议）。

### 5.2 reducer 规则表（event_type → state 变换）

> reduce 顺序 = seq 升序；同批事件天然有序。表中「pv」= player_view，「en」= engine。未列 = 不改 state（纯审计/电文类）。

| event_type | state 变换 |
|---|---|
| SESSION_CREATED | 初始化整棵 state：从 scenario_units/locations/config 构建 en.units、资源、pv；session_status=CREATED |
| TURN_STARTED | turn/node_key/weather 更新；session_status=BRIEFING；en+pv.signal_capacity 重置（used=0, capacity=config）；pv.available_interventions=payload 值 |
| BRIEFING_SHOWN | session_status=ORDERING |
| INTEL_RECEIVED | pv.intel_reports 追加；pv.enemy_estimates 按 subject_unit_key 聚合刷新（新报置换旧估计，confidence 取新值） |
| INTEL_MISTRANSLATED | en.mistranslation_ledger 追加（revealed=false）；**pv 不变**（玩家不知） |
| INTEL_VERIFIED | 对应 pv.intel_reports.verified=true、confidence=new_confidence；有 corrected_estimate 则刷新 pv.enemy_estimates；从 en.pending_verifications 移除该项。**容量不在此扣**——容量变化只由 CAPACITY_CONSUMED 事件承载（复核请求时随 INTEL_VERIFY_REQUESTED 同批已扣一次）；此处若再扣会在下一回合 TURN_STARTED 容量重置后吃掉下回合预算，造成双扣（BLOCKER-5 裁决） |
| INTEL_VERIFY_REQUESTED | en.pending_verifications 追加 {intel_report_id, method, capacity_cost, result_turn}；容量扣减走同批 CAPACITY_CONSUMED，本事件不改容量 |
| ORDER_SUBMITTED | pv.pending_orders 追加（status=SUBMITTED）；session_status=AI_CONSULTING（自然语言）或保持 ORDERING（按钮） |
| ORDER_PARSED | 对应 pending_order.items=payload.items，status=PARSED |
| ORDER_ACCEPTED | pending_order.status=ACCEPTED；对应 en.units[*].posture = items.action 映射值 |
| ORDER_REJECTED | pending_order.status=REJECTED（保留供玩家改单） |
| CAPACITY_CONSUMED | en+pv.signal_capacity.used=payload.used_after，overloaded/delay_chance 同步 |
| COMMANDER_ADVICE / COMMANDER_OBJECTION | pv 无结构变化（电文走 telegrams）；en.enemy_ai_memo 不涉 |
| SUBORDER_DISPATCHED | 对应 pending_order 追加 suborders（供复盘展示拆令链） |
| COUNCIL_CONVENED | pv.council={active:true, ...}；session_status=AI_CONSULTING；signal_capacity.used += cost |
| COUNCIL_STATEMENT | pv.council.statements_count += 1 |
| COUNCIL_RESOLVED | pv.council={active:false, status:RESOLVED, options=payload.options}；决议产生的 order 走独立 ORDER_* 事件；**session_status→ORDERING**（回到下令期，api-contract §2.3.12 拍板） |
| UNIT_MOVED | en.units[unit_key]：DEPART→location_key=null、march=payload.march；PROGRESS→march 进度更新；ARRIVE→location_key=to、march=null；fatigue += fatigue_delta；RED 单位同步 pv.units |
| UNIT_ENGAGED | en.units[*].engaged=true；en.engagements 追加（status=ACTIVE）；session_status=BATTLE_THEATER |
| BATTLE_TICK | en.engagements[id] 更新 tick_no/phase/front_progress(标量)/nodes(holder+control)；ammo_delta/morale_delta 按 unit_id 施加到 en.units（RED 同步 pv.units）；casualties.{red,enemy} 为累计估值仅供显示（逐单位真值扣减由 CASUALTIES_APPLIED 承载）；en.hq_threat=payload.hq_threat（pv.hq_threat 同步）；units[] 战术坐标/posture 供前端棋子渲染、events[] 纯演出，均不改持久 state |
| INTERVENTION_PLAYED | 按 intervention_key：COMMIT_CADRE_REGIMENT→cadre_regiment.posture=ATTACK、en 标记 reserve_depleted；ZHU_DE_FRONTLINE→en.enemy_ai_memo.zhu_de_frontline=true（后续 MORALE_CHANGED 体现收益）；RECALL_RED_2_DIVISION→red_2_division 生成回援 march；PARTIAL_WITHDRAW/PREPARE_WEST_CROSSING→相关单位 posture 变更 |
| HQ_THREAT_CHANGED | en+pv.hq_threat=new；components 存 en.hq_threat_components |
| CASUALTIES_APPLIED | en.units[unit_key].troop_current=troop_after、wounded=wounded_after（RED 同步 pv） |
| RESOURCE_CHANGED | UNIT：en.units[unit_key].ammo/food=after；SESSION：en+pv.crossing_assets（BOATS/BRIDGE_PROGRESS）或 signal_capacity（RED 资源同步 pv） |
| MORALE_CHANGED | en.units[unit_key].morale=after（RED 同步 pv） |
| BATTLE_RESOLVED | en.engagements[id].status=RESOLVED；参战单位 engaged=false；session_status 离开 BATTLE_THEATER（→WAITING_PLAYER 或 RESOLVING） |
| CROSSING_STARTED | 相关单位 posture=PREPARE_CROSSING；crossing_assets.sites[site].bridge_status=BUILDING（PONTOON 时） |
| CROSSING_COMPLETED | en.units[unit_key].crossed_river=true、location_key='gulin_exit'；pv 同步 |
| TURN_RESOLVED | session_status=WAITING_PLAYER（或终局判定）；pv.objectives 按 summary_stats 刷新 done；快照落库（TURN_END） |
| SAFETY_TRIGGERED | 无 state 变化（L4 由 PLAYER_RELIEVED 生效） |
| PLAYER_RELIEVED | session_status=PLAYER_RELIEVED |
| SESSION_SURRENDERED | session_status=REVIEW；ending 待定为 DEFEAT（终态由随后的 generate_replay 定；解权局不走此路径） |
| SESSION_FINISHED | 按 ending_type→终态映射（见下表）置 session_status：`ending_type=RELIEVED` 时**保持 PLAYER_RELIEVED 不覆盖**，其余映射到 FINISHED_VICTORY/FINISHED_FAILURE；en.mistranslation_ledger 全部 revealed=true（同时补发 REVIEW 揭示事件）（BLOCKER-6 裁决） |
| ORDER_DELAYED | pending_order.status=DELAYED；effective_turn += delay_turns |
| ORDER_GARBLED | en 内对应执行项替换为 garbled 值；**pv.pending_orders 仍显示原命令**（玩家以为发对了） |
| ORDER_LOST | en 内该执行项作废；pv.pending_orders 仍显示原命令，status 停在 DISPATCHED |
| WEATHER_CHANGED | weather=new |
| REPLAY_GENERATED / LLM_FALLBACK_APPLIED / TELEGRAM_SENT | 无 state 变化（审计/送信） |

**ending_type → 终态映射（BLOCKER-6 裁决，SESSION_FINISHED reducer 据此置 session_status）：**

| ending_type | session_status 终态 | 说明 |
|---|---|---|
| HISTORICAL | FINISHED_VICTORY | 历史达成 |
| EXCELLENT | FINISHED_VICTORY | 优秀达成 |
| MASTERSTROKE | FINISHED_VICTORY | 奇谋达成 |
| PYRRHIC | FINISHED_VICTORY | 惨胜（仍归胜方终态；分享放行，评分低） |
| DEFEAT | FINISHED_FAILURE | 失败（含主动 surrender 局） |
| RELIEVED | PLAYER_RELIEVED（**保持不覆盖**） | 解权局；见下 |

解权局（L4，ending_type=RELIEVED）**不发 SESSION_FINISHED**——generate_replay 只发 `REPLAY_GENERATED`，session_status 停在 PLAYER_RELIEVED，从而 api-contract §2.4.2「解权局禁止发布分享」的状态门槛得以生效（若被洗成 FINISHED_* 会被 publish 放行）。api-contract §5 generate_replay 行已同步注明。

---

## 6. 情报双轨模型

### 6.1 两条轨道的存储

| 轨道 | 存储位置 | 内容 |
|---|---|---|
| **真值轨（服务端私有）** | ① units 表（敌军行）② snapshot.state.engine ③ game_events(visibility='SERVER') ④ en.mistranslation_ledger | 敌军真实兵力/位置/士气/意图、误译真相、误传/丢失真相、敌 AI 决策依据 |
| **玩家轨** | ① intel_reports 表 ② snapshot.state.player_view ③ game_events(visibility='PLAYER') ④ telegrams | 敌情估计（scale_text/区间/方向/置信度）、己方部队全量、显示用危机值 |

玩家轨的敌军数据**只有推测**：`pv.enemy_estimates` 由 intel_reports 聚合，永远不引用 en.units 的敌军数值。生成情报时，规则引擎读真值 → 施加误差/误译 → 只把**失真结果**写入 intel_reports + INTEL_RECEIVED(PLAYER)；真值与失真参数写 INTEL_MISTRANSLATED(SERVER)。

### 6.2 API 层结构性隔离（不是"字段过滤约定"，是"路径上不存在"）

1. **唯一出口函数**：`backend/app/services/game/player_view.py::get_player_view(session_id) -> PlayerSnapshot`。SQL 只取 `state #> '{player_view}'`（JSONB 路径抽取，engine 分支不进程序内存）；所有玩家端点（REST `GET /sessions/{id}/snapshot`、WS `state.patch`）只允许 import 这个函数。`services/game/engine_state.py`（读 engine 分支）位于独立模块，API 路由层 **import 它即 CI 失败**（import-linter 契约：`api.*` 禁止依赖 `services.game.engine_state`）。
2. **响应模型白名单**：`schemas/player/*.py` 全部 pydantic `model_config = ConfigDict(extra="forbid")`；`PlayerSnapshot`/`PlayerUnit`/`EnemyEstimate` 中**不存在**敌军 troop/morale/位置真值字段——想泄漏连字段都没有。
3. **事件/回放查询构造器强制过滤**：`EventQuery.for_player(session)` 统一追加 `visibility='PLAYER'`（进行中）/ `visibility IN ('PLAYER','REVIEW')`（REVIEW 后）；repository 层不提供无过滤的玩家侧查询方法；replays.timeline 生成函数签名只接收过滤后事件流（§2.19）。
4. **units 表无玩家序列化器**：不存在 `UnitOut` 之类直接映射 units 表的响应 schema；units 只被 worker 的结算代码读写。
5. **合约测试（CI 强制）**：对全部玩家端点响应做递归 key/值扫描，断言禁止标识不出现：`engine`、`real_troop`、`multiplier`、`mistranslation`、`enemy_ai_memo`、`rng_state`，以及任何敌方 unit_key 携带 `troop_current/morale/fatigue` 数值对象；另跑一条「误译局」端到端用例：真值 10000，断言响应任何角落不出现 10000。

### 6.3 旅/团误译事件的数据层表示（scenario-mvp §7 公式落库）

触发（回合 3，`source=RADIO_INTERCEPT`、`event=tucheng_enemy_strength`，概率 0.35，参数在 config.intel.mistranslation）时，规则引擎在**同一事务**写入：

1. `intel_reports` 一行：`estimate.troop_low/high = real * uniform(0.55, 0.65)` 区间化；`confidence = min(100, base_confidence + 15)`（虚高）；`scale_text="约4个团"`。**无任何真值列、无误译标记列**——数据库层面这行与正常情报不可区分（玩家轨自洽）。
2. `game_events`：`INTEL_RECEIVED`（PLAYER，显示值）+ `INTEL_MISTRANSLATED`（SERVER，真值 10000、multiplier、confidence_inflation=15、rule_ref）。
3. `snapshot.state.engine.mistranslation_ledger` 追加 `{intel_report_id, real_troop, multiplier, revealed:false}`。

玩家投入复核（侦察/电台复核/俘虏审讯，消耗机要科容量与时间）→ `INTEL_VERIFIED`：按 config.intel.verification 的成功率修正估计并生成 superseding 报告；复核成功即把 ledger 项 revealed=true（复盘不再重复揭示）。未复核则 SESSION_FINISHED 时统一补发 REVIEW 级揭示事件，复盘页显示「你当时看到 5000-6500，实际约 10000」——这正是评分锚点 `underestimated_guo` 的判定数据。

---

## 7. 规则引擎参数：scenarios.config JSONB 结构

technical-design §10-§12 与 scenario-mvp §6/§7/§9 的全部数值参数集中于此；规则引擎启动时用 pydantic `ScenarioConfig` 模型校验加载。**改参数 = 出新 scenario version 行，不改代码。**

```json
{
  "config_version": 1,
  "movement": {
    "base_speed_kmh": {"HQ": 3.5, "CORPS": 4.0, "DIVISION": 4.5, "REGIMENT": 5.0, "GROUP": 4.0, "GARRISON": 3.0, "REMNANT": 3.0},
    "terrain_cost": {"road": 1.0, "mountain_path": 1.5, "ridge": 1.9, "riverbank": 1.3, "river_crossing": 2.5},
    "weather_cost": {"CLEAR": 1.0, "LIGHT_RAIN": 1.15, "RAIN": 1.35, "FOG": 1.2},
    "fatigue_cost_bands": [[0, 1.0], [50, 1.15], [75, 1.35], [90, 1.6]],
    "command_delay": {"LOW": 1.1, "NORMAL": 1.0, "HIGH": 0.95, "URGENT": 0.9},
    "night_march_factor": 1.25,
    "forced_march": {"speed_factor": 1.3, "fatigue_per_hour": 4},
    "wounded_drag_factor_per_1000": 0.06
  },
  "combat": {
    "tick_minutes": 30,
    "base_casualty_rate_per_tick": 0.008,
    "ammo_factor_bands": [[0, 0.5], [30, 0.8], [60, 1.0]],
    "morale_factor_bands": [[0, 0.6], [25, 0.8], [50, 1.0], [80, 1.1]],
    "fatigue_factor_bands": [[0, 1.0], [50, 0.9], [75, 0.75], [90, 0.6]],
    "posture_factor": {"ATTACK": 1.0, "DEFEND": 1.35, "FEINT": 0.6, "WITHDRAW": 0.7, "RESERVE": 0.0,
                        "MARCH": 0.5, "RECON": 0.4, "PREPARE_CROSSING": 0.5, "REST": 0.3},
    "terrain_factor": {"HIGHGROUND": 1.3, "STRONGPOINT": 1.2, "CITY": 1.2, "PASS": 1.15, "TOWN": 1.1, "FERRY": 1.05, "BATTLEFIELD": 1.0, "EXIT": 1.0},
    "terrain_lethality": {"STRONGPOINT": 1.25, "HIGHGROUND": 1.2, "PASS": 1.15, "CITY": 1.1, "FERRY": 1.1, "BATTLEFIELD": 1.0, "TOWN": 0.9, "EXIT": 0.9},
    "exposure": {"ATTACK": 1.2, "DEFEND": 0.8, "WITHDRAW": 1.1, "FEINT": 0.9},
    "commander_factor_range": [0.9, 1.15],
    "wounded_ratio_of_casualties": 0.7
  },
  "signal_capacity": {
    "per_turn_base": 10,
    "cost_corps_order": 2, "cost_division_order": 3, "cost_regiment_order": 4,
    "urgent_surcharge": 2, "vague_surcharge_range": [1, 3], "council_cost": 3,
    "verification_cost": {"SCOUT": 2, "RADIO_INTERCEPT": 1, "PRISONER": 2},
    "overload_delay_chance_per_point": 0.08,
    "overload_garble_chance_per_point": 0.03,
    "overload_loss_chance_per_point": 0.01,
    "interventions_free": true
  },
  "hq_threat": {
    "warning_threshold": 80, "breach_threshold": 100,
    "weights": {"enemy_position_progress": 0.40, "red_line_break": 0.25, "morale_drop": 0.20, "reserve_depleted": 0.15}
  },
  "battle_theater": {
    "front_nodes": ["qinggangpo", "yingpengding", "yongansi", "loufengya", "red5_line", "hq_position", "ferry_road"],
    "min_interventions_supported": 5
  },
  "intel": {
    "mistranslation": {
      "trigger_source": "RADIO_INTERCEPT", "trigger_event": "tucheng_enemy_strength",
      "probability": 0.35, "scale_low": 0.55, "scale_high": 0.65, "confidence_inflation": 15
    },
    "generic_noise": {"troop_error_pct": 0.15, "confidence_decay_per_turn": 5},
    "verification": {"success_rate": {"SCOUT": 0.6, "PRISONER": 0.7, "RADIO_INTERCEPT": 0.5}, "turns_delay": 1}
  },
  "crossing": {
    "sites": {
      "hunxikou": {"initial_boats": 10, "boat_capacity_per_hour": 40, "pontoon_allowed": true},
      "caijiatuo": {"initial_boats": 6, "boat_capacity_per_hour": 40, "pontoon_allowed": true},
      "yuanhou": {"initial_boats": 8, "boat_capacity_per_hour": 40, "pontoon_allowed": true}
    },
    "pontoon_build_hours": 6, "pontoon_capacity_per_hour": 2000,
    "wounded_slowdown_factor": 1.3, "night_crossing_factor": 0.8
  },
  "pressure_clock": {"xue_yue_per_turn": 8, "extra_per_turn_after": {"turn": 6, "amount": 6}, "jiang_escalation_turns": [3, 6]},
  "weather_schedule": {"1": "CLEAR", "2": "LIGHT_RAIN", "3": "FOG", "4": "LIGHT_RAIN", "5": "FOG", "6": "CLEAR", "7": "RAIN", "8": "FOG"},
  "failure": {
    "troop_ratio_floor": 0.60,
    "morale_floor": 25, "morale_floor_turns": 2, "morale_floor_units": ["red_1_corps","red_3_corps","red_5_corps"],
    "escape_deadline_turn": 8,
    "ferry_blocked_defeat": true
  },
  "endings": {
    "historical_casualty_benchmark": {"low": 3000, "high": 4000, "presentation": "约数+区间+口径存差异"},
    "excellent_casualty_max": 3000,
    "pyrrhic_casualty_min": 5000, "pyrrhic_morale_avg_max": 40,
    "masterstroke_requires": {"crossed": true, "non_historical_route": true, "zone_max": "YELLOW", "score_min": 70}
  },
  "scoring": {
    "weights": {"survival": 0.30, "casualty": 0.20, "timing": 0.15, "intel_handling": 0.15,
                 "command_quality": 0.10, "historical_insight": 0.10},
    "anchors": ["identified_north_infeasible", "underestimated_guo", "timely_stop_loss",
                 "cadre_regiment_usage", "completed_crossing", "avoided_attrition"]
  },
  "supply": {"food_consumption_per_turn": 8, "ammo_resupply_in_town": 5},
  "llm": {
    "per_turn_budget_yuan": null,
    "cache_ttl_seconds": 86400,
    "pricing": {"deepseek-chat": {"in_per_1k": 0.001, "out_per_1k": 0.002},
                 "qwen-plus": {"in_per_1k": 0.0008, "out_per_1k": 0.002},
                 "qwen-turbo": {"in_per_1k": 0.0003, "out_per_1k": 0.0006}}
  }
}
```

说明：
- `terrain_factor`/`terrain_lethality` 现按 `location_type_enum` 八值全覆盖（TOWN/BATTLEFIELD/HIGHGROUND/STRONGPOINT/PASS/FERRY/CITY/EXIT）。新增的 STRONGPOINT/FERRY/CITY/EXIT 值按已有梯度**艺术化内插**（MAJOR-11）：STRONGPOINT 工事致死最高、CITY 城防守势偏高、FERRY 渡口临河带薄掩护、EXIT 开阔脱离带低强度；均可调参。**查找优先级**：`scenario_locations.terrain` 的 per-location 值（§2.7 的 lethality/move_cost）**优先**，缺失时回落本 config 按 `location_type` 的默认值。
- 渡口参数双源去歧义：规则引擎初始化 CrossingAssets 时**以 `config.crossing.sites` 为唯一真理源**；`scenario_locations.ferry_props`（§2.7）为派生/展示用途，seed 校验器断言两处 initial_boats/boat_capacity_per_hour/pontoon_allowed 一致。
- `interventions_free: true`：**拍板**——战术剧场六项干预不消耗机要科容量（危机时刻不该被容量卡死；源文档未定义，此处定死并可调）。
- `weather_schedule` 为艺术化设定（1 月黔北阴冷多雾基调），非史实气象记录；可整体调参。
- 过载三种后果的概率（delay/garble/loss）分档递减，delay 沿用 technical-design §11 的 8%/点。
- `llm.pricing` 为成本日志计价快照，随行情在新 version 中更新，不追改旧局。

---

## 8. seed 数据格式（backend/app/data/）

通用规则：
- 本节 schema 化的五个文件（scenario/locations/units/commanders/claims）均为 UTF-8 JSON；顶层带 `seed_version`（字符串）与 `entries`（数组）。另有第六个 seed 文件 `prompts.json`（PromptRegistry 种子，conventions §7、mvp-build-spec M1-3 裁决），其 schema 属 prompt 域，见 agent-prompts-v1.md，不在本文展开。
- seed 加载器 `python -m app.data.load_seed` 幂等：按自然键（code+version / location_key / unit_key / commander_key / claim_key / prompt_key）upsert，可重复执行。
- 所有 key 值必须与 conventions.md 一字不差；加载器启动即做全量交叉校验（unit 的 commander_key 必须在 commanders.json，location 引用必须在 locations.json，claim_refs 必须在 historical_claims.json），失败即退出。
- 兵力/资源数值为**艺术化游戏基线**，锚定 historical_claims 的区间，不宣称精确史实。

### 8.1 locations.json → scenario_locations

Schema：

```json
{
  "type": "object", "required": ["seed_version", "scenario_code", "entries"],
  "properties": {
    "seed_version": {"type": "string"}, "scenario_code": {"const": "yidu_chishui"},
    "entries": {"type": "array", "minItems": 14, "maxItems": 14, "items": {
      "type": "object",
      "required": ["location_key", "name_1935", "x", "y", "location_type", "terrain", "adjacency"],
      "properties": {
        "location_key": {"enum": ["tucheng","qinggangpo","yingpengding","yongansi","loufengya","hunxikou",
          "caijiatuo","yuanhou","bingan","fuxingchang","huangpidong","chishuicheng","gulin_exit","xishui_donghuang"]},
        "name_1935": {"type": "string"}, "name_modern": {"type": ["string","null"]},
        "x": {"type": "integer", "minimum": 0, "maximum": 1000},
        "y": {"type": "integer", "minimum": 0, "maximum": 1000},
        "location_type": {"enum": ["TOWN","BATTLEFIELD","HIGHGROUND","STRONGPOINT","PASS","FERRY","CITY","EXIT"]},
        "terrain": {"type": "object", "required": ["terrain_type"], "properties": {
          "terrain_type": {"enum": ["road","mountain_path","ridge","riverbank","river_crossing"]},
          "move_cost": {"type": "number", "description": "可省略，缺省回落 config.movement.terrain_cost"},
          "lethality": {"type": "number", "description": "可省略，缺省回落 config.combat.terrain_lethality（§7 查找优先级：per-location 优先）"},
          "cover": {"type": "number"}}},
        "ferry_props": {"type": ["object","null"]},
        "adjacency": {"type": "array", "items": {"type": "object",
          "required": ["to_location_key", "distance_km", "road_type"],
          "properties": {"to_location_key": {"type": "string"}, "distance_km": {"type": "number"},
            "road_type": {"enum": ["road","mountain_path","ridge","riverbank","river_crossing"]}}}},
        "notes": {"type": ["string","null"]}
      }
    }}
  }
}
```

示例条目（坐标照录 conventions §2；14 条必须全量、逐条对照）：

```json
{
  "location_key": "tucheng", "name_1935": "土城", "name_modern": "习水县土城镇",
  "x": 412, "y": 700, "location_type": "TOWN",
  "terrain": {"terrain_type": "road", "cover": 0.3},
  "ferry_props": null,
  "adjacency": [
    {"to_location_key": "qinggangpo", "distance_km": 3.0, "road_type": "mountain_path"},
    {"to_location_key": "hunxikou", "distance_km": 2.0, "road_type": "riverbank"},
    {"to_location_key": "caijiatuo", "distance_km": 14.0, "road_type": "riverbank"},
    {"to_location_key": "yuanhou", "distance_km": 28.0, "road_type": "mountain_path"}
  ],
  "notes": "统帅部所在；双名制标注（compliance §10 人工审校点）"
}
```

```json
{
  "location_key": "hunxikou", "name_1935": "浑溪口", "name_modern": "土城渡口",
  "x": 395, "y": 690, "location_type": "FERRY",
  "terrain": {"terrain_type": "river_crossing", "cover": 0.1},
  "ferry_props": {"initial_boats": 10, "boat_capacity_per_hour": 40, "pontoon_allowed": true},
  "adjacency": [
    {"to_location_key": "tucheng", "distance_km": 2.0, "road_type": "riverbank"},
    {"to_location_key": "gulin_exit", "distance_km": 40.0, "road_type": "mountain_path"}
  ],
  "notes": "一渡主渡口之一；渡河即向河西（x 减小方向）脱离"
}
```

### 8.2 units.json → scenario_units

Schema：

```json
{
  "type": "object", "required": ["seed_version", "scenario_code", "entries"],
  "properties": {
    "seed_version": {"type": "string"}, "scenario_code": {"const": "yidu_chishui"},
    "entries": {"type": "array", "minItems": 13, "maxItems": 13, "items": {
      "type": "object",
      "required": ["unit_key", "name", "side", "echelon", "initial_stats", "is_offmap", "player_controllable"],
      "properties": {
        "unit_key": {"enum": ["red_1_corps","red_2_division","red_3_corps","red_5_corps","red_9_corps",
          "junwei_column","cadre_regiment","guo_xunqi_group","pan_zuo_group","chishui_garrison",
          "qianjun_remnant","central_pressure","chuanjun_command"]},
        "name": {"type": "string"},
        "side": {"enum": ["RED","CHUAN","QIAN","CENTRAL"]},
        "echelon": {"enum": ["HQ","CORPS","DIVISION","REGIMENT","GROUP","GARRISON","REMNANT","OFFMAP","COMMAND"]},
        "commander_key": {"type": ["string","null"]},
        "parent_unit_key": {"type": ["string","null"]},
        "initial_location_key": {"type": ["string","null"]},
        "initial_stats": {"type": "object",
          "required": ["troop","ammo","food","fatigue","morale","wounded","training","equipment"],
          "properties": {"troop": {"type": "integer"}, "ammo": {"type": "integer"}, "food": {"type": "integer"},
            "fatigue": {"type": "integer"}, "morale": {"type": "integer"}, "wounded": {"type": "integer"},
            "training": {"type": "number"}, "equipment": {"type": "number"}}},
        "is_offmap": {"type": "boolean"}, "player_controllable": {"type": "boolean"},
        "notes": {"type": ["string","null"]}
      }
    }}
  }
}
```

示例条目：

```json
{
  "unit_key": "red_3_corps", "name": "红三军团", "side": "RED", "echelon": "CORPS",
  "commander_key": "peng_dehuai", "parent_unit_key": null,
  "initial_location_key": "qinggangpo",
  "initial_stats": {"troop": 13000, "ammo": 55, "food": 60, "fatigue": 35, "morale": 78, "wounded": 300, "training": 1.05, "equipment": 0.85},
  "is_offmap": false, "player_controllable": true,
  "notes": "青杠坡主攻；兵力为艺术化基线，锚定 claim: red_army_total_strength_193501"
}
```

```json
{
  "unit_key": "guo_xunqi_group", "name": "郭勋祺部", "side": "CHUAN", "echelon": "GROUP",
  "commander_key": "guo_xunqi", "parent_unit_key": null,
  "initial_location_key": "xishui_donghuang",
  "initial_stats": {"troop": 8000, "ammo": 75, "food": 70, "fatigue": 20, "morale": 72, "wounded": 0, "training": 1.0, "equipment": 1.1},
  "is_offmap": false, "player_controllable": false,
  "notes": "主追敌，战力强；回合3 误译情报的真值来源（连同潘佐部合计逾万，锚定 claim: tucheng_enemy_strength）"
}
```

### 8.3 commanders.json → commanders

Schema：

```json
{
  "type": "object", "required": ["seed_version", "entries"],
  "properties": {
    "seed_version": {"type": "string"},
    "entries": {"type": "array", "minItems": 16, "maxItems": 16, "items": {
      "type": "object",
      "required": ["commander_key", "name", "side", "role_1935", "agent_mode", "authority_level",
                   "command_scope", "behavior_weights", "persona", "speech_style", "mechanics",
                   "prompt_key", "prompt_version", "source_level"],
      "properties": {
        "commander_key": {"type": "string"}, "name": {"type": "string"},
        "side": {"enum": ["RED","CHUAN","QIAN","CENTRAL"]},
        "role_1935": {"type": "string"},
        "agent_mode": {"enum": ["LLM_REALTIME","LLM_TEMPLATE","SCRIPTED_PUBLIC","LLM_RESEARCH","RULE_CLOCK","RULE_WEAK","EVENT_SOURCE"]},
        "research_agent_mode": {"type": ["string","null"]},
        "authority_level": {"type": "integer", "minimum": 0, "maximum": 100},
        "command_scope": {"type": "array", "items": {"type": "string"}},
        "behavior_weights": {"type": "object",
          "required": ["risk_tolerance","casualty_sensitivity","intel_skepticism","mobility_preference",
                       "defense_preference","frontline_presence","obedience_style"],
          "properties": {
            "risk_tolerance": {"type": "number", "minimum": 0, "maximum": 1},
            "casualty_sensitivity": {"type": "number", "minimum": 0, "maximum": 1},
            "intel_skepticism": {"type": "number", "minimum": 0, "maximum": 1},
            "mobility_preference": {"type": "number", "minimum": 0, "maximum": 1},
            "defense_preference": {"type": "number", "minimum": 0, "maximum": 1},
            "frontline_presence": {"type": "number", "minimum": 0, "maximum": 1},
            "obedience_style": {"enum": ["accept","advise","argue","delay","resist_when_redline"]}}},
        "persona": {"type": "object", "description": "persona-schema 的 soul/core_tension/war_objectives/decision_bias/strengths/blind_spots/relationships 原样"},
        "speech_style": {"type": "object"},
        "mechanics": {"type": "array", "items": {"type": "string"}},
        "prompt_key": {"type": "string"}, "prompt_version": {"type": "string"},
        "source_level": {"type": "string"},
        "public_bio_md": {"type": ["string","null"]}, "portrait_asset": {"type": ["string","null"]}
      }
    }}
  }
}
```

示例条目 1（彭德怀，behavior_weights 编译自 core-personas-v1「敢啃硬骨头，但最恨白白送人」：能硬打/火气来自对部队负责→risk 偏高、casualty_sensitivity 高、亲临前线倾向高）：

```json
{
  "commander_key": "peng_dehuai", "name": "彭德怀", "side": "RED",
  "role_1935": "红三军团军团长",
  "agent_mode": "LLM_REALTIME", "research_agent_mode": null,
  "authority_level": 82,
  "command_scope": ["red_3_corps"],
  "behavior_weights": {
    "risk_tolerance": 0.70, "casualty_sensitivity": 0.85, "intel_skepticism": 0.55,
    "mobility_preference": 0.45, "defense_preference": 0.40, "frontline_presence": 0.85,
    "obedience_style": "argue"
  },
  "persona": {
    "soul": "他能硬打，是因为愿意把自己和部队压在最难的地方；他发火，是因为看不得命令轻飘飘地消耗士兵。",
    "core_tension": "有主攻职责不能遇难就退；但若敌情错了，硬拼就是把红三军团往消耗里推。",
    "war_objectives": ["完成青杠坡主攻任务", "不打没有意义的消耗仗"],
    "decision_bias": ["正面攻坚", "重视士气", "反感'不惜代价'式命令"],
    "strengths": ["攻坚", "带兵", "临阵决断"],
    "blind_spots": ["对拖延式机动缺乏耐心"],
    "relationships": [{"target": "liu_bocheng", "type": "peer", "battle_effect": "刘算风险，彭问'谁来顶住这一线'", "dialogue_note": "战术争论，不越界"}]
  },
  "speech_style": {"register": "半白话、军令电文", "sentence_length": "short", "tone": "刚烈",
    "favorite_moves": ["把话落到人、弹药、阵地上"], "never_say": ["现代政治评价", "史实外私生活臆造", "侮辱性表达"]},
  "mechanics": ["hard_assault", "casualty_alarm", "frontline_pressure"],
  "prompt_key": "persona_peng_dehuai", "prompt_version": "persona_v1_20260706",
  "source_level": "A/B",
  "public_bio_md": null, "portrait_asset": "portrait_peng_dehuai"
}
```

示例条目 2（刘伯承，数值直接取 core-personas-v1「数据库 seed 建议」，补 risk_tolerance/obedience_style）：

```json
{
  "commander_key": "liu_bocheng", "name": "刘伯承", "side": "RED",
  "role_1935": "总参谋长、军委纵队司令员",
  "agent_mode": "LLM_REALTIME", "research_agent_mode": null,
  "authority_level": 85,
  "command_scope": ["junwei_column"],
  "behavior_weights": {
    "risk_tolerance": 0.35, "casualty_sensitivity": 0.76, "intel_skepticism": 0.92,
    "mobility_preference": 0.72, "defense_preference": 0.55, "frontline_presence": 0.45,
    "obedience_style": "advise"
  },
  "persona": {
    "soul": "把情绪化战场变成可计算问题：敌从哪来、哪条山路能走、渡口能过多少人，是他开口前先算的东西。",
    "core_tension": "熟悉川军和地形因此更能看见危险；但参谋长不能只说'不行'，必须给出替代路线。",
    "war_objectives": ["敌情、地形、路线判断准确", "为统帅部保留可执行的第二方案"],
    "decision_bias": ["多源核对敌情", "先算时间和渡口容量"],
    "strengths": ["敌情分析", "路线规划", "战场算账"],
    "blind_spots": ["基础情报整体污染时，精算也会得出错误结论"],
    "relationships": [{"target": "peng_dehuai", "type": "peer", "battle_effect": "要求强攻四项条件齐备（敌编制/制高点/预备队/退路）", "dialogue_note": "指出执行条件，不羞辱"}]
  },
  "speech_style": {"register": "半白话、参谋术语", "sentence_length": "medium", "tone": "精算",
    "favorite_moves": ["先问敌情来源", "先算时间"], "never_say": ["现代政治评价", "史实外私生活臆造", "侮辱性表达"]},
  "mechanics": ["intel_audit", "route_planner", "battlefield_math"],
  "prompt_key": "persona_liu_bocheng", "prompt_version": "persona_v1_20260706",
  "source_level": "A/B",
  "public_bio_md": null, "portrait_asset": "portrait_liu_bocheng"
}
```

示例条目 3（毛泽东——演示公开模式结构性无实时 LLM：`agent_mode=SCRIPTED_PUBLIC`，仅研究模式切 `LLM_RESEARCH`）：

```json
{
  "commander_key": "mao_zedong", "name": "毛泽东", "side": "RED",
  "role_1935": "遵义会议后进入核心军事决策层",
  "agent_mode": "SCRIPTED_PUBLIC", "research_agent_mode": "LLM_RESEARCH",
  "authority_level": 95,
  "command_scope": [],
  "behavior_weights": {
    "risk_tolerance": 0.65, "casualty_sensitivity": 0.70, "intel_skepticism": 0.80,
    "mobility_preference": 0.90, "defense_preference": 0.30, "frontline_presence": 0.20,
    "obedience_style": "advise"
  },
  "persona": {
    "soul": "总在问：敌我力量变了没有，地形和时间变了没有，原计划是不是已经变成死棋；把目标从固定地点里抽出来。",
    "core_tension": "需要用胜利证明新指挥路线有效，但土城恰恰暴露了情报误判；敢冒险，但更重视保住主力和主动权。",
    "war_objectives": ["保住主力", "夺回战略主动权"],
    "decision_bias": ["敌变我变", "止损转向", "疑兵佯动"],
    "strengths": ["战略重构", "止损判断"],
    "blind_spots": ["基础情报错得太厉害时也可能误判伏击时机"],
    "relationships": []
  },
  "speech_style": {"register": "半白话、短句、把问题拆成敌我地时势", "sentence_length": "short", "tone": "沉稳",
    "favorite_moves": ["先指出矛盾，再给转向"], "never_say": ["现代政治评价", "史实外私生活臆造", "侮辱性表达"]},
  "mechanics": ["strategic_reframe", "stop_loss_trigger", "feint_bonus"],
  "prompt_key": "persona_mao_zedong", "prompt_version": "persona_v1_20260706",
  "source_level": "A/B",
  "public_bio_md": null, "portrait_asset": "portrait_mao_zedong"
}
```

> 公开模式下 `SCRIPTED_PUBLIC` 走预写文案库 + 规则触发（scripted_events / 固定节点建议），AgentRuntime 对该模式**没有 LLM 调用分支**；behavior_weights 仍被规则引擎的建议器使用（如 stop_loss_trigger 阈值判断）。zhou_enlai 同构。

### 8.4 scenario_yidu.json → scenarios + scenario_nodes

Schema：

```json
{
  "type": "object", "required": ["seed_version", "scenario", "nodes"],
  "properties": {
    "seed_version": {"type": "string"},
    "scenario": {"type": "object",
      "required": ["code", "version", "title", "start_date", "end_date", "total_turns", "briefing_md", "config"],
      "properties": {
        "code": {"const": "yidu_chishui"}, "version": {"type": "string"},
        "title": {"type": "string"}, "subtitle": {"type": ["string","null"]},
        "start_date": {"const": "1935-01-24"}, "end_date": {"const": "1935-01-29"},
        "total_turns": {"const": 8},
        "briefing_md": {"type": "string"},
        "config": {"type": "object", "description": "§7 ScenarioConfig 全量"}}},
    "nodes": {"type": "array", "minItems": 8, "maxItems": 8, "items": {
      "type": "object",
      "required": ["turn", "node_key", "title", "battle_date_label", "briefing_md", "objectives",
                   "interventions", "scripted_events", "transition_rules"],
      "properties": {
        "turn": {"type": "integer", "minimum": 1, "maximum": 8},
        "node_key": {"enum": ["occupy_tucheng","north_setback","assess_pursuers","ambush_qinggangpo",
          "tucheng_bloody_morning","crisis_intervention","westward_decision","cross_chishui"]},
        "title": {"type": "string"}, "battle_date_label": {"type": "string"},
        "briefing_md": {"type": "string"},
        "objectives": {"type": "array", "items": {"type": "object", "required": ["key","text"],
          "properties": {"key": {"type": "string"}, "text": {"type": "string"}, "weight": {"type": "number"}}}},
        "interventions": {"type": "array", "items": {"type": "string"}},
        "scripted_events": {"type": "array", "items": {"type": "object",
          "required": ["at_phase", "event_type", "payload"],
          "properties": {"at_phase": {"enum": ["TURN_START","MID_TURN","TURN_END"]},
            "event_type": {"type": "string"}, "payload": {"type": "object"}}}},
        "transition_rules": {"type": "object"}
      }
    }}
  }
}
```

示例 node 条目 1（回合 4）：

```json
{
  "turn": 4, "node_key": "ambush_qinggangpo", "title": "青杠坡设伏", "battle_date_label": "1935-01-27",
  "briefing_md": "军委二局报：尾追川军先头已过东皇殿…（此为剧情化简报，非史实原文。历史战役艺术化沙盘，非测绘导航地图）",
  "objectives": [
    {"key": "deploy_ambush", "text": "决定是否在青杠坡设伏并部署红三、红五军团", "weight": 0.6},
    {"key": "reserve_plan", "text": "明确干部团与红一军团回援安排", "weight": 0.4}
  ],
  "interventions": [],
  "scripted_events": [
    {"at_phase": "TURN_START", "event_type": "INTEL_RECEIVED",
     "payload": {"source": "SCOUT", "subject_unit_key": "guo_xunqi_group",
       "headline": "侦察连报：敌先头部队已进至漏风垭以东山地",
       "estimate": {"scale_text": "先头约一至两个团", "direction": "西向青杠坡"}, "confidence": 65}}
  ],
  "transition_rules": {"advance_when": "orders_resolved", "next_node_key": "tucheng_bloody_morning"}
}
```

示例 node 条目 2（回合 8）：

```json
{
  "turn": 8, "node_key": "cross_chishui", "title": "架桥渡河·一渡赤水", "battle_date_label": "1935-01-29",
  "briefing_md": "军委决议西渡。浑溪口、蔡家沱两处门板浮桥连夜架设…（剧情化简报，非史实原文）",
  "objectives": [
    {"key": "main_crossing", "text": "组织主力自浑溪口、蔡家沱、猿猴场西渡", "weight": 0.5},
    {"key": "rear_guard", "text": "指定后卫压住追敌，保障渡河序列", "weight": 0.3},
    {"key": "wounded_care", "text": "妥善安置伤员随队渡河", "weight": 0.2}
  ],
  "interventions": ["PREPARE_WEST_CROSSING", "PARTIAL_WITHDRAW"],
  "scripted_events": [
    {"at_phase": "TURN_START", "event_type": "WEATHER_CHANGED",
     "payload": {"turn": 8, "old": "RAIN", "new": "FOG", "effects_note": "晨雾掩护渡河"}}
  ],
  "transition_rules": {"finish_when": "red_main_crossed_ratio>=0.9 or defeat_condition", "ending_evaluation": true}
}
```

### 8.5 historical_claims.json → historical_claims

Schema：

```json
{
  "type": "object", "required": ["seed_version", "entries"],
  "properties": {
    "seed_version": {"type": "string"},
    "entries": {"type": "array", "items": {
      "type": "object",
      "required": ["claim_key", "category", "statement", "sources", "source_level_best", "confidence", "gameable"],
      "properties": {
        "claim_key": {"type": "string", "pattern": "^[a-z0-9_]+$"},
        "category": {"enum": ["EVENT","DATE","LOCATION","PERSON","STRENGTH","CASUALTY","QUOTE","ARTIFACT"]},
        "statement": {"type": "string"},
        "event_date": {"type": ["string","null"]},
        "location_key": {"type": ["string","null"]},
        "subjects": {"type": "array", "items": {"type": "string"}},
        "value": {"type": ["object","null"]},
        "sources": {"type": "array", "minItems": 1, "items": {"type": "object",
          "required": ["level", "title"],
          "properties": {"level": {"enum": ["A","B","C"]}, "title": {"type": "string"},
            "publisher": {"type": "string"}, "url": {"type": ["string","null"]},
            "accessed_date": {"type": ["string","null"]}, "note": {"type": ["string","null"]}}}},
        "source_level_best": {"enum": ["A","B","C"]},
        "confidence": {"type": "integer", "minimum": 0, "maximum": 100},
        "gameable": {"type": "boolean"},
        "review_status": {"enum": ["DRAFT","REVIEWED","FROZEN"]},
        "notes": {"type": ["string","null"]}
      }
    }}
  }
}
```

示例条目 1（误译机制的史实锚点）：

```json
{
  "claim_key": "tucheng_enemy_strength", "category": "STRENGTH",
  "statement": "土城战役前，红军对尾追川军兵力的判断明显低于实际；战斗中川军投入兵力持续增加，实际参战规模显著超出战前情报估计（不同史料口径存差异）。",
  "event_date": "1935-01-26/1935-01-28", "location_key": "qinggangpo",
  "subjects": ["guo_xunqi_group", "pan_zuo_group", "liu_bocheng"],
  "value": {"reported_scale": "约4个团", "actual_scale": "6个团以上、逾万人（口径存差异）", "presentation": "约数+区间+口径存差异"},
  "sources": [
    {"level": "A", "title": "四渡赤水纪念馆陈列史料", "publisher": "四渡赤水纪念馆", "url": "https://www.sdcs1935.com/", "accessed_date": "2026-07-06", "note": "土城战役敌情误判展陈"},
    {"level": "B", "title": "中央红军长征战史类学术著作（编制与兵力考订章节）", "publisher": "军史出版物", "url": null, "note": "旅/团编制歧义的来源依据"}
  ],
  "source_level_best": "A", "confidence": 85, "gameable": true,
  "review_status": "DRAFT",
  "notes": "游戏内「旅/团误译」机制（scenario-mvp §7）的史实锚点；具体数字为艺术化处理"
}
```

示例条目 2（一渡赤水日期/地点）：

```json
{
  "claim_key": "yidu_crossing_19350129", "category": "EVENT",
  "statement": "1935 年 1 月 29 日凌晨起，中央红军主力分由土城浑溪口、蔡家沱及猿猴场（今元厚）等渡口西渡赤水河，即『一渡赤水』。",
  "event_date": "1935-01-29", "location_key": "hunxikou",
  "subjects": ["junwei_column", "red_1_corps", "red_3_corps", "red_5_corps", "red_9_corps"],
  "value": {"crossing_sites": ["hunxikou", "caijiatuo", "yuanhou"]},
  "sources": [
    {"level": "A", "title": "四渡赤水纪念馆战役年表", "publisher": "四渡赤水纪念馆", "url": "https://www.sdcs1935.com/", "accessed_date": "2026-07-06", "note": null},
    {"level": "A", "title": "党史/军史文献中的一渡赤水条目", "publisher": "党史文献出版物", "url": null, "note": "日期与渡口交叉印证"}
  ],
  "source_level_best": "A", "confidence": 95, "gameable": true,
  "review_status": "DRAFT",
  "notes": "回合 8 结算与复盘『史实线』对照的基准事件"
}
```

示例条目 3（伤亡口径，复盘展示模板）：

```json
{
  "claim_key": "tucheng_casualties_range", "category": "CASUALTY",
  "statement": "土城（青杠坡）战斗红军伤亡约 3000 至 4000 人，不同史料口径存差异。",
  "event_date": "1935-01-28", "location_key": "qinggangpo",
  "subjects": ["red_3_corps", "red_5_corps", "cadre_regiment"],
  "value": {"low": 3000, "high": 4000, "unit": "人", "presentation": "约数+区间+口径存差异"},
  "sources": [
    {"level": "A", "title": "四渡赤水纪念馆土城战役展陈", "publisher": "四渡赤水纪念馆", "url": "https://www.sdcs1935.com/", "accessed_date": "2026-07-06", "note": null},
    {"level": "B", "title": "参战将领回忆录（土城战斗章节）", "publisher": "回忆录出版物", "url": null, "note": "口径差异来源"}
  ],
  "source_level_best": "A", "confidence": 80, "gameable": true,
  "review_status": "DRAFT",
  "notes": "config.endings.historical_casualty_benchmark 的数据来源；前端按 compliance §8 呈现，不做血腥表现"
}
```

---

## 9. alembic 迁移策略

1. **首版单迁移**：`alembic/versions/0001_initial.py` 一次建全（22 表 + 34 枚举（§3.1 的 12 + §3.2 的 22）+ 全部索引/触发器）。开发期 schema 迭代 = 删库重跑 0001（`alembic downgrade base && upgrade head`），**不追加 000x 小迁移**；对外发布（第一批真实用户数据落库）后冻结 0001，改走增量迁移。
2. **PG enum 手动 CREATE TYPE（铁律）**：autogenerate 不会为 enum 列生成 CREATE TYPE。0001 的 `upgrade()` 开头集中建类型：
   ```python
   from sqlalchemy.dialects import postgresql

   _ENUMS = {
       "session_status_enum": ["CREATED","BRIEFING","ORDERING","AI_CONSULTING","RESOLVING",
                                "BATTLE_THEATER","WAITING_PLAYER","REVIEW","FINISHED_VICTORY",
                                "FINISHED_FAILURE","PLAYER_RELIEVED"],
       # …… §3.1 的 12 个 + §3.2 的 22 个 = 34 个，值全大写，与 conventions 一字不差
   }

   def upgrade():
       bind = op.get_bind()
       for name, values in _ENUMS.items():
           postgresql.ENUM(*values, name=name).create(bind, checkfirst=True)   # checkfirst 幂等
       op.create_table(..., sa.Column("status",
           postgresql.ENUM(name="session_status_enum", create_type=False)), ...)  # create_type=False 防重复建
   ```
   - 列定义处必须 `create_type=False`，否则 create_table 会再次 CREATE TYPE 报 duplicate。
   - `downgrade()` 末尾逆序 `DROP TYPE IF EXISTS`（先删表后删类型）。
3. **SAEnum 对齐**：模型里 `SAEnum(PyEnum, name="xxx_enum", native_enum=True)`；Python 成员名=值=PG 值全大写（§1.3），杜绝 `.name`/`.value` 错位。
4. **append-only 触发器入迁移**：
   ```python
   op.execute("""
   CREATE OR REPLACE FUNCTION reject_mutation() RETURNS trigger AS $$
   BEGIN RAISE EXCEPTION '% is append-only', TG_TABLE_NAME; END;
   $$ LANGUAGE plpgsql;
   CREATE TRIGGER trg_game_events_append_only
     BEFORE UPDATE OR DELETE ON game_events
     FOR EACH ROW EXECUTE FUNCTION reject_mutation();
   """)
   ```
   （telegrams 例外：`is_read`、intel_reports 例外：`verified/superseded_by/telegram_id`——这两表不挂全表触发器，靠 ORM 白名单列更新纪律。）
5. **部分唯一索引用原生 SQL**：`op.create_index(..., postgresql_where=sa.text("idempotency_key IS NOT NULL"))`；users email 的 `lower(email)` 函数索引同理。
6. **扩展**：`op.execute("CREATE EXTENSION IF NOT EXISTS pgcrypto")`（gen_random_uuid，PG13 以下需要；容器 PG16 亦保留以兼容）。
7. **seed 不进迁移**：迁移只管 schema；seed 由 `python -m app.data.load_seed` 独立执行（幂等 upsert，§8），CI 里 `upgrade head && load_seed && pytest`。
8. **未来 ALTER TYPE 注意**：PG 的 `ALTER TYPE ... ADD VALUE` 不能在事务块内执行（alembic 默认事务内）→ 需要 `with op.get_context().autocommit_block():`；这是把 event_type 留成 VARCHAR 的另一动机。

---

## 10. ER 关系总览

```mermaid
erDiagram
    users ||--o| guest_identities : "1:1 游客身份"
    users ||--o| user_settings : "1:1"
    users ||--o| user_quotas : "1:1"
    users ||--o{ player_memories : ""
    users ||--o{ game_sessions : ""

    scenarios ||--o{ scenario_nodes : "8 回合节点"
    scenarios ||--o{ scenario_locations : "14 地点"
    scenarios ||--o{ scenario_units : "13 单位模板"
    scenario_units }o--o| commanders : "commander_key"

    scenarios ||--o{ game_sessions : ""
    game_sessions ||--o{ game_state_snapshots : "每回合快照"
    game_sessions ||--o{ units : "实例化(真值,含敌军)"
    game_sessions ||--o{ intel_reports : "玩家可见敌情"
    game_sessions ||--o{ orders : ""
    game_sessions ||--o{ telegrams : ""
    game_sessions ||--o{ council_meetings : ""
    game_sessions ||--o{ game_events : "append-only 事实源"
    game_sessions ||--o| replays : "1:1 复盘"

    units }o--o| commanders : "commander_key"
    orders }o--o| council_meetings : "决议产单"
    council_meetings ||--|| game_state_snapshots : "locked_snapshot"
    telegrams }o--o| commanders : "sender"
    telegrams }o--o| orders : ""
    telegrams }o--o| intel_reports : ""
    telegrams }o--o| council_meetings : ""
    telegrams }o--o| llm_call_logs : ""
    intel_reports |o--o| intel_reports : "superseded_by"

    game_sessions ||--o{ llm_call_logs : ""
    game_sessions ||--o{ safety_audit_logs : ""
    users ||--o{ llm_call_logs : ""
    users ||--o{ safety_audit_logs : ""
    safety_audit_logs }o--o| llm_call_logs : ""
    commanders ||--o{ llm_call_logs : "commander_key"
    player_memories }o--o| commanders : "commander_key"
    historical_claims ||..o{ telegrams : "claim_refs(JSONB,逻辑引用)"
    historical_claims ||..o{ replays : "史实线对照(逻辑引用)"
```

文字补充（mermaid 表达不了的）：
- `game_events` 与 units/intel_reports/orders 等的关系是**事件→投影**（payload 里以业务键/UUID 逻辑引用，不建 FK——事件必须能先于/独立于投影行存在）。
- `scenario_locations.location_key` 被 units.location_key、march.path、intel_reports.location_key、historical_claims.location_key 以字符串逻辑引用（§1.5 校验策略）。
- 真值/玩家视图的边界不在 ER 里而在**访问路径**：units 表与 snapshot.engine 只有 worker 可读写；玩家侧一切读取都终止于 snapshot.player_view、intel_reports、telegrams、visibility='PLAYER' 的 game_events（§6）。

---

## 附：本文档对上游文档的遵从声明

- 所有业务 ID、枚举值、回合/地点/单位/人物注册表：与 conventions.md v1 一字不差；新增项集中在 §3.3「conventions 增补建议」，待回写 conventions 后生效。
- 所有 AI 台词示例（含 seed briefing、事件示例中的电文文案）均为**剧情化文本，非史实原话**；telegrams.historical_note 列级强制。
- 公开模式下 `mao_zedong` / `zhou_enlai` 的 `agent_mode=SCRIPTED_PUBLIC` 使实时 LLM 在代码路径上不可达（conventions §8-2）；仅 `user_settings.research_mode_enabled=true` 且弹窗确认后，AgentRuntime 才按 `research_agent_mode=LLM_RESEARCH` 装载。
