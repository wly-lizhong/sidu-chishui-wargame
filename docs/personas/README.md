# 人物智能体设定包

本目录用于沉淀《四渡赤水：统帅席》的历史人物 AI 设定。目标不是写“像不像”的泛泛标签，而是让每个将领在同一战局下做出有差异、有史实约束、有行为逻辑的判断。

## 文件

- `source-audit.md`：社区 skill / RunningHub / 史实资料源审计。
- `persona-schema.md`：人物卡字段、prompt 结构、JSON 输出规范。
- `core-personas-v1.md`：一渡赤水 MVP 核心人物角色卡。

## 使用方式

Claude/Codex 施工时，先读 `source-audit.md` 和 `persona-schema.md`，再把 `core-personas-v1.md` 拆成数据库 seed、prompt 模板和自动测试样例。

所有“剧情化回电”都是游戏化写作，不得标成史实原话。
