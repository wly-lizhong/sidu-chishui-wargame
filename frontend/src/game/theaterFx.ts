/**
 * theaterFx —— L2 演出纯函数层（sandbox-visual-spec §9.3/§9.6）。
 * 职责：把 battle.tick 的事件与相邻 tick 差分归一为前端演出指令（FxDirective），
 * 供 TheaterFxLayer / TacticalTheater 消费。本文件禁止 import react/leaflet（vitest node 直测）。
 *
 * kind 兼容口径（两套并收，未知返回 null 不抛）：
 * - 后端实际发的大写集（backend/app/services/rules/theater.py）：CHARGE_WAVE / COUNTER_CHARGE /
 *   PHASE_CHANGE / COMMANDER_PRESENCE / REINFORCE_ORDERED / REINFORCE_ARRIVED / ASSAULT_ORDER /
 *   WITHDRAW_ORDER / CROSSING_PREP
 * - 规格 §9.6 小写集：chuan_wave_started / wave_repelled / node_contested / node_lost / …
 * 后端不发 node_contested / node_lost / hq 越档三类，由 deriveFx 从相邻 tick 差分推导。
 */
import type { BattleTickPayload } from '../api/types.ts'
import { hqThreatBand, TAC_W, THEATER_NODE_BY_BACKEND_KEY } from './theaterMap.ts'

// ===== 演出指令 =====

export type FxType =
  | 'WAVE' // 冲锋波次前锋线（§9.3 波次线）
  | 'WAVE_BREAK' // 波次被击退：前锋线破碎回退渐隐
  | 'FERRY_GLOW' // 渡口河光亮起（撤出/西渡线）
  | 'REINFORCE_FLASH' // 援军抵达/士气提振光斑闪
  | 'PHASE_PULSE' // 阶段切换全场轻脉冲
  | 'FIRELINE_ON' // 节点进入争夺：火线生成（差分推导）
  | 'NODE_LOST' // 节点失守：烟柱+置顶卡（差分推导）
  | 'CRISIS_FOCUS' // hq_threat 首跨 WARNING_80 危机聚焦（一次性）

export interface FxDirective {
  /** React key 兼去重键：`${tick_no}:${type}@${node_key}` */
  id: string
  type: FxType
  /** 后端七键（conventions §6.3） */
  node_key?: string
  /** 本 tick 5s 窗口内演出偏移（ms，@1×） */
  offset_ms: number
}

// ===== kind 归一 =====

/** 两套 kind → FxType；不在表内（纯电文类/未知）→ normalizeKind 返回 null */
export const KIND_MAP: Readonly<Record<string, FxType>> = {
  // 后端大写集
  CHARGE_WAVE: 'WAVE',
  COUNTER_CHARGE: 'WAVE_BREAK',
  CROSSING_PREP: 'FERRY_GLOW',
  REINFORCE_ARRIVED: 'REINFORCE_FLASH',
  PHASE_CHANGE: 'PHASE_PULSE',
  COMMANDER_PRESENCE: 'REINFORCE_FLASH',
  // §9.6 小写集（规格口径兼容）
  chuan_wave_started: 'WAVE',
  wave_repelled: 'WAVE_BREAK',
  crossing_prep_started: 'FERRY_GLOW',
  red2_arrived: 'REINFORCE_FLASH',
  node_contested: 'FIRELINE_ON',
  node_lost: 'NODE_LOST',
  node_retaken: 'REINFORCE_FLASH',
  theater_opened: 'PHASE_PULSE',
}

/** 未知 kind 返回 null，绝不抛（REINFORCE_ORDERED 等纯电文类走电讯流，不产视觉指令） */
export function normalizeKind(kind: string): FxType | null {
  return KIND_MAP[kind] ?? null
}

// ===== 差分推导 =====

/**
 * deriveFx：本帧演出指令 = 事件类（events[].kind 归一）+ 差分类（相邻 tick 推导）。
 * - holder RED→CONTESTED → FIRELINE_ON；CONTESTED→CHUAN → NODE_LOST
 * - hqThreatBand 首次跨入 WARNING_80（含直跳 BREACH_100）且 !crisisFired → CRISIS_FOCUS（一次性）
 * 同 type@node 去重（事件与差分重合时只出一条）。
 */
export function deriveFx(
  prev: BattleTickPayload | null,
  tick: BattleTickPayload,
  crisisFired: boolean,
): FxDirective[] {
  const out: FxDirective[] = []
  const seen = new Set<string>()
  const push = (type: FxType, nodeKey: string | undefined, offsetMs: number) => {
    const dedup = `${type}@${nodeKey ?? ''}`
    if (seen.has(dedup)) return
    seen.add(dedup)
    out.push({ id: `${tick.tick_no}:${dedup}`, type, node_key: nodeKey, offset_ms: offsetMs })
  }

  // 事件类
  for (const ev of tick.events ?? []) {
    const type = normalizeKind(ev.kind)
    if (type) push(type, ev.node_key, ev.offset_ms ?? 0)
  }

  // 差分类：节点 holder 迁移
  const prevNodes = new Map((prev?.nodes ?? []).map((n) => [n.node_key, n]))
  for (const node of tick.nodes ?? []) {
    const before = prevNodes.get(node.node_key)
    if (!before) continue
    if (before.holder === 'RED' && node.holder === 'CONTESTED') push('FIRELINE_ON', node.node_key, 0)
    if (before.holder === 'CONTESTED' && node.holder === 'CHUAN') push('NODE_LOST', node.node_key, 0)
  }

  // 差分类：hq 首跨 WARNING_80（一次性；prev 缺省按 0 起算，首帧即 ≥80 也触发）
  if (!crisisFired) {
    const prevBand = hqThreatBand(prev?.hq_threat ?? 0)
    const band = hqThreatBand(tick.hq_threat)
    const inCrisis = band === 'WARNING_80' || band === 'BREACH_100'
    const wasCrisis = prevBand === 'WARNING_80' || prevBand === 'BREACH_100'
    if (inCrisis && !wasCrisis) push('CRISIS_FOCUS', 'hq_position', 0)
  }

  return out
}

// ===== 承压闪烁频率 =====

/**
 * 守方阵地条泛白闪频率（Hz）：按相邻 tick 的 control 下降速率推导（§9.3），
 * 上限 3Hz 防光敏不适；control 未降（含回升）= 0。
 */
export function pressureHz(prevControl: number, control: number): number {
  const drop = prevControl - control
  return Math.min(3, Math.max(0, drop * 30))
}

// ===== 川军主攻轴线（§9.1）=====

export interface AxisSegment {
  from: string
  to: string
}

/**
 * 攻击轴线表（后端七键；锚点坐标由 THEATER_NODE_BY_BACKEND_KEY 提供）：
 * qinggangpo → yingpengding / loufengya → red5_line → hq_position；yongansi 为侧翼要点。
 */
export const ATTACK_AXIS: readonly AxisSegment[] = [
  { from: 'qinggangpo', to: 'yingpengding' },
  { from: 'qinggangpo', to: 'loufengya' },
  { from: 'yingpengding', to: 'yongansi' },
  { from: 'yingpengding', to: 'red5_line' },
  { from: 'loufengya', to: 'red5_line' },
  { from: 'red5_line', to: 'hq_position' },
  { from: 'hq_position', to: 'ferry_road' },
]

/** 轴线上某节点的前驱锚点键（敌来向）；无前驱（入口节点）返回 null */
export function axisPredecessor(nodeKey: string): string | null {
  const seg = ATTACK_AXIS.find((s) => s.to === nodeKey)
  return seg ? seg.from : null
}

export interface FxLine {
  x1: number
  y1: number
  x2: number
  y2: number
}

/**
 * 火线/波次线端点（战术图 px @2048×1536）：前驱锚点 → 节点锚点；
 * 入口节点（qinggangpo）无前驱时自东侧图缘引入。未知节点返回 null 不抛。
 */
export function firelineEndpoints(nodeKey: string): FxLine | null {
  const node = THEATER_NODE_BY_BACKEND_KEY[nodeKey]
  if (!node) return null
  const predKey = axisPredecessor(nodeKey)
  const pred = predKey ? THEATER_NODE_BY_BACKEND_KEY[predKey] : undefined
  const x1 = pred ? pred.x : Math.min(TAC_W - 8, node.x + 180)
  const y1 = pred ? pred.y : node.y
  return { x1, y1, x2: node.x, y2: node.y }
}

// ===== 危机急电（§9.3 剧情化系统电文）=====

/** 危机聚焦置顶急电正文（剧情化系统电文示例，sandbox §9.3 原文） */
export const CRISIS_TELEGRAM_TEXT = '敌先头已迫近指挥所警戒线，请统帅席速决！'
/** 合规标注（compliance §8 / conventions §8.1 口径：非史实原话） */
export const CRISIS_TELEGRAM_NOTE = '（剧情化系统电文，非史实原话）'
