# 四渡赤水：统帅席

大众 PC 网页 2.5D 军事沙盘游戏。第一版为"一渡赤水"垂直切片（1935-01-24 至 01-29，8 个战略回合）：
玩家坐在中央红军统帅席，只看情报推测、不看真实敌情，通过自然语言电报 / 按钮 / 地图拖拽指挥；
AI 将领会回电、建议、争论、抗命、拆任务；规则引擎是唯一裁判，LLM 只输出 JSON 意图。

## 文档索引（施工唯一依据，冲突时按此优先级）

`docs/user-answers.md` > `docs/compliance.md` > `docs/conventions.md` > `docs/mvp-build-spec.md` > 各专项文档
（`data-model.md` / `api-contract.md` / `agent-prompts-v1.md` / `sandbox-visual-spec.md`）

## 本机运行（混合模式，推荐）

```bash
# 1. 起依赖（需 Docker Desktop 已启动）
docker compose -f infra/docker-compose.yml up -d

# 2. 后端（venv 在 backend/.venv）
cd backend
.venv/Scripts/python -m alembic upgrade head
.venv/Scripts/python scripts/load_seeds.py
.venv/Scripts/python -m uvicorn app.main:app --reload --port 8000

# 3. 前端
cd frontend
npm run dev            # http://localhost:5173，/api 已代理到 8000
```

环境变量：复制 `infra/env.example` 为项目根 `.env`。`LLM_MODE=mock` 时无需任何 API key。

## 测试

```bash
cd backend
.venv/Scripts/python -m pytest             # 无 DB 单元层（sqlite/纯函数）
# 集成层需要 PG（先 docker compose up）：
.venv/Scripts/python -m pytest -m integration
cd ../frontend && npm run build            # tsc + vite build
```

## 工程铁律（详见 docs/mvp-build-spec.md）

规则引擎唯一裁判；LLM 只出 JSON 意图；PG 枚举全大写；prompt 渲染只用 `.replace()`；
领袖公开版无实时 LLM 代码路径；所有 AI 台词带"剧情化回电，非史实原话"；
事件流 append-only 且可重放出同一 snapshot；真实敌情结构性不出网。

## 关于本仓

个人原创项目，作者王露苑；涉及的第三方云服务 API（DeepSeek / 通义千问等 LLM 端点）全部为可选配置，`LLM_MODE=mock` 下无需任何 API key 即可完整运行。
