# API 契约 v1（api-contract.md）

> 本文档是《四渡赤水：统帅席》**前后端并行施工的唯一接口依据**。
> 字段真理源 = `docs/data-model.md`；ID / 枚举 / 回合 / 地点 / 单位 / 人物真理源 = `docs/conventions.md`，本文所有引用与其一字不差；冲突时以上述两文档为准并回写本文件。
> 阅读前置：conventions.md、data-model.md、technical-design.md、ai-agents.md、product.md。
> 合规声明：本文所有 AI 台词示例均为**剧情化回电，非史实原话**；公开模式下 `mao_zedong` / `zhou_enlai` 无实时 LLM 调用路径（conventions §8-2），本契约不提供任何绕过该约束的接口。

---

## 1. 全局约定

### 1.1 Base path 与版本

- 所有 REST 端点前缀：`/api`（无 `/v1` 段；MVP 期间破坏性变更直接改文档+双端同步，对外发布后再引入版本段）。
- WebSocket 端点前缀：`/ws`（不带 `/api`，与 technical-design §8 一致）。
- 开发环境：API `http://localhost:8000`，前端 dev `http://localhost:5173`（CORS 允许该 origin，`Authorization` / `X-Request-Id` / `Idempotency-Key` 入 `Access-Control-Allow-Headers`）。
- `Content-Type: application/json; charset=utf-8`（请求与响应）。非 JSON 请求体 → `400 VALIDATION_JSON_MALFORMED`。

### 1.2 通用请求头

| 头 | 必填 | 说明 |
|---|---|---|
| `Authorization` | 除 §1.3 豁免端点外必填 | `Bearer gt_<token>`；缺失 → 401 `AUTH_MISSING_TOKEN` |
| `X-Request-Id` | 否 | 客户端生成的请求追踪 ID（≤64 字符，建议 UUID）。服务端原样回显到响应头；缺省时服务端生成 `req_<ulid>`。所有错误信封携带最终 `request_id`，前后端排障对账用 |
| `Idempotency-Key` | 见 §1.8 | 幂等键（≤200 字符）。`POST /sessions`、`POST .../orders`、`POST .../advance`、`POST .../council`、`POST .../interventions`、`POST .../surrender` 支持；orders 与 advance **强烈要求客户端始终携带** |
| `Content-Type` | 有请求体时必填 | `application/json` |

响应头：所有响应回带 `X-Request-Id`；幂等重放的响应额外带 `Idempotency-Replayed: true`；429 带 `Retry-After`（秒）。

### 1.3 游客 token 签发与校验流程

**鉴权豁免端点**（仅两个）：`POST /api/auth/guest`、`GET /api/replays/{share_code}`。其余一切端点（含 WS）都要求 Bearer token。

**token 形态**：`gt_` 前缀 + 32 字节 CSPRNG 的 base64url（共 46 字符）。**不是 JWT**——服务端只存 `sha256(token)` 于 `guest_identities.guest_token_hash`（data-model §2.2），token 原文只在签发响应中出现一次，丢失即重开游客身份。

**签发**（`POST /api/auth/guest`，详见 §2.1.1）：
1. 校验 IP 限流（§7.2）；
2. 同一事务插入：`users`(kind=GUEST) + `guest_identities`(device_hash=sha256(指纹), guest_token_hash) + `user_settings`(全默认) + `user_quotas`(默认值，开发期 limit=NULL)；
3. 返回 token 原文。`expires_at=NULL`（长期有效，MVP 不过期；后续风控可回填）。

**校验**（FastAPI dependency `get_current_user`，每请求执行）：
1. 取 `Authorization` 头，格式非 `Bearer gt_*` → 401 `AUTH_INVALID_TOKEN`；
2. `sha256(token)` 查 `guest_identities.guest_token_hash`（唯一索引）→ 未命中 401 `AUTH_INVALID_TOKEN`；
3. `expires_at` 非空且已过 → 401 `AUTH_TOKEN_EXPIRED`；
4. 关联 `users.status`：`BANNED`/`DELETED` → 403 `AUTH_USER_BANNED`；
5. 通过后节流更新 `last_seen_at`（每用户 ≥60s 才写一次，Redis 记上次写入时刻，避免读路径写放大）。
6. 升级注册（`POST /api/auth/upgrade`）后 **guest token 继续有效**（guest_identities 行保留），后续版本再加 email+password 登录换发。

**归属校验（全局纪律）**：凡路径含 `{session_id}` 的端点，先查 `game_sessions.user_id == 当前用户`；**不匹配与不存在一律返回 404 `SESSION_NOT_FOUND`**（不区分 403，防归属探测；UUID 主键已防枚举，此为双保险）。council / intel / order 等子资源同理：子资源不属于该 session → 404 对应 `*_NOT_FOUND`。

### 1.4 统一错误信封

任何非 2xx 响应体固定为：

```json
{
  "error": {
    "code": "ORDER_CAPACITY_EXCEEDED",
    "message": "本回合机要科容量已用尽（10/10），命令未能发出。",
    "detail": {"capacity": 10, "used": 10, "requested_cost": 2},
    "request_id": "req_01J1ZK8Q2M5X"
  }
}
```

- `code`：错误码（§1.5 总表），机读、全大写、分组前缀。
- `message`：**可直接展示给玩家的简体中文**（电报体语气可选，不含堆栈/内部术语）。
- `detail`：结构化机读补充，各错误码自定义 schema，可为 `{}`；**永不包含 engine 真值区数据**。
- `request_id`：同响应头 `X-Request-Id`。
- FastAPI 默认 422 校验错误统一改写为 `VALIDATION_ERROR` 信封，`detail.errors = [{loc, msg, type}]`（pydantic 原始条目）。

### 1.5 错误码总表

| code | HTTP | 触发场景 | detail 关键字段 |
|---|---|---|---|
| **AUTH_ 组** | | | |
| `AUTH_MISSING_TOKEN` | 401 | 未带 Authorization | — |
| `AUTH_INVALID_TOKEN` | 401 | token 格式错/查无此 hash | — |
| `AUTH_TOKEN_EXPIRED` | 401 | expires_at 已过 | `expired_at` |
| `AUTH_USER_BANNED` | 403 | users.status=BANNED/DELETED | — |
| `AUTH_ALREADY_REGISTERED` | 409 | 已注册用户再调 upgrade | — |
| `AUTH_EMAIL_TAKEN` | 409 | upgrade 邮箱已被占用 | — |
| **SESSION_ 组** | | | |
| `SESSION_NOT_FOUND` | 404 | 战局不存在**或不属于当前用户** | — |
| `SESSION_INVALID_STATE` | 409 | 当前 session_status 不允许此端点（§3 矩阵） | `current_status`, `allowed_statuses` |
| `SESSION_LOCKED` | 409 | Redis 战局锁被占（并发 advance/orders 撞锁） | `retry_after_ms` |
| `SESSION_PAUSED` | 409 | 软暂停中调用写端点（§2.3.15） | — |
| `SESSION_SCENARIO_NOT_FOUND` | 404 | 开局时 scenario_code/version 无 ACTIVE 行 | `scenario_code` |
| `SESSION_COUNCIL_ACTIVE` | 409 | 已有未决会议再 convene | `council_meeting_id` |
| `SESSION_COUNCIL_NOT_FOUND` | 404 | council_meeting_id 不存在/不属于该局 | — |
| `SESSION_COUNCIL_NOT_READY` | 409 | 会议未到待拍板态（synthesis 未就绪）就 resolve | `council_status` |
| `SESSION_INTEL_NOT_FOUND` | 404 | intel_report_id 不存在/不属于该局 | — |
| `SESSION_REPLAY_NOT_READY` | 404 | 复盘报告尚未生成（generate_replay 未完成） | `session_status` |
| **ORDER_ 组** | | | |
| `ORDER_NOT_FOUND` | 404 | order_id 不存在/不属于该局 | — |
| `ORDER_EMPTY` | 422 | NL 无 raw_text / 结构化无 items | — |
| `ORDER_CAPACITY_EXCEEDED` | 422 | 机要科容量不足（同步结算路径） | `capacity`, `used`, `requested_cost` |
| `ORDER_UNKNOWN_UNIT` | 422 | target_unit 不在 conventions §3 / 非本局单位 | `unit_key` |
| `ORDER_UNKNOWN_LOCATION` | 422 | location 不在 conventions §2 | `location_key` |
| `ORDER_OUT_OF_SCOPE` | 422 | 对非 player_controllable 单位下令 | `unit_key` |
| `ORDER_INVALID_ACTION` | 422 | action 与单位/地点组合非法（如对非渡口 PREPARE_CROSSING） | `item_id`, `reason` |
| `ORDER_INTERVENTION_UNAVAILABLE` | 422 | intervention_key 不在 pv.available_interventions | `intervention_key`, `available` |
| `ORDER_VERIFY_NOT_VERIFIABLE` | 422 | 情报不可复核 / 已复核 / 已被替代 | `intel_report_id` |
| **SAFETY_ 组** | | | |
| `SAFETY_INPUT_BLOCKED` | 422 | 输入触发 L3_FALLBACK，命令/发言不受理 | `action:"L3_FALLBACK"`, `fallback_telegram_id` |
| `SAFETY_RELIEVED` | 403 | 输入触发 L4_RELIEVE，本局解除指挥权 | `action:"L4_RELIEVE"` |
| `SAFETY_RESEARCH_CONFIRM_REQUIRED` | 428 | 开研究模式未带确认标志/文案版本不符；或 mode=RESEARCH 开局但设置未启用 | `confirm_text_version`, `confirm_text_md` |
| `SAFETY_LEVEL_FORBIDDEN` | 403 | 公开环境把 content_safety_level 调到 0 | `min_level` |
| **RATE_ 组** | | | |
| `RATE_LIMITED` | 429 | 通用频控命中（§7.2） | `scope`, `retry_after_seconds` |
| `RATE_SESSION_QUOTA` | 429 | user_quotas.daily_sessions 用尽 | `limit`, `used`, `resets_at` |
| `RATE_LLM_QUOTA` | 429 | daily_llm_tokens/cost 额度用尽（开发期 NULL=不触发） | `resets_at` |
| **VALIDATION_ 组** | | | |
| `VALIDATION_ERROR` | 422 | pydantic 字段校验失败 | `errors[]` |
| `VALIDATION_JSON_MALFORMED` | 400 | 请求体非合法 JSON / Content-Type 错误 | — |
| `VALIDATION_IDEMPOTENCY_CONFLICT` | 409 | 同 Idempotency-Key 不同请求体；或首个请求仍在执行中 | `in_flight`(bool) |
| `VALIDATION_PAGINATION` | 422 | 分页参数非法（after_id/before_id 同给、limit 越界） | — |

WS 关闭码（非 HTTP，见 §4.6）：`4400/4401/4404/4408/4409`。

### 1.6 时间与格式约定

- **现实时间**一律 ISO8601 UTC 带 `Z`：`2026-07-06T08:12:31Z`（毫秒可选）。数据库 TIMESTAMPTZ → 序列化为 UTC。
- **战役内时间**（GameTime）用 data-model §4.5 `$defs.GameTime` 模式：`1935-01-28T10:30`（无时区，纯剧情时间轴，前端直接展示）。
- 业务键（`unit_key`/`location_key`/`commander_key`/`node_key`）：`^[a-z0-9_]+$`，取值 = conventions 注册表。
- 枚举值：请求与响应中一律**全大写**（与 PG enum、Python enum 三者恒等，data-model §1.3）。
- UUID：标准 36 字符小写连字符形式。
- 金额：字符串化的 decimal（如 `"0.031500"`，单位元），避免浮点误差。

### 1.7 分页约定

三种分页形态，端点各自声明用哪种：

| 形态 | 参数 | 适用 | 响应包络 |
|---|---|---|---|
| **seq 增量** | `after_seq`(≥0, 默认 0) + `limit`(1..500, 默认 100) | `GET .../events` | `{"items": [...], "latest_seq": 812, "has_more": false}` |
| **id 游标** | `after_id` **或** `before_id`（互斥，都不给 = 最新一页）+ `limit`(1..100, 默认 30) | `GET .../telegrams` | `{"items": [...], "latest_id": 145, "has_more": false}` |
| **不透明游标** | `cursor`(服务端签发的 base64 串) + `limit`(1..100, 默认 20) | `GET /sessions`、`GET /archive/sources` | `{"items": [...], "next_cursor": "eyJv...", "has_more": true}` |

- `items` 排序：seq 增量与 `after_id` 升序；`before_id` 与不透明游标按 `created_at DESC`。
- **seq 有空洞**：`game_events.seq` 对玩家不可见的事件（visibility=SERVER/REVIEW）占号但不返回，客户端**不得假设连续**，翻页只认 `latest_seq`/`has_more`。
- 越界/互斥违规 → 422 `VALIDATION_PAGINATION`。

### 1.8 幂等策略（Idempotency-Key）

**目标**：网络重试 / 双击 / 前端重连补发不会二次扣容量、二次开局、二次结算。

机制（双保险，与 data-model §4.3 对齐）：

1. **API 层响应缓存**：Redis key `idem:{user_id}:{sha256(method + path + idempotency_key)}`，value = `{status_code, response_body, body_sha256}`，TTL 24h。
   - 命中且请求体 sha256 相同 → 原样重放缓存响应 + 响应头 `Idempotency-Replayed: true`，**不执行任何副作用**；
   - 命中但请求体不同 → 409 `VALIDATION_IDEMPOTENCY_CONFLICT`；
   - 首个请求执行期间（写占位 value `{in_flight:true}`，TTL 60s）重复到达 → 409 `VALIDATION_IDEMPOTENCY_CONFLICT`，`detail.in_flight=true`，客户端退避 2s 重试。
2. **事件层去重兜底**：该请求写入的事件批次头事件携带 `game_events.idempotency_key = "api:{endpoint_tag}:{session_id}:{idempotency_key}"`（如 `api:orders:7f9c…:d6e1a2…`），部分唯一索引冲突 → 短路返回既有结果（Redis 失效时兜底）。**事件层列宽为 VARCHAR(300)（data-model §2.18），组合键 `api:{endpoint_tag}:{session_id}:{≤200 客户端 key}` 最长约 255，不得超此**。
3. **advance 的额外状态门槛**：请求体可带 `expected_turn` / `expected_status` 乐观锁（§2.3.14）；即使不带 Idempotency-Key，状态已推进的重复 advance 也只会得到 409 `SESSION_INVALID_STATE`，不会二次结算。
4. 客户端生成规则建议：`crypto.randomUUID()`，每次**用户意图**一个 key（重试复用同 key，新意图换 key）。

### 1.9 公共响应结构（$defs，全文引用）

以下结构被多个端点复用，字段与 data-model 对应表一致；**所有玩家侧响应模型 pydantic `extra="forbid"`，不存在 engine 真值字段**（data-model §6.2）。

**`SessionOut`**（游标源 `game_sessions`；`rng_seed`、`llm_budget` 明细、`last_event_seq` 分配器不出网）：

```json
{
  "id": "7f9c1e2a-3b4d-4c5e-8f60-112233445566",
  "scenario": {"id": "0a1b2c3d-…", "code": "yidu_chishui", "version": "1.0.0", "title": "一渡赤水·统帅席"},
  "mode": "STANDARD",
  "status": "ORDERING",
  "current_turn": 5,
  "current_node_key": "tucheng_bloody_morning",
  "paused": false,
  "ending_type": null,
  "counterfactual_zone": null,
  "score": null,
  "latest_event_seq": 812,
  "llm_degraded": false,
  "started_at": "2026-07-06T07:58:00Z",
  "finished_at": null,
  "created_at": "2026-07-06T07:57:41Z"
}
```

- `latest_event_seq`：= `game_sessions.last_event_seq` 当前值（含不可见事件占号），WS 重连与 events 拉取的游标基准。
- `paused`：软暂停标志（Redis，§2.3.15），非 session_status。
- `llm_degraded`：= `llm_budget.degraded`，前端可提示「参谋部通讯繁忙，回电从简」。

**`PlayerSnapshotOut`**（`GET .../snapshot` 与 WS `state.patch` 共用）：

```json
{
  "session_id": "7f9c1e2a-…",
  "turn": 5,
  "node_key": "tucheng_bloody_morning",
  "session_status": "ORDERING",
  "weather": "FOG",
  "game_time": "1935-01-28T09:00",
  "basis": {"snapshot_id": "ee40c3d4-…", "event_seq": 806},
  "latest_event_seq": 812,
  "player_view": { "…": "结构与 data-model §5.1 的 player_view 分支一字不差" }
}
```

- `player_view` 的 JSON Schema **不在本文重复**，唯一定义在 data-model §5.1（`units`(仅 RED)/`enemy_estimates`/`intel_reports`/`hq_threat`/`signal_capacity`/`crossing_assets`/`pending_orders`/`council`/`objectives`/`available_interventions`/`recent_telegram_ids`）。
- `basis`：本视图基于的最近快照；`latest_event_seq`：已 reduce 到的事件号（= 服务端当场把快照后事件 reduce 完再出网，客户端拿到的是**即时一致视图**）。
- 服务端实现约束（施工纪律）：本结构只能由 `services/game/player_view.py::get_player_view()` 产出（data-model §6.2-1）。

**`TelegramOut`**（源 `telegrams`；`llm_call_log_id` 内部审计字段不出网）：

```json
{
  "id": 121,
  "turn": 5,
  "kind": "COMMANDER_REPLY",
  "sender_commander_key": "liu_bocheng",
  "sender_label": "刘伯承",
  "body_md": "敌情来源单一，未可全信。建议红二师先行回撤待命，渡口工事同步准备，两手都要硬。（剧情化回电，非史实原话）",
  "payload": {"intent": "ADVISE", "summary": "敌情来源单一，建议双保险", "confidence": 0.78},
  "tone": "GRAVE",
  "historical_note": "剧情化回电，非史实原话",
  "claim_refs": [],
  "order_id": "cc20c3d4-…",
  "intel_report_id": null,
  "council_meeting_id": null,
  "is_read": false,
  "created_at": "2026-07-06T08:12:31Z"
}
```

- `tone`：**可选**，枚举 `CALM`/`GRAVE`/`INTENSE`，缺省 `CALM`；用途=前端立绘表情切换（sandbox-visual-spec §11.3）。源自 `telegrams.payload.tone`（data-model §2.16），由服务端按电文语气写入，`telegram.new` 帧一并下发。

**`EventOut`**（源 `game_events`，仅 visibility 允许行；`id`(BIGSERIAL) 不出网，业务序号是 `seq`）：

```json
{
  "seq": 807,
  "turn": 5,
  "event_type": "CAPACITY_CONSUMED",
  "actor": "RULE_ENGINE",
  "visibility": "PLAYER",
  "payload": {"order_id": "cc20c3d4-…", "cost": 5, "used_after": 7, "capacity": 10, "overloaded": false},
  "caused_by_seq": 805,
  "created_at": "2026-07-06T08:12:30Z"
}
```

- `payload` schema 按 event_type 查 data-model §4.5（41 类全集），本文不重复。
- `visibility`：进行中恒为 `PLAYER`；REVIEW 后可出现 `REVIEW`（复盘揭示，前端用于「真相」样式）。
- `caused_by_seq` 若指向玩家不可见事件，序列化时**置 null**（防侧信道）。

**`OrderOut`**（源 `orders`；`parse_llm_call_id` 不出网）：

```json
{
  "id": "cc20c3d4-…",
  "turn": 5,
  "source": "NATURAL_LANGUAGE",
  "raw_text": "命令彭德怀继续压住青杠坡，干部团准备投入",
  "map_refs": ["qinggangpo", "cadre_regiment"],
  "player_intent": {"intent": "attack_with_reserve", "constraints": ["avoid_high_casualties"], "urgency": "HIGH"},
  "items": [{"item_id": "i1", "target_unit": "red_3_corps", "action": "ATTACK", "location": "qinggangpo", "priority": "HIGH", "assigned_commander": "peng_dehuai"}],
  "status": "PARSED",
  "priority": "HIGH",
  "capacity_cost": null,
  "council_meeting_id": null,
  "reject_reason": null,
  "created_at": "2026-07-06T08:12:29Z",
  "updated_at": "2026-07-06T08:12:31Z"
}
```

**`CouncilOut`**（源 `council_meetings`）：

```json
{
  "id": "dd30c3d4-…",
  "turn": 7,
  "topic": "CROSS_WEST",
  "topic_detail": null,
  "status": "IN_PROGRESS",
  "attendee_keys": ["zhu_de", "liu_bocheng", "peng_dehuai", "lin_biao", "dong_zhentang"],
  "staff_summary_md": "参谋部汇总：当面之敌不少于六个团…（剧情化文本，非史实原文）",
  "synthesis": {"conflicts": ["强攻与西渡不可兼得"], "risks": ["渡口容量不足"], "options": [{"option_id": "o1", "label": "准备西渡赤水", "summary": "…", "supporters": ["liu_bocheng", "lin_biao", "zhu_de"], "order_items": [{"item_id": "co1", "target_unit": "junwei_column", "action": "PREPARE_CROSSING", "location": "hunxikou", "priority": "URGENT"}]}], "recommendation": "o1"},
  "resolution": null,
  "capacity_cost": 3,
  "fallback_applied": false,
  "convened_at": "2026-07-06T08:40:00Z",
  "resolved_at": null
}
```

**`SafetyBlock`**（写端点响应中随和平级安全动作附带；L3/L4 不用此块而走错误信封）：

```json
{"action": "L2_REWRITE", "notice": "统帅，此话已按战地电文体例转发。", "rewritten_text": "命令红三军团加强青杠坡正面攻势"}
```

**`MeOut`**：见 §2.1.3。

---

## 2. 端点契约

> 每个端点按固定格式给出：鉴权与状态、请求 schema、响应 schema、错误码、副作用（写表/发事件/推 WS/派 Celery）、幂等、示例。
> 「状态」列指允许调用的 `session_status`（§3 矩阵是汇总视图）；违反 → 409 `SESSION_INVALID_STATE`。
> 所有 2xx 写端点响应中的电文均已带 `historical_note`。

### 2.1 认证与用户

#### 2.1.1 `POST /api/auth/guest` —— 签发游客身份

- 鉴权：**无**（豁免端点）。限流：10 次/小时/IP（§7.2）。
- 请求：

```json
{
  "device_fingerprint": "fp_9b1c…（string, 16..128, 前端指纹库产出，服务端只存 sha256）",
  "user_agent_summary": "Chrome 127 / Win11（string, ≤200, 可选）"
}
```

- 响应 `201`：

```json
{
  "token": "gt_Xk3jP9…（仅此一次返回原文）",
  "token_type": "Bearer",
  "expires_at": null,
  "user": {"id": "b1a2c3d4-…", "kind": "GUEST", "display_name": "无名统帅", "created_at": "2026-07-06T07:55:00Z"}
}
```

- 错误：`VALIDATION_ERROR`、`RATE_LIMITED`。
- 副作用：INSERT `users` + `guest_identities` + `user_settings` + `user_quotas`（单事务）；无 game_events。
- 幂等：无 Idempotency-Key（重复调用 = 新游客身份，本身无害；靠限流约束）。

#### 2.1.2 `POST /api/auth/upgrade` —— 游客升级注册（预留）

- 鉴权：Bearer（kind=GUEST）。
- 请求：`{"email": "a@b.com（RFC 格式）", "password": "string, 8..72"}`
- 响应 `200`：`{"user": {"id": "…", "kind": "REGISTERED", "display_name": "无名统帅", "email": "a@b.com", "upgraded_at": "…"}}`
- 错误：`AUTH_ALREADY_REGISTERED`(409)、`AUTH_EMAIL_TAKEN`(409)、`VALIDATION_ERROR`。
- 副作用：UPDATE `users`（kind=REGISTERED、email、password_hash=argon2id、upgraded_at）。guest token 继续有效。
- 幂等：同 email 同用户重复调用 → `AUTH_ALREADY_REGISTERED`（天然幂等语义）。

#### 2.1.3 `GET /api/me` —— 当前用户 + 设置 + 配额

- 鉴权：Bearer。任何状态可调。
- 响应 `200`（**MeOut**）：

```json
{
  "user": {"id": "b1a2c3d4-…", "kind": "GUEST", "display_name": "无名统帅", "created_at": "2026-07-06T07:55:00Z"},
  "settings": {
    "research_mode": false,
    "long_term_memory": false,
    "content_safety_level": 1,
    "theater_speed": "NORMAL",
    "model_quality": "STANDARD",
    "ui_prefs": {"volume": 0.8, "font_scale": 1.0, "colorblind": false}
  },
  "quotas": {"daily_sessions_limit": 3, "daily_sessions_used": 1, "resets_at": "2026-07-06T16:00:00Z"}
}
```

- 字段映射（data-model §2.3/§2.4）：`research_mode`↔`research_mode_enabled`；`long_term_memory`↔`memory_enabled`；`content_safety_level`↔`safety_level`；`theater_speed`/`model_quality` 存于 `ui_prefs` JSONB 顶层键（下同），响应中提升为一级字段；LLM token/费用额度开发期 NULL 不返回明细。
- 副作用：无。

#### 2.1.4 `PATCH /api/me/settings` —— 修改设置（研究模式入口）

- 鉴权：Bearer。任何状态可调（设置对**新发生**的 LLM 调用生效，进行中任务不回溯）。
- 请求（全部字段可选，最少给 1 个）：

```json
{
  "research_mode": true,
  "research_mode_confirm": true,
  "research_confirm_text_version": "rc_v1",
  "long_term_memory": false,
  "content_safety_level": 1,
  "theater_speed": "SLOW | NORMAL | FAST | SKIP",
  "model_quality": "ECONOMY | STANDARD | PREMIUM",
  "ui_prefs": {"volume": 0.5}
}
```

- 规则（详见 §8）：
  - `research_mode:true` **必须**同时携带 `research_mode_confirm:true` 且 `research_confirm_text_version` == 服务端当前文案版本（compliance §6 弹窗文案），否则 428 `SAFETY_RESEARCH_CONFIRM_REQUIRED`，`detail` 返回当前版本号与确认文案 md 供前端弹窗；通过后写 `research_mode_confirmed_at=now()` + `research_confirm_text_version`。
  - `research_mode:false` 关闭无需确认。
  - `content_safety_level`：0|1|2；公开环境请求 0 → 403 `SAFETY_LEVEL_FORBIDDEN`（`detail.min_level=1`；0 仅内部测试构建可用，data-model §2.3）。
  - `ui_prefs` 为浅合并（只覆盖给出的键）。
- 响应 `200`：`{"settings": {…同 MeOut.settings…}}`
- 错误：`SAFETY_RESEARCH_CONFIRM_REQUIRED`(428)、`SAFETY_LEVEL_FORBIDDEN`(403)、`VALIDATION_ERROR`。
- 副作用：UPDATE `user_settings`；无 game_events（设置不属于战局事实流）。
- 幂等：PATCH 天然幂等（同值重写无副作用）。

### 2.2 剧本与档案

#### 2.2.1 `GET /api/scenarios` —— 剧本列表

- 鉴权：Bearer。查询参数：无分页（MVP 行数极少），固定只返回 `status=ACTIVE` 行。
- 响应 `200`：

```json
{
  "items": [{
    "id": "0a1b2c3d-…", "code": "yidu_chishui", "version": "1.0.0",
    "title": "一渡赤水·统帅席", "subtitle": "1935-01-24 至 01-29",
    "start_date": "1935-01-24", "end_date": "1935-01-29", "total_turns": 8
  }]
}
```

- **`scenarios.config`（规则引擎参数全集）与 `scenario_nodes.scripted_events/transition_rules/objectives` 永不出本组 API**（防剧透 + 引擎内部参数不出网，本文档拍板）。
- 副作用：无。

#### 2.2.2 `GET /api/scenarios/{scenario_id}` —— 剧本详情

- 鉴权：Bearer。`{scenario_id}` = UUID 主键（业务码过滤走列表端点）。
- 响应 `200`：

```json
{
  "scenario": {"id": "0a1b2c3d-…", "code": "yidu_chishui", "version": "1.0.0", "title": "一渡赤水·统帅席", "subtitle": "…", "start_date": "1935-01-24", "end_date": "1935-01-29", "total_turns": 8, "briefing_md": "……（含「历史战役艺术化沙盘，非测绘导航地图」声明）"},
  "nodes": [{"turn": 1, "node_key": "occupy_tucheng", "title": "占土城", "battle_date_label": "1935-01-24"}, {"turn": 2, "node_key": "north_setback", "title": "北取赤水受挫", "battle_date_label": "1935-01-25"}, "……8 条全量，仅此 4 字段"],
  "locations": [{"location_key": "tucheng", "name_1935": "土城", "name_modern": "习水县土城镇", "x": 412, "y": 700, "location_type": "TOWN"}, "……14 条全量（沙盘打点用；terrain/adjacency/ferry_props 不出网）"]
}
```

- 错误：`SESSION_SCENARIO_NOT_FOUND`(404，复用该码)。
- 副作用：无。响应可 CDN/内存缓存（内容随 version 冻结）。

#### 2.2.3 `GET /api/archive/commanders` —— 人物图鉴

- 鉴权：Bearer。查询参数：`side`（可选，RED/CHUAN/QIAN/CENTRAL）。
- 响应 `200`：

```json
{
  "items": [{
    "commander_key": "peng_dehuai", "name": "彭德怀", "side": "RED",
    "role_1935": "红三军团军团长",
    "public_bio_md": "……（不含现代政治评价，data-model §2.9）",
    "portrait_asset": "portrait_peng_dehuai"
  }]
}
```

- **不出网字段**：`agent_mode`、`behavior_weights`、`persona`、`mechanics`、`prompt_key`（游戏内部机制与提示词资产）。
- 副作用：无。

#### 2.2.4 `GET /api/archive/sources` —— 史实 claim 库（资料馆）

- 鉴权：Bearer。分页：不透明游标（§1.7）。查询参数：`category`（claim_category_enum 值，可选）、`location_key`（可选）。
- 响应 `200`：

```json
{
  "items": [{
    "claim_key": "tucheng_casualties_range",
    "category": "CASUALTY",
    "statement": "土城（青杠坡）战斗红军伤亡约 3000 至 4000 人，不同史料口径存差异。",
    "event_date": "1935-01-28",
    "location_key": "qinggangpo",
    "subjects": ["red_3_corps", "red_5_corps", "cadre_regiment"],
    "value": {"low": 3000, "high": 4000, "unit": "人", "presentation": "约数+区间+口径存差异"},
    "sources": [{"level": "A", "title": "四渡赤水纪念馆土城战役展陈", "publisher": "四渡赤水纪念馆", "url": "https://www.sdcs1935.com/", "accessed_date": "2026-07-06", "note": null}],
    "source_level_best": "A",
    "confidence": 80
  }],
  "next_cursor": null,
  "has_more": false
}
```

- 过滤：仅返回 `review_status IN ('REVIEWED','FROZEN')` 且 `gameable=true` 的行（DRAFT 不对玩家展示；MVP 冻结前开发构建可用 env 开关放开）。`notes`、`review_status`、`gameable` 不出网。
- 副作用：无。

### 2.3 战局

#### 2.3.1 `POST /api/sessions` —— 创建战局

- 鉴权：Bearer。支持 `Idempotency-Key`。
- 请求：

```json
{
  "scenario_code": "yidu_chishui",
  "scenario_version": "1.0.0（可选；缺省取该 code 的 ACTIVE 行）",
  "mode": "NOVICE | STANDARD | HISTORICAL | RESEARCH（默认 STANDARD）"
}
```

- 校验：`mode=RESEARCH` 要求 `user_settings.research_mode_enabled=true`，否则 428 `SAFETY_RESEARCH_CONFIRM_REQUIRED`；`daily_sessions` 配额（NULL=不限）不足 → 429 `RATE_SESSION_QUOTA`。
- 响应 `201`：`{"session": SessionOut}`（status=CREATED, current_turn=1, latest_event_seq=1）。
- 错误：`SESSION_SCENARIO_NOT_FOUND`、`SAFETY_RESEARCH_CONFIRM_REQUIRED`、`RATE_SESSION_QUOTA`、`VALIDATION_*`。
- 副作用（单事务，同步完成，无 Celery）：
  - INSERT `game_sessions`（status=CREATED, rng_seed 生成, current_node_key='occupy_tucheng'）；
  - 从 `scenario_units` 实例化 13 行到 `units`；
  - 写事件 `SESSION_CREATED`(seq=1, actor=SYSTEM, visibility=PLAYER)；
  - 写初始快照 `game_state_snapshots`(turn=1, kind=MANUAL, event_seq=1)——保证 `GET snapshot` 从创建起恒有结果；
  - `user_quotas.daily_sessions_used += 1`。
- 幂等：批次头事件 idempotency_key = `api:sessions:{user_id}:{key}`。
- 示例：请求 `{"scenario_code":"yidu_chishui","mode":"STANDARD"}` → 201，见 `SessionOut` 样例（status=CREATED）。

#### 2.3.2 `GET /api/sessions` —— 我的战局列表（增补端点）

- 鉴权：Bearer。分页：不透明游标。查询参数：`status_group` = `ACTIVE`（默认，非终局）| `FINISHED`（FINISHED_* + PLAYER_RELIEVED）| `ALL`。
- 响应 `200`：`{"items": [SessionOut…], "next_cursor": null, "has_more": false}`（按 created_at DESC；CampaignLobby「继续存档」数据源）。
- 副作用：无。

#### 2.3.3 `GET /api/sessions/{session_id}` —— 战局元信息

- 鉴权：Bearer + 归属（§1.3）。任何状态。
- 响应 `200`：`{"session": SessionOut}`。
- 错误：`SESSION_NOT_FOUND`。副作用：无。

#### 2.3.4 `GET /api/sessions/{session_id}/snapshot` —— 玩家视图快照

- 鉴权：Bearer + 归属。任何状态。
- 响应 `200`：`PlayerSnapshotOut`（§1.9；`player_view` schema = data-model §5.1，唯一出口函数 `get_player_view()`）。
- 错误：`SESSION_NOT_FOUND`。
- 副作用：**无**（纯读；不隐式发 BRIEFING_SHOWN 之类事件——所有状态推进显式走 advance）。
- 说明：服务端取最近 snapshot 的 `state #> '{player_view}'` + 其后 PLAYER 可见事件 reduce 出即时视图；engine 分支不进内存（data-model §6.2）。

#### 2.3.5 `GET /api/sessions/{session_id}/events?after_seq=` —— 增量事件拉取（增补端点）

- 鉴权：Bearer + 归属。任何状态。分页：seq 增量（§1.7）。
- 查询参数：`after_seq`(≥0, 默认 0)、`limit`(1..500, 默认 100)、`types`（可选，逗号分隔 event_type 白名单过滤）、`turn`（可选）。
- visibility 规则（强制注入，data-model §4.4）：session_status ∈ {REVIEW, FINISHED_VICTORY, FINISHED_FAILURE, PLAYER_RELIEVED} 时 `visibility IN ('PLAYER','REVIEW')`，否则 `visibility='PLAYER'`。SERVER 行不存在返回路径。
- 响应 `200`：

```json
{"items": [EventOut…], "latest_seq": 812, "has_more": false}
```

- `latest_seq` = 会话当前 `last_event_seq`（含不可见占号）；客户端把它存为 WS 重连游标。
- 错误：`SESSION_NOT_FOUND`、`VALIDATION_PAGINATION`。副作用：无。
- 示例：`GET /api/sessions/7f9c…/events?after_seq=806&limit=50` → 返回 seq 807、809、812 三条（808/810/811 为 SERVER 事件占号跳过）。

#### 2.3.6 `GET /api/sessions/{session_id}/telegrams` —— 电报分页（增补端点）

- 鉴权：Bearer + 归属。任何状态。分页：id 游标（§1.7）。
- 查询参数：`after_id` / `before_id`（互斥）、`limit`(1..100, 默认 30)、`kind`（telegram_kind_enum 值，可选）、`turn`（可选）、`unread_only`（bool，可选）。
- 响应 `200`：`{"items": [TelegramOut…], "latest_id": 145, "has_more": false}`。
- 错误：`SESSION_NOT_FOUND`、`VALIDATION_PAGINATION`。副作用：无。
- 用法：进场/重连先 `after_id=<本地最大id>` 增量补齐；历史回翻用 `before_id`。

#### 2.3.7 `POST /api/sessions/{session_id}/telegrams/read` —— 批量已读（增补端点）

- 鉴权：Bearer + 归属。任何状态（含终局，复盘翻电报也可标已读）。
- 请求（二选一）：`{"telegram_ids": [118, 121]}`（1..200 个）**或** `{"up_to_id": 145}`（≤该 id 全部标已读）。
- 响应 `200`：`{"updated": 12}`。
- 错误：`SESSION_NOT_FOUND`、`VALIDATION_ERROR`。
- 副作用：UPDATE `telegrams.is_read=true`（该表唯一允许 UPDATE 的列，data-model §2.16）；无事件、无 WS。
- 幂等：天然幂等。

#### 2.3.8 `POST /api/sessions/{session_id}/orders` —— 提交军令（核心端点）

- 鉴权：Bearer + 归属。状态：`ORDERING` / `AI_CONSULTING`。支持 `Idempotency-Key`（**必带**）。限流：10 次/分钟/session（§7.2）。
- 请求 JSON Schema：

```json
{
  "type": "object",
  "required": ["source"],
  "properties": {
    "source": {"enum": ["NATURAL_LANGUAGE", "TELEGRAM_PANEL", "MAP_ACTION", "BUTTON"]},
    "raw_text": {"type": "string", "minLength": 2, "maxLength": 500,
                 "description": "source=NATURAL_LANGUAGE/TELEGRAM_PANEL 必填"},
    "map_refs": {"type": "array", "maxItems": 10, "items": {"type": "string", "pattern": "^[a-z0-9_]+$"},
                 "description": "地图引用的 location_key/unit_key"},
    "items": {"type": "array", "minItems": 1, "maxItems": 6,
              "description": "source=BUTTON/MAP_ACTION 必填；结构化子命令",
              "items": {
                "type": "object", "required": ["target_unit", "action"],
                "properties": {
                  "target_unit": {"type": "string", "pattern": "^[a-z0-9_]+$"},
                  "action": {"enum": ["MARCH","ATTACK","DEFEND","RECON","WITHDRAW","PREPARE_CROSSING","RESERVE","FEINT","REST"]},
                  "location": {"type": "string", "pattern": "^[a-z0-9_]+$"},
                  "priority": {"enum": ["LOW","NORMAL","HIGH","URGENT"]},
                  "constraints": {"type": "array", "maxItems": 5, "items": {"type": "string", "maxLength": 60}}
                }}},
    "priority": {"enum": ["LOW","NORMAL","HIGH","URGENT"], "default": "NORMAL"}
  }
}
```

- 处理管线（顺序固定）：
  1. **SafetyGateway 输入审**（同步，词表 + qwen-turbo 分类，预算 800ms；分类超时按 L0 放行并转 `safety_review_async` 兜底）→ L1/L2 附 `SafetyBlock` 继续；L3 → 422 `SAFETY_INPUT_BLOCKED`（不建 order 行，写 `safety_audit_logs` + `SAFETY_TRIGGERED` 事件，回退史实电文以 WS `telegram.new`(kind=SAFETY_NOTICE) 推送）；L4 → 403 `SAFETY_RELIEVED`（session→PLAYER_RELIEVED，见 §7.1）；
  2. **结构化路径**（BUTTON/MAP_ACTION）：同步 OrderEngine 校验（单位/地点/职权/容量）→ INSERT `orders`(status=ACCEPTED 或 REJECTED) + 事件 `ORDER_SUBMITTED`+`ORDER_ACCEPTED`+`CAPACITY_CONSUMED`（或 `ORDER_REJECTED`）→ 派 `run_commander_agents`（相关将领回电）→ 响应 `201`；
  3. **自然语言路径**（NATURAL_LANGUAGE/TELEGRAM_PANEL）：INSERT `orders`(status=SUBMITTED) + 事件 `ORDER_SUBMITTED` → 派 Celery `parse_player_order`（解析→裁决→回电链）→ 响应 `202`；后续 `ORDER_PARSED/ACCEPTED/REJECTED`、`CAPACITY_CONSUMED`、将领回电全部经 WS 推送（§4/§5）。
- 响应 `201`（结构化，同步结果）：

```json
{
  "order": {"…OrderOut, status=ACCEPTED…"},
  "capacity": {"cost": 2, "used": 7, "capacity": 10, "overloaded": false},
  "safety": null
}
```

- 响应 `202`（自然语言，异步解析）：

```json
{
  "order": {"…OrderOut, status=SUBMITTED, items=[]…"},
  "safety": {"action": "L1_REMIND", "notice": "统帅，电文请聚焦当面战事。", "rewritten_text": null}
}
```

- 错误：`SESSION_INVALID_STATE`、`SESSION_PAUSED`、`SESSION_LOCKED`、`ORDER_EMPTY`、`ORDER_UNKNOWN_UNIT`、`ORDER_UNKNOWN_LOCATION`、`ORDER_OUT_OF_SCOPE`、`ORDER_INVALID_ACTION`、`ORDER_CAPACITY_EXCEEDED`（结构化同步路径；NL 路径容量不足在解析后以 `ORDER_REJECTED` 事件出现，reason_code=CAPACITY_EXCEEDED）、`SAFETY_INPUT_BLOCKED`、`SAFETY_RELIEVED`、`RATE_LIMITED`、`VALIDATION_*`。
- 副作用汇总：写 `orders`、`game_events`(ORDER_*、CAPACITY_CONSUMED、SAFETY_TRIGGERED)、`safety_audit_logs`（有安全动作时）、`telegrams`(ORDER_CONFIRM 机要科确认电，同步路径)；派 `parse_player_order` 或 `run_commander_agents`；WS 推 `state.patch`（pending_orders/容量变化）。
- 幂等：`api:orders:{session_id}:{key}`。

#### 2.3.9 `GET /api/sessions/{session_id}/orders` —— 命令列表（增补端点）

- 鉴权：Bearer + 归属。任何状态。查询参数：`turn`（默认当前回合）、`status`（order_status_enum 值，可选）。
- 响应 `200`：`{"items": [OrderOut…]}`（按 created_at ASC，一回合命令量小无需分页）。
- 错误：`SESSION_NOT_FOUND`。副作用：无。

#### 2.3.10 `POST /api/sessions/{session_id}/intel/{intel_report_id}/verify` —— 情报复核（增补端点）

- 鉴权：Bearer + 归属。状态：`ORDERING` / `AI_CONSULTING`。
- 请求：`{"method": "SCOUT | PRISONER | RADIO_INTERCEPT"}`（成功率/成本 = config.intel.verification 与 signal_capacity.verification_cost）。
- 校验：情报存在且属本局；`verifiable=true` 且 `verified=false` 且未被 supersede，否则 422 `ORDER_VERIFY_NOT_VERIFIABLE`；容量足够，否则 422 `ORDER_CAPACITY_EXCEEDED`。
- 响应 `202`：

```json
{"intel_report_id": "aa10c3d4-…", "method": "PRISONER", "capacity_cost": 2, "result_expected_turn": 6}
```

- 副作用：事件 `INTEL_VERIFY_REQUESTED`（**增补 event_type**，见附录 A-4；payload `{intel_report_id, method, capacity_cost, result_turn}`，visibility=PLAYER）+ `CAPACITY_CONSUMED`；复核结果在 `result_turn` 的 `resolve_turn` 内按成功率掷骰产生 `INTEL_VERIFIED`（data-model §6.3）并 WS 推送。
- 幂等：同一 intel_report_id 的未决复核只允许一个（重复请求 → 422 `ORDER_VERIFY_NOT_VERIFIABLE`，detail.reason="pending"）。

#### 2.3.11 `POST /api/sessions/{session_id}/council` —— 召开军委会议

- 鉴权：Bearer + 归属。状态：`ORDERING` / `AI_CONSULTING`（且无活跃会议，否则 409 `SESSION_COUNCIL_ACTIVE`）。支持 `Idempotency-Key`。
- 请求：

```json
{
  "topic": "NORTH_PLAN | CONTINUE_ASSAULT | WITHDRAW | CROSS_WEST | REDEPLOY | INTEL_REVIEW | OTHER",
  "topic_detail": "string ≤200，topic=OTHER 必填；过 SafetyGateway 输入审",
  "attendee_keys": ["zhu_de", "liu_bocheng", "peng_dehuai", "lin_biao", "dong_zhentang"]
}
```

- `attendee_keys` 可选（2..8 人），默认 `["zhu_de","liu_bocheng","peng_dehuai","lin_biao","dong_zhentang"]`；**允许包含 `mao_zedong`/`zhou_enlai`**——AgentRuntime 按 `agent_mode` 路由，公开模式下二人发言出自 SCRIPTED_PUBLIC 预写文案库，无实时 LLM 分支（API 层不特判，代码层结构性不可达，conventions §8-2）。
- 容量校验：council_cost=3（config），不足 → 422 `ORDER_CAPACITY_EXCEEDED`。
- 响应 `202`：`{"council": CouncilOut(status=CONVENED, synthesis={}, staff_summary_md=null)}`
- 错误：`SESSION_INVALID_STATE`、`SESSION_COUNCIL_ACTIVE`、`ORDER_CAPACITY_EXCEEDED`、`SAFETY_*`、`VALIDATION_*`。
- 副作用：写快照 `game_state_snapshots`(kind=COUNCIL_LOCK)；INSERT `council_meetings`(CONVENED)；事件 `COUNCIL_CONVENED` + `CAPACITY_CONSUMED`；session_status→`AI_CONSULTING`（reducer）；派 Celery `run_council_meeting`；WS 推 `session.status`、`state.patch`。
- 幂等：`api:council:{session_id}:{key}`。
- 会议后续流（异步，§4.4 `council.message`）：参谋摘要 → 各将领 `COUNCIL_STATEMENT`（逐条推送）→ DebateRoom `synthesis` 就绪 → `council_meetings.status=IN_PROGRESS`（**待玩家拍板态**，本文档拍板定义）→ 等待 2.3.12。LLM 全链失败 → `fallback_applied=true`，synthesis 只含参谋摘要 + 3 个按钮方案（ai-agents §12）。

#### 2.3.12 `POST /api/sessions/{session_id}/council/{council_meeting_id}/resolve` —— 会议拍板（增补端点）

- 鉴权：Bearer + 归属。状态：`AI_CONSULTING` 且 council.status=`IN_PROGRESS`（未就绪 → 409 `SESSION_COUNCIL_NOT_READY`）。
- 请求（`chosen_option_id` 与 `dismiss` 二选一）：

```json
{"chosen_option_id": "o1", "decree_text": "string ≤300 可选，玩家决议措辞，过 SafetyGateway", "dismiss": false}
```

- 响应 `200`：

```json
{
  "council": {"…CouncilOut, status=RESOLVED, resolution={chosen_option_id, decree_text, order_id}…"},
  "order": {"…OrderOut, source=COUNCIL_RESOLUTION, status=ACCEPTED…（dismiss=true 时为 null）"}
}
```

- 错误：`SESSION_COUNCIL_NOT_FOUND`、`SESSION_COUNCIL_NOT_READY`、`SESSION_INVALID_STATE`、`ORDER_*`（决议单校验失败）、`SAFETY_*`、`VALIDATION_*`。
- 副作用：UPDATE `council_meetings`(status=RESOLVED, resolution, resolved_at)；事件 `COUNCIL_RESOLVED`；选中方案 → 以 `option.order_items` 同步建 `orders`(source=COUNCIL_RESOLUTION) 走 OrderEngine（`ORDER_SUBMITTED`+`ORDER_ACCEPTED`，**决议单免二次 LLM 解析、免安全再审**——方案文本产自服务端）；session_status→`ORDERING`（回到下令期，本文档拍板）；WS 推 `council.message`(phase=RESOLVED)、`state.patch`、`telegram.new`（决议正式电文，kind=SYSTEM_BULLETIN，含 historical_note）。
- 幂等：council 行状态机兜底（已 RESOLVED 再 resolve → 409 `SESSION_COUNCIL_NOT_READY`，detail.council_status="RESOLVED"）。

#### 2.3.13 `POST /api/sessions/{session_id}/interventions` —— 战术剧场干预（增补端点）

- 鉴权：Bearer + 归属。状态：`ORDERING` / `AI_CONSULTING` / `BATTLE_THEATER`。支持 `Idempotency-Key`。
- 请求：

```json
{
  "intervention_key": "COMMIT_CADRE_REGIMENT | ZHU_DE_FRONTLINE | RECALL_RED_2_DIVISION | CONTINUE_ASSAULT | PARTIAL_WITHDRAW | PREPARE_WEST_CROSSING",
  "params": {"objective": "yongansi", "mode": "counter_charge"}
}
```

- 校验：`intervention_key ∈ player_view.available_interventions`（当前回合节点开放集），否则 422 `ORDER_INTERVENTION_UNAVAILABLE`；同一 key 一回合一次（重复 → 同错误码，detail.reason="already_played"）。
- 响应 `200`：

```json
{"event_seq": 933, "intervention_key": "COMMIT_CADRE_REGIMENT", "accepted": true,
 "effects_summary": "干部团出预备队位置，向永安寺方向反冲击。（剧情化描述，非史实原话）"}
```

- 副作用：事件 `INTERVENTION_PLAYED`（免机要科容量，config.signal_capacity.interventions_free=true）+ reducer 规定的单位姿态/标记变更（data-model §5.2）；BATTLE_THEATER 中由 `resolve_battle` 在下一 tick 生效；WS 推 `state.patch`、`telegram.new`（相关将领确认电，剧情化回电，非史实原话）。
- 幂等：`api:interventions:{session_id}:{key}` + 一回合一次约束双兜底。

#### 2.3.14 `POST /api/sessions/{session_id}/advance` —— 推进（三义推进键）

- 鉴权：Bearer + 归属。支持 `Idempotency-Key`（**必带**）。并发：Redis 战局锁 `lock:session:{id}`（TTL 30s），撞锁 → 409 `SESSION_LOCKED`。
- **语义按当前状态分派**（单按钮三义，本文档拍板）：

| 当前状态 | 动作 | 同步/异步 | 结果状态 |
|---|---|---|---|
| `CREATED` | 开启回合 1：事件 `TURN_STARTED`(turn=1) + 快照(kind=TURN_START) | 同步 | `BRIEFING` |
| `BRIEFING` | 确认简报：事件 `BRIEFING_SHOWN` | 同步 | `ORDERING` |
| `ORDERING` / `AI_CONSULTING` | 锁定本回合命令，派 `resolve_turn` | 异步(202) | `RESOLVING` |
| `WAITING_PLAYER` | 开启下一回合：事件 `TURN_STARTED`(turn+1) + 快照 | 同步 | `BRIEFING` |
| 其余状态 | — | 409 `SESSION_INVALID_STATE` | — |

- 请求（body 可为 `{}`；乐观锁字段可选但**建议携带**）：

```json
{"expected_turn": 5, "expected_status": "ORDERING"}
```

  不匹配当前值 → 409 `SESSION_INVALID_STATE`（detail 含 current 值），防连点误推进。
- 限制：`AI_CONSULTING` 且有活跃会议未 resolve → 409 `SESSION_COUNCIL_ACTIVE`（先拍板或 dismiss）；软暂停中 → 409 `SESSION_PAUSED`。
- 响应 `200`（同步分支）/ `202`（结算分支）：

```json
{"from_status": "ORDERING", "to_status": "RESOLVING", "phase": "RESOLVE_TURN", "turn": 5, "task_dispatched": true}
```

  `phase` ∈ `START_TURN` | `SHOW_BRIEFING` | `RESOLVE_TURN`。
- 错误：`SESSION_INVALID_STATE`、`SESSION_LOCKED`、`SESSION_PAUSED`、`SESSION_COUNCIL_ACTIVE`、`VALIDATION_IDEMPOTENCY_CONFLICT`。
- 副作用：见上表事件；RESOLVE_TURN 分支派 Celery `resolve_turn`（内部可链 `resolve_battle`）；全部分支 WS 推 `session.status` + `state.patch`；`TURN_STARTED` 时若天气变化另发 `WEATHER_CHANGED`。
- 幂等：`api:advance:{session_id}:{key}` + 状态门槛（§1.8-3）。

#### 2.3.15 `POST /api/sessions/{session_id}/pause` / `POST .../resume` —— 软暂停

- 鉴权：Bearer + 归属。状态：`BRIEFING` / `ORDERING` / `AI_CONSULTING` / `BATTLE_THEATER` / `WAITING_PLAYER`（resume 仅在已暂停时有意义，未暂停时调用返回当前值，不报错）。
- 请求：无 body。响应 `200`：`{"paused": true}` / `{"paused": false}`。
- 语义（**本文档拍板**：conventions §6 无 PAUSED 枚举，故实现为软暂停，不入状态机、不写事件）：
  - Redis `pause:session:{id}` = 1（无 TTL，resume 删除）；
  - 暂停期间：一切写端点（orders/council/resolve/verify/interventions/advance）→ 409 `SESSION_PAUSED`；`resume`、`surrender`、全部 GET、telegrams/read 不受影响；
  - `BATTLE_THEATER` 中 `resolve_battle` worker 每 tick 前检查该键，暂停时挂起演出推送（战斗时钟冻结）；
  - MVP 为回合制，无其他实时时钟需要冻结。
- 错误：`SESSION_INVALID_STATE`（终局/RESOLVING 中调用 pause）。
- 幂等：天然幂等。

#### 2.3.16 `POST /api/sessions/{session_id}/surrender` —— 主动结束本局

- 鉴权：Bearer + 归属。状态：任何**非终局**状态（CREATED..WAITING_PLAYER；RESOLVING 中也允许——标记后在结算尾部生效）。支持 `Idempotency-Key`。
- 请求：`{"confirm": true}`（必须为 true，防误触；否则 422 `VALIDATION_ERROR`）。
- 响应 `202`：

```json
{"session_status": "REVIEW", "ending_pending": "DEFEAT", "replay_generating": true}
```

- 副作用：事件 `SESSION_SURRENDERED`（**增补 event_type**，见附录 A-3；actor=PLAYER，visibility=PLAYER；reducer：session_status=REVIEW）；派 `generate_replay`（ending_type=DEFEAT 口径评分与史实对照）；完成后事件 `REPLAY_GENERATED` + `SESSION_FINISHED`(ending_type=DEFEAT) → `FINISHED_FAILURE`；WS 推 `session.status`×2、`telegram.new`（旁白收束电文，kind=NARRATOR，剧情化文本）。
- 幂等：`api:surrender:{session_id}:{key}` + 状态门槛（已在 REVIEW 后重复调用 → 409 `SESSION_INVALID_STATE`）。

### 2.4 复盘与分享

#### 2.4.1 `GET /api/sessions/{session_id}/after-action-report` —— 复盘报告（AAR）

- 鉴权：Bearer + 归属。状态：`REVIEW` / `FINISHED_VICTORY` / `FINISHED_FAILURE` / `PLAYER_RELIEVED`；报告未生成完 → 404 `SESSION_REPLAY_NOT_READY`（前端轮询或等 WS `session.status`）。
- 响应 `200`：

```json
{
  "session_id": "7f9c1e2a-…",
  "ending_type": "HISTORICAL",
  "counterfactual_zone": "GREEN",
  "score": {"total": 76.5, "survival": 26, "casualty": 13, "timing": 12, "intel_handling": 9.5, "command_quality": 8, "historical_insight": 8, "anchors": {"identified_north_infeasible": true, "underestimated_guo": true, "timely_stop_loss": true, "cadre_regiment_usage": true, "completed_crossing": true, "avoided_attrition": false}},
  "report": {"…replays.report 全量：divergences(≥3, 含 player_line/historical_line/claim_refs)、casualty_presentation(约数+区间+口径存差异)…"},
  "timeline": [{"seq": 2, "turn": 1, "event_type": "TURN_STARTED", "summary": "占土城：战役开始", "at": "2026-07-06T07:58:01Z"}],
  "share": {"is_public": false, "share_code": null}
}
```

- `timeline` 仅由 visibility ∈ (PLAYER, REVIEW) 事件生成（data-model §2.19）；REVIEW 揭示条目（误译真相、ORDER_GARBLED/LOST）在 timeline 中带 `"revealed": true` 标记。
- `share.share_code` 仅 `is_public=true` 后返回。
- 副作用：无。

#### 2.4.2 `POST /api/sessions/{session_id}/replay` —— 发布分享

- 鉴权：Bearer + 归属。状态：`REVIEW` / `FINISHED_VICTORY` / `FINISHED_FAILURE`。**`PLAYER_RELIEVED` 局禁止发布**（409 `SESSION_INVALID_STATE`，本文档拍板：违规解权局不提供传播路径）。
- 请求：`{"publish": true, "title": "string ≤64 可选（缺省用系统生成标题）"}`
- 响应 `200`：

```json
{"share_code": "7GX4K9Q2ZC", "share_url": "/replay/7GX4K9Q2ZC", "is_public": true, "published_at": "2026-07-06T09:31:00Z"}
```

- 错误：`SESSION_REPLAY_NOT_READY`(404，报告未生成)、`SESSION_INVALID_STATE`。
- 副作用：UPDATE `replays`(is_public=true, published_at, title)；share_code 在 `generate_replay` 时已生成（10 位 Crockford base32），本端点不重新生成；无事件（发布不属战局事实流）。研究模式局的领袖自由对话本就不入 timeline（data-model §2.19），无需此处过滤。
- 幂等：天然幂等（重复发布返回同 share_code）。

#### 2.4.3 `GET /api/replays/{share_code}` —— 公开回放（未登录可读）

- 鉴权：**无**（豁免端点）。限流：60 次/分钟/IP + CDN 可缓存 60s。
- `share_code` 不存在**或 is_public=false** → 404 `SESSION_NOT_FOUND`（统一码，防探测）。
- 响应 `200`：

```json
{
  "share_code": "7GX4K9Q2ZC",
  "title": "冷静止损者：一渡赤水",
  "summary_md": "……",
  "ending_type": "HISTORICAL",
  "counterfactual_zone": "GREEN",
  "score": {"total": 76.5, "…": "…"},
  "report": {"…同 AAR report，公开子集…"},
  "timeline": [ "…同 AAR timeline…" ],
  "view_count": 42,
  "published_at": "2026-07-06T09:31:00Z"
}
```

- `counterfactual_zone=YELLOW` 时前端**强制**显示「非史实推演」水印（data-model §2.19）；报告内伤亡一律「约数+区间+口径存差异」口径。
- 副作用：`view_count += 1`（Redis 计数异步合并回写，不保证强一致）。

---

## 3. 状态机 × 端点矩阵

`session_status`（conventions §6 十一态）× 写端点。`✅`=允许，`—`=409 `SESSION_INVALID_STATE`。
全部 **GET 端点在任何状态均允许**（events/AAR 的 visibility/就绪规则见各端点）；`telegrams/read` 在任何状态均允许。
软暂停（paused=true）叠加规则：下表 ✅ 的写端点（resume/surrender 除外）→ 409 `SESSION_PAUSED`。

| session_status | orders | intel verify | council | council resolve | interventions | advance | pause | resume | surrender | replay publish |
|---|---|---|---|---|---|---|---|---|---|---|
| `CREATED` | — | — | — | — | — | ✅ START_TURN | — | — | ✅ | — |
| `BRIEFING` | — | — | — | — | — | ✅ SHOW_BRIEFING | ✅ | ✅ | ✅ | — |
| `ORDERING` | ✅ | ✅ | ✅ | — | ✅① | ✅ RESOLVE_TURN | ✅ | ✅ | ✅ | — |
| `AI_CONSULTING` | ✅ | ✅ | ✅② | ✅③ | ✅① | ✅④ | ✅ | ✅ | ✅ | — |
| `RESOLVING` | — | — | — | — | — | — | — | — | ✅⑤ | — |
| `BATTLE_THEATER` | — | — | — | — | ✅① | — | ✅ | ✅ | ✅ | — |
| `WAITING_PLAYER` | — | — | — | — | — | ✅ START_TURN | ✅ | ✅ | ✅ | — |
| `REVIEW` | — | — | — | — | — | — | — | — | — | ✅⑥ |
| `FINISHED_VICTORY` | — | — | — | — | — | — | — | — | — | ✅ |
| `FINISHED_FAILURE` | — | — | — | — | — | — | — | — | — | ✅ |
| `PLAYER_RELIEVED` | — | — | — | — | — | — | — | — | — | —⑦ |

① 且 `intervention_key ∈ pv.available_interventions`，否则 422 `ORDER_INTERVENTION_UNAVAILABLE`。
② 无活跃会议时才允许再 convene（否则 409 `SESSION_COUNCIL_ACTIVE`）。
③ 仅 council.status=IN_PROGRESS（否则 409 `SESSION_COUNCIL_NOT_READY`）。
④ 有活跃未决会议 → 409 `SESSION_COUNCIL_ACTIVE`（先拍板/搁置）。
⑤ RESOLVING 中 surrender 被记录，结算尾部生效。
⑥ 需 `generate_replay` 已完成，否则 404 `SESSION_REPLAY_NOT_READY`。
⑦ 解权局禁止公开分享（本文档拍板）；AAR 的 GET 仍允许。

认证/用户/剧本/档案端点（§2.1、§2.2）与战局状态无关，恒可调用。

---

## 4. WebSocket 契约

### 4.1 连接与鉴权

- URL：`ws(s)://<host>/ws/sessions/{session_id}`（无 query 参数；**token 不进 URL**，防日志泄漏）。
- 鉴权 = **首帧 auth**：连接建立后客户端必须在 **5 秒内**发送：

```json
{"type": "auth", "token": "gt_Xk3jP9…", "last_event_seq": 806}
```

- `last_event_seq`：客户端已消费到的事件号（首连给 0 或省略 = 不补发历史，只发 auth.ok + 全量 state.patch）。
- 服务端校验（同 §1.3 流程 + 归属校验）通过 → 回：

```json
{"type": "auth.ok", "session_id": "7f9c1e2a-…", "latest_event_seq": 812, "server_time": "2026-07-06T08:12:40Z"}
```

- 失败 → 关闭连接（关闭码见 §4.6），**不回错误帧**（防探测）。
- 连接数限制：同一 session 最多 2 条并发连接、同一用户最多 5 条（超限关 4409）。

### 4.2 消息信封（服务端→客户端）

```json
{
  "type": "telegram.new",
  "session_id": "7f9c1e2a-…",
  "event_seq": 812,
  "ts": "2026-07-06T08:12:31Z",
  "payload": { }
}
```

- `event_seq`：该消息锚定的 `game_events.seq`；无事件锚点的消息（`commander.typing`、`cost.update`、控制帧）为 `null`。客户端以收到的最大 `event_seq` 更新本地游标（乱序到达时取 max）。
- 8 类业务消息（technical-design §8 全集）+ 控制帧（`auth.ok` / `event.replay` / `ping` / `pong`，不属于业务 8 类）。

### 4.3 八类业务消息 payload schema 与示例

#### 4.3.1 `state.patch` —— 玩家视图更新

```json
{"type": "object", "required": ["mode", "snapshot"],
 "properties": {
   "mode": {"enum": ["FULL", "DELTA"]},
   "snapshot": {"$ref": "PlayerSnapshotOut（mode=FULL 时全量）"},
   "delta": {"type": ["object", "null"], "description": "DELTA 预留，MVP 不实现"}}}
```

**MVP 拍板：只实现 `mode=FULL`**（player_view 全量 <20KB，全量推送换确定性一致，DELTA 留优化位）。示例：

```json
{"type": "state.patch", "session_id": "7f9c…", "event_seq": 812, "ts": "2026-07-06T08:12:31Z",
 "payload": {"mode": "FULL", "snapshot": {"…PlayerSnapshotOut 全量…"}, "delta": null}}
```

推送时机：任何改变 player_view 的事件批次提交后（合并节流：同批次只推一次，battle tick 期间 ≤1 次/秒）。

#### 4.3.2 `telegram.new` —— 新电文

payload = `TelegramOut`（§1.9）。示例：

```json
{"type": "telegram.new", "session_id": "7f9c…", "event_seq": 809, "ts": "2026-07-06T08:12:31Z",
 "payload": {"id": 121, "turn": 5, "kind": "COMMANDER_REPLY", "sender_commander_key": "liu_bocheng",
   "sender_label": "刘伯承",
   "body_md": "敌情来源单一，未可全信。建议红二师先行回撤待命，渡口工事同步准备。（剧情化回电，非史实原话）",
   "payload": {"intent": "ADVISE", "summary": "敌情来源单一，建议双保险", "confidence": 0.78},
   "historical_note": "剧情化回电，非史实原话", "claim_refs": [], "order_id": "cc20c3d4-…",
   "intel_report_id": null, "council_meeting_id": null, "is_read": false, "created_at": "2026-07-06T08:12:31Z"}}
```

#### 4.3.3 `commander.typing` —— 将领起草中（演出信号）

```json
{"type": "object", "required": ["commander_key", "sender_label", "state"],
 "properties": {
   "commander_key": {"type": "string"}, "sender_label": {"type": "string"},
   "state": {"enum": ["START", "STOP"]},
   "order_id": {"type": ["string", "null"]}, "council_meeting_id": {"type": ["string", "null"]},
   "expected_seconds": {"type": ["number", "null"]}}}
```

示例：`{"type": "commander.typing", "event_seq": null, "payload": {"commander_key": "peng_dehuai", "sender_label": "彭德怀", "state": "START", "order_id": "cc20c3d4-…", "council_meeting_id": null, "expected_seconds": 6}}`
（LLM 任务开始时发 START，电文落库/失败降级后发 STOP；STOP 后必跟 `telegram.new` 或静默降级。）

#### 4.3.4 `council.message` —— 会议进程

```json
{"type": "object", "required": ["council_meeting_id", "phase"],
 "properties": {
   "council_meeting_id": {"type": "string"},
   "phase": {"enum": ["STAFF_SUMMARY", "STATEMENT", "SYNTHESIS", "RESOLVED", "FAILED"]},
   "staff_summary_md": {"type": ["string", "null"]},
   "statement": {"type": ["object", "null"], "description": "phase=STATEMENT：{commander_key, stance, intent, telegram_id}"},
   "synthesis": {"type": ["object", "null"], "description": "phase=SYNTHESIS：council_meetings.synthesis 全量"},
   "resolution": {"type": ["object", "null"], "description": "phase=RESOLVED"},
   "fallback_applied": {"type": "boolean"}}}
```

示例（发言帧；电文正文另走 telegram.new，本帧只带结构化立场）：

```json
{"type": "council.message", "event_seq": 845, "payload": {
  "council_meeting_id": "dd30c3d4-…", "phase": "STATEMENT",
  "statement": {"commander_key": "lin_biao", "stance": "同意西渡；要求明确各军团渡河序列与红二师任务", "intent": "ACCEPT", "telegram_id": 145},
  "fallback_applied": false}}
```

#### 4.3.5 `battle.tick` —— 战术剧场心跳

payload = `BATTLE_TICK` 事件 payload 原样（**v2 权威结构，与 data-model §4.5-21 逐字段一致**）：engagement_id/tick_no/game_time/phase/front_progress(标量，敌向我推进度 0-1，1=阵线被压穿)/hq_threat/hq_threat_causes/casualties({red,enemy} 估值)/ammo_delta/morale_delta/nodes(node_key+holder+control，control=红方控制度 0-1)/units(战术图 1000×1000 归一化坐标 x/y、posture、strength_pct、visible)/events(取代旧 highlights)/interventions_available/is_final。**front_progress 与 nodes[].control 语义独立，勿混**；伤亡为玩家侧估值。示例：

```json
{"type": "battle.tick", "event_seq": 901, "payload": {
  "engagement_id": "qgp-1", "tick_no": 12, "game_time": "1935-01-28T10:35:00",
  "phase": "ASSAULT", "front_progress": 0.42, "hq_threat": 55,
  "hq_threat_causes": ["enemy_position_progress", "red_line_break"],
  "casualties": {"red": 120, "enemy": 90},
  "ammo_delta": {"red_3_corps": -4}, "morale_delta": {"red_5_corps": -3},
  "nodes": [{"node_key": "yingpengding", "holder": "CHUAN", "control": 0.35}],
  "units": [{"unit_id": "red_3_corps", "x": 412, "y": 300, "posture": "ATTACK", "strength_pct": 86, "visible": true}],
  "events": [{"offset_ms": 1200, "kind": "CHARGE_WAVE", "node_key": "loufengya", "text": "川军又一波冲锋压向漏风垭"}],
  "interventions_available": ["COMMIT_CADRE_REGIMENT", "ZHU_DE_FRONTLINE"],
  "is_final": false}}
```

推送节奏：由 `resolve_battle` 按 `user_settings.theater_speed` 控制现实间隔，**基准 5s/tick @1×**（NORMAL 即 1× ≈ 5s/tick，与 sandbox-visual-spec/mvp-build-spec 口径一致；SLOW≈10s、FAST≈2s、SKIP=不逐 tick 推送，只推 `BATTLE_RESOLVED` 后的 state.patch）；软暂停时挂起。

#### 4.3.6 `safety.warning` —— 安全提示

```json
{"type": "object", "required": ["action", "direction", "notice"],
 "properties": {
   "action": {"enum": ["L1_REMIND", "L2_REWRITE", "L3_FALLBACK", "L4_RELIEVE"]},
   "direction": {"enum": ["INPUT", "OUTPUT"]},
   "notice": {"type": "string", "description": "可直接展示的中文提示"},
   "telegram_id": {"type": ["integer", "null"], "description": "关联的 SAFETY_NOTICE/回退电文"}}}
```

示例：`{"type": "safety.warning", "event_seq": 951, "payload": {"action": "L3_FALLBACK", "direction": "OUTPUT", "notice": "该回电未通过审查，已以史实电文替代。", "telegram_id": 152}}`

#### 4.3.7 `session.status` —— 状态机变更

```json
{"type": "object", "required": ["old_status", "new_status", "turn", "node_key"],
 "properties": {
   "old_status": {"type": "string"}, "new_status": {"type": "string"},
   "turn": {"type": "integer"}, "node_key": {"type": "string"},
   "reason": {"type": ["string", "null"], "description": "如 TURN_RESOLVED / SESSION_SURRENDERED / L4_RELIEVE"}}}
```

示例：`{"type": "session.status", "event_seq": 960, "payload": {"old_status": "RESOLVING", "new_status": "WAITING_PLAYER", "turn": 5, "node_key": "tucheng_bloody_morning", "reason": "TURN_RESOLVED"}}`

#### 4.3.8 `cost.update` —— LLM 成本（开发期观测）

```json
{"type": "object", "required": ["session_yuan_total", "turn_yuan", "degraded"],
 "properties": {
   "session_yuan_total": {"type": "string", "description": "decimal 字符串"},
   "turn_yuan": {"type": "string"}, "degraded": {"type": "boolean"},
   "calls_count": {"type": "integer"}, "cache_hit_rate": {"type": ["number", "null"]}}}
```

示例：`{"type": "cost.update", "event_seq": null, "payload": {"session_yuan_total": "0.184200", "turn_yuan": "0.031500", "degraded": false, "calls_count": 27, "cache_hit_rate": 0.35}}`
（**拍板**：始终推送；前端仅在 dev 构建/研究模式显示，公开界面隐藏。）

### 4.4 断线重连补发

1. 客户端重连后发 `auth` 帧携带 `last_event_seq`（本地持久化的最大已见 seq）。
2. 服务端：`auth.ok`（含 `latest_event_seq`）→ 立即推一帧 `state.patch(mode=FULL)`（当前即时视图）→ 对 `game_events` 中 `seq > last_event_seq` 且 visibility 允许（§2.3.5 同规则）的事件**逐条按 seq 升序**发补发帧：

```json
{"type": "event.replay", "session_id": "7f9c…", "event_seq": 809, "ts": "…", "payload": {"…EventOut…"}}
```

3. 补发用统一 `event.replay` 帧（**不重放** `telegram.new`/`battle.tick` 原始帧）；客户端从 `TELEGRAM_SENT` 补发事件拿到 telegram_id 后，用 `GET .../telegrams?after_id=` 拉正文（职责分离：WS 补事实，REST 补内容）。
4. 补发条数上限 500；超过（离线太久）→ `auth.ok` 中带 `"resync": true`，客户端放弃增量、走全量（snapshot + events + telegrams 三接口重拉）。
5. 补发完成发 `{"type": "event.replay.done", "up_to_seq": 812}`。

### 4.5 心跳

- 服务端每 **30s** 发 `{"type": "ping", "ts": "…"}`；客户端 10s 内回 `{"type": "pong"}`。连续 2 次未回 → 服务端关 4408。
- 客户端也可主动发 `ping`（服务端回 `pong`），建议前台 25s 一次以穿透代理空闲超时。
- 客户端→服务端合法帧**只有** `auth` / `ping` / `pong`；其余一切操作走 REST（收到非法帧 → 关 4400）。

### 4.6 关闭码

| 码 | 含义 | 客户端动作 |
|---|---|---|
| `1000` | 正常关闭（服务重启/session 终局后闲置） | 按需重连 |
| `4400` | 首帧非 auth / 非法客户端帧 | 修 bug，勿重试 |
| `4401` | auth 超时（5s）/ token 无效 | 重新获取 token |
| `4404` | session 不存在或不属于该用户 | 返回大厅 |
| `4408` | 心跳超时 | 立即重连（带 last_event_seq） |
| `4409` | 连接数超限 | 关闭多余标签页后重连 |

### 4.7 服务端内部投递约定（施工级）

- Worker 完成事件批次后向 Redis 发布：channel `ws:session:{session_id}`，message = 完整消息信封 JSON（§4.2）。
- API 进程每 WS 连接订阅对应 channel 转发；API 自身同步端点产生的推送走同一 channel（统一路径，便于多实例水平扩展）。
- 顺序保证：单 session 的事件批次由行锁串行化（data-model §4.2），publish 在事务提交后进行；客户端仍须容忍乱序（按 event_seq 去重/排序）。

---

## 5. Celery 任务 ↔ WS 消息映射表

technical-design §9 的 10 个任务。「写事件」列为该任务正常路径写入 `game_events` 的类型（payload schema 见 data-model §4.5）；幂等键格式见 data-model §4.3。

| Celery 任务 | 触发点 | 写事件（visibility） | 推 WS 消息（顺序） | 失败降级的对外表现 |
|---|---|---|---|---|
| `parse_player_order` | POST orders（NL 路径）202 后 | `ORDER_PARSED`(P)；裁决通过：`ORDER_ACCEPTED`(P)+`CAPACITY_CONSUMED`(P)；拒绝：`ORDER_REJECTED`(P)；过载掷骰：`ORDER_DELAYED`(P)/`ORDER_GARBLED`(S)/`ORDER_LOST`(S) | `state.patch`（pending_orders/容量）→ 触发 `run_commander_agents` | 解析失败：fallback_level 升级（修复重试→模板），仍失败 → `ORDER_REJECTED`(reason=INVALID_STATE 之外的解析拒绝走 detail) + `telegram.new`（机要科请重述电文，kind=ORDER_CONFIRM）+ `LLM_FALLBACK_APPLIED`(S) |
| `run_commander_agents` | 命令被解析/接受后；新情报到达；危险命令劝阻 | `COMMANDER_ADVICE`(P) / `COMMANDER_OBJECTION`(P)、`SUBORDER_DISPATCHED`(P)、`TELEGRAM_SENT`(P) | 每将领：`commander.typing`(START) → `telegram.new`(COMMANDER_REPLY) → `commander.typing`(STOP)；末尾 `state.patch`、`cost.update` | 单将领失败：`LLM_FALLBACK_APPLIED`(S)，回电换规则模板文案（玩家无感知，电文照发，仍带 historical_note） |
| `run_council_meeting` | POST council 202 后 | `COUNCIL_STATEMENT`(P)×N、`TELEGRAM_SENT`(P)×N | `council.message`(STAFF_SUMMARY) → 每将领 `commander.typing`+`telegram.new`(COUNCIL_STATEMENT)+`council.message`(STATEMENT) → `council.message`(SYNTHESIS) → `cost.update` | 全链失败：`council.message`(SYNTHESIS, fallback_applied=true)——只剩参谋摘要+3 按钮方案（ai-agents §12）；council 行 `fallback_applied=true` |
| `resolve_turn` | POST advance（RESOLVE_TURN 分支）202 后 | `UNIT_MOVED`(P/S)、`RESOURCE_CHANGED`(P)、`MORALE_CHANGED`(P)、`CASUALTIES_APPLIED`(P)、`INTEL_RECEIVED`(P)+`INTEL_MISTRANSLATED`(S)、`INTEL_VERIFIED`(P)、`WEATHER_CHANGED`(P)、`UNIT_ENGAGED`(P)、`TURN_RESOLVED`(P)、终局时 `SESSION_FINISHED`(P)；快照 TURN_END | `session.status`(RESOLVING→…) → 结算中间 `state.patch`（节流）→ 遭遇战时转 `resolve_battle` → `telegram.new`（旁白/敌情电文）→ `TURN_RESOLVED` 后 `state.patch`(FULL) + `session.status` | 规则引擎为确定性代码，异常即 retry（同 idempotency_key 短路防重写）；连续失败 → session 卡 RESOLVING 由运维介入（对玩家显示「参谋部整理战况中」） |
| `resolve_battle` | resolve_turn 检出交战（青杠坡）后链式调用 | `BATTLE_TICK`(P)×N、`HQ_THREAT_CHANGED`(P)、`CASUALTIES_APPLIED`(P)、`MORALE_CHANGED`(P)、`INTERVENTION_PLAYED` 生效反馈、`BATTLE_RESOLVED`(P) | `session.status`(→BATTLE_THEATER) → `battle.tick`×N（按 theater_speed 限速）→ 威胁越阈 `telegram.new`(NARRATOR 危机电文) → `BATTLE_RESOLVED` 后 `state.patch`(FULL)+`session.status` | tick 循环崩溃：从最后 BATTLE_TICK 事件恢复（tick 级幂等键）；SKIP 速度：不推 tick，只推终帧 |
| `generate_telegram` | 各任务内的电文落库子步骤（也可独立派发，如剧本 scripted_events 电文） | `TELEGRAM_SENT`(P) | `telegram.new` | 文案生成失败 → 预写模板电文（历史电文库），`LLM_FALLBACK_APPLIED`(S) |
| `generate_replay` | 终局判定（TURN_RESOLVED 终局分支 / SESSION_SURRENDERED / PLAYER_RELIEVED）后 | `REPLAY_GENERATED`(P)；**正常/投降局**加发 `SESSION_FINISHED`(P)（→FINISHED_*，见 data-model §5.2 ending_type→终态映射）；**解权局（PLAYER_RELIEVED，ending_type=RELIEVED）只发 `REPLAY_GENERATED`、不发 `SESSION_FINISHED`**，状态停在 PLAYER_RELIEVED，保证 §2.4.2 禁止分享的门槛生效（BLOCKER-6）。写 `replays` 行、FINAL 快照、补发 REVIEW 揭示事件（误译/误传真相） | `session.status`(REVIEW→FINISHED_*；解权局无此跳转) → `telegram.new`(NARRATOR 收束电文) | 复盘 LLM 失败：AAR 的叙述段落用规则模板拼装（divergences 仍产自事件因果链），`LLM_FALLBACK_APPLIED`(S)；`REVIEW` 态可重派 |
| `summarize_memory` | 终局后（memory_enabled=true 才派） | 无（写 `player_memories`，不属战局事实流） | 无 | 失败静默丢弃，不阻断（ai-agents §12） |
| `safety_review_async` | 输入分类超时放行后的兜底复审；输出电文落库后的巡检（POST_AUDIT） | `SAFETY_TRIGGERED`(P)（命中时） | `safety.warning`；命中输出违规：追发 `telegram.new`（替换用 SAFETY_NOTICE 电文，原电文前端按 id 作废标记） | 复审服务失败：只记 `safety_audit_logs`，不打断游戏 |
| `aggregate_costs` | beat 周期任务（每 5 分钟）+ 每回合结算尾 | 无（汇总 `llm_call_logs` → 更新 `user_quotas`、session `llm_budget.used_this_turn_yuan`） | 有活跃 WS 的 session 推 `cost.update` | 失败下轮补算（成本日志本体在 `llm_call_logs` 从未丢失） |

注：`(P)`=visibility PLAYER，`(S)`=SERVER。所有任务：批次头事件带 idempotency_key（data-model §4.3），retry 复用同 celery_task_id 时 `ON CONFLICT DO NOTHING` 短路，绝不二次写批次。

---

## 6. 核心闭环调用时序（文字时序图）

覆盖 technical-design §14 第一阶段验收全链路。`C`=前端，`A`=API，`W`=Celery worker，`R`=Redis pub/sub。

```text
[进场]
C → A   POST /api/auth/guest {device_fingerprint}                → 201 token=gt_…
C → A   POST /api/sessions {scenario_code:"yidu_chishui"}
          (Idempotency-Key: k1)
        A: 事务[game_sessions + units×13 + SESSION_CREATED(seq1) + MANUAL快照]
                                                                  → 201 session(status=CREATED)
C → WS  connect /ws/sessions/{id} → 首帧 {type:auth, token, last_event_seq:0}
        WS: auth.ok(latest_event_seq=1) → state.patch(FULL)
C → A   GET /api/sessions/{id}/snapshot                           → 200 PlayerSnapshotOut

[回合开始]
C → A   POST /api/sessions/{id}/advance {expected_status:"CREATED"} (k2)
        A: TURN_STARTED(turn1) + TURN_START快照 → status=BRIEFING → 200 phase=START_TURN
        WS: session.status(CREATED→BRIEFING) → state.patch → telegram.new(回合简报电文)
C → A   POST .../advance {expected_status:"BRIEFING"} (k3)
        A: BRIEFING_SHOWN → status=ORDERING → 200 phase=SHOW_BRIEFING
        WS: session.status(→ORDERING)

[提交军令 + AI 咨询]
C → A   POST .../orders {source:"NATURAL_LANGUAGE",
          raw_text:"命令彭德怀继续压住青杠坡，干部团准备投入"} (k4)
        A: SafetyGateway(L0 通过) → orders(SUBMITTED) + ORDER_SUBMITTED
           → 派 parse_player_order                                → 202 order(SUBMITTED)
        （reducer：status→AI_CONSULTING；WS: session.status、state.patch）
W(parse_player_order): deepseek-chat 解析 → ORDER_PARSED
           → OrderEngine 裁决 → ORDER_ACCEPTED + CAPACITY_CONSUMED
           → R: publish state.patch
W(run_commander_agents):
        R → WS: commander.typing(peng_dehuai, START)
        deepseek-chat 生成回电（结构化 JSON + 输出安全审）
        telegrams 落库 + COMMANDER_ADVICE + TELEGRAM_SENT
        R → WS: telegram.new(彭德怀回电[剧情化回电，非史实原话])
               → commander.typing(STOP) → state.patch → cost.update

[（可选）军委会议]
C → A   POST .../council {topic:"CROSS_WEST"} (k5)               → 202 council(CONVENED)
W(run_council_meeting): COUNCIL_LOCK 快照已在 API 侧完成
        R → WS: council.message(STAFF_SUMMARY)
        并行各将领 → typing/telegram.new/council.message(STATEMENT)×5
        DebateRoom 汇总 → council.status=IN_PROGRESS
        R → WS: council.message(SYNTHESIS, options=[o1,o2,o3])
C → A   POST .../council/{cid}/resolve {chosen_option_id:"o1"}
        A: COUNCIL_RESOLVED + orders(COUNCIL_RESOLUTION, ACCEPTED) → 200
        WS: council.message(RESOLVED) → telegram.new(决议电文) → state.patch
        （status→ORDERING）

[结算]
C → A   POST .../advance {expected_turn:5, expected_status:"ORDERING"} (k6)
        A: status→RESOLVING，派 resolve_turn                      → 202 phase=RESOLVE_TURN
        WS: session.status(→RESOLVING)
W(resolve_turn): 行军/补给/情报生成(INTEL_RECEIVED[P]+INTEL_MISTRANSLATED[S])…
        检出青杠坡交战 → UNIT_ENGAGED → status=BATTLE_THEATER
W(resolve_battle):
        WS: session.status(→BATTLE_THEATER)
        WS: battle.tick ×N（5s/tick @1×，theater_speed=NORMAL）
C → A   POST .../interventions {intervention_key:"COMMIT_CADRE_REGIMENT"} (k7)
        A: INTERVENTION_PLAYED → 200；下一 tick 生效
        WS: state.patch → telegram.new(陈赓确认电[剧情化回电，非史实原话])
W:      BATTLE_RESOLVED → 回 resolve_turn 收尾 → TURN_RESOLVED + TURN_END 快照
        WS: state.patch(FULL) → session.status(→WAITING_PLAYER) → telegram.new(战报)

[循环 8 回合]
C → A   POST .../advance (WAITING_PLAYER→turn+1) … 重复上述循环至 turn 8

[终局与复盘]
W(resolve_turn turn8): 渡河判定 red_main_crossed_ratio≥0.9
        → TURN_RESOLVED(终局分支) → status=REVIEW → 派 generate_replay
        WS: session.status(→REVIEW)
W(generate_replay): replays 行 + share_code 生成 + REVIEW 揭示事件补发
        （「你当时看到 5000-6500，实际约 10000」）
        → REPLAY_GENERATED + SESSION_FINISHED(HISTORICAL)
        → status=FINISHED_VICTORY + FINAL 快照
        WS: session.status(REVIEW→FINISHED_VICTORY) → telegram.new(收束旁白)
C → A   GET /api/sessions/{id}/after-action-report                → 200 AAR(score, divergences≥3)
C → A   POST /api/sessions/{id}/replay {publish:true}             → 200 share_code=7GX4K9Q2ZC

[分享传播]
任何人（未登录）→ A  GET /api/replays/7GX4K9Q2ZC                  → 200 公开回放
        （counterfactual_zone=YELLOW 时前端强制「非史实推演」水印）

[断线重连（任意时刻）]
C → WS  reconnect → auth{last_event_seq:806}
        WS: auth.ok(latest=812) → state.patch(FULL)
            → event.replay(seq807) → event.replay(seq809) → event.replay(seq812)
            → event.replay.done(up_to_seq=812)
C → A   GET .../telegrams?after_id=121（按补发事件中的 TELEGRAM_SENT 拉正文）
```

---

## 7. 安全与限流

### 7.1 SafetyGateway 拦截的响应形态（L1-L4 × HTTP/WS）

输入审（POST orders / council topic_detail / council resolve decree_text，同步执行）：

| 级别 | HTTP 表现 | 请求是否受理 | 落库/事件 | WS |
|---|---|---|---|---|
| `L1_REMIND` | **2xx 正常**，响应附 `safety: {action:"L1_REMIND", notice}` | ✅ 原文受理（「提醒后仍执行」，ai-agents §7） | `safety_audit_logs`(INPUT/INPUT_CLASSIFY) + `SAFETY_TRIGGERED`(P)；`telegrams`(SAFETY_NOTICE) | `safety.warning` + `telegram.new` |
| `L2_REWRITE` | **2xx 正常**，`safety.rewritten_text` 返回改写后文本 | ✅ 以改写文本受理（`orders.raw_text` 存改写前文本的脱敏版，data-model §2.15） | 同上 + `final_text`=改写文本 | 同上 |
| `L3_FALLBACK` | **422** `SAFETY_INPUT_BLOCKED`，`detail.fallback_telegram_id` | ❌ 不受理（不建 order 行） | `safety_audit_logs` + `SAFETY_TRIGGERED`(P)；回退史实电文/旁白入 `telegrams`（historical_note='史实电文（有来源）'，claim_refs 非空） | `safety.warning` + `telegram.new`(SAFETY_NOTICE) |
| `L4_RELIEVE` | **403** `SAFETY_RELIEVED` | ❌ 不受理；**本局终结** | `safety_audit_logs` + `SAFETY_TRIGGERED`(P) + `PLAYER_RELIEVED`(P)；session_status→PLAYER_RELIEVED，ending_type=RELIEVED；派 `generate_replay` | `session.status`(→PLAYER_RELIEVED) + `safety.warning` |

- L4 判定依据含累犯识别（`safety_audit_logs (user_id, created_at)` 索引，data-model §2.21）；触发后该 session 一切写端点 → 409 `SESSION_INVALID_STATE`，AAR 可读、禁止发布分享（§2.4.2）。
- 输出审（worker 内异步，电文出库前）：不体现为 HTTP；L2=改写后照发、L3=替换史实电文，均可附 `safety.warning`（OUTPUT）。玩家自由聊天类输入复用 orders 通道前的范围判定，同表处理。
- 分类器：词表（0 成本）→ 命中直接定级；未命中 → qwen-turbo 分类（预算 800ms，超时按 L0 放行 + `safety_review_async` 兜底复审）。全部动作写 `safety_audit_logs`（content_masked 脱敏，原文不落库）。

### 7.2 限流建议值（Redis 滑动窗口，`rl:{scope}:{key}`）

| 范围 | 键 | 建议值 | 超限响应 |
|---|---|---|---|
| 全局 | IP | 20 req/s，突发 40（nginx/Caddy 层一道 + 应用层一道） | 429 `RATE_LIMITED` + `Retry-After` |
| `POST /auth/guest` | IP | 10 次/小时 | 429 `RATE_LIMITED` |
| `POST /sessions` | user | 10 次/天（叠加 `user_quotas.daily_sessions`，配额优先报 `RATE_SESSION_QUOTA`） | 429 |
| `POST .../orders` | session | 10 次/分钟；其中 NL 命令 6 次/分钟（LLM 保护） | 429 `RATE_LIMITED`（`detail.scope="orders"`） |
| `POST .../council` | session | 2 次/回合（容量已限）+ 4 次/小时 | 429 |
| `POST .../advance` | session | 30 次/小时（正常一局 ≤~24 次） | 429 |
| 读端点（snapshot/events/telegrams/orders） | user | 合计 120 次/分钟 | 429 |
| `GET /replays/{share_code}` | IP | 60 次/分钟 + CDN 缓存 60s | 429 |
| WS 连接 | session / user | 2 条/session，5 条/user | 关闭码 4409 |
| WS 客户端帧 | 连接 | 10 帧/秒（超限关 4400） | — |
| LLM 日额度 | user | `user_quotas.daily_llm_*`（开发期 NULL 不限，成本照记 `llm_call_logs`） | 429 `RATE_LLM_QUOTA`；游戏内表现为降级规则建议，不中断战局 |

- 命中限流**不写** game_events（非战局事实）；连续高频命中由风控按 `device_hash` 聚合观察。
- 负载测试目标（technical-design §13）：100 游客并发开局，orders/advance P95 < 500ms（不含 LLM 异步链）。

---

## 8. 研究模式与设置（PATCH /api/me/settings 细则）

端点契约见 §2.1.4，本节定行为语义：

| 字段 | 落库 | 生效范围 |
|---|---|---|
| `research_mode` | `user_settings.research_mode_enabled` + `research_mode_confirmed_at` + `research_confirm_text_version` | 开启后允许 `POST /sessions {mode:"RESEARCH"}`；已有战局 mode 不变（**mode 随局冻结**，改设置不影响进行中战局） |
| `long_term_memory` | `user_settings.memory_enabled` | 关→开：从下一局开始记忆（`summarize_memory` 才会派发）；开→关：立即停写，已有 `player_memories` 保留（后续版本提供删除端点） |
| `content_safety_level` | `user_settings.safety_level` | 下一次 LLM 调用即生效；公开环境强制 ≥1 |
| `theater_speed` | `ui_prefs.theater_speed` | `resolve_battle` 每 tick 读取（Redis 缓存 60s），战斗中改速下一 tick 生效 |
| `model_quality` | `ui_prefs.model_quality` | ModelRouter 路由参考：`ECONOMY`=尽量低档+缓存优先；`STANDARD`=conventions §7 默认分档；`PREMIUM`=会议/复盘允许升档（成本仍记账） |

**研究模式确认流程（compliance §6 / conventions §8-3）**：

1. 前端请求开启但未带确认 → 428 `SAFETY_RESEARCH_CONFIRM_REQUIRED`，`detail` = `{"confirm_text_version": "rc_v1", "confirm_text_md": "……（compliance §6 弹窗全文）"}`；
2. 前端弹窗展示原文，用户确认后重发 PATCH（`research_mode:true, research_mode_confirm:true, research_confirm_text_version:"rc_v1"`）→ 200；
3. 服务端文案版本升级后（rc_v2），旧版本确认失效：再次开启/创建 RESEARCH 局时按步骤 1 重新确认（`user_settings.research_confirm_text_version` 与当前不符即 428）；
4. 研究模式行为差异（对 API 可见处）：`mao_zedong`/`zhou_enlai` 按 `commanders.research_agent_mode=LLM_RESEARCH` 装载实时 agent；对话仍限战役/军令/史实复盘范围（SafetyGateway 同规则）；研究模式局的领袖自由对话**不进** `replays.timeline`（data-model §2.19），分享内容与公开模式同一净化标准。

---

## 附录 A：对上游文档的增补与矛盾裁决（回写清单）

以下条目为本契约撰写中发现的源文档缺口/矛盾及**本文档拍板**，需回写 conventions.md / data-model.md：

1. **PAUSED 状态缺失**：technical-design §7 有 pause/resume 端点，但 conventions §6 `session_status_enum` 无 PAUSED → 拍板实现为**软暂停**（Redis 标志 + `SessionOut.paused`，不入状态机、不写事件，§2.3.15）。
2. **事件名不一致**：technical-design §5 示例 `ORDER_CREATED`/`SESSION_FAILED` 不在 conventions/data-model event_type 全集 → 以 `ORDER_SUBMITTED`/`SESSION_FINISHED` 为准，technical-design 待更正。
3. **新增 event_type `SESSION_SURRENDERED`**（PLAYER/PLAYER；reducer：session_status=REVIEW，ending 待定为 DEFEAT）——surrender 需要事件载体（事件是唯一事实源纪律）。建议并入 conventions §6 与 data-model §4.5。
4. **新增 event_type `INTEL_VERIFY_REQUESTED`**（PLAYER/PLAYER；payload `{intel_report_id, method, capacity_cost, result_turn}`）+ `snapshot.state.engine.pending_verifications` 数组——复核有 1 回合延迟（config.intel.verification.turns_delay），排队状态需可回放存储。
5. **幂等键口径**：technical-design §9 的 `task_id + session_id + event_id` 与 data-model §4.3 `{task_name}:{session_id}:{scope}` 不一致 → 以 data-model 为准；本文 API 层再叠加 `api:{endpoint_tag}:{session_id}:{key}`（§1.8）。
6. **agent intent 大小写**：ai-agents §6 示例为小写且集合与 `agent_intent_enum` 不一致（`dispatch` vs `SPLIT_ORDER`，缺 `REQUEST_INTEL`/`REFUSE`）→ API/事件层一律用 conventions 全大写枚举。
7. **council 待拍板态**：`council_status_enum` 的 `CONVENED→IN_PROGRESS` 转换时机未定义 → 拍板：`run_council_meeting` 完成 synthesis 后置 `IN_PROGRESS`（=待玩家拍板）；resolve 后 `RESOLVED`。
8. **设置字段落点**：product §7 的「演出速度/模型质量」在 user_settings 无专列 → 存 `ui_prefs` JSONB（§8）。
9. **不出网清单**（本契约强制）：`scenarios.config`、`scenario_nodes.objectives/scripted_events/transition_rules`、`scenario_locations.terrain/adjacency/ferry_props`、`commanders.agent_mode/behavior_weights/persona/mechanics/prompt_*`、`orders.parse_llm_call_id`、`telegrams.llm_call_log_id`、`game_sessions.rng_seed/last_event_seq`、一切 `engine` 分支与 SERVER 事件。
10. **surrender 结局口径**：ending_type=DEFEAT（RELIEVED 仅留给 L4）。

---

## 附录 B：契约测试清单（CI 强制，配 technical-design §13）

1. 玩家端点响应递归扫描：禁止出现 `engine`、`real_troop`、`multiplier`、`mistranslation`、`enemy_ai_memo`、`rng_state` 及敌方 unit 数值对象（data-model §6.2-5）；误译局端到端断言真值 10000 不出现在任何响应/WS 帧。
2. 状态机矩阵逐格测试：11 状态 × 10 写端点 = 每格断言 2xx 或 409 `SESSION_INVALID_STATE`。
3. 幂等三连测：同 key 同体（重放）、同 key 异体（409）、并发同 key（一个执行一个 409 in_flight）；orders/advance 各一组。
4. WS 重连补发：断线 → 注入 5 个事件（含 1 个 SERVER）→ 重连带旧 seq → 断言只补 4 帧 PLAYER + done 帧。
5. 安全四级：L1/L2 返回 2xx+safety 块、L3 返回 422+回退电文、L4 后全端点 409 且 AAR 可读、分享 409。
6. 所有 AI 电文样例断言 `historical_note` 非空；史实电文断言 `claim_refs` 非空。

