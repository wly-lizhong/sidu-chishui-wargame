# 2.5D 沙盘视觉与交互规格（sandbox-visual-spec v1）

> 本文档是《四渡赤水：统帅席》前端沙盘施工与 AI 资产生产的唯一视觉依据。
> 所有 location_id / unit_id / commander_id / node_key / 枚举值与 `conventions.md` 一字不差；
> 合规红线以 `compliance.md` 为准（尤其 §3 人物呈现、§8 伤亡呈现、§10 地图审图）。
> 阅读顺序建议：§1 艺术方向 → §3 技术分层 → §5 坐标换算 → 其余按施工模块查阅。
> 文中所有 AI 台词示例均为**剧情化回电，非史实原话**，仅作 UI 文案格式示范。

---

## 0. 版本与关联文档

| 项 | 值 |
|---|---|
| 版本 | v1（对应 MVP：一渡赤水垂直切片，回合 1-8） |
| 分辨率基准 | 1920×1080；最低支持 1440×900 |
| 帧率目标 | 战略沙盘 60 FPS，战术剧场 ≥45 FPS（见 §13） |
| 上游文档 | conventions.md（ID/坐标/枚举）、scenario-mvp.md（剧本）、compliance.md（红线）、technical-design.md（WS/资源模型）、product.md（页面清单） |
| 下游产物 | frontend/src/game/*（Leaflet+Pixi 层）、frontend/src/pages/*、AI 资产生产工单 |

---

## 1. 艺术方向：庄重写实·电影级军事作战桌

### 1.1 一句话定调

玩家打开页面的第一眼，看到的不是"网页游戏 UI"，而是**1935 年冬夜黔北某处指挥部里的一张木质作战桌**：桌面摊着一幅手工沙盘，油灯从左上方打来暖光，桌边压着电报纸、红蓝铅笔和放大镜。所有 UI 面板都"长在桌面上"（纸张、木牌、铜件质感），而不是浮在屏幕上。

### 1.2 氛围关键词清单（AI 生图 prompt 方向，中英对照可直接投喂）

**环境与光**：
- 1935 冬季黔北山地 / 1935 winter, northern Guizhou mountains, cold misty valleys
- 油灯、马灯暖光，左上 45° 主光源 / oil lamp & storm lantern warm glow, key light from upper-left
- 指挥部夜色、窗外冷蓝与桌面暖黄对比 / cold blue night outside vs warm amber lamplight on table
- 薄雾、山谷晨雾、细雨后的湿冷 / thin fog, valley morning mist, damp cold after drizzle
- 硝烟远景、灰白烟柱（克制，不见人体）/ distant gun smoke columns, restrained

**桌面道具层**：
- 深色木质作战桌、磨损木纹、桐油光泽 / worn dark wooden war table, tung-oil sheen
- 手工等高线沙盘、纸浆/黏土混合质感 / handcrafted contour sand table, paper-craft & clay texture
- 电报纸、牛皮纸、蜡封电文、油墨手写体 / telegram paper, kraft paper, wax-sealed dispatch, ink handwriting
- 红蓝铅笔标线、图钉、放大镜、黄铜圆规 / red & blue pencil arrows, pins, magnifier, brass divider
- 军用马灯、搪瓷缸、斗笠蓑衣挂在墙角（背景虚化）/ army lantern, enamel mug, bamboo hat blurred in background

**地形语言**：
- 赤水河深切河谷、层叠山地褶皱 / deep-cut Chishui river valley, layered mountain folds
- 冬季枯黄植被、灰绿与赭石色调 / withered winter vegetation, grey-green & ochre palette
- 石板小镇、吊脚楼剪影（丙安/土城风格化）/ stone-paved town, stilted-house silhouettes, stylized

**镜头语言**：
- cinematic lighting, volumetric light, shallow depth of field on table edges
- muted desaturated palette, film grain subtle, 1930s war-room documentary mood

### 1.3 全局色板（UI 与资产统一取色，代码用 token 名）

| token | HEX | 用途 |
|---|---|---|
| `--wood-dark` | #2B2118 | 桌面木纹暗部、页面最底色 |
| `--wood-mid` | #6B4F2E | 桌沿、面板木质边框 |
| `--paper-kraft` | #D8C49A | 牛皮纸面板底 |
| `--paper-telegram` | #EFE6CE | 电报纸、卡片底 |
| `--ink` | #1B1B1B | 正文墨色 |
| `--lamp-amber` | #E8A13C | 灯光光晕、高亮、当前回合 |
| `--terrain-base` | #A89B7C | 沙盘地表基色 |
| `--river-teal` | #5E7F86 | 赤水河水面（带赭调高光 #8A7F66） |
| `--red-army` | #C8402F | RED 阵营主色 |
| `--red-army-dark` | #7A241A | RED 描边/按压态 |
| `--chuan-blue` | #4A6B8A | CHUAN 阵营主色（青灰蓝） |
| `--qian-ochre` | #9C8437 | QIAN 阵营主色（土黄） |
| `--central-navy` | #37456F | CENTRAL 阵营主色（藏青，仅场外压力条用） |
| `--warn` | #C9A227 | 警示琥珀（弹药紧张/情报存疑） |
| `--danger` | #A5302A | 危急（hq_threat ≥80、失败态） |
| `--calm-grey` | #8A8F98 | 低可信度、禁用态 |

字体（全部 OFL 开源，随包分发）：
- 标题/章节名：**思源宋体 Noto Serif SC** Bold
- UI 正文/数值：**思源黑体 Noto Sans SC** Regular/Medium
- 电报正文/将领回电：**霞鹜文楷 LXGW WenKai**（手写感，区分"人写的字"与"系统的字"）
- 数字等宽场景（tick、坐标调试）：Noto Sans Mono

### 1.4 禁止清单（资产验收一票否决）

1. **不复制电影《四渡》任何素材**：不用剧照、不临摹其海报构图、不还原其服化道细节、不模仿其片名书法体。电影只作"氛围目标"参考（user-answers R1#31、R2#22），生产环节禁止将电影画面作为 img2img / ControlNet 输入。
2. **不用真实照片版权资产**：不使用未授权历史照片、纪念馆展板扫描、卫星影像、电影地图（compliance §10）。真实地形只允许以 DEM/等高线数据为参考做风格化重绘。
3. **不做 Q 版 / 鬼畜 / 表情包 / 恶搞皮肤**（compliance §3）。
4. **人物不丑化、不夸张表情**；领袖级形象只用于庄重场景（旁白卡、档案），禁止用于战败嘲讽、加载小动画等轻佻位置。
5. **伤亡呈现克制**（compliance §8）：全游戏不出现尸体、血泊、断肢、惨叫音效；命中反馈用白/琥珀短闪、烟尘、战力条下降表达；文案用"约数+区间"（如"伤亡约千余人，口径存差异"）。
6. **无现代穿帮**：塑料、现代字体印刷品、LED、迷彩、现代军械外形一律不得出现在场景资产中。
7. **地图无敏感要素**：不出现全国国界、省界政区色块、现代交通网、军事设施符号；固定角标"历史战役艺术化沙盘，非测绘导航地图"永不可关闭。
8. **AI 生图统一负面词基线**（所有生产工单默认附加）：
   `text, letters, watermark, logo, national borders, modern objects, plastic, cars, satellite photo, photo-realistic real person, blood, gore, corpse, dismemberment, cartoon, chibi, anime, meme, exaggerated expression`

---

## 2. StrategicTable 主页面布局

### 2.1 1920×1080 基准线框

```text
1920 × 1080（尺寸单位 px；比例 = 占轴百分比）
┌──────────────────────────────────────────────────────────────────────────────────┐
│ A. TopResourceBar [1920×64 | 高 5.9%]                                            │
│  兵力|弹药|粮食|疲劳|士气|伤员|机要科|渡船 ‖ 回合3·1935-01-26 ‖ 模式徽章|音量|设置   │
├──────────────┬────────────────────────────────────────────────┬──────────────────┤
│ B. 将领面板   │ C. 沙盘视口 SandboxViewport [1224×920]          │ D. 电报中心       │
│ [300×920]    │ ┌────────────────────────────────────────────┐ │ [396×920]        │
│ 宽 15.6%     │ │ C1 作战桌外框氛围层：视口四周 16~24px        │ │ 宽 20.6%         │
│              │ │    木质内衬 + 铜角件 + 内阴影（DOM/CSS）     │ │ ┌──────────────┐ │
│ ┌──────────┐ │ │ ┌────────────────────────────────────────┐ │ │ │ D1 收发流     │ │
│ │头像64 名字│ │ │ │ C2 Leaflet 底图层（CRS.Simple, 4096²）  │ │ │ │ [396×600]    │ │
│ │职务·位置  │ │ │ │ C3 PixiJS overlay（棋子/标线/虚影/演出）│ │ │ │ tabs:收|发|全 │ │
│ │状态chips  │ │ │ │ C4 DOM 悬浮件（选中HUD/路名牌/罗盘）    │ │ │ └──────────────┘ │
│ │主动建议 ● │ │ │ └────────────────────────────────────────┘ │ │ ┌──────────────┐ │
│ └──────────┘ │ │  右下固定 DOM 角标（永不遮挡、永不关闭）：   │ │ │ D2 三合一     │ │
│  ×7 行       │ │  "历史战役艺术化沙盘，非测绘导航地图"        │ │ │ 下令入口      │ │
│  每行 300×108│ │  左下：示意比例尺"约十里(示意)" + 指北针     │ │ │ [396×320]    │ │
│              │ └────────────────────────────────────────────┘ │ └──────────────┘ │
├──────────────┴────────────────────────────────────────────────┴──────────────────┤
│ E. 时间轴与回合控制 [1920×96 | 高 8.9%]                                            │
│  ①占土城…⑧一渡赤水 8 节点轴 ‖ [推进回合] ‖ 演出速度 0.5/1/2/4× ‖ 暂停 ‖ 战局状态徽章 │
└──────────────────────────────────────────────────────────────────────────────────┘
```

尺寸推导：中央视口宽 = 1920 − 300(B) − 396(D) = **1224**；高 = 1080 − 64(A) − 96(E) = **920**。

### 2.2 A 区：顶部资源栏（8 项）

数据源 = technical-design §10 资源模型。**`intelConfidence` 不进顶栏**（它是"每份情报各自的属性"，在情报卡上展示，见 §7）。

| 顺序 | 资源 | 字段 | STANDARD 模式显示 | 图标意象 |
|---|---|---|---|---|
| 1 | 兵力 | `troopCurrent` | "约 3.0 万"（约数，user-answers R1#24） | 队列小旗 |
| 2 | 弹药 | `ammo` (0-100) | 数值条 | 弹匣木箱 |
| 3 | 粮食 | `food` (0-100) | 数值条 | 米袋 |
| 4 | 疲劳 | `fatigue` (0-100，越高越差) | 数值条（反色） | 草鞋 |
| 5 | 士气 | `morale` (0-100) | 数值条 | 军号 |
| 6 | 伤员 | `wounded` | "伤员约 xx"（约数） | 担架 |
| 7 | 机要科容量 | `capacity` | 圆点 pips ●●●●●●○○○○（10 格，见 §8.4） | 电键 |
| 8 | 渡船/架桥 | `bridgeAsset` | "渡船 x / 桥材 y" | 渡船 |

每项 hover 出牛皮纸 tooltip：数值 + 一句影响说明（如"疲劳过高将拖慢行军并加剧伤亡"）。资源变化时数字滚动 + 变化量浮字（+/-，`--lamp-amber` 增 / `--danger` 减），并在 D1 流里落一条 `RESOURCE_CHANGED` 事件卡。

**新手模式（NOVICE）数值→文字映射规则**（前端唯一映射表，写死在 `frontend/src/game/noviceText.ts`；阈值为 UI 默认值，规则引擎数值调参不影响此表结构）：

| 资源 | 档位阈值 | 文案 |
|---|---|---|
| 兵力（现/满编比） | ≥85% / 60-85% / 35-60% / <35% | 兵力充足 / **兵力尚可** / 兵力吃紧 / 伤亡惨重 |
| 弹药 | ≥70 / 40-70 / 15-40 / <15 | 弹药充足 / 弹药尚可 / **弹药紧张** / 弹药将尽 |
| 粮食 | ≥70 / 40-70 / 15-40 / <15 | 粮秣充足 / 粮秣尚可 / 粮秣趋紧 / 粮秣告急 |
| 疲劳 | <30 / 30-60 / 60-80 / ≥80 | 体力充沛 / 略有疲态 / 疲劳明显 / **疲劳严重** |
| 士气 | ≥75 / 50-75 / 25-50 / <25 | **士气高昂** / 士气稳定 / 士气低落 / 士气濒溃 |
| 伤员（伤员/兵力比） | <10% / 10-25% / ≥25% | 伤员少量 / 伤员渐增 / 伤员压力沉重 |
| 机要科 | 余≥6 / 3-5 / 1-2 / 0 | 通信从容 / 通信趋紧 / 通信拥堵 / 机要科超载 |
| 渡船 | ≥所需 / 不足 / 0 | 渡具可用 / 渡具不足 / 无渡具 |

- 士气 `<25` 阈值与 technical-design §12 失败条件（士气连续 2 回合低于 25）对齐。
- NOVICE 下顶栏只显示文字档位（无数字无进度条）；文字颜色 = 档位映射（好→`--ink`，中→`--warn`，差→`--danger`）。
- NOVICE 额外在 D2 上方常驻"参谋建议"条：系统给出 3 个推荐方案 chips（user-answers R2#10），点击即预填对应命令。

### 2.3 B 区：将领面板（左侧 300px）

只列**可收玩家电令的红军将领**，7 行（每行 300×108）：
`zhu_de`、`liu_bocheng`、`peng_dehuai`、`lin_biao`、`dong_zhentang`、`luo_binghui`、`chen_geng`。

> `mao_zedong` / `zhou_enlai` **不出现在此面板**。公开模式下二人无实时 LLM（conventions §8.2），其内容以"军委旁白卡"形式出现在 D1 电报流与 WarCouncil 中（SCRIPTED_PUBLIC 预写文案），无输入框、无对话入口——代码层不可达，不是 UI 隐藏。

单行结构（木牌+纸条质感）：
```text
┌────────────────────────────────────┐
│ [头像64×64] 彭德怀        红三军团  │ ← 姓名(思源宋体) + 所率 unit
│  军团长 · 青杠坡          [典型中] │ ← 职务·当前位置(location 双名 tooltip)
│  态势: 攻坚  士气: 稳定  ● 2       │ ← 状态chips + 主动建议红点(未读数)
└────────────────────────────────────┘
```
- 主动建议红点：将领 `COMMANDER_ADVICE`/`COMMANDER_OBJECTION` 未读数（`--danger` 圆点 + 数字）。点击行 → 展开该将领抽屉（该人往来电报过滤视图 + 快捷"去电"按钮）。
- `commander.typing` WS 消息 → 行内出现"正在拟电…"电键闪烁动画。
- M1 占位头像：深色剪影 + 名牌（见 §11.4）。

### 2.4 C 区：沙盘视口

- C1 氛围层：视口不是"贴到边"的地图，四周留 16-24px 木质内衬 + 内阴影，营造"沙盘嵌在桌面凹槽里"。页面全局背景（A/B/D/E 后面）就是作战桌木纹 + 左上灯光渐变 + 角落道具静态图（被面板半遮挡，只露边角——道具永远不抢操作区）。
- 时间氛围：按回合日期做全局色调层（Pixi 全屏 tint quad）：白天中性、黄昏 #C77B3B 10%、夜间 #1F2A3E 25% multiply + UI 灯光更暖。回合 8 拂晓渡河用"夜转晨"渐变演出。
- 右下角标（DOM，`position:absolute`，opacity 0.85，字号 12px，永不关闭）：**历史战役艺术化沙盘，非测绘导航地图**。
- 左下：风格化指北针（仅装饰）+ 示意比例尺（文案"约十里（示意）"，避免测绘暗示）。

### 2.5 E 区：时间轴与回合控制

- 8 节点轴，节点名与日期直接取 conventions §5（`occupy_tucheng` 占土城 01-24 … `cross_chishui` 一渡赤水 01-29）。
- 当前节点：灯光琥珀高亮 + 放大 1.2×；已过节点：墨色实心；未来节点：灰色空心 + 不剧透文案（未来节点只显示日期，不显示名称，避免剧透"青杠坡设伏"——**HISTORICAL 模式例外**，全部显示并可点开史实卡）。
- [推进回合] 主按钮（红漆木章造型，按下有盖章音/动效）；按钮文案随 `session_status` 变化：ORDERING→"下达完毕，推进"；AI_CONSULTING→"将领拟电中…"（禁用+菊花）；BATTLE_THEATER→"进入战术剧场"。
- 演出速度组：0.5× / 1× / 2× / 4× + 暂停 + 跳过演出（跳过需二次确认；速度设置持久化到 Settings）。

### 2.6 1440×900 适配策略

断点：`≥1680px` 全尺寸；`1280-1679px` 紧凑档；`<1280` 或高度 `<800` 显示"建议窗口不小于 1440×900"顶部条幅（不阻断，允许页面纵向滚动兜底）。

紧凑档（1440×900 实测值）：
| 区 | 1920 基准 | 1440 紧凑档 | 手段 |
|---|---|---|---|
| A 顶栏 | 64 | 56 | 图标 20→18，文字 14→13 |
| B 将领面板 | 300 | **72（头像轨道）** | 收成头像列，hover/点击弹出 288px 浮层抽屉 |
| D 电报中心 | 396 | 340 | 卡片内边距收紧 |
| E 时间轴 | 96 | 72 | 节点名收成序号+缩写，hover 出全名 |
| C 视口 | 1224×920 | **1028×772** | 自适应剩余空间 |

字号体系用 `rem` + `clamp()`；棋子/军标在 Pixi 内按视口 DPR 与缩放独立渲染，不随 DOM 断点变化。

---

## 3. 技术分层：Leaflet + PixiJS + DOM

### 3.1 分层栈（自底向上）

```text
z-index 0   body 背景：作战桌木纹 + 灯光渐变 + 道具静态图（CSS）
z-index 10  #sandbox  Leaflet 容器（CRS.Simple）
             ├─ overlayPane: L.imageOverlay(战略底图 4096×4096)
             └─ (Leaflet 自身矢量层不用，全部交给 Pixi)
z-index 20  #pixi-canvas  PixiJS <canvas>，绝对定位覆盖 #sandbox，
             pointer-events: none（事件路由见 §3.4）
             stage 子层顺序：terrainDecor < fogHatch < routeLines
                            < enemyGhosts < units < labels < effects
z-index 30  DOM 悬浮件：选中单位 HUD、右键菜单、命令确认卡（锚定 latLng
             经 latLngToContainerPoint 定位）
z-index 40  固定 DOM：角标、比例尺、指北针、演出字幕条
```

### 3.2 三套坐标系与换算公式（全项目唯一权威）

| 坐标系 | 定义 | 用途 |
|---|---|---|
| 归一化坐标 `norm` | 1000×1000，x 向东，y 向南，原点西北角（conventions §2） | 后端存储、seed 数据、API 传输 **唯一格式** |
| 底图像素 `px` | 4096×4096，与 norm 同向同原点 | Pixi stage 内部唯一坐标系；所有 sprite.position 用它 |
| Leaflet `latlng` | CRS.Simple，`unproject(px, NATIVE_ZOOM)` 所得 | 仅 Leaflet 视图控制（fitBounds/flyTo/事件） |

常量与换算（`frontend/src/game/coords.ts`）：

```ts
export const IMG_SIZE = 4096;          // 战略底图边长 px
export const NORM_MAX = 1000;          // conventions 归一化坐标满量程
export const NATIVE_ZOOM = 2;          // 底图在 Leaflet zoom=2 时 1:1 像素
export const PX_PER_NORM = IMG_SIZE / NORM_MAX;   // = 4.096
export const KM_PER_NORM = 0.1;        // 艺术化标定：1 norm ≈ 0.1km，全图≈100km见方
export const PX_PER_KM = PX_PER_NORM / KM_PER_NORM; // = 40.96 px/km

export interface NormPt { x: number; y: number }

export const normToPx = (p: NormPt) =>
  ({ x: p.x * PX_PER_NORM, y: p.y * PX_PER_NORM });

export const pxToNorm = (p: { x: number; y: number }): NormPt =>
  ({ x: p.x / PX_PER_NORM, y: p.y / PX_PER_NORM });

// latlng 只经 map.unproject / map.project 产生，禁止手写 lat=-y 之类的展开式
export const pxToLatLng = (map: L.Map, p: { x: number; y: number }) =>
  map.unproject([p.x, p.y], NATIVE_ZOOM);

export const latLngToPx = (map: L.Map, ll: L.LatLng) => {
  const pt = map.project(ll, NATIVE_ZOOM);
  return { x: pt.x, y: pt.y };
};

export const normToLatLng = (map: L.Map, p: NormPt) => pxToLatLng(map, normToPx(p));
```

Leaflet 初始化：

```ts
const map = L.map('sandbox', {
  crs: L.CRS.Simple,
  zoomSnap: 0.25,
  zoomControl: false,          // 自绘缩放钮（木质+铜件风格）
  attributionControl: false,
});
const sw = map.unproject([0, IMG_SIZE], NATIVE_ZOOM);
const ne = map.unproject([IMG_SIZE, 0], NATIVE_ZOOM);
const bounds = new L.LatLngBounds(sw, ne);
L.imageOverlay(strategicMapUrl, bounds).addTo(map);
map.setMaxBounds(bounds.pad(0.05));
map.setMinZoom(map.getBoundsZoom(bounds));  // 动态：视口恰好装下全图
map.setMaxZoom(3);                           // 原生像素 2× 放大上限
map.fitBounds(bounds);
// 开场运镜：flyTo 土城—青杠坡簇
map.flyTo(normToLatLng(map, { x: 430, y: 680 }), 1.5, { duration: 1.6 });
```

**zoom 层级建议**：minZoom = 全图适配值（1224 视口约 0.25，1028 视口约 0）；默认视野 1.25-1.5（半图，看清土城战区）；maxZoom 3（底图 2× 放大，超过会糊，禁止再高）。`zoomSnap 0.25`，滚轮 `wheelPxPerZoomLevel: 120`。

### 3.3 Pixi overlay 同步方案

所有 Pixi 对象一律以**底图像素坐标**摆放，整个 stage 做一次仿射变换跟随地图：

```ts
// frontend/src/game/SandboxOverlay.ts
function syncStage(map: L.Map, stage: PIXI.Container) {
  const scale = map.getZoomScale(map.getZoom(), NATIVE_ZOOM); // 2^(zoom-2)
  const origin = map.latLngToContainerPoint(map.unproject([0, 0], NATIVE_ZOOM));
  stage.position.set(origin.x, origin.y);
  stage.scale.set(scale);
}
map.on('move zoom viewreset resize', () => syncStage(map, app.stage));
// Leaflet 动画缩放期间 'zoom' 每帧触发，无需额外 zoomanim 处理；
// 若观察到拖影，改为在 app.ticker 里每帧调用 syncStage（幂等，开销可忽略）。
```

- 需要**不随缩放变大小**的元素（地名标签、可信度环、选中框）：放同一 stage，但每帧 `obj.scale.set(1 / stage.scale.x)` 反向补偿（封装 `ScreenSpaceGroup` 容器统一处理）。
- 棋子采用**半补偿**：`pieceScale = clamp(1/stageScale, 0.75, 1.5) * stageScale⁰`——即缩小地图时棋子最多缩到 0.75×，放大时最多 1.5×，保证远观不糊成点、近看不遮地形。

### 3.4 事件路由（Pixi 与 Leaflet 抢事件）

canvas 保持 `pointer-events:none`，在 Leaflet 容器上统一监听 pointerdown/move/up：

1. 将 containerPoint 换算为 stage 坐标，调 `app.renderer.events.rootBoundary.hitTest(x, y)` 命中检测；
2. 命中棋子/卡片 → `stopPropagation`，进入选中/拖拽状态机（§8.1），并调 `map.dragging.disable()` 直至 pointerup；
3. 未命中 → 放行给 Leaflet（平移/缩放）。
4. hover 节流 60ms 做 hitTest 更新指针样式与 tooltip。

### 3.5 战术剧场复用

TacticalTheater 复用同一套 `coords.ts`，参数化：`IMG_SIZE_TAC = 2048×1536`、`NATIVE_ZOOM_TAC = 1`、独立 Leaflet 实例（禁用用户平移缩放，摄像机完全交给演出系统，见 §9）。

---

## 4. 战略底图规格

### 4.1 尺寸与切片决策

| 项 | 决策 |
|---|---|
| 成图尺寸 | **4096×4096**（正式版与 M1 同尺寸，方便坐标恒定） |
| 生产尺寸 | AI 出图 + 修图在 8192×8192 完成，交付时降采样到 4096（抗锯齿更好） |
| 切瓦片 | **MVP 不切**。4096 JPEG（质量 82）约 2.5-4MB、解码内存约 67MB，PC 端单 imageOverlay 可承受。若未来升级 8192 上线，必须改 gdal2tiles 256px 瓦片（8192 解码 268MB 不可接受），届时 `NATIVE_ZOOM` 相应 +1 |
| 格式 | 首选 JPEG q82 + 1024×1024 低清 WebP 先行占位（blur-up，见 §13.3） |
| 文字 | **底图零文字**。所有地名、番号一律 overlay 渲染（AI 生图必出乱字；且双名制/多模式切换需要动态标签） |

### 4.2 生图 prompt 方向要点

正向要点（配合 §1.2 关键词）：
- `top-down view of a handcrafted military sand table, 1930s Guizhou China mountainous terrain, deep winding river valley, layered contour-like mountain folds, winter muted palette (ochre, grey-green, dun), paper-craft and clay diorama texture, warm lamp light from upper-left casting soft shadows, stylized miniature stone towns, no text`
- 关键控制：**用程序生成的控制线稿做 ControlNet 输入**——由 §5 锚点表 + §4.4 河道 polyline 自动渲染一张 SVG 线稿（河道粗线、山脊示意短线、城镇圆点、道路细虚线），保证 AI 出图的河流走向、城镇相对位置与 conventions §2 完全一致。生成后人工在 PS 按锚点逐点校验（偏差 >24px 即修图或重跑）。

负面词：§1.4 基线 + `national border lines, province boundaries, modern highway, grid lines, compass rose text, map legend, snow-capped peaks（黔北冬季无常年积雪）, tropical vegetation`。

### 4.3 地形要素规范

| 要素 | 画法 |
|---|---|
| 赤水河 | 按 §4.4 polyline 走向，河面宽 18-28px（4096 基准，约 0.5km 视觉宽，艺术夸张），`--river-teal` 底 + 浅赭高光边；河谷两岸做 60-90px 深色陡坡阴影带，强调"深切河谷、渡河不易" |
| 山地褶皱 | 等高线沙盘语言：3-5 层台地色阶 + 手工纸边缘感，山脊向光面暖、背光面冷；青杠坡—营棚顶一带褶皱密度最高（战场暗示） |
| 城镇 | 风格化石板屋顶簇（土城最大、赤水城次之、丙安带吊脚楼剪影），不写字 |
| 渡口 | 岸边小栈桥 + 泊船剪影（hunxikou/caijiatuo/yuanhou 三处） |
| 道路 | 土黄细虚线小径连接相邻地点（视觉参考，不承载寻路逻辑） |
| 场外方向暗示 | 东缘（xishui_donghuang 外）画渐深的烟尘晕染=川军来向；南缘画淡藏青色压暗带=薛岳/中央军压力方向（配合 CENTRAL 压力条 UI） |

### 4.4 赤水河 polyline（norm 坐标控制点，供线稿脚本与修图用）

依 conventions §2 走向（自南向北）："`gulin_exit` 东侧 → `hunxikou` → `tucheng` 西缘 → `caijiatuo` → `yuanhou` → `bingan` → `chishuicheng`"。浑溪口即土城西缘渡口，两点相邻，绘制时河道先贴土城西缘再过浑溪口不影响拓扑：

```json
[[335,955],[370,820],[402,706],[395,690],[375,583],[312,467],
 [225,300],[250,183],[268,40]]
```

（首尾两点为出图边缘延伸；Catmull-Rom 平滑后使用。`gulin_exit`(62,750) 在河西，与河道最近距离约 270 norm ≈ 27km 艺术压缩，符合"渡河即向西脱离"。）

### 4.5 地名双名制标注（overlay 渲染）

- 主名 = 1935 历史名（思源宋体 SemiBold，20px @native），副名 = 今名（12px，60% 透明度），如：**土城**／习水县土城镇。副名在 zoom <1 时自动隐藏。
- 14 个地点全量双名数据取 conventions §2 表格第 2、3 列，一字不差。
- `gulin_exit`、`xishui_donghuang` 是方向类地点：标签样式改为"古蔺方向 →"箭头字牌，贴图缘摆放。
- 标签实现：PIXI.Text 逐个生成后 `cacheAsTexture`（仅 14 个，不需要 BitmapFont），放 `ScreenSpaceGroup`。

### 4.6 固定角标

角标文案（conventions §8.6 / compliance §10 原文）：**历史战役艺术化沙盘，非测绘导航地图**。
- 实现为 DOM 固定层（§3.1 z40），同时**在底图右下角再烘焙一份浅色水印**（防截图脱离 UI 传播时丢失声明）。双保险。

### 4.7 M1 占位底图

写一个 node 脚本 `frontend/tools/gen-placeholder-map.mts`：读 §4.4 polyline + §5 锚点表 → 渲染 SVG（地表 `--terrain-base` 底色 + simplex noise 山地明暗 + 河道 + 城镇圆点）→ resvg 导出 4096 PNG。保证 M1 期间坐标/交互开发与正式底图零耦合。

---

## 5. 14 地点锚点表

坐标直接引用 conventions §2（norm），底图像素 = `round(norm × 4.096)`：

| location_id | 1935 名 | 今名/备注 | norm(x,y) | px(x,y) @4096 | 类型 |
|---|---|---|---|---|---|
| `tucheng` | 土城 | 习水县土城镇 | 412,700 | 1688,2867 | TOWN |
| `qinggangpo` | 青杠坡 | 土城东北约3km | 462,667 | 1892,2732 | BATTLEFIELD |
| `yingpengding` | 营棚顶 | 青杠坡制高点 | 475,675 | 1946,2765 | HIGHGROUND |
| `yongansi` | 永安寺 | 青杠坡战场要点 | 456,650 | 1868,2662 | STRONGPOINT |
| `loufengya` | 漏风垭 | 青杠坡战场要点 | 481,692 | 1970,2834 | PASS |
| `hunxikou` | 浑溪口 | 土城渡口 | 395,690 | 1618,2826 | FERRY |
| `caijiatuo` | 蔡家沱 | 渡口 | 375,583 | 1536,2388 | FERRY |
| `yuanhou` | 猿猴场 | 今元厚镇，渡口 | 312,467 | 1278,1913 | FERRY |
| `bingan` | 丙安 | 丙安古镇 | 225,300 | 922,1229 | TOWN |
| `fuxingchang` | 复兴场 | 赤水受挫点之一 | 187,250 | 766,1024 | TOWN |
| `huangpidong` | 黄陂洞 | 赤水受挫点之一 | 275,333 | 1126,1364 | PASS |
| `chishuicheng` | 赤水城 | 赤水县城方向 | 250,183 | 1024,750 | CITY |
| `gulin_exit` | 古蔺方向 | 西渡后出口（河西） | 62,750 | 254,3072 | EXIT |
| `xishui_donghuang` | 习水/东皇 | 敌东侧方向 | 850,617 | 3482,2527 | TOWN |

代码片段（seed 的 locations.json 只存 norm；px/latlng 全部运行时换算，**禁止把 px 写进数据**）：

```ts
import locations from '@/data/locations.json'; // 与 backend/app/data 同源生成
import { normToPx, normToLatLng } from '@/game/coords';

for (const loc of locations) {
  const px = normToPx(loc);                    // Pixi 摆放
  anchorLayer.addChild(makeAnchor(loc.location_id, px));
  // Leaflet 视角控制示例：
  // map.flyTo(normToLatLng(map, loc), 1.75)
}
```

锚点渲染：地点本体在底图上已有画面，overlay 只加①交互热区（半径 28px 圆，hover 高亮圈）②双名标签③类型小徽记（FERRY=船锚符、PASS=垭口符、HIGHGROUND=三角高地符，8px 铜色小icon，HISTORICAL 模式点击出史实卡）。

---

## 6. 棋子与军标

### 6.1 形制总则

2.5D"沙盘立牌"式棋子：椭圆接地阴影 + 木质底座 + 直立牌面（顶部阵营色带 + 单位简称竖排 + 层级记号）。整体像"参谋捏着放上桌的木牌"，移动时带轻微起落，符合作战桌世界观。

### 6.2 阵营配色与形制

| 阵营 | 主色/描边 | 牌面形制 | 备注 |
|---|---|---|---|
| RED | `--red-army` / `--red-army-dark` | 矩形立牌，顶带红色，简称白字 | 己方，实体棋子 |
| CHUAN | `--chuan-blue` / #2F4A63 | 六角切角立牌 | 情报虚影为主（§7），实体仅在接敌可见时 |
| QIAN | `--qian-ochre` / #6E5D25 | 六角切角立牌（同 CHUAN 形，色区分） | 弱部队，尺寸 -1 档 |
| CENTRAL | `--central-navy` | **不上棋盘**（conventions：OFFMAP） | 呈现为南缘"压力条"：藏青色渐变带 + 距离文案（"薛岳部先头距我约 x 日行程"） |

### 6.3 规格差异（@native px，牌面 宽×高）

| echelon | 尺寸 | 记号 | 适用 unit_id |
|---|---|---|---|
| HQ | 52×64 + 红星顶饰 | ★ | `junwei_column` |
| CORPS | 48×58 | 牌面右上 3 短杠 | `red_1_corps` `red_3_corps` `red_5_corps` `red_9_corps` |
| DIVISION | 40×48 | 2 短杠 | `red_2_division`（随红一军团时以小角标吸附在其牌侧） |
| REGIMENT | 32×40 | 1 短杠 | `cadre_regiment` |
| GROUP | 46×56 | 敌方六角 + 2 杠 | `guo_xunqi_group` `pan_zuo_group` |
| GARRISON | 38×46 | 敌方六角 + 城垛符 | `chishui_garrison` |
| REMNANT | 34×42 | 敌方六角 + 裂纹纹理 | `qianjun_remnant` |

牌面简称：红一/红二师/红三/红五/红九/军委/干部团；郭部/潘部/守备/黔残。指挥官徽记：有 commander 的单位牌面下缘加 6px 铜色小印（hover tooltip 显示 commander 姓名，与将领面板联动高亮）。

### 6.4 交互态

| 态 | 视觉 |
|---|---|
| 默认 | 落桌静置，接地阴影 100% |
| hover | 牌面 outline 2px `--lamp-amber` 辉光 + 抬起 2px + 顶浮双行 tooltip（单位名/兵力档位） |
| 选中 | 四角铜色括角 + 底座下压印圈；B 区对应将领行同步高亮；可拖拽提示（微幅呼吸浮动） |
| 拖拽中 | scale 1.08 + 阴影偏移拉大（"被手拿起"）；路径橡皮筋线实时绘制（§8.1） |
| 不可下令（非玩家方/结算中） | 灰度 40%，点击出"该部不受统帅席直接指挥"toast |

### 6.5 行军动画

- 沿路径 polyline 匀速滑动，速度 = `RULE 层 move_hours 折算`，演出上限：任何单次移动演出 ≤4s（超出压缩），速度受 E 区演出速度倍率控制。
- 移动中：牌面朝移动方向轻微前倾 3°；身后留**虚线足迹**（0.8s 渐隐）；`MARCH`（急行军）额外 4-6 粒尘土 puff + 足迹更密；夜间移动足迹改暗蓝。
- 到达：轻落桌 squash 5% 一帧 + 尘土一扑；`UNIT_MOVED` 事件卡落 D1。

### 6.6 损耗/士气视觉（克制原则）

- 兵力：底座前缘 5 格战力 pips（满编 5 格；每格≈20%），只减格、无数字血条既视感。
- 士气低落（<50）：牌面顶色带饱和度 -30%、旗形顶饰下垂 15°；濒溃（<25）：整牌低频明暗呼吸（1.2s 周期）+ B 区/D1 出预警电文。
- 承受伤亡瞬间：牌面白→琥珀 120ms 单次闪 + 一缕灰烟粒子（≤4 粒）。**禁止**红色溅射、尸体、惨叫（compliance §8）。
- 伤员累积：HQ/军团牌侧出现小担架角标（仅图标，无数字，hover 出"伤员压力沉重"档位文案）。

---

## 7. 情报迷雾视觉语言

### 7.1 原则

玩家**永远看不到敌军真实数据**（scenario-mvp 验收§11）。沙盘地形全知（地图是自己人的沙盘），"迷雾"只作用于**敌情**：敌方单位一律以"情报虚影"呈现，其位置/规模/可信度全部来自 `intel_reports`，与后端真实 state 无任何直连。

### 7.2 敌军推测位置 = 虚影棋子 + 可信度环 + 误差圈

```text
        ┌ 可信度环（270°弧规仪表，缺口朝下）
   ╭────┴────╮
   │ 虚影棋子 │  ← 敌方形制棋子，半透明+边缘噪点溶解 shader
   ╰────┬────╯
        └ 误差圈（虚线圆，中心=推测位置）
```

映射公式（`frontend/src/game/intelViz.ts`）：

```ts
ghostAlpha   = clamp(0.25 + 0.55 * confidence, 0.25, 0.80); // confidence∈[0,1]
ringFill     = confidence;                                   // 弧长占比
ringColor    = confidence >= 0.7 ? '#4F8A6B'                 // 铜绿=较可信
             : confidence >= 0.4 ? '#C9A227'                 // 琥珀=存疑
             :                     '#8A8F98';                // 灰=传闻
errRadiusPx  = max(24, pos_error_km * PX_PER_KM);            // 误差圈半径
```

- 虚影棋子牌面**不写具体番号数字**，只写情报口径文案："川军·约 4 团?"。规模文字来自 `enemy_scale` 显示值（已被误译机制加工过的值，前端无从知道真值）。
- 误差圈内部 8% 透明度阵营色噪点填充；`pos_error_km` 来自 intel_reports 误差范围字段。
- 同一敌军多份冲突情报：显示**最新一份**为主虚影，旧份缩为 40% 小标记 + 连虚线（"情报漂移轨迹"），最多保留 2 代。
- 来源徽记（`intel_source_enum`）盖在情报卡右上角，像火漆章：`RADIO_INTERCEPT`=电波纹章 / `SCOUT`=马蹄章 / `PRISONER`=镣铐章 / `LOCAL_REPORT`=乡音章 / `FRONTLINE_CONTACT`=交火章。

### 7.3 未知区域

不做黑色遮罩。无任何情报覆盖的区域（如东缘敌后）：底图去饱和 20% + 45° 细斜线 hatch 纹理（8% 透明度）+ 无任何敌方标记。有情报但过期（>1 回合未更新）：虚影整体降一档透明度并加"情报已过时 x 日"角标。

### 7.4 侦察反馈动画

下达 `RECON` 并结算后（收到 `INTEL_RECEIVED`/`INTEL_VERIFIED` 事件）：
1. 侦察出发单位向目标区域扫出虚线扇形 sweep（1.2s）；
2. 目标虚影"聚焦"：alpha 升档、误差圈半径按新 `pos_error_km` 收缩（0.8s ease-out）、可信度环动画补间到新值；
3. D1 落"侦察报告"电文卡，卡面盖来源火漆章；若规模口径被修正，卡内旧值划线、新值加"复核"红章。

### 7.5 "旅/团误译"事件的 UI 呈现（土城核心机制）

**关键纪律：误译发生时玩家不能被告知这是误译**（否则机制作废）。呈现分三个阶段：

1. **误译生效期**（`INTEL_MISTRANSLATED` 事件仅后端记录，前端收到的就是被加工的 intel）：情报卡如实显示加工后的口径，编制字样带**通用弱提示**——"约 4 个团（编制按译电口径）"，虚线下划线 + hover 提示"电文编制译法存在惯例差异，可复核"。该弱提示对**所有** `RADIO_INTERCEPT` 来源的编制字样统一出现，不暴露哪份被误译。
2. **冲突暴露期**：当另一来源（俘虏/侦察）给出矛盾规模时，两张情报卡并排出现"口径冲突"红章，编制字样变为"旅? / 团?"存疑标记，可信度环强制降档闪烁一次；系统电文建议复核（消耗机要科容量，§8.4）。
3. **复盘揭示期**（ReplayReport）：完整揭示"电台破译将'旅'误译为'团'，敌实际约 x，你当时判断 y"，双线对照（§10.4）。

情报卡存疑标记规范：存疑字段用 `--warn` 色 + 虚线下划线 + 前缀"?"；已复核字段加 12px "复核" 朱红小章；不可用颜色以外的方式（如删除线）表达未证实——删除线只用于"已被证伪"。

---

## 8. 下令交互三合一

三种输入产出同一结构（`orders` 表：自然语言原文 + 结构化意图），UI 上互相打通：拖拽/按钮生成的命令**最终都以电报形式发出**（自动拟电，玩家可改文字），维持"一切命令皆电报"的世界观。

### 8.1 a) 地图拖拽

状态机：`idle → unitSelected → dragging → pathPreview → confirmCard → telegramSent`

1. 点选己方单位（§6.4 选中态）；
2. 按住拖出：橡皮筋**路径预览线**（红军=红色箭头虚线，2px，箭头指向目标；沿途每 1km 一个小刻度点）；目标点吸附：距 14 锚点 60px 内自动吸附并高亮该锚点；也允许落在任意空白点（norm 坐标直传后端）；
3. 释放 → 弹**命令确认卡**（DOM，锚定释放点）：

```text
┌─ 命令确认 ────────────────────────┐
│ 红三军团  青杠坡 → 营棚顶          │
│ 动作: [行军 MARCH ▾]  (下拉可换 §8.2 全部动作) │
│ 优先级: 常规 ▾   预计: 约3小时(参谋估算) │
│ 机要科消耗: ●● (2)   剩余: ●●●●●●○○ │
│ 风险提示: 沿途可能接敌（漏风垭方向有敌情虚影） │
│ [拟电发出]        [取消]           │
└───────────────────────────────────┘
```
4. [拟电发出] → 右侧 D2 自动生成电文草稿（模板见下），玩家可直接发或改写后发。

自动拟电模板（**系统拟电模板示例，非史实原话**）：
> 「彭：着红三军团即刻由青杠坡向营棚顶行进，途中注意漏风垭方向敌情，到位后固守待命。——统帅席」

ETA 由后端 preview 接口按 technical-design §10 移动公式估算，前端文案一律加"（参谋估算）"字样，不承诺精确。

### 8.2 b) 按钮命令面板

与 `order_action_enum` 对齐。主面板 7 键（高频），次级"更多"收 2 键（保证枚举全覆盖）：

| 按钮 | enum | 图标意象 | 快捷键 |
|---|---|---|---|
| 强攻 | `ATTACK` | 交叉刺刀 | A |
| 撤退 | `WITHDRAW` | 回折箭头 | W |
| 设伏 | `DEFEND` | 埋伏坡符 | D |
| 侦察 | `RECON` | 望远镜 | R |
| 急行军 | `MARCH` | 疾行足迹 | M |
| 架桥 | `PREPARE_CROSSING` | 浮桥 | C |
| 休整 | `REST` | 营帐 | E |
| （更多）待命 | `RESERVE` | 竖枪 | — |
| （更多）佯动 | `FEINT` | 虚箭头 | — |

流程：选单位 → 点按钮 → 若动作需目标（ATTACK/RECON/MARCH/FEINT/PREPARE_CROSSING）地图进入选点模式（光标变红蓝铅笔）→ 同 §8.1 确认卡。REST/RESERVE/DEFEND 无目标直接出确认卡。按钮按下 = 铅笔在纸上划一道的音效+动效。NOVICE 模式：面板顶部常驻 3 个推荐方案 chips（点击=预填单位+动作+目标）。

### 8.3 c) 自然语言电报输入

D2 区主体：电报纸质感 textarea（霞鹜文楷），placeholder："以统帅席名义拟电，如：令红一军团主力于明晨前回援青杠坡…"。
- 发出 → 卡片飞入 D1 流 + 电键"滴答"音 → 状态角标：`拟发→已发→译电中→将领已复电`（对应 `ORDER_SUBMITTED→ORDER_PARSED→COMMANDER_ADVICE/ORDER_ACCEPTED`）。
- 后端解析出的结构化意图回显为电文卡下挂的"参谋摘记"小条：`红一军团 → 青杠坡 · 急行军 · 紧急`，玩家发现解析偏差可点"更正"重新拟电（重新消耗容量，文案提示）。
- 模糊表述被解析器加价（technical-design §11"模糊自然语言 +1~3"）时，摘记条上显示"电文含糊，机要科加译 +2"。

### 8.4 机要科容量的即时反馈

- 顶栏 pips：每次进入确认卡，**预扣的格子变琥珀色闪烁**；发出后变实心红；回合结算时按 `CAPACITY_CONSUMED` 事件对账。
- 容量不足：确认卡"拟电发出"按钮禁用，pips 整排红色 shake 300ms，出选项："降为次回合发出（排队）"或"取消"。
- 超载风险提示：本回合用量超过 10 时，D2 顶部出常驻黄条："机要科超载，电令可能延迟或误传（每超 1 点 +8% 延迟率）"——数值口径与 technical-design §11 delay_chance 一致。

### 8.5 危险命令的将领异议弹出

触发：后端返回 `agent_intent_enum` 中 `OBJECT`（异议）/`ADVISE`（建议修改）等。呈现为**异议电报卡**从左侧将领面板对应行"抽出"滑入屏幕中央偏左（不全屏遮罩，沙盘仍可见）：

```text
┌─ 董振堂 复电 · 异议 ──────────────────────┐
│ 「统帅席：五军团当面之敌火力甚烈，弹药所剩   │
│   不足三成。若再行正面反击，恐难持久。建议   │
│   依托永安寺一线固守，待干部团或二师到位     │
│   再作计较。」                              │
│   （剧情化回电，非史实原话）                 │
│ ┌────────┬────────┬──────────┬─────────┐ │
│ │坚持执行 │采纳建议 │召开军委会议│ 撤回命令 │ │
│ │        │(改令)   │(容量-3)   │         │ │
│ └────────┴────────┴──────────┴─────────┘ │
└──────────────────────────────────────────┘
```

- 「坚持执行」对应 user-answers R2#12"提醒后仍执行"：非红线命令提醒一次即放行，卡片盖"存档备查"灰章（暗示复盘会算账）。
- `REFUSE`（抗命）卡无"坚持执行"钮，替换为"改令"与"召开军委会议"；抗命属黄区反事实，卡片顶部加"非史实推演"角标（compliance §7）。
- 卡片左侧竖排将领头像+职务，异议强度用印章区分：`ADVISE`=蓝章"建议"、`OBJECT`=琥珀章"异议"、`REFUSE`=朱红章"碍难从命"。
- 所有回电文字下方固定灰字标注**（剧情化回电，非史实原话）**——这是 conventions §8.1 的 UI 落地，字号 11px，不可省略。

---

## 9. 青杠坡战术剧场（TacticalTheater 完整演出版规格）

> **裁决引用**：干预 key 与端点以 data-model / api-contract 为准（mvp-build-spec 附录裁决 6/7）；battle.tick payload 权威定义在 data-model §4.5（BATTLE_TICK v2），本节 §9.5 为其 TS 消费契约（同构照录）。

### 9.1 场景与战术地图

独立战术底图 **2048×1536**（AI 生成，风格与战略底图一致但比例尺放大：约覆盖 6×4.5km，341px/km）。7 个战术节点（scenario-mvp §6）坐标（战术图 px）：

| tac node_key | 名称 | px(x,y) | 视觉锚 |
|---|---|---|---|
| `qgp_entrance` | 青杠坡入口 | 1840,620 | 东侧谷口，川军来向，烟尘晕染 |
| `qgp_yingpengding` | 营棚顶制高点 | 1420,420 | 全图最高台地，争夺焦点 |
| `qgp_yongansi` | 永安寺 | 980,300 | 北侧要点，小庙剪影 |
| `qgp_loufengya` | 漏风垭 | 1560,1080 | 东南垭口 |
| `qgp_red5_line` | 红五军团阵地 | 1150,900 | 中南横向阵地带（战壕线纹理） |
| `qgp_hq` | 军委指挥所 | 520,760 | 西侧，红星帐+电台天线，玩家情感锚点 |
| `qgp_ferry_west` | 赤水河渡口方向 | 140,980 | 西缘出口，河光一线 |

> `qgp_*` 七个 key 为**前端战术图内部视觉锚点键**，仅供 `theaterMap.ts` 使用，**不入 conventions、不进后端 payload**（mvp-build-spec 附录裁决 5）。战术剧场摄像机默认框住 [300,200]-[1900,1200]。

**后端节点键 ↔ 前端 qgp_* 映射表（theaterMap.ts 施工依据）**：battle.tick payload 的 `nodes[].node_key` 用后端七键（data-model/api-contract 权威），前端按下表映射到 qgp_* 视觉锚点渲染。

| 后端 node_key（payload 收到） | 前端 qgp_* 视觉锚 | 说明 |
|---|---|---|
| `qinggangpo` | `qgp_entrance` | **qgp_entrance 即后端 qinggangpo 节点的视觉锚点（收它的数据），不是无数据装饰**；东侧谷口 = 川军来向/接敌入口 |
| `yingpengding` | `qgp_yingpengding` | 营棚顶制高点 |
| `yongansi` | `qgp_yongansi` | 永安寺要点 |
| `loufengya` | `qgp_loufengya` | 漏风垭垭口 |
| `red5_line` | `qgp_red5_line` | 红五军团阵地带 |
| `hq_position` | `qgp_hq` | 军委指挥所 |
| `ferry_road` | `qgp_ferry_west` | 赤水河渡口方向 |

川军主攻轴线：`qgp_entrance → qgp_yingpengding / qgp_loufengya → qgp_red5_line → qgp_hq`（hq_threat 的空间化表达：敌前锋每逼近一级节点，仪表与镜头同步升压）。

### 9.2 L1（M2 交付底线）

**必须全部实现，占位美术亦可验收：**

1. **battle tick 驱动**：每 tick 按 §9.5 payload 更新棋子位置（`units[].x/y` 为 1000×1000 归一化坐标，前端反算为战术图 px 后 tween 至新位）、阵地状态、仪表。tick 播放节奏：1 tick = 5s @1×（后端一次性或流式给 60 tick ≈ 模拟 0700-1700 战况 → 1× 演出约 5 分钟，落在产品要求 5-8 分钟区间）。
2. **阵地状态条**：7 节点每个头顶横条：红蓝双色占比 = `control`（1=红全控），CONTESTED 时条内斜纹闪烁；节点旗帜按 `holder` 换色。
3. **事件电报流**：剧场右侧保留 300px 窄版电报流（复用 D1 组件），battle 事件按 §9.6 落卡，关键卡（阵地失守/hq 危急）自动置顶并铃声。
4. **hq_threat 仪表**：左上角铜框半圆仪表 0-100，指针阻尼摆动；色区 `<50` 墨色"稳" / `50-79` 琥珀"承压" / `80-99` 朱红"危急" / `100` 黑"突破"。阈值与 scenario-mvp §6 一致（≥80 危急、≥100 失败）。≥80 起整屏 `--danger` vignette 低频脉动。仪表下方最多 3 条成因 chips（如"敌迫近指挥所""五军团阵地告破风险""预备队已用尽"——只给文字暗示，不暴露公式数值）。
5. **6 张干预卡**（底部中央扇形握牌区，卡面 220×320；6 张按弧形两列排布——左三右三，中央略上抬，可用卡高亮、不可用卡压暗后排）。`intervention_key` 全大写，与 data-model §3.3 / api-contract §2.3.13 一字不差；可用集来自 payload `interventions_available[]`：

| intervention_key | 名称 | 可用条件（后端下发） | 打出流程 |
|---|---|---|---|
| `COMMIT_CADRE_REGIMENT` | 投入干部团 | 干部团未投入 | 确认弹窗强提示"最后预备队，用掉即无兜底" |
| `ZHU_DE_FRONTLINE` | 朱德亲临前线 | 未打出 | 庄重确认文案，打出后 hq 节点出朱德小旗标 |
| `RECALL_RED_2_DIVISION` | 调红二师回援 | 红二师未回援 | 打出后剧场顶部出"红二师回援中 · 约x tick 后到达"倒计时条 |
| `CONTINUE_ASSAULT` | 继续强攻 | 总攻窗口内 | 打出即刻，全线态势箭头转攻 |
| `PARTIAL_WITHDRAW` | 局部撤出 | 任意时刻 | 确认后演出转入"交替掩护撤出"段落，收束该阵地压力（不必然离场，可与后续西渡衔接） |
| `PREPARE_WEST_CROSSING` | 准备西渡 | 任意时刻 | 确认后 `qgp_ferry_west` 河光亮起 + 工兵架桥演出，剧场提前收束，衔接回合 7/8 |

  打出流程统一：点卡抬起放大 → 确认 → 卡片化作一封电报飞向对应单位 → 卡位变"已执行"灰烬态（不可再用）→ `INTERVENTION_PLAYED` 事件卡落流。卡不可用时压暗 + hover 说明条件。打出走 api-contract §2.3.13 `POST /api/sessions/{id}/interventions {intervention_key}`（非纯前端行为）。
6. **播放控制**：右上角 暂停/继续、0.5-4× 速度、跳过（二次确认："跳过将直接结算并进入战报"）。暂停时打干预卡允许（掀桌思考是统帅席的权利）。

### 9.3 L2（演出增强）

- **冲锋波次线**：`chuan_wave_started` 事件 → 从 `qgp_entrance` 沿攻击轴生成"波次前锋线"（横向短弧线阵列，`--chuan-blue`，向西推进，前锋带三角浪尖标记），一波 = 一条线；被击退时前锋线破碎成 6-8 段短划回退渐隐。
- **阵地攻防状态**：CONTESTED 节点间绘"火线"——两色曳光短划相向流动（各≤12 段）；守方阵地条下缘间歇泛白闪（弹幕示意，频率与该节点承压程度成正比——由前端按相邻 tick 的 `control` 下降速率推导，payload 不再单列 pressure；上限 3Hz，防光敏不适）。
- **氛围光效**：争夺节点火光光斑（橙色点光贴图，2-3 个/节点，随机呼吸）；烟柱粒子（灰白，每发生地 ≤20 粒，全场≤§13 上限）；全场轻微尘霾层提升"血战整日"的浑浊感——均不表现人体。
- **军委指挥所受威胁**：`hq_threat` 首次 ≥80 触发一次性演出：镜头 1.2s 推近 `qgp_hq`（zoom×1.4）→ 帐内灯光急闪 2 次 → 电台急促滴答声起 → 屏幕四缘 `--danger` vignette 常驻 → 电报流置顶系统急电（示例，**剧情化系统电文，非史实原话**）：「敌先头已迫近指挥所警戒线，请统帅席速决！」

### 9.4 L3（电影化收束）

**运镜**（摄像机 = 对战术 Leaflet 视口的程序控制，禁用户操作）：
| 时机 | 镜头 |
|---|---|
| 开场 | 全景缓推（12s，zoom 0.9→1.1），字幕条"1935·1·28 晨 青杠坡" |
| 每波冲锋起 | 快切至波次源，0.4s 轻推 |
| 阵地易手 | 0.6s 切至该节点 + 6px 振幅震动 200ms（可在 Settings 关闭震动） |
| hq_threat ≥80 | §9.3 危机聚焦，之后镜头基线抬升至半场景（不再回全景，压迫感不泄） |
| 干预卡生效 | 跟拍电报飞行 → 落点单位特写 1s |
| 收束 | 按结局分支：撤出线 = 镜头随后卫向 `qgp_ferry_west` 缓移，河光渐亮；强攻线 = 全景拉远，烟尘弥漫 |

**音效清单**（全部原创/CC0 采购，禁用影视截取）：
| id | 内容 | 触发 |
|---|---|---|
| sfx_gun_far | 远处闷炮/机枪滚动底噪（循环，-18dB） | 剧场全程 |
| sfx_gun_near | 近距点射（随机 8-20s 间隔） | CONTESTED 节点在镜头内时 |
| sfx_charge_bugle | 冲锋号（敌我音色区分：川军号闷、红军号亮） | wave/反冲击 |
| sfx_telegraph | 电报机滴答（快/慢两速） | 电文收发、hq 危机 |
| sfx_wind | 山谷风（循环） | 全程铺底，音量随镜头高度 |
| sfx_paper | 纸张/盖章/铅笔 | UI 操作 |
| sfx_alarm | 急促电键+低鼓（非现代电子警报） | hq_threat ≥80 |
| sfx_river | 水声渐入 | 收束撤出线 |

**演出节奏曲线**（1× 速度基准，总长约 5min30s；后端按此调 hq_threat 事件密度，前端按此排音乐层）：

```text
hq_threat
100 ┤                                    ╭─峰值(若无干预→突破失败)
 80 ┤ 危急线              ╭──反扑▲──╮ ╭─╯╲
 60 ┤              ╭─▲──╯          ╰─╯   ╲  ← 干预生效/撤出
 40 ┤      ╭──▲──╯                        ╲___
 20 ┤ ▲──╯                                    ╲── 收束
  0 └──┬──────┬──────┬──────┬──────┬──────┬────→ 分钟
     0:00   1:00   2:00   3:00   4:00   5:00
     铺垫   接敌   首轮反扑  危机爬升  危机峰值  转折/收束
```
段落：铺垫（0-1min，设伏就位、薄雾、只有风声）→ 接敌（1-2min，首波冲锋，威胁 40）→ 反扑（2-3.5min，营棚顶易手，威胁 60-70）→ 危机峰值（3.5-4.5min，hq ≥80 聚焦演出，干预窗口高亮）→ 转折（干预生效或恶化）→ 收束（威胁回落或 100 失败）。

### 9.5 battle tick 数据结构（前端消费契约）

> **权威出处**：本结构逐字段照录 data-model §4.5（BATTLE_TICK v2）/ api-contract §4.3.5，字段名与语义一字不差。本节仅是其 TS 消费契约（同构），字段有分歧时以 data-model 为准。tick 节奏统一口径 **5s/tick @1×**。

WS 消息 `battle.tick`（technical-design §8），payload：

```ts
// phase 四段（PROBE 试探 / ASSAULT 强攻 / CRISIS 危机 / TURNING 转折）
type TheaterPhase = 'PROBE' | 'ASSAULT' | 'CRISIS' | 'TURNING';

interface BattleTickMsg {
  type: 'battle.tick';                 // WS 信封判别字段
  engagement_id: string;               // 本次交战 ID
  tick_no: number;                     // 从 0 递增
  game_time: string;                   // "1935-01-28T09:40" 模拟时刻，字幕条用
  phase: TheaterPhase;
  front_progress: number;              // 0-1，敌向我推进度（1=我阵线被压穿）——全局战线态势，越大越危
  hq_threat: number;                   // 0-100，仪表直读
  hq_threat_causes: string[];          // ≤3 条文字 chips（后端拼好，前端不算）
  casualties: { red: number; enemy: number };   // 累计伤亡（约数展示，见 §9.6 克制口径）
  ammo_delta: Record<string, number>;  // {unit_id: int} 本 tick 弹药增减
  morale_delta: Record<string, number>;// {unit_id: int} 本 tick 士气增减
  nodes: {
    node_key: string;                  // 后端七键（qinggangpo/yingpengding/…），前端按 §9.1 映射表转 qgp_*
    holder: 'RED' | 'CHUAN';
    control: number;                   // 0-1，红方控制度（1=红全控），状态条直读
    // 注意：control 与 front_progress 语义独立——control 是"单个节点红方掌控度"（越大越好），
    //       front_progress 是"全局敌推进度"（越大越危），二者不是互补关系，各自独立判读。
  }[];
  units: {
    unit_id: string;                   // conventions §3
    x: number; y: number;              // 战术图 1000×1000 归一化坐标；前端按 theaterMap 缩放到 2048×1536 px 渲染
    posture: 'ATTACK' | 'DEFEND' | 'WITHDRAW' | 'MOVE' | 'ROUT';
    strength_pct: number;              // 0-1 → 战力 pips
    visible: boolean;                  // 敌方单位战场可见性（剧场内接敌即实体，不走虚影）
  }[];
  events: {
    offset_ms: number;                 // 在本 tick 5s 窗口内的演出偏移
    kind: string;                      // 演出事件类型 = §9.6 表第一列
    node_key?: string;
    text?: string;                     // 落电报流的文案（后端生成，已含合规标注）
  }[];
  interventions_available: string[];   // 可打出的 intervention_key（全大写，见 §9.2）
  is_final: boolean;                   // true → 播完本 tick 进战报结算页
}
```

前端播放器：`TheaterDirector` 单例，维护 tick 队列 + 速度倍率；每 tick 依序执行 units 坐标反归一化后 tween(≤4s) → events（按 offset_ms 调度）→ 仪表/状态条补间。暂停 = 冻结队列；跳过 = 丢弃队列、请求最终结算摘要。

### 9.6 演出事件映射表（后端 `events[].kind` → 前端演出指令）

> 第一列即 §9.5 payload `events[].kind` 的取值域；`node_key` / `text` 走同事件对象的 `node_key` / `text` 字段。

| kind (`events[].kind`) | 后端触发 | 前端演出（L1 / L2+ 增强） | 音效(L3) | 中断规则 |
|---|---|---|---|---|
| `theater_opened` | 剧场开始 | L1: 淡入+字幕条；L3: 开场缓推 | sfx_wind | 不可跳 |
| `chuan_wave_started` | 新冲锋波次 | L1: 敌棋子前移+事件卡；L2: 波次前锋线 | sfx_charge_bugle(闷) | 可叠加 |
| `wave_repelled` | 波次被击退 | L1: 敌棋子回退；L2: 前锋线破碎回退 | sfx_gun_near | — |
| `node_contested` | 节点进入争夺 | 状态条斜纹闪 + 旗帜半降；L2: 火线生成 | sfx_gun_near | — |
| `node_lost` | 节点失守 | 旗帜换色动画 + 事件卡置顶 + 200ms 震动(L3) | 低鼓单击 | 打断同节点动画 |
| `node_retaken` | 节点夺回 | 旗帜换色 + 红军号(L3) | sfx_charge_bugle(亮) | 同上 |
| `red5_line_strain` | 红五阵地承压升档 | 阵地带纹理加密 + 董振堂告急电文卡 | sfx_telegraph | — |
| `hq_threat_band_crossed` | 仪表跨阈值档（`CAUTION_50` / `WARNING_80` / `BREACH_100`，与 data-model HQ_THREAT_CHANGED.threshold_crossed 枚举对齐，保留 50 档） | `CAUTION_50`: 仪表泛黄；`WARNING_80`: §9.3 危机聚焦全套；`BREACH_100`: 黑场→失败结算 | sfx_alarm | **最高优先级，打断一切** |
| `intervention_played` | 干预卡确认（`INTERVENTION_PLAYED`） | 电报飞行→落点特写→单位入场/转向动画（干部团自 `qgp_hq` 西侧入场楔形反冲；朱德=hq 出小旗+全场红军士气条微升脉冲；红二师=倒计时条；强攻=全线箭头转攻；撤出=交替掩护段落） | sfx_paper+sfx_telegraph | 插队至当前 tick 末 |
| `red2_arrived` | 红二师抵达 | 北缘入场行军纵队动画 + 事件卡 | sfx_charge_bugle(亮) | — |
| `casualties_applied` | 伤亡结算（`CASUALTIES_APPLIED`） | 战力 pips 减格 + 单次琥珀闪 + 灰烟；文案约数（"红三军团伤亡渐增，约千人上下"） | 无（克制） | — |
| `crossing_prep_started` | 撤出线：渡口方向开始架桥 | `qgp_ferry_west` 河光亮起 + 工兵小动画 | sfx_river | — |
| `battle_resolved` | 剧场结算（`BATTLE_RESOLVED`） | 收束运镜 → 结算摘要卡（伤亡区间/阵地得失/干预记录）→ 返回战略层 | 音乐收束 | is_final 配套 |

伤亡文案红线复述：一律"约数+区间"，禁绝具体到个位的死亡数字与任何血腥描写（compliance §8）。

---

## 10. 其他页面视觉基调

### 10.1 Landing

暗室中一张作战桌俯拍全景：沙盘微光、油灯一盏、一封摊开的电报，标题书法字《四渡赤水：统帅席》（定制书法或霞鹜文楷加工，**不模仿电影片名字体**）。单一主 CTA"入席"（游客一键进入，`POST /api/auth/guest` 直达 CampaignLobby），次级入口"档案馆"。滚动下探一屏：三张特性卡（AI 将领电报往来 / 情报迷雾 / 史实复盘）。
关键元素：hero 大图（AI 生成 2560×1440）、书法标题、入席按钮（红漆木章）、页脚合规声明（艺术化沙盘声明 + 备案位）。

### 10.2 CampaignLobby

作战桌抽屉拉开的"战役卷宗"视角：一渡赤水 = 摊开的牛皮纸卷宗卡（可进入/继续存档，显示上局进度：回合数+称号）；二渡、三渡四渡、巧渡金沙江 = 三只**火漆封缄的卷宗**（锁定态，压"待启"章，hover 出一句预告）。
关键元素：卷宗卡×4、继续存档条（快照时间+当前 node 名）、模式选择四档（NOVICE/STANDARD/HISTORICAL/RESEARCH，RESEARCH 灰显直至 Settings 完成确认弹窗）、右下小字合规声明。

### 10.3 WarCouncil

夜间指挥部内景：长条木桌透视，油灯吊顶光，参会将领**半身立绘横列**（出席者由后端给定），每人身前一张**立场卡**（观点摘句 + 印章表意：主攻/主守/主渡/存疑，对应 `COUNCIL_STATEMENT`）。发言时该立绘亮起 + 立场卡翻面展开全文（文末标注"剧情化发言，非史实原话"）。玩家席在画面下缘正中（第一人称位）：拍板按钮"依此定策"+ 复议按钮。`mao_zedong`/`zhou_enlai` 公开模式以"军委书面意见"纸条形式入场（SCRIPTED 文案卡，无立绘发言动画），研究模式方可出现实时发言位。
关键元素：会议桌背景图、立绘位×3-6、立场卡组件、决议木槌章动效、`COUNCIL_RESOLVED` 决议电文生成动画。

### 10.4 ReplayReport

战报 = 一份可翻阅的纸质档案：米白战报纸 + 红蓝铅笔双线图。核心版面：①结局横幅（`ending_type_enum` 六型各配一枚不同印章：历史达成 HISTORICAL=朱红方章、优秀达成 EXCELLENT=描金圆章、奇谋 MASTERSTROKE=铜章、惨胜 PYRRHIC=褪色章、失败 DEFEAT=墨章、解除指挥权 RELIEVED=灰章——六值六章一一对应，与资产清单 #19「印章族 ×6」相符）；②**史实对照双线图**——横轴 8 回合，双折线（玩家线=红铅笔、史实线=蓝铅笔）叠画伤亡/士气/进度，关键分歧点打"⊗"并出对照批注卡（"你在回合 5 即投入干部团，史实于 28 日午后投入"）；③反事实标注：黄区决策全部盖"非史实推演"章（`counterfactual_zone`）；④称号 + 评分雷达（六维 = scenario-mvp §9 权重项）；⑤分享海报生成按钮。误译揭示卡（§7.5 第 3 阶段）在此版面。
关键元素：纸纹背景、双线图（Canvas 手绘笔触样式）、批注卡、印章族、海报导出模板。

### 10.5 Archive

档案馆 = 木质卡片柜隐喻：四个抽屉——人物（16 人档案卡：立绘+生平+战役角色+史料来源）、装备图鉴、地图档案（14 地点卡，双名制+今昔说明）、史料来源（`historical_claims` 浏览器：claim 原文+来源分级 A/B/C 徽章）。每张卡右下必有"来源"角标，点开列 source 列表（compliance §9：每卡至少 1 个 A/B 来源）。
关键元素：抽屉柜导航、档案卡模板（纸卡+回形针照片位）、来源徽章、检索框。

### 10.6 Settings

设置 = 机要科登记簿：左侧签条导航（通用/演出/AI 与研究模式/账号）。研究模式开关必经 compliance §6 原文确认弹窗（弹窗为庄重公文样式，非现代弹窗）；长期记忆开关默认关；演出速度、镜头震动、音量分轨（环境/音效/电报）；模型质量档位（标准/高级）。每个开关右侧小字说明后果。
关键元素：登记簿背景、公文确认弹窗、开关组件（铜拨杆样式）、危险项（清除存档）需输入"确认"二字。

---

## 11. 立绘规范

### 11.1 风格

庄重写实半身像（user-answers R2#3）：类油画/厚涂写实，1935 冬季着装，中性偏凝重光（左上暖主光 + 冷环境光），深色单色背景（阵营色 5% 倾向）。禁止：Q 版、夸张表情、时尚化、丑化、还原电影演员长相或电影造型（§1.4）。

### 11.2 尺寸与裁切

| 项 | 规格 |
|---|---|
| 母版 | 1536×2048（3:4），PSD 分层（人物/背景/光效） |
| 游戏交付 | WebP：会议/对话立绘 768×1024（≤200KB）；面板头像 256×256（方裁，≤40KB） |
| 裁切线 | 顶部留白 ≥6%；双眼位于画高 38%±3%；下缘裁至胸口下缘（约第二颗纽扣）；头像方裁以双眼为中心上 1/3 处 |
| 命名 | `portrait_{commander_id}_{state}.webp`，state ∈ `calm`/`grave`/`intense` |

### 11.3 表情状态数

| 档 | 人物 | 状态数 |
|---|---|---|
| LLM_REALTIME 红军 6 人（zhu_de/liu_bocheng/peng_dehuai/lin_biao/dong_zhentang/chen_geng） | 3 态起步：常态 CALM / 凝重 GRAVE / 激烈 INTENSE（激烈=语气峻切，非狰狞） |
| LLM_REALTIME 敌 3 人（guo_xunqi/liu_xiang/pan_wenhua） | 2 态（calm/grave），主要出现在情报卡与复盘 |
| LLM_TEMPLATE（nie_rongzhen/luo_binghui） | 2 态 |
| 领袖级（mao_zedong/zhou_enlai） | 1 态（庄重常态），仅用于旁白卡/会议书面意见/档案馆，公开模式无对话动画位 |
| 其余（xue_yue/jiang_jieshi/wang_jialie） | 档案馆 1 态或剪影即可 |

表情状态由回电的语气分类驱动——来源为 **telegram.new payload 的 `tone` 字段（api-contract 已注册）**，枚举 `CALM` / `GRAVE` / `INTENSE`，缺省 `CALM`；该字段亦作为 agent 行为输出的可选字段。前端切换时 300ms 交叉淡化。（立绘文件名 state token 沿用小写 `calm`/`grave`/`intense`，见 §11.2，与 tone 枚举一一对应。）

### 11.4 M1 占位方案

深色剪影（统一模板：肩部轮廓 + 军帽轮廓差异化 3 款）+ 下方木质名牌（姓名 + 职务）。剪影底色按阵营。保证 M1 全 UI 布局、状态切换逻辑先行跑通，正式立绘到位后仅替换纹理。

### 11.5 AI 生成 + 人工修图管线

1. 工单输入：人物档案卡（年龄段/体貌史料记述/1935 职务/着装要点）+ §1.2 关键词 + §1.4 负面词。**RunningHub 仅作为工具管线**（batch 生成、抠图、upscale），不改变"生成→人工审核"的流程地位。
2. 着装史实性人工审核 checklist：红军=灰蓝布棉军装、八角帽红五星、绑腿、草鞋/布鞋，冬季可披旧棉大衣/蓑衣；川军军官=灰黄呢制服；**不得还原电影具体造型**（对照审核：与电影剧照相似度主观判定，存疑即重做）；不出现错误时代元素（拉链、现代眼镜框、手表特写）。
3. 长相纪律：领袖与著名将领采用"庄重神似不追求照片级复刻"策略——参考公开标准像的气质与轮廓，**禁止**用真实照片 img2img（版权 + 肖像风险，compliance §12"人物无丑化"逐版验收）。
4. 三态同人一致性：同一人物用同一 seed/LoRA 出三态，人工修图统一光位；交付前三态并排审看。
5. 每人交付物：母版 PSD + 3 尺寸 WebP + 审核记录（生成参数、审核人、对照来源）。

---

## 12. 资产清单总表

优先级：P0=M1 闭环必需（占位可）；P1=W11 美术周正式化；P2=L2/L3 打磨。

| # | 资产 | 用途 | 规格 | M1 占位方案 | 正式版生产方式 | 优先级 |
|---|---|---|---|---|---|---|
| 1 | 战略底图 | StrategicTable | 4096×4096 JPEG q82 + 1024 低清 WebP | §4.7 程序生成 SVG→PNG | AI(ControlNet 线稿)+人工修图 | P0→P1 |
| 2 | 战术底图（青杠坡） | TacticalTheater | 2048×1536 JPEG | 程序生成（同法，7 节点+等高线噪声） | 同上 | P0→P1 |
| 3 | 桌面木纹背景 | 全页面底 | 2560×1440 JPEG + 平铺纹理 512² | CSS 纯色渐变 #2B2118 | AI 生成+调色 | P0→P1 |
| 4 | 灯光光晕/道具角图 | 氛围层四角 | PNG ×4（≤300KB each） | 无（纯渐变） | AI 生成+抠图 | P1 |
| 5 | 电报纸纹理 ×3（收/发/系统） | 电报卡底 | 512×640 9-slice WebP | CSS 底色+边框 | AI 生成+人工 9-slice | P0→P1 |
| 6 | UI 面板纸/牛皮纸 9-slice | 面板/卡片 | 512² ×3 | CSS | 同上 | P1 |
| 7 | 资源图标 ×8 | 顶栏 | SVG 24px 单色 | emoji 级线框 SVG | 人工矢量绘制 | P0 |
| 8 | 命令按钮图标 ×9 | §8.2 面板 | SVG 28px | 线框 SVG | 人工矢量 | P0 |
| 9 | 棋子 atlas（全阵营全层级+状态） | 沙盘/剧场 | 2048² WebP atlas（TexturePacker） | PIXI.Graphics 程序绘制色块牌 | 人工绘制→atlas | P0→P1 |
| 10 | 军标/徽记小符号集 | 锚点/棋子角标 | 同 atlas 内 | Graphics | 人工矢量 | P1 |
| 11 | 虚影溶解噪声图 | §7 敌影 shader | 256² 灰度 PNG | 纯 alpha 无噪点 | 程序噪声图 | P1 |
| 12 | 路径箭头/足迹纹理 | 行军线 | 64² ×4 | Graphics 虚线 | 人工 | P1 |
| 13 | 粒子贴图（烟/尘/火光/水花） | 效果层 | 64² ×6，同 1024² 效果 atlas | 圆形渐变 Graphics | 人工/程序 | P1→P2 |
| 14 | 干预卡卡面 ×5 | §9.2 | 440×640 WebP（@2x） | 纯文字卡 | AI 场景插画+人工排版 | P1 |
| 15 | 立绘（§11 分档共 16 人 / 约 34 态） | 面板/会议/档案 | §11.2 | 剪影+名牌 | AI+人工修图管线 | P0(剪影)→P1(将领面板 7 人=6 实时+luo_binghui)→P2(其余) |
| 16 | Landing hero | 首页 | 2560×1440 | 底图截图+暗角 | AI 生成+修图 | P1 |
| 17 | 战役卷宗卡 ×4 | Lobby | 640×420 ×4 | 纯 CSS 卡 | AI+排版 | P1 |
| 18 | 会议室背景 | WarCouncil | 2560×1440 | 深色渐变 | AI 生成 | P1 |
| 19 | 战报纸背景+印章族 ×6 | ReplayReport | 1440 宽长图 + 印章 PNG ×6 | CSS 纸色+文字章 | AI/人工 | P1 |
| 20 | 档案馆背景+卡模板 | Archive | 2560×1440 + 卡 9-slice | CSS | AI/人工 | P2 |
| 21 | 称号徽章 ×8 起 | 复盘/分享 | 256² ×N | 文字章 | 人工矢量 | P2 |
| 22 | 分享海报模板 | 传播 | 1080×1920 竖版 | 简版文字排版 | 人工排版模板 | P1 |
| 23 | 音效包（§9.4 清单 8 项+UI 音 6 项） | 全局/剧场 | OGG 48k，≤5MB 总量 | 静音（占位 stub 调用点） | CC0 采购+自制混音 | P2 |
| 24 | 字体 3 款 subset | 全局 | woff2，中文子集化（常用 3500 字+项目专名单） | 系统字体栈 | fonttools 子集化 | P0 |
| 25 | logo/favicon 印章 | 品牌 | SVG + 64² | 文字 | 人工 | P1 |
| 26 | 加载页/进度动画 | 全局 | Lottie 或 CSS | 纯文字"译电中…" | 人工 | P2 |
| 27 | 全局色调 LUT（昼/黄昏/夜/晨） | §2.4 时间氛围 | 程序 tint 参数表 | 直接参数 | 调色定稿 | P1 |

---

## 13. 性能预算

### 13.1 帧率与硬指标

| 指标 | 预算 |
|---|---|
| 战略沙盘 | 60 FPS（≥55 达标）；拖拽/缩放期间 ≥45 |
| 战术剧场 | ≥45 FPS（L2 全开）；<45 持续 5s 自动降效果档 |
| 首屏可交互（Landing→Lobby） | <2.5s（宽带）；StrategicTable 进入 <4s（低清底图先显） |
| draw call | 战略 <80；剧场 <120（Pixi batch 后计） |
| JS heap | <400MB |
| 解码图像内存 | <300MB（战略底图 67MB + 战术 12.6MB + atlas/立绘） |
| GPU 纹理 | <350MB |
| 首包 JS（gzip） | <900KB（Pixi+Leaflet+React 拆 chunk 懒加载页面） |

### 13.2 PixiJS 纪律

- **对象池**：足迹段、曳光短划、粒子、浮字、事件卡 DOM 一律池化（`ObjectPool<T>` 通用实现，预热量：粒子 1024、短划 256、浮字 32）。禁止演出循环内 new/destroy。
- **纹理 atlas**：棋子+军标+UI 小件合 2048² 一张；效果贴图合 1024² 一张；标签文本 cacheAsTexture。跨 atlas 交叉引用为 0（防 batch 断裂）。
- **粒子上限**：战略层全场 ≤200；剧场 ≤800（软上限，逼近时新发射器减半发射率）；单发射器 ≤64。
- **效果分档**：EFFECTS_HIGH/MED/LOW 三档（Settings 可手选，默认 AUTO：FPS 监控降档）。LOW = 关粒子/关火线/保留状态条与棋子动画（即 L1 视觉）。
- 文本：动态数字用位图字体；中文长文本走 DOM（电报卡本来就是 DOM）。
- `app.ticker` 单一入口调度；页面不可见（`visibilitychange`）时暂停 ticker 与音频。

### 13.3 加载策略分级

| 级 | 内容 | 时机 |
|---|---|---|
| T0 预载 | UI atlas、字体 subset、图标、低清底图 1024 WebP（~120KB） | 进入 StrategicTable 前（Lobby 期间 prefetch） |
| T1 后台 | 全清战略底图 4096、棋子 atlas、6 主将立绘 calm 态 | T0 完成后 idle 加载；底图 blur-up 替换 |
| T2 懒加载 | 其余立绘/其余表情态（首次展示该人物/该 tone 时拉取）、档案馆资源 | 按需 |
| T3 预判预载 | 战术底图+剧场资产+音效包 | 回合 3 结束即后台 prefetch（回合 4-5 必用），进剧场零等待 |

- 立绘单文件 ≤200KB WebP；同人三态共享同一 HTTP/2 连接批量拉取。
- 底图与 atlas 走长缓存（hash 文件名 + immutable）；版本更新靠文件名失效。
- 内存回收：离开剧场后 `destroy(true)` 战术底图与剧场 atlas；档案馆立绘 LRU 缓存上限 24 张。

### 13.4 监控埋点

`performance.now()` 采样 FPS（1s 窗口）+ `PIXI.Ticker.FPS`，超阈值降档事件与设备信息写前端日志（上报到后端 `game_events` 之外的独立埋点通道，不污染战局事件流）。验收基准机：i5 级核显笔记本 1080p Chrome 最新版，全程 L2 效果 ≥45 FPS。

---

## 附A. M1"先简后美"落地对照

| 模块 | M1 版本（占位跑通闭环） | 正式版 |
|---|---|---|
| 底图 | 程序生成 SVG→PNG（§4.7） | AI+修图 4096 |
| 棋子 | PIXI.Graphics 色块立牌+文字 | atlas 立牌 |
| 立绘 | 剪影+名牌 | §11 管线 |
| 氛围层 | CSS 渐变 | 木纹+灯光+道具 |
| 剧场 | L1 全量（占位美术） | +L2/L3 |
| 音效 | 静音 stub | §9.4 清单 |
| 迷雾 | 无噪点纯 alpha 虚影 | 溶解 shader |

M1 验收口径 = implementation-plan W4/W8：看得到 14 地点与单位、拖拽/按钮/电报三合一可下令、剧场 tick 驱动可暂停加速跳过。

## 附B. 上游回写登记项（均已裁决销账）

本节四项登记债已全部裁决落地，保留仅作追溯：

1. ~~`qgp_*` 7 个战术节点 key 回写 conventions~~ →**作废**。`qgp_*` 为前端 `theaterMap.ts` 内部视觉锚点键，**不入 conventions、不进后端 payload**；后端七键 ↔ 前端 qgp_* 映射见 §9.1 映射表（mvp-build-spec 附录裁决 5）。
2. ~~干预卡 `card_key` 5 项回写 conventions~~ →**作废**。改为 6 个大写 `intervention_key`，权威定义在 data-model §3.3 / api-contract §2.3.13，§9.2 已照录（mvp-build-spec 附录裁决 6）。
3. ~~新增端点 `POST /api/sessions/{id}/theater/intervene` 提案 + `battle.tick` payload 契约回写~~ →**作废**。干预端点以 api-contract §2.3.13 `POST /api/sessions/{id}/interventions` 为准；`battle.tick` 权威 payload 为 data-model §4.5（BATTLE_TICK v2），§9.5 为其 TS 消费契约（同构照录）。剧场播放控制（暂停/速度/跳过）仍为纯前端行为，无需 WS 消息（mvp-build-spec 附录裁决 7）。
4. ~~`telegrams` payload 需带 `tone` 字段回写~~ →**销账**。`tone` 枚举（`CALM`/`GRAVE`/`INTENSE`，缺省 `CALM`）已注册于 api-contract 的 telegram.new payload 与 agent 行为输出可选字段，§11.3 已改为引用；`historical_note` 前端消费位见 §8.5。
