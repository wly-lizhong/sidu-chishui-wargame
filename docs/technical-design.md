# 《四渡赤水：统帅席》技术设计 v1

## 1. 总体原则

规则引擎是唯一可信裁判。LLM 将领只生成建议、军令解释、执行意图和电文文本，不允许直接修改战局状态。

所有兵力移动、资源消耗、战斗伤亡、胜负判定，都由 deterministic rule engine 结算，便于回放、调参和史实评分。

## 2. 技术栈

后端：

```text
FastAPI + PostgreSQL + Redis + Celery + Docker Compose
```

前端：

```text
React + TypeScript + Vite + Leaflet + PixiJS + Zustand
```

部署：

```text
Docker Compose local/prod 双配置
Nginx 或 Caddy 做 HTTPS、反代、静态资源缓存
```

## 3. 服务划分

- `api`：FastAPI 主服务，负责用户、战局、命令、存档、回放、内容安全、WebSocket。
- `worker`：Celery 异步任务，负责 LLM 调用、战斗结算、回放生成、摘要生成、成本统计。
- `postgres`：持久化用户、剧本、事件、存档、LLM 日志。
- `redis`：Celery broker、WebSocket 临时状态、限流、战局锁。
- `frontend`：React 静态站点。
- `nginx/caddy`：公网部署时做 HTTPS、反代、静态资源缓存。

## 4. 推荐目录结构

```text
sidu-chishui/
  backend/
    app/
      main.py
      core/
      api/
      models/
      schemas/
      services/
        game/
        llm/
        safety/
        replay/
        cost/
      workers/
      data/
      tests/
    alembic/
    Dockerfile
    pyproject.toml
  frontend/
    src/
      api/
      pages/
      game/
      ws/
      stores/
  infra/
    docker-compose.yml
    docker-compose.prod.yml
    nginx.conf
    env.example
  docs/
    product.md
    technical-design.md
    ai-agents.md
    scenario-mvp.md
    compliance.md
    qa-requirements.md
```

## 5. 数据库核心表

用户与权限：

- `users`：用户或游客主表。
- `guest_identities`：游客身份、设备标识 hash、游客 token hash。
- `user_settings`：研究模式、长期记忆、内容安全级别。
- `user_quotas`：每日免费局数、LLM 额度、重置时间。

剧本与战局：

- `scenarios`：剧本主表，一渡赤水为第一条。
- `scenario_nodes`：回合节点（8 个战略回合），承载每回合简报/目标/可用干预/转场规则；地理点（土城、青杠坡、猿猴场等 14 地点）见 `scenario_locations`（data-model §2.6/§2.7、conventions §5）。
- `scenario_units`：初始部队配置。
- `commanders`：将领档案，人设、职级、阵营、权限、prompt_key。
- `game_sessions`：玩家战局。
- `game_state_snapshots`：每回合快照。
- `units`：战局内实例化部队。
- `intel_reports`：敌情报告，含可信度、误差范围、来源。
- `orders`：玩家命令，含自然语言和结构化意图。
- `telegrams`：将领回电、系统电文、敌情电文。
- `council_meetings`：军委会议记录。
- `game_events`：事件溯源主表，append-only。
- `replays`：分享码、回放摘要、公开访问权限。
- `llm_call_logs`：模型调用、tokens、成本、延迟、安全结果。
- `safety_audit_logs`：被拦截内容、触发规则、处置动作。
- `player_memories`：长期记忆，默认关闭。
- `historical_claims`：史实 claim、来源、置信度。

`game_events` 是核心。任何状态变化都必须写事件，如 `ORDER_SUBMITTED`、`COMMANDER_ADVICE`、`UNIT_MOVED`、`BATTLE_RESOLVED`、`SESSION_FINISHED`、`PLAYER_RELIEVED`（事件名以 conventions §6 / data-model §4.5 全集为准）。当前状态由 snapshot + event reducer 得到。

## 6. 战局状态机

`game_sessions.status`：

```text
CREATED
BRIEFING
ORDERING
AI_CONSULTING
RESOLVING
BATTLE_THEATER
WAITING_PLAYER
REVIEW
FINISHED_VICTORY
FINISHED_FAILURE
PLAYER_RELIEVED
```

典型流程：

```text
CREATED -> BRIEFING -> ORDERING -> AI_CONSULTING -> RESOLVING
-> BATTLE_THEATER? -> ORDERING/WAITING_PLAYER -> REVIEW -> FINISHED_*
```

## 7. 关键 API

认证与用户：

- `POST /api/auth/guest`
- `POST /api/auth/upgrade`
- `GET /api/me`
- `PATCH /api/me/settings`

剧本与资料：

- `GET /api/scenarios`
- `GET /api/scenarios/{id}`
- `GET /api/archive/commanders`
- `GET /api/archive/sources`

战局：

- `POST /api/sessions`
- `GET /api/sessions/{id}`
- `GET /api/sessions/{id}/snapshot`
- `POST /api/sessions/{id}/orders`
- `POST /api/sessions/{id}/council`
- `POST /api/sessions/{id}/advance`
- `POST /api/sessions/{id}/pause`
- `POST /api/sessions/{id}/resume`
- `POST /api/sessions/{id}/surrender`

回放与分享：

- `POST /api/sessions/{id}/replay`
- `GET /api/replays/{share_code}`
- `GET /api/sessions/{id}/after-action-report`

## 8. WebSocket

连接：`/ws/sessions/{session_id}`。

消息类型：

- `state.patch`
- `telegram.new`
- `commander.typing`
- `council.message`
- `battle.tick`
- `safety.warning`
- `session.status`
- `cost.update`

Celery 任务完成后通过 Redis pub/sub 通知 API，再由 API 推送给前端。

## 9. Celery 任务

- `parse_player_order`
- `run_commander_agents`
- `run_council_meeting`
- `resolve_turn`
- `resolve_battle`
- `generate_telegram`
- `generate_replay`
- `summarize_memory`
- `safety_review_async`
- `aggregate_costs`

所有任务必须幂等：幂等键格式以 data-model §4.3 为准 —— `{task_name}:{session_id}:{scope}`（如 `resolve_turn:{session_id}:turn=5`），批次头事件携带该键、部分唯一索引 `ON CONFLICT DO NOTHING` 短路，避免 retry（复用同 celery_task_id）重复写事件。

## 10. 规则引擎

资源：

```text
兵力 troopCurrent
弹药 ammo 0-100
粮食 food
疲劳 fatigue 0-100
士气 morale 0-100
伤员 wounded
电台/机要科 capacity
渡船/架桥 bridgeAsset
情报可信度 intelConfidence
```

移动公式：

```text
move_hours = distanceKm / base_speed
  * terrain_cost
  * weather_cost
  * fatigue_cost
  * command_delay
```

战斗战力：

```text
combat_power =
  troopCurrent
  * training
  * equipment
  * ammo_factor
  * morale_factor
  * fatigue_factor
  * terrain_factor
  * commander_factor
  * posture_factor
```

伤亡：

```text
casualty_rate =
  base_rate
  * enemy_power / own_power
  * exposure
  * terrain_lethality
  * duration
```

## 11. 指挥链与机要科容量

MVP 参数：

```text
每回合基础容量 10
给军团长命令 cost=2
给师长命令 cost=3
给团长命令 cost=4
紧急命令 +2
模糊自然语言 +1~3
军委会议 cost=3
```

命令过载会导致延迟、误传、丢失：

```text
delay_chance = max(0, used_capacity - turn_capacity) * 8%
```

## 12. 失败与胜利

失败条件：

- 红军主力有效兵力低于 60%。
- 军委指挥所被突破。
- 核心军团士气连续 2 回合低于 25。
- 未能完成战略脱离。
- 关键渡口被封且无替代路线。
- 恶意越界触发“解除指挥权”。

胜利分层：

- 历史达成：成功一渡赤水。
- 优秀达成：成功渡河且伤亡低于史实。
- 奇谋达成：合理反事实路线成功脱离。
- 惨胜：渡河成功但伤亡/士气代价过高。

## 13. 测试策略

- 单元测试：状态机、规则结算、order parser、cost calculator。
- 集成测试：游客开局、下令、AI 回电、推进回合、生成复盘。
- LLM 合约测试：mock provider，验证 JSON Schema 和 fallback。
- 安全测试：越界输入、辱骂、现代政治问题、prompt injection。
- 回放测试：从 `game_events` 重放得到同一 snapshot。
- 负载测试：100 个游客同时开局，Celery 队列不阻塞主 API。

## 14. 第一阶段验收

- 游客打开网页可创建战局。
- 提交自然语言军令。
- 收到将领电报。
- 推进一渡赤水 8 个节点。
- 生成可分享复盘。
- 全程状态可恢复。
- 事件可重放。
- LLM 成本可追踪。
- 越界内容可拦截。
