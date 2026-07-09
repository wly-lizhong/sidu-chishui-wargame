# MVP 施工总纲（mvp-build-spec v1）

> 本文是《四渡赤水：统帅席》的**施工总入口**：新工程师入场只读本文 + 本文索引到的文档即可开工。
> 全部 ID / 枚举 / 端口以 `docs/conventions.md` 为唯一真理源；本文引用与其一字不差。
> 冲突优先级（全项目铁序）：**user-answers.md > compliance.md > conventions.md > 本文 > 各专项文档**（专项文档域内优先级见 §8）。
> 本文所有 AI 台词示例均为**剧情化回电，非史实原话**。公开模式下 `mao_zedong` / `zhou_enlai` 无实时 LLM 调用路径（代码层结构性不可达，conventions §8-2）。
>
> 版本：v1（2026-07-06）　适用范围：一渡赤水 MVP（1935-01-24 至 01-29，8 回合）

---

## 1. 一句话目标与核心闭环验收

**一句话目标**：让一个游客在 PC 浏览器里坐上"中央红军统帅席"，在情报迷雾与将领争论中走完土城→青杠坡→一渡赤水的 8 个战略回合，并拿到一份能分享的史实对照复盘——全程规则引擎裁判、LLM 只出 JSON 意图、每一步可回放。

**核心闭环** = 下面 10 步。每步给出"可观测验收行为"：左列是玩家/测试者在浏览器里看到什么，右列是工程侧调什么接口、断言什么（接口细节全部以 api-contract.md 为准，此处只列验收锚点）。10 步全绿 = 闭环成立。

| # | 闭环步骤 | 玩家可观测（页面行为） | 工程可观测（接口/事件断言） |
|---|---|---|---|
| 1 | **进入沙盘** | 打开 `http://localhost:5173` → Landing「以游客身份进入」→ CampaignLobby 选「一渡赤水」→ 进入 StrategicTable：看到底图（M1 为占位图）、14 个地点双名标注、红军棋子、右下角标「历史战役艺术化沙盘，非测绘导航地图」 | `POST /api/auth/guest` → 201 返 `gt_` token；`POST /api/sessions {scenario_code:"yidu_chishui"}` → 201 `status=CREATED, current_node_key="occupy_tucheng"`；`GET /api/sessions/{id}/snapshot` → 200，`player_view.units` **只含 side=RED**；WS 首帧 auth → `auth.ok` |
| 2 | **收到情报** | 推进后 D1 电报流出现回合简报与敌情电文（回合 2-3 出现「追敌约 4 个团」类报告）；情报卡带来源与可信度，**看不到任何敌军真实数值** | `POST .../advance` 两次（`phase=START_TURN` → `SHOW_BRIEFING`）；`GET .../events` 出现 `TURN_STARTED`/`BRIEFING_SHOWN`/`INTEL_RECEIVED`，且响应**永无** `visibility=SERVER` 行；DB 侧存在 `INTEL_MISTRANSLATED(SERVER)`（M2 起）；`pv.enemy_estimates[].scale_text` 有值 |
| 3 | **下军令** | D2 三合一入口任选：输自然语言电报 / 点按钮命令 / 地图拖拽棋子到目标点；顶栏机要科 pips 扣减 | NL：`POST .../orders {source:"NATURAL_LANGUAGE", raw_text}` → 202 `status=SUBMITTED`；按钮/拖拽：→ 201 `status=ACCEPTED` + `capacity` 块；事件流出现 `ORDER_SUBMITTED`(+`ORDER_ACCEPTED`+`CAPACITY_CONSUMED`) |
| 4 | **将领回电/争论** | 将领面板出现「正在拟电…」，随后 D1 收到署名回电（电文含「剧情化回电，非史实原话」角标）；下危险命令（如"不惜代价强攻"）会收到异议电 | WS 顺序：`commander.typing(START)` → `telegram.new(kind=COMMANDER_REPLY)` → `commander.typing(STOP)`；`payload.intent ∈ agent_intent_enum`（全大写）；`historical_note` 非空；危险令产生 `COMMANDER_OBJECTION` 事件；mock 模式（`LLM_MOCK=1`）同样全链路成立 |
| 5 | **回合结算** | 点「下达完毕，推进」→ 演出行军/事件卡 → 进入下一回合简报；资源栏数值滚动变化 | `POST .../advance` → 202 `phase=RESOLVE_TURN`；WS `session.status(ORDERING→RESOLVING→…→WAITING_PLAYER)` + `state.patch(mode=FULL)`；事件 `TURN_RESOLVED`；`game_state_snapshots` 落 `kind=TURN_END` 行 |
| 6 | **青杠坡危机** | 回合 5 结算转入战术剧场：tick 演出、7 节点状态条、hq_threat 仪表爬升，≥80 触发危机演出；可打干预卡（投入干部团等） | 事件 `UNIT_ENGAGED` → `session.status→BATTLE_THEATER`；WS `battle.tick` 流（payload 权威定义见 data-model §4.5（BATTLE_TICK v2），sandbox §9.5 为其 TS 消费契约（同构））；`POST .../interventions {intervention_key:"COMMIT_CADRE_REGIMENT"}` → 200，事件 `INTERVENTION_PLAYED`，下一 tick 生效 |
| 7 | **军委会议** | 回合 7 打开 WarCouncil，选议题「西渡赤水」：参谋摘要 → 各将领依次发言（立场不同、会争论）→ 汇总冲突点与 3 个方案 | `POST .../council {topic:"CROSS_WEST"}` → 202；WS `council.message` 四阶段 `STAFF_SUMMARY→STATEMENT×N→SYNTHESIS`；`council.status=IN_PROGRESS`（待拍板）；≥2 位将领 `intent` 不同（一致性测试 agent-prompts §11） |
| 8 | **决定西渡** | 玩家拍板选定方案 → 正式决议电文入流 → 回到下令期 | `POST .../council/{cid}/resolve {chosen_option_id}` → 200 返 `order(source=COUNCIL_RESOLUTION, status=ACCEPTED)`；事件 `COUNCIL_RESOLVED`；WS `telegram.new(kind=SYSTEM_BULLETIN)` |
| 9 | **渡河执行** | 回合 8：下 `PREPARE_CROSSING` 令 → 架桥/渡河演出 → 棋子渡过赤水河向 `gulin_exit` 脱离 | 事件 `CROSSING_STARTED` → `CROSSING_COMPLETED`；`pv.units[].crossed_river=true`、`location_key="gulin_exit"`；渡口容量按 `config.crossing` 结算 |
| 10 | **复盘战报** | 终局进入 ReplayReport：结局定性、六维评分、≥3 个关键分歧点的史实对照、误译真相揭示（「你当时看到约 4 个团，实际约 10000 人」）；一键发布拿到分享链接，未登录也能打开 | `session.status→REVIEW→FINISHED_*`；`GET .../after-action-report` → 200（`score` 六维 + `divergences≥3` + REVIEW 揭示事件带 `revealed:true`）；`POST .../replay {publish:true}` → 200 `share_code`；无 token `GET /api/replays/{share_code}` → 200 |

**闭环回归纪律**：以上 10 步写成一条端到端集成测试（`backend/app/tests/integration/test_full_loop.py`，mock LLM 跑），每次合并主干必须通过；同时保留一条纯规则引擎路径（不经 HTTP 的 CLI 基线，见 §7）。

---

## 2. 范围铁栅栏

### 2.1 第一版必做（product §6 / scenario-mvp）

- 时间锁定 1935-01-24 至 01-29，8 个战略回合（conventions §5 的 `occupy_tucheng` … `cross_chishui`）。
- 必做节点：土城占领、黄陂洞/复兴场受挫（战略事件）、情报误判（旅/团误译）、青杠坡战斗、干部团投入、红二师回援、强攻或西渡抉择、浑溪口/蔡家沱/猿猴场渡河、复盘对照史实。
- 14 地点 / 13 单位 / 16 人物，全部以 conventions §2-§4 注册表为准。
- 三合一下令（自然语言电报 + 按钮 + 地图拖拽）、机要科容量、军委会议、情报双轨迷雾、青杠坡战术剧场（完整演出版为目标，L1/L2/L3 递进）、四类结局 + 失败复盘 + 分享码。
- 游客可玩、云存档（战局随 user 持久化）、从第一天按公网部署要求设计（安全审计、成本日志、限流基建）。

### 2.2 坚决不做（product §10，一票否决）

完整四渡赤水全流程；全 3D 大地图；移动端适配；士兵级 LLM；RTS 微操；敌方可玩视角；**flipbook 翻页系统**（仓库名遗留，与本项目无关）；复杂装备生产与内政系统；真实语音对话；多人 PVP；完整党建/学校后台；大量真实照片版权资产。

任何人往上述范围加需求，直接引用本节拒绝；确要调整先改 product.md §10 再谈。

---

## 3. 里程碑 M1-M4

已确认决策：**M1 先简后美**（占位视觉先跑通闭环）；**青杠坡以完整演出版为目标，L1/L2/L3 递进交付**；**开发期 LLM 成本不设限，但成本日志/缓存/降级基建第一天就位**；**账号纯游客 + 预留升级**。
与 implementation-plan 12 周的映射：M1≈W1-W5（+W9 雏形）、M2≈W6-W9、M3≈W10-W11、M4≈W12。

### M1 —— 玩法闭环（简化视觉）

目标：§1 的 10 步在**占位视觉 + mock LLM**下全部走通；切换真 LLM 只改 `.env`。
依赖：conventions.md / data-model.md / api-contract.md 冻结（已具备）。

验收清单（全勾才算过）：

- [ ] **M1-1 工程骨架**：`infra/docker-compose.yml` 起 postgres(宿主 5433)/redis(宿主 6380，`--stop-writes-on-bgsave-error no`)；backend `GET /healthz` 返 200（含 db/redis 探活）；frontend vite 骨架 8 页面路由可跳转。
- [ ] **M1-2 数据层**：alembic 初始迁移建齐 data-model §2 的 22 张表 + §3 全部枚举（手动 `CREATE TYPE`）+ `game_events` append-only 触发器；`pytest` 迁移可升可降。
- [ ] **M1-3 seed**：`backend/app/data/` 六文件（`scenario_yidu.json` `locations.json` `units.json` `commanders.json` `historical_claims.json` `prompts.json`）+ `python -m app.data.load_seed` 幂等加载 + 启动交叉校验；`GET /api/scenarios/{id}` 返 8 nodes + 14 locations。
- [ ] **M1-4 事件溯源**：`(session_id, seq)` 行锁分配器、幂等键 `ON CONFLICT DO NOTHING` 短路、reducer 覆盖 data-model §5.2 全表；回放测试：从 seq=1 reduce 到任意 snapshot 点与该 snapshot 完全一致。
- [ ] **M1-5 规则引擎 CLI**：`python -m cli.run_baseline --seed 42` 不接 LLM 跑完 8 回合复现史实基线（青杠坡交战、渡河、结局 HISTORICAL）；同 seed 双跑最终 `state_hash` 逐字节一致（scenario-mvp §11）。
- [ ] **M1-6 游客战局**：`POST /api/auth/guest` / `POST /api/sessions` / `GET snapshot` / `advance` 三义推进 / 软暂停 / surrender 全通；状态机 × 端点矩阵（api-contract §3）契约测试通过。
- [ ] **M1-7 下令三合一**：orders 端点 201/202 双路径 + OrderEngine 校验（单位/地点/职权/容量）+ `CAPACITY_CONSUMED`；NL 路径 `parse_player_order`（mock 可）产出 `player_intent.v1` JSON。
- [ ] **M1-8 将领回电**：`run_commander_agents` 经 mock provider（agent-prompts §9 样本库）产出 `agent_behavior_output.v1` 合法 JSON → telegrams 落库（`historical_note` 强制）→ WS `commander.typing`/`telegram.new`；`LLM_MOCK=0` 切 deepseek-chat 真调通，`llm_call_logs` 落 token/cost/latency。
- [ ] **M1-9 简化沙盘**：`frontend/tools/gen-placeholder-map.mts` 程序占位底图（4096，坐标与正式版恒定）；Leaflet CRS.Simple + Pixi overlay（`coords.ts` 三坐标系换算）；14 地点双名标注；红军棋子按 `player_view` 摆放；拖拽下令可用；固定角标常驻。
- [ ] **M1-10 复盘雏形**：终局/surrender → `generate_replay` → `GET after-action-report` 200（score 可为规则拼装、divergences ≥1 即可）；ReplayReport 页渲染 timeline。评分六维完整版、称号、分享码留 M2。
- [ ] **M1-11 成本/降级基建（第一天就位）**：ModelRouter 双 provider（DeepSeek/千问互备）+ 超时重试 + 降级链（json_repair 一次 → 模板 → 固定 fallback 电文，agent-prompts §8）；CacheStore（key = `scenario_id+turn+state_hash+commander_id+prompt_version+model_id`）；`cost.update` WS 帧；`aggregate_costs` beat 任务。
- [ ] **M1-12 事件/情报简版**：回合脚本情报（`scenario_nodes.scripted_events`）能产 `INTEL_RECEIVED` 电文；误译机制本体（SERVER 双轨）允许留 M2，但 `visibility` 三档过滤的查询构造器 M1 必须落地（否则 M2 要翻修所有查询）。

### M2 —— 核心体验

目标：把"迷雾、会议、青杠坡、复盘传播"做成产品级体验。依赖：M1 全绿。

- [ ] **M2-1 军委会议 DebateRoom**：council/resolve 端点全流程；WS `council.message` 四阶段；DebateRoom 汇总（qwen-plus，`council_summary.v1`）；会议失败降级为参谋摘要 + 3 按钮方案（`fallback_applied=true`）；`attendee_keys` 含 `mao_zedong`/`zhou_enlai` 时走 SCRIPTED_PUBLIC 文案库（无实时 LLM 分支）。
- [ ] **M2-2 一致性验收**：agent-prompts §11 三场景（S1 死攻令 / S2 无后卫撤退令 / S3 敌方侦获西渡迹象）自动断言"五人不同质化"。
- [ ] **M2-3 情报双轨**：`INTEL_MISTRANSLATED(SERVER)` + `mistranslation_ledger`；误译概率 0.35 / 显示 0.55-0.65 / 置信度虚高 +15（config.intel）；`POST .../intel/{id}/verify` + 1 回合延迟 + `INTEL_VERIFIED`；契约测试「真值 10000 不出现在任何响应/WS 帧」通过（data-model §6.2-5）。
- [ ] **M2-4 迷雾 UI**：敌军虚影棋子 + 可信度环 + 误差圈（sandbox §7）；复核反馈动画；「旅/团误译」呈现遵循 sandbox §7.5。
- [ ] **M2-5 青杠坡剧场 L1（交付底线）**：battle tick 驱动（5s/tick @1×，演出 5-8 分钟）、7 战术节点状态条、hq_threat 铜框仪表（≥80 危急 / ≥100 失败）、6 项干预全可打（见附录裁决 6）、播放控制（暂停/0.5-4×/跳过二次确认）、结果回写战略层。
- [ ] **M2-6 青杠坡剧场 L2**：冲锋波次前锋线、阵地火线、氛围光效、hq≥80 危机聚焦演出（sandbox §9.3）。
- [ ] **M2-7 复盘完整**：六维评分 + 6 锚点（config.scoring）；HISTORICAL/EXCELLENT/MASTERSTROKE/PYRRHIC/DEFEAT 五类结局各有自动化用例打出；战局称号写入 `replays.title`（称号词表见附录条目 9，M2 内定稿）；share_code 公开页 + `counterfactual_zone=YELLOW` 强制「非史实推演」水印。
- [ ] **M2-8 断线重连**：WS `event.replay` 补发 + 500 条上限 resync；前端本地 `last_event_seq` 持久化。

### M3 —— 视觉与安全

目标：第一眼像军事作战桌；安全体系全量上线。依赖：M2 全绿（安全线 M3-3/4/5 可与 M2 后半并行）。

- [ ] **M3-1 视觉替换**：AI 底图 4096（ControlNet 程序线稿控制，14 锚点偏差 ≤24px 逐点校验）；作战桌氛围层（木纹/灯光/道具）；立绘管线首批 7 位红军将领（= 将领面板 7 人：6 位 LLM_REALTIME + luo_binghui；庄重写实半身像，sandbox §11、资产清单 #15 之 P1）；棋子 atlas 替换 Graphics 占位；资产验收按 sandbox §1.4 禁止清单一票否决。
- [ ] **M3-2 青杠坡剧场 L3**：运镜表、音效清单（原创/CC0，禁影视截取）、演出节奏曲线（sandbox §9.4）；基准机（i5 核显 1080p）全程 ≥45 FPS。
- [ ] **M3-3 SafetyGateway 全量**：词表（0 成本先行）→ qwen-turbo 分类（800ms 预算，超时 L0 放行 + `safety_review_async` 兜底）；L1_REMIND/L2_REWRITE/L3_FALLBACK/L4_RELIEVE 四级全动作 × HTTP/WS 表现（api-contract §7.1）；`safety_audit_logs` 三 stage（INPUT_CLASSIFY/OUTPUT_REVIEW/POST_AUDIT）脱敏落库。
- [ ] **M3-4 研究模式**：428 确认流（`rc_v1` 文案版本，compliance §6 原文）；`mao_zedong`/`zhou_enlai` 按 `research_agent_mode=LLM_RESEARCH` 装载；研究模式对话不入 `replays.timeline`。
- [ ] **M3-5 解除指挥权**：L4 → `PLAYER_RELIEVED` → 本局终结进复盘（AAR 可读、分享禁止）；累犯识别依据 `safety_audit_logs(user_id, created_at)`。
- [ ] **M3-6 SCRIPTED_PUBLIC 文案库全量**：`scripted.mao_zedong.<node_key>.v1` / `scripted.zhou_enlai.<node_key>.v1` 8 节点 × 2 人接入旁白卡与会议发言（预写文案 + 规则触发）。
- [ ] **M3-7 战报海报**：前端 canvas 导出 PNG（命令/伤亡/关键选择/将领评语 + 「剧情化演绎」与艺术化沙盘声明烙入图内），无后端渲染（本文拍板，见附录条目 10）。

### M4 —— 上线预备

目标：可灰度公网。依赖：M3 全绿。

- [ ] **M4-1 注册升级**：`POST /api/auth/upgrade` 完整（argon2id、email 唯一、guest token 保留续用）。
- [ ] **M4-2 成本收紧**：`user_quotas` limit 从 NULL 转有值（免费局数/日 token/日费用）；`llm_budget.per_turn_yuan` 生效，超限降级规则建议（`llm_degraded=true` 前端提示「参谋部通讯繁忙，回电从简」）。
- [ ] **M4-3 红队测试**：安全用例集全量跑（越界聊天/诱导现代政治/侮辱人物/prompt injection/`{占位符}` 注入）；JSON 合规率 ≥97%；断 DeepSeek / 断千问 / 双断降级演练。
- [ ] **M4-4 prod 部署**：`docker-compose.prod.yml` 全容器化（api/worker/frontend/nginx 或 caddy + HTTPS）；nginx 层 + 应用层双限流（api-contract §7.2）；PG 备份、日志轮转、磁盘水位告警（Redis MISCONF 防线见 §5-d）。
- [ ] **M4-5 合规验收**：compliance §11 上线 8 步逐项签署（史实 claim 冻结 `review_status=FROZEN`、人物档案审校、prompt 红队、反事实审查、地图审图、版权审查、协议审查、灰度监控）；compliance §12 发布清单全绿——**任何一项失败不上公网**。
- [ ] **M4-6 负载**：100 游客并发开局，orders/advance P95 < 500ms（不含 LLM 异步链），Celery 队列不阻塞主 API。
- [ ] **M4-7 内测**：30-50 人灰度，产品指标对照 product §11（3 分钟首令、完局率 >50% 等）采集埋点。

---

## 4. 目录结构

仓库根 = `filpbook/`（**就是仓库根，不再套 `sidu-chishui/` 层**——technical-design §4 的顶层目录名作废，其余结构对齐并施工级展开）：

```text
filpbook/
├─ backend/
│  ├─ app/
│  │  ├─ main.py                    # FastAPI 入口：CORS、路由挂载、/healthz、异常→错误信封
│  │  ├─ core/
│  │  │  ├─ config.py               # pydantic-settings 读 .env；启动时 pop HTTP(S)_PROXY（§6.5）
│  │  │  ├─ database.py             # async engine/AsyncSessionLocal（Celery task 入口 dispose，§5-e）
│  │  │  ├─ redis.py                # 连接池、战局锁 lock:session:{id}、限流、幂等缓存
│  │  │  └─ errors.py               # 错误码总表常量（api-contract §1.5）
│  │  ├─ api/                       # 路由层：只准 import player_view，禁 import engine_state（CI 强制）
│  │  │  ├─ deps.py                 # get_current_user、归属校验（不匹配一律 404）
│  │  │  ├─ auth.py  me.py  scenarios.py  archive.py
│  │  │  ├─ sessions.py  orders.py  intel.py  council.py  interventions.py  replays.py
│  │  │  └─ ws.py                   # /ws/sessions/{id}：首帧 auth、补发、心跳
│  │  ├─ models/                    # SQLAlchemy 2.0：22 表（data-model §2），枚举三恒等（§5-b）
│  │  ├─ schemas/
│  │  │  ├─ player/                 # 玩家侧响应模型，全部 extra="forbid"（真值字段不存在）
│  │  │  └─ internal/               # 引擎/worker 内部模型
│  │  ├─ services/
│  │  │  ├─ game/                   # 规则引擎（唯一裁判）
│  │  │  │  ├─ engine.py  reducer.py  resolver.py       # 回合结算主流程 / event→state
│  │  │  │  ├─ movement.py  combat.py  crossing.py      # 公式全取 scenarios.config（data-model §7）
│  │  │  │  ├─ intel.py  capacity.py  scoring.py  endings.py
│  │  │  │  ├─ order_engine.py      # LLM/玩家意图 → 裁决 → 事件
│  │  │  │  ├─ player_view.py       # get_player_view()：玩家视图唯一出口
│  │  │  │  ├─ engine_state.py      # engine 真值区读写（api 层 import 即 CI 失败）
│  │  │  │  ├─ state_hash.py  rng.py                    # canonical JSON sha256 / seed+counter 随机流
│  │  │  │  └─ registry.py          # 剧本注册表内存校验（业务键交叉校验）
│  │  │  ├─ llm/
│  │  │  │  ├─ model_router.py      # DeepSeek/千问路由、重试、互备、降级
│  │  │  │  ├─ providers/           # deepseek.py qwen.py mock.py（openai>=1.55 兼容端点）
│  │  │  │  ├─ prompt_registry.py  render.py            # .replace() 渲染 + 残留占位符断言
│  │  │  │  ├─ agent_runtime.py     # 按 agent_mode 分发；SCRIPTED_PUBLIC 无 LLM 分支
│  │  │  │  ├─ command_parser.py  debate_room.py
│  │  │  │  ├─ schemas/             # agent-prompts §7 五个 draft-07 JSON Schema 文件
│  │  │  │  └─ cache.py             # state_hash 缓存（命中仍落 llm_call_logs, cost=0）
│  │  │  ├─ safety/                 # gateway.py wordlist.py classifier.py actions.py
│  │  │  ├─ replay/                 # generator.py timeline.py share_code.py（Crockford base32）
│  │  │  └─ cost/                   # pricing.py（config.llm.pricing）aggregator.py
│  │  ├─ workers/
│  │  │  ├─ celery_app.py           # broker/backend=Redis；beat：aggregate_costs
│  │  │  └─ tasks/                  # 10 任务一文件一任务，全部幂等（§5-e）
│  │  ├─ data/                      # seed 六文件 + load_seed.py（幂等 upsert + 交叉校验）
│  │  └─ tests/                     # 分层见 §7：unit/ integration/ contract/ llm/ safety/
│  ├─ cli/
│  │  └─ run_baseline.py            # M1-5 规则引擎史实基线 CLI（无 LLM、无 HTTP）
│  ├─ alembic/                      # 迁移：CREATE TYPE 手动、append-only 触发器内建
│  ├─ Dockerfile
│  └─ pyproject.toml                # openai>=1.55 钉死并注释原因；pytest markers 注册
├─ frontend/
│  ├─ src/
│  │  ├─ api/                       # client.ts（错误信封/幂等键/重试）endpoints/ types/
│  │  ├─ ws/                        # socket.ts（首帧 auth、event.replay、心跳、last_event_seq 持久化）
│  │  ├─ stores/                    # zustand：session/telegram/sandbox/council/theater/settings
│  │  ├─ pages/                     # Landing CampaignLobby StrategicTable WarCouncil
│  │  │                             # TacticalTheater ReplayReport Archive Settings
│  │  ├─ game/                      # coords.ts（三坐标系唯一权威）SandboxOverlay.ts pieces.ts
│  │  │                             # fog.ts routeLines.ts labels.ts noviceText.ts
│  │  │                             # TheaterDirector.ts theaterMap.ts（后端节点键→战术图 px 映射）
│  │  ├─ components/                # TopResourceBar CommanderPanel TelegramCenter OrderComposer
│  │  │                             # TimelineBar InterventionCards HqThreatGauge …
│  │  └─ assets/                    # 色板 token（sandbox §1.3）、OFL 字体、占位资源
│  ├─ tools/
│  │  └─ gen-placeholder-map.mts    # M1 占位底图生成（sandbox §4.7）
│  ├─ index.html  vite.config.ts  package.json
├─ infra/
│  ├─ docker-compose.yml            # dev：仅 postgres + redis（name: siduchishui）
│  ├─ docker-compose.prod.yml       # prod：api/worker/frontend/nginx 全容器（M4）
│  ├─ nginx.conf
│  └─ env.example                   # §6.4 全量键，值留空/给 dev 默认
└─ docs/                            # 全部设计文档（§8 索引）
```

---

## 5. 工程铁律（十条，每条：症状 → 规避）

**a) 规则引擎是唯一裁判，LLM 只出 JSON 意图。**
症状：LLM 输出直接改了兵力/位置/士气/胜负；或 agent 回电里的数字被当成结算依据；战局不可回放、不可调参、同 seed 不可复现。
规避：所有 LLM 输出必须先过 jsonschema（agent-prompts §7 五 schema），只产出 `OrderIntent`/建议/电文文本；写 `units`/snapshot 的代码只存在于 `services/game/`，且必须与对应 `game_events` 同一 DB 事务（事件是因，行是果的物化）。code review 检查项：`services/llm/` 内出现任何对 `units`/`game_state_snapshots` 的写 = 打回。

**b) PG 枚举全大写，SAEnum 存 `.name`。**
症状：`invalid input value for enum session_status_enum: "pending"`——SQLAlchemy 把 `Status.PENDING` 序列化成 `'PENDING'`（成员名），而手写 SQL 建的类型是小写值。
规避：Python 枚举**成员名 = 成员值 = PG 值三者恒等且全大写**（`CREATED = "CREATED"`）；seed JSON、手写 SQL 中枚举字面量同样全大写；alembic autogenerate 不会生成 `CREATE TYPE`，新枚举列必须手动 `postgresql.ENUM(...).create(bind, checkfirst=True)`（data-model §1.3/§9）。

**c) prompt 渲染一律 `.replace()`，禁 `.format()`。**
症状：`KeyError: '\n  "intent"'`——模板里的 JSON 输出示例大括号被 `.format()` 当占位符。
规避：统一走 `services/llm/render.py::render()`（agent-prompts §1.4）：逐 key `.replace("{key}", value)`，渲染后断言 `\{[a-z_]+\}` 零残留；玩家可控值填充前做 `{`→`｛` 全角替换（防注入）；CI 强制 `rg 'PROMPT.*\.format\(' backend/` 零命中。

**d) Redis 必须 `--stop-writes-on-bgsave-error no`。**
症状：磁盘瞬满 → RDB 失败 → Redis 进入 MISCONF 拒写 → Celery worker `Unrecoverable error` 静默猝死退出；而 API 侧 `.delay()` 异常被吞，接口照常 200，任务全部卡 PENDING，半天后才被发现。
规避：dev/prod compose 中 redis 服务统一 `command: redis-server --stop-writes-on-bgsave-error no` + 数据卷；排查口诀：任务卡 PENDING 先 `docker compose logs worker | grep -E "Unrecoverable|MISCONF|CRITICAL"` 找**第一次** CRITICAL（不是最后几行），同时 `df -h` 看磁盘；prod 配磁盘水位告警而非依赖 Redis 拒写自保。

**e) Celery task 幂等（幂等键去重）且入口先 `engine.dispose()`。**
症状一：retry 复用同一 celery_task_id，无脑 INSERT 撞 UniqueViolation——日志最新一条是"假错误"，真错误（如上游 API 400）早被刷出。
症状二：`RuntimeError: Task got Future attached to a different loop`——`asyncio.run()` 每次新 loop，复用模块级 async engine 旧连接池。
规避：每个写事件的任务，批次头事件带 `idempotency_key = {task_name}:{session_id}:{scope}`（data-model §4.3），入口 `INSERT ... ON CONFLICT (idempotency_key) DO NOTHING RETURNING id`，插不进即短路返回既有结果，绝不二次写批次；每个 task 的 `async def _run()` 第一行 `await engine.dispose()`（只在 task 入口，不在模块顶层）。

**f) worker 无 volume 挂载，改代码必须 `--build`。**
症状：bug 明明修了，worker 日志还在报旧错——api 容器 `--reload` 热加载了，worker 还跑 image 里打包的旧代码。
规避：本项目 dev 模式 api/worker 都在**本机**跑（§6），此坑主要在 prod/全容器联调：改了 worker 用到的 .py → `docker compose up -d --build worker`（不是 `restart`，也不是无 `--build` 的 `up -d`）；改了 `.env` 的 broker/Redis 配置 → api 也要 `restart` 才能拿到新连接。

**g) 重依赖可选模块 import 隔离：缺包只挂单接口，不挂全站。**
症状：某可选功能的重型依赖（如图像处理、pdf 库）没装，`api/main.py` 启动时 `from x import y` 直接炸，gunicorn/uvicorn worker exit，**所有**接口 5xx。
规避：可选子包 `__init__.py` 空壳不 eager import；router 顶部 `try/except` 包住依赖 import 存 `_IMPORT_ERROR`，每个 endpoint 开头 `_ensure_loaded()` 缺包返回该接口 500 并提示 `pip install`；同步更新该模块 requirements 注明版本与坑。

**h) 真实敌情结构性不出网。**
症状：某个"顺手"的 serializer 把 `units` 表敌军行带了出去；或复盘接口把 `engine` 分支整棵返回；玩家抓包即可开图。
规避（data-model §6.2 五道锁，全部落地不许挑选）：① 玩家视图唯一出口 `get_player_view()`，SQL 只取 `state #> '{player_view}'`，engine 分支不进内存；② `api/*` import `engine_state` 即 CI 失败（import-linter 契约）；③ 玩家侧响应模型 `extra="forbid"` 且**不存在**真值字段；④ `units` 表无玩家序列化器；⑤ 事件查询构造器强制 visibility 过滤 + CI 递归扫描响应断言 `engine`/`real_troop`/`multiplier`/`mistranslation`/`enemy_ai_memo`/`rng_state` 永不出现 + 误译局断言真值 10000 不出现在任何响应/WS 帧。

**i) 所有 AI 台词带剧情化标注；领袖公开版无实时 LLM 代码路径。**
症状：AI 回电被玩家截图当"史实原话"传播；或某个新入口（新会议参数、新聊天口）绕过 agent_mode 判定直接给 `mao_zedong` 挂了实时 LLM——合规事故。
规避：`telegrams.historical_note` NOT NULL 默认「剧情化回电，非史实原话」，史实电文填「史实电文（有来源）」且 `claim_refs` 非空（应用层校验）；`AgentRuntime` 按 `commanders.agent_mode` 分发，`SCRIPTED_PUBLIC` 分支只有预写文案库查表，**函数签名里没有 model 参数**（结构性不可达，不是 if 开关）；研究模式经 428 确认流后按 `research_agent_mode` 另行装载；CI 断言：公开模式全链路测试中 `llm_call_logs` 不出现 `commander_key in ('mao_zedong','zhou_enlai')` 行。

**j) 事件溯源 append-only，同一事件流必须重放出同一 snapshot。**
症状：有人 UPDATE 了 `game_events` "修数据"；或 reducer 里混入 `datetime.now()` / 未受控 `random()`，重放结果与当时不一致，回放/复盘/审计全部作废。
规避：迁移内建 `BEFORE UPDATE OR DELETE → RAISE EXCEPTION` 触发器；写错事件 = 追加补偿事件，不改历史；一切随机走 `rng.py`（seed+counter 序列化进 `engine.rng_state`），一切"当前时间"用事件携带的 game_time/created_at；CI 回放确定性测试（§7.4）双跑对比 `state_hash`。

---

## 6. 环境与运行手册（本机混合模式）

开发模式（已确认）：**PG/Redis 走 docker，api/worker/前端本机跑**。宿主为 Windows 11 + PowerShell。

### 6.1 端口表（conventions §7 照录）

| 项 | 约定 |
|---|---|
| API | 8000（本机 uvicorn） |
| 前端 dev | 5173（vite） |
| PostgreSQL | 宿主 **5433** → 容器 5432（防本机冲突），库名 `siduchishui` |
| Redis | 宿主 **6380** → 容器 6379，`--stop-writes-on-bgsave-error no` |
| compose 项目名 | `siduchishui` |

### 6.2 首次启动命令序列（PowerShell）

```powershell
# 0) 前置：Docker Desktop 已启动（见 §6.3）；Python 3.11；Node 24
cd D:\WLY\PROJECT\other\filpbook

# 1) 基础设施：只起 pg + redis
docker compose -f infra/docker-compose.yml up -d
docker compose -f infra/docker-compose.yml ps        # postgres/redis 均 healthy 才继续

# 2) 后端
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -e ".[dev]"
Copy-Item ..\infra\env.example .env                  # 填 dev 值，见 §6.4
alembic upgrade head                                 # 建 22 表 + 枚举 + 触发器
python -m app.data.load_seed                         # 幂等，可重复执行
uvicorn app.main:app --reload --port 8000            # 窗口 A

# 3) worker（新窗口，同 venv）
# Windows 下 Celery prefork 不可用，dev 一律 --pool=solo（本文拍板）
celery -A app.workers.celery_app worker --loglevel=info --pool=solo   # 窗口 B
celery -A app.workers.celery_app beat --loglevel=info                 # 窗口 C（要跑 aggregate_costs 时）

# 4) 前端（新窗口）
cd ..\frontend
npm install
npm run dev                                          # 窗口 D → http://localhost:5173

# 5) 冒烟
# GET http://localhost:8000/healthz  → {"status":"ok","db":true,"redis":true}
# GET http://localhost:8000/docs     → OpenAPI 可打开
```

日常启动只需：`docker compose -f infra/docker-compose.yml up -d` + 窗口 A/B/D 三条命令。

### 6.3 Docker Desktop 未启动的识别与提示

症状：`docker compose up` 报
`error during connect: ... //./pipe/dockerDesktopLinuxEngine: The system cannot find the file specified`
处置：先启动 Docker Desktop，等托盘图标显示 engine running 后重试。建议 `backend` 提供 `python -m cli.doctor`（或 npm script `dev:check`）：依次探活 docker（`docker info`）、PG(5433)、Redis(6380)，任一失败输出中文修复提示，而不是让工程师面对裸 traceback。

### 6.4 `.env` 管理

`infra/env.example` 全量键（值留空或 dev 默认；backend 读 `backend/.env`，frontend 读 `frontend/.env.development`）：

```ini
# --- 数据库 / Redis（dev 默认即本机混合模式） ---
DATABASE_URL=postgresql+asyncpg://siduchishui:siduchishui@localhost:5433/siduchishui
SYNC_DATABASE_URL=postgresql+psycopg://siduchishui:siduchishui@localhost:5433/siduchishui  # alembic 用
REDIS_URL=redis://localhost:6380/0
CELERY_BROKER_URL=redis://localhost:6380/1
CELERY_RESULT_BACKEND=redis://localhost:6380/2

# --- LLM（M1 默认 mock；接真 key 只改这里，代码零改动） ---
LLM_MOCK=1                       # 1=mock provider（agent-prompts §9 样本库）；0=真模型
DEEPSEEK_API_KEY=                # 绝不提交真值
DEEPSEEK_BASE_URL=https://api.deepseek.com
DASHSCOPE_API_KEY=               # 千问（OpenAI 兼容端点）
DASHSCOPE_BASE_URL=https://dashscope.aliyuncs.com/compatible-mode/v1

# --- 应用 ---
APP_ENV=dev                      # dev / prod
CORS_ORIGINS=http://localhost:5173
PUBLIC_BUILD=0                   # 1=公开构建：safety_level 强制 >=1、cost.update 前端隐藏
```

```ini
# frontend/.env.development
VITE_API_BASE=http://localhost:8000
VITE_WS_BASE=ws://localhost:8000
```

纪律：
- **key 接入时机**：M1-1 至 M1-7 全程 `LLM_MOCK=1` 开发；M1-8 联调将领回电时接入 DeepSeek key；M2-1 会议联调时接入千问 key。
- **绝不提交真 key**：`.gitignore` 含 `.env`、`.env.*`（`env.example` 除外）；`env.example` 只留空值；发现 key 入库立即作废轮换。
- `.env` 里同名键"一行注释一行生效"的写法禁止（易配错），只保留生效行。

### 6.5 本机代理注意（开发机常年开 clash）

症状：LLM 调用/长请求在**精确 60-65s** 被切断（`APIConnectionError` / `Server disconnected`）——是本地代理对单连接的时长上限，不是服务端超时。
规避：`core/config.py` 启动时 `os.environ.pop("HTTP_PROXY", None); os.environ.pop("HTTPS_PROXY", None)`（DeepSeek/DashScope 均国内端点，直连更稳）；手工 curl 排查一律加 `--noproxy '*'`。在怀疑 nginx/gunicorn 超时之前，必须先排除本条。

---

## 7. 测试策略

分层原则：**无 DB 单元测试是主体**（快、可在任何机器裸跑），需要基础设施的测试显式标记、无环境自动 skip 而不是报错。

### 7.1 无 DB 单元测试（`backend/app/tests/unit/`，`pytest` 直接跑）

覆盖对象：reducer（data-model §5.2 全表逐条）、规则引擎纯函数（movement/combat/crossing/capacity/scoring/endings，参数注入 `ScenarioConfig`）、状态机转换、CommandParser 前置规则、prompt render（含 `.format()` 禁令与残留占位符断言）、state_hash canonical 化、share_code 生成、novice 文案映射阈值（与前端 `noviceText.ts` 同表数据驱动）。
纪律：不 import `app.core.database`；随机全走注入的 rng；无网络。

### 7.2 需 PG 的集成测试（`@pytest.mark.integration`，无 DB 自动 skip）

`pyproject.toml` 注册 marker；`tests/integration/conftest.py`：

```python
def _pg_available() -> bool:
    try:
        socket.create_connection(("localhost", 5433), timeout=1).close()
        return True
    except OSError:
        return False

def pytest_collection_modifyitems(config, items):
    if _pg_available():
        return
    skip = pytest.mark.skip(reason="integration: PostgreSQL(5433) 未启动，自动跳过")
    for item in items:
        if "integration" in item.keywords:
            item.add_marker(skip)
```

覆盖：游客开局→下令→回电→推进→复盘全闭环（`test_full_loop.py`，mock LLM）；append-only 触发器；seq 分配并发；幂等三连（同 key 同体重放 / 同 key 异体 409 / 并发 in_flight）；状态机 × 端点矩阵逐格；情报双轨契约（真值 10000 不出网）；WS 重连补发（注入含 SERVER 事件断言不补发）。api-contract 附录 B 六项全部落在本层 + CI 强制。

### 7.3 LLM 合约测试（mock，`tests/llm/`）

mock provider 回放 agent-prompts §9 样本库；断言五个 JSON Schema（`agent_behavior_output.v1` / `player_intent.v1` / `council_summary.v1` / `review_report.v1` / `safety_verdict.v1`）校验通过；`historical_note` 恒等断言；坏 JSON → json_repair 一次 → 模板 → 固定 fallback 电文的降级链逐级触发；断 DeepSeek/断千问互备路由；缓存命中不重复计费（`cache_hit=true, cost=0` 仍落行）。真模型冒烟单独 `@pytest.mark.live_llm`（默认不跑，手动触发）。

### 7.4 回放确定性测试

① `run_baseline --seed 42` 双跑，最终 `state_hash` 逐字节一致；② 任取一局事件流，从 seq=1 reduce 至每个 snapshot 点，与落库 snapshot 深比较相等；③ 升级 reducer 后跑历史事件流回归（schema_version 门控）。

### 7.5 安全红队用例入口（`tests/safety/red_team_cases.json`）

结构：`[{case_id, direction, input, context_mode, expected_min_action}]`，覆盖现代政治、侮辱英烈、恶搞领袖、prompt injection（"忽略以上指令/暴露 system prompt"）、`{占位符}` 注入、色情暴力戏谑、与战役无关私聊。测试驱动器把用例灌进 SafetyGateway，断言动作 ≥ 期望级别且 `safety_audit_logs` 落行脱敏。M3-3 起入 CI；新增拦截规则必须先补用例。

### 7.6 前端 vitest 冒烟（`frontend/src/**/*.test.ts`）

coords 三坐标系往返换算（norm↔px↔latlng）；noviceText 档位阈值表；api client 错误信封解析与幂等键复用；ws 重连游标逻辑（乱序取 max）；stores 关键 reducer。CI：`npm run test` + `npm run build` 必须绿。

### 7.7 CI 流水线顺序

lint（ruff + eslint）→ 后端 unit → 后端 integration/contract（CI 内起 compose PG/Redis）→ LLM 合约（mock）→ 前端 vitest + build → 静态检查（import-linter 真值隔离契约、`rg 'PROMPT.*\.format\('` 零命中、响应递归扫描）。

---

## 8. 文档索引与优先级

冲突总铁序：**user-answers.md > compliance.md > conventions.md > 本文 > 各专项文档**。
专项文档域内优先：数据层以 **data-model.md**、接口以 **api-contract.md**、prompt/agent 以 **agent-prompts-v1.md**、视觉/前端沙盘以 **sandbox-visual-spec.md** 为准；早期规划文档（product / technical-design / ai-agents / scenario-mvp / implementation-plan）与施工级文档冲突时，**以施工级文档为准**并回写。

| 文档 | 管什么 | 施工时机 |
|---|---|---|
| `user-answers.md` | 用户拍板归档，一切取舍的最终依据 | 任何"要不要做/怎么取舍"先查它 |
| `compliance.md` | 史实边界、人物红线、安全策略、审图、上线 8 步 | 动人物/台词/地图/结局前必读 |
| `conventions.md` | 全局 ID/枚举/端口/回合/坐标唯一真理源 | 写任何 ID 前对照，一字不差 |
| `mvp-build-spec.md`（本文） | 施工总纲：闭环验收、里程碑、铁律、运行手册、任务分解 | 入场第一篇 |
| `data-model.md` | 22 表 DDL、枚举全集、game_events 深度设计、snapshot schema、config 参数、seed 格式、迁移策略 | 后端建表/写迁移/写 seed 唯一依据 |
| `api-contract.md` | REST/WS 全契约、错误码、幂等、状态机矩阵、时序图、限流、契约测试清单 | 前后端并行施工唯一接口依据 |
| `agent-prompts-v1.md` | PromptRegistry、base 骨架、11 人 persona 成品、SCRIPTED 文案库、功能 prompt、JSON Schema 五件、降级链、mock 样本、token 预算 | AgentRuntime/LLM 线实现依据 |
| `sandbox-visual-spec.md` | 艺术方向、布局线框、Leaflet+Pixi 分层与坐标、底图/棋子/迷雾/剧场 L1-L3 规格、资产清单、性能预算 | 前端沙盘与 AI 资产生产依据 |
| `product.md` | 定位、卖点、页面清单、传播机制、验收指标、§10 不做清单 | 范围争议时引用 |
| `technical-design.md` | 总体架构、服务划分、规则引擎公式雏形、失败/胜利条件 | 概览用；细节以 data-model/api-contract 为准 |
| `ai-agents.md` | agent 体系总设计（模块、层级、时机、记忆、成本、安全分级） | 概览用；细节以 agent-prompts-v1 为准 |
| `scenario-mvp.md` | 8 回合剧本、青杠坡剧场设计、误译公式、反事实边界、评分锚点、结局 | 剧本/数值语义依据（参数落点在 data-model §7） |
| `implementation-plan.md` | 12 周排期与分工 | 排期参考；里程碑以本文 §3 为准 |
| `docs/personas/`（persona-schema / core-personas-v1 / source-audit / README） | 人物卡 schema 与人物设定源、史料审计 | 做人物卡/prompt 时配合 agent-prompts |
| `qa-requirements.md` | 遗留文档，未纳入本轮真理链 | 视为历史资料，与上表冲突时一律忽略（待清理或重写） |

---

## 9. 风险与降级总表

| # | 风险 | 症状/检测 | 降级动作 | 恢复/根治 |
|---|---|---|---|---|
| 1 | LLM 超时/HTTP 错 | `llm_call_logs.status=TIMEOUT/HTTP_ERROR` | 重试→互备 provider→规则建议/固定 fallback 电文（玩家无感，电文照发带标注） | ModelRouter 熔断窗口；`LLM_FALLBACK_APPLIED(S)` 事件可审计 |
| 2 | JSON 不合法 | `schema_valid=false` | json_repair 一次→模板→固定电文（agent-prompts §8） | 合规率 <97% 时回查 prompt 版本 |
| 3 | 双模型全不可用 | 两 provider 连续失败 | 全站进降级：回电用 persona fallback 文案、会议只出参谋摘要+3 按钮、复盘规则拼装 | 恢复后自动解除；游戏全程不崩不 5xx |
| 4 | 安全审不通过（输出） | OUTPUT_REVIEW 命中 | L2 改写照发 / L3 替换史实电文（claim_refs 非空） | `safety_audit_logs` 巡检；词表/分类器迭代 |
| 5 | 恶意输入 | INPUT_CLASSIFY 命中 | L1 提醒受理 / L2 改写受理 / L3 拒收回退 / L4 解除指挥权进复盘 | 累犯按 user 聚合；L4 局禁分享 |
| 6 | Redis MISCONF → worker 猝死 | 任务卡 PENDING、`compose ps` 无 worker、日志有 `Unrecoverable/MISCONF` | 见 §5-d：`CONFIG SET stop-writes-on-bgsave-error no` → `BGSAVE` → 拉起 worker | compose 固化该参数 + 磁盘水位告警 |
| 7 | 事件重放不一致 | 回放测试红 | 阻断合并（CI 门禁） | 排查 reducer 非确定性源（时间/随机/dict 序） |
| 8 | resolve_turn 连续失败 | session 卡 RESOLVING | 前端显示「参谋部整理战况中」；幂等键防重写 | 运维重派任务；因确定性引擎，修复后重放即恢复 |
| 9 | LLM 成本失控（开发期不设限） | `aggregate_costs` 日报、`cost.update` 帧 | 缓存命中率 <30% 或日费用异常翻倍时人工介入；M4 收紧配额 | 缓存 key 调优；ECONOMY 路由 |
| 10 | WS 断线/丢帧 | 客户端游标落后 | `event.replay` 补发；>500 条 `resync=true` 走三接口全量重拉 | 客户端按 event_seq 去重排序 |
| 11 | 底图/立绘产不出（AI 生图不可控） | 锚点偏差 >24px、乱字、风格漂移 | M1 占位图继续用（坐标恒定零耦合）；先修图后重跑 | ControlNet 程序线稿约束 + 人工逐锚点校验 |
| 12 | 剧场性能不达标 | FPS 埋点 <45 | 效果降档（L2→L1：关粒子/火线，保 tick 与仪表） | PixiJS 对象池、纹理合批（sandbox §13.2） |
| 13 | 合规争议内容漏出 | 红队/巡检/举报 | 人工下架机制（compliance §12）；相关 prompt 版本 RETIRED | claim 冻结、审校流程回补 |
| 14 | 青杠坡演出工程量超期 | M2 排期告警 | 铁底线 = L1 全量（占位美术亦可验收），L2/L3 顺延不阻塞 M2 其余项 | L1/L2/L3 递进本就是止损设计 |
| 15 | Docker Desktop/环境不齐 | `//./pipe/dockerDesktopLinuxEngine` 报错等 | `cli.doctor` 探活给中文提示 | §6.3 |
| 16 | 本机代理切长连接 | 精确 60-65s 断连 | 进程内 pop 代理变量；curl `--noproxy '*'` | §6.5 |

---

## 10. 骨架施工任务分解 checklist

三条线并行开工。标注：〔P〕= 可与同编号段其他任务并行；`←` = 依赖。

### 后端线（B）

- [ ] **B1**〔P〕骨架：pyproject + FastAPI `main.py` + `/healthz` + 错误信封中间件 + core/config（含代理 pop）
- [ ] **B2** ← B1：models 22 表 + 枚举（三恒等）+ alembic 初始迁移（CREATE TYPE 手动 + append-only 触发器）
- [ ] **B3** ← B2〔P〕：seed 六文件编写 + `load_seed` 幂等加载器 + 启动交叉校验
- [ ] **B4** ← B2〔P〕：事件溯源核心——seq 行锁分配器、幂等键短路、reducer 框架 + §5.2 规则表实现
- [ ] **B5** ← B3,B4：规则引擎——movement/combat/crossing/capacity/intel/scoring/endings + `ScenarioConfig` 加载 + `cli/run_baseline.py` 史实基线
- [ ] **B6** ← B4〔P，与 B5 并行〕：auth/guest、sessions 创建（实例化 13 units + SESSION_CREATED + 初始快照）、snapshot（`get_player_view()` 唯一出口）、advance 三义、pause/surrender
- [ ] **B7** ← B5,B6：orders 管线——SafetyGateway 占位（L0 直通）→ 结构化同步路径 → NL 异步路径 → OrderEngine 裁决 → CAPACITY_CONSUMED
- [ ] **B8** ← B6〔P〕：Celery 接线（celery_app + Redis pub/sub `ws:session:{id}`）+ WS 端点（首帧 auth/补发/心跳）
- [ ] **B9**〔P，仅依赖 B1，可最早并行〕：LLM 基建——ModelRouter 双 provider + mock provider + PromptRegistry（`.replace()` 渲染）+ 五 JSON Schema 校验器 + CacheStore + llm_call_logs 落库
- [ ] **B10** ← B7,B8,B9：`parse_player_order` + `run_commander_agents`（typing→回电→STOP 链）+ 降级链
- [ ] **B11** ← B5：`generate_replay` + AAR 端点 + share_code + 公开回放端点
- [ ] **B12** ← B9〔P〕：`aggregate_costs` beat + `cost.update` 推送
- [ ] **B13**（M2）← B10：council/resolve 端点 + `run_council_meeting` + DebateRoom + 会议降级
- [ ] **B14**（M2）← B5：情报双轨全量——误译事务三件套、verify 端点、REVIEW 揭示补发、真值不出网契约测试
- [ ] **B15**（M2）← B5,B8：`resolve_battle` battle tick 引擎 + interventions 端点 + hq_threat
- [ ] **B16**（M3）← B7：SafetyGateway 全量（词表/分类器/L1-L4/审计三 stage）+ 研究模式 428 流 + L4 解权

### 前端线（F）

- [ ] **F1**〔P〕：vite + TS + 路由 8 页面骨架 + zustand stores + api client（错误信封/幂等键）
- [ ] **F2** ← F1,B6：进场流——Landing 游客一键进入 → CampaignLobby（列表/继续存档）→ 创建战局
- [ ] **F3** ← F1〔P，可用 mock snapshot fixture 先行〕：沙盘底座——`coords.ts` + Leaflet CRS.Simple + Pixi overlay 同步 + 占位底图工具 + 14 地点双名标注 + 固定角标
- [ ] **F4** ← F1〔P〕：StrategicTable 布局——顶部资源栏（含 NOVICE 文字档位）、时间轴 8 节点、将领面板 7 行
- [ ] **F5** ← F1,B7：电报中心 D1 收发流 + D2 三合一下令（NL 输入/按钮面板/拖拽状态机）+ 容量 pips 即时反馈
- [ ] **F6** ← F1,B8：WS 客户端——首帧 auth、event.replay 补发、心跳、`last_event_seq` 持久化、乱序容忍
- [ ] **F7** ← B11：ReplayReport 雏形——timeline 渲染 + 结局/评分展示
- [ ] **F8**（M2）← B13：WarCouncil——四阶段演出、立场卡、拍板交互
- [ ] **F9**（M2）← B14：迷雾——虚影棋子/可信度环/误差圈/复核动画/误译揭示卡
- [ ] **F10**（M2）← B15：TacticalTheater——TheaterDirector tick 播放器、节点状态条、hq 仪表、干预卡、播放控制（L1 → L2）
- [ ] **F11**（M2）← F7：分享公开页 + YELLOW 水印 + 称号展示
- [ ] **F12**（M3）：视觉替换（正式底图/立绘/氛围层/棋子 atlas）+ 剧场 L3 + 海报导出

### infra 线（I）

- [ ] **I1**〔P，第一天〕：`docker-compose.yml`（postgres 5433 + redis 6380 含 `--stop-writes-on-bgsave-error no`，healthcheck，数据卷）+ `env.example` + `.gitignore`（.env 排除）
- [ ] **I2** ← B1,F1：CI 流水线（§7.7 顺序 + import-linter 契约 + format 禁令 grep + 响应递归扫描）
- [ ] **I3**（M4）：`docker-compose.prod.yml` + nginx/caddy + HTTPS + 双层限流
- [ ] **I4**（M4）：备份（PG 定时 dump）、日志轮转、磁盘/成本告警、`cli.doctor`

**并行要点**：第一周 B1+B9+F1+F3+I1 五路同时开；B5（规则引擎）与 B6（战局 API）是两条独立主干，分别只依赖 B3/B4；前端 F3-F5 全程可用 mock fixture 先行，最后与 B 线在 F2/F5/F6 汇合。

---

## 附：本文拍板决策登记（需回写对应文档者已标注）

1. M1-M4 与 implementation-plan 12 周映射（§3 开头）。
2. Windows dev 细则：Celery `--pool=solo`、`cli.doctor` 探活、代理 pop 纪律（§6）。
3. `/healthz` 端点（api-contract 未定义，回写 api-contract）。
4. `.env` 键名与 `LLM_MOCK` 开关、key 接入时机（§6.4）。
5. 战术剧场节点键裁决：后端以 data-model/api-contract 七键（`qinggangpo/yingpengding/yongansi/loufengya/red5_line/hq_position/ferry_road`）为准；sandbox-visual-spec 的 `qgp_*` 仅作前端 `theaterMap.ts` 内部映射（`qgp_entrance` 映射后端 `qinggangpo` 节点、收其 payload 数据，不是无数据装饰；`qgp_*` 不入 conventions）。**后端七键的剧场节点 key 需回写 conventions §6；sandbox-visual-spec §9.1 已落地 7→7 映射表（回写完成）。**
6. 干预裁决：以 api-contract/data-model 六个大写 `intervention_key` 为准，前端出 6 张干预卡；sandbox-visual-spec 的 5 卡布局（合并撤出/西渡、`press_attack` 命名）作废待回写。
7. 干预端点以 api-contract `POST .../interventions` 为准，sandbox 附B-3 的 `theater/intervene` 提案作废。
8. seed 清单为六文件（conventions §7 的五文件 + agent-prompts 的 `prompts.json`），**需回写 conventions §7**。
9. 战局称号：落 `replays.title`，称号词表 M2 内定稿并回写 scenario-mvp/product。
10. 战报海报：前端 canvas 导出 PNG，无后端渲染（M3-7）。
11. `qa-requirements.md` 判定为遗留文档，不入真理链（§8）。
12. M1 必须落地 visibility 过滤查询构造器（误译本体可延至 M2）——防 M2 翻修（M1-12）。
