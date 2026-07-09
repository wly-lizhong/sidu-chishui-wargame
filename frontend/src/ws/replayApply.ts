/**
 * event.replay 补发帧分类（api-contract §4.4：WS 重连按 last_event_seq 逐帧补发）。
 * 纯函数、无副作用：只判定每帧应走的前端处置通道，落地动作由 connection.ts 执行。
 * event_type 取值域 = docs/conventions.md §6 事件类型基础集；未知类型一律 NOOP 不抛
 * （基础集允许扩展，前端对新事件保持前向兼容）。
 */
import type { BattleTickPayload } from '../api/types.ts'

/** event.replay 帧 payload（backend/app/ws/routes.py 补发结构，字段与 EventOut 对齐） */
export interface ReplayEventFrame {
  seq?: number
  turn?: number
  event_type?: string
  actor?: string
  visibility?: string
  payload?: unknown
  caused_by_seq?: number | null
  created_at?: string | null
}

export type ReplayAction =
  | { kind: 'TICK'; payload: BattleTickPayload }
  | { kind: 'TELEGRAM' }
  | { kind: 'INTEL_VERIFIED'; id: string | null }
  | { kind: 'STATUS' }
  | { kind: 'NOOP' }

/** 会改变 session 状态面的事实帧 → 补发结束后需二次 refresh 对齐 */
const STATUS_EVENT_TYPES: ReadonlySet<string> = new Set([
  'SESSION_FINISHED',
  'TURN_RESOLVED',
  'PLAYER_RELIEVED',
])

/**
 * 补发帧分类：
 * - BATTLE_TICK → TICK（payload 直通 theaterStore.enqueue，按 tick_no 去重天然幂等）
 * - TELEGRAM_SENT → TELEGRAM（正文不在事件帧内，靠 telegrams 增量轮询补齐）
 * - INTEL_VERIFIED → INTEL_VERIFIED（携 intel_report_id，供情报 UI 标记已核实）
 * - SESSION_FINISHED / TURN_RESOLVED / PLAYER_RELIEVED → STATUS
 * - 其余（含未知/畸形输入）→ NOOP，永不抛
 */
export function classifyReplayEvent(ev: unknown): ReplayAction {
  if (ev === null || typeof ev !== 'object') return { kind: 'NOOP' }
  const frame = ev as ReplayEventFrame
  const et = frame.event_type
  if (typeof et !== 'string') return { kind: 'NOOP' }

  if (et === 'BATTLE_TICK') {
    const p = frame.payload
    if (p === null || typeof p !== 'object') return { kind: 'NOOP' }
    return { kind: 'TICK', payload: p as BattleTickPayload }
  }
  if (et === 'TELEGRAM_SENT') return { kind: 'TELEGRAM' }
  if (et === 'INTEL_VERIFIED') {
    const p = frame.payload
    const rec = p !== null && typeof p === 'object' ? (p as Record<string, unknown>) : {}
    const raw = rec['intel_report_id']
    return { kind: 'INTEL_VERIFIED', id: typeof raw === 'string' ? raw : null }
  }
  if (STATUS_EVENT_TYPES.has(et)) return { kind: 'STATUS' }
  return { kind: 'NOOP' }
}
