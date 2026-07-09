/**
 * 情报迷雾可视化纯函数（sandbox-visual-spec §7.2/§7.4/§7.5）。
 * 纪律：
 * - 本模块不 import react / leaflet（vitest node 环境直测）；
 * - 只消费 player_view 的情报口径字段（enemy_estimates / intel_reports），
 *   绝不出现、也无从出现敌军精确真值（工程铁律 h）；
 * - confidence 后端口径为 0-100 整数，但历史代码/部分 mock 按 0-1 传，
 *   统一经 normalizeConfidence 归一后再进任何映射公式。
 */
import type { IntelReportBrief, PlayerView } from '../api/types.ts'
import { PX_PER_KM } from './coords.ts'

const clamp = (v: number, lo: number, hi: number): number => Math.min(hi, Math.max(lo, v))

/**
 * 可信度双口径归一到 [0,1]：
 * - 输入 >1 视为 0-100 整数口径（后端 pv.enemy_estimates[].confidence 事实口径）→ /100；
 * - 输入 ∈[0,1] 视为已归一；负数收 0，超过 100 收 1。
 */
export function normalizeConfidence(c: number): number {
  if (!Number.isFinite(c)) return 0
  const v = c > 1 ? c / 100 : c
  return clamp(v, 0, 1)
}

/** 虚影透明度：clamp(0.25 + 0.55c, 0.25, 0.80)（§7.2 映射公式，c∈[0,1]） */
export function ghostAlpha(c01: number): number {
  return clamp(0.25 + 0.55 * c01, 0.25, 0.8)
}

/** 可信度环三档配色（§7.2）：铜绿=较可信 / 琥珀=存疑 / 灰=传闻 */
export function ringColor(c01: number): string {
  if (c01 >= 0.7) return '#4F8A6B'
  if (c01 >= 0.4) return '#C9A227'
  return '#8A8F98'
}

/**
 * 推测位置误差（km）—— pos_error_km 收口点。
 * 后端 player_view 目前【没有】pos_error_km 字段，前端从 confidence 单点推导：
 * clamp(6 - 5c, 1, 6)，即全不可信 ≈6km、全可信 ≈1km。
 * 将来后端补字段时只改本函数（改为直读），调用方一律经此取值，禁止散落各处自行推导。
 */
export function estimateErrorKm(c01: number): number {
  return clamp(6 - 5 * c01, 1, 6)
}

/** 误差圈半径（底图 px）：max(24, km × PX_PER_KM)（§7.2） */
export function errRadiusPx(km: number): number {
  return Math.max(24, km * PX_PER_KM)
}

/**
 * 可信度环 270° 弧路径（SVG path d），缺口朝下（§7.2 弧规仪表）。
 * 弧从"底部偏左 135°"顺时针扫到"底部偏右 45°"，fill∈[0,1] 为弧长占比。
 * fill<=0 返回空串（不画）；坐标保留 2 位小数。
 */
export function ringArcPath(cx: number, cy: number, r: number, fill: number): string {
  const f = clamp(fill, 0, 1)
  if (f <= 0) return ''
  const startDeg = 135
  const sweepDeg = 270 * f
  const pt = (deg: number): { x: number; y: number } => {
    const rad = (deg * Math.PI) / 180
    return { x: cx + r * Math.cos(rad), y: cy + r * Math.sin(rad) }
  }
  const fmt = (n: number): number => Number(n.toFixed(2))
  const p0 = pt(startDeg)
  const p1 = pt(startDeg + sweepDeg)
  const largeArc = sweepDeg > 180 ? 1 : 0
  return `M ${fmt(p0.x)} ${fmt(p0.y)} A ${fmt(r)} ${fmt(r)} 0 ${largeArc} 1 ${fmt(p1.x)} ${fmt(p1.y)}`
}

/** intel_source_enum（conventions §6）五源火漆章单字文案 */
export const INTEL_SOURCE_LABEL: Record<string, string> = {
  RADIO_INTERCEPT: '译',
  SCOUT: '侦',
  PRISONER: '俘',
  LOCAL_REPORT: '乡',
  FRONTLINE_CONTACT: '战',
}

/** 来源章文案（未知来源兜底"情"） */
export function intelSourceSeal(source: string | null | undefined): string {
  return (source && INTEL_SOURCE_LABEL[source]) || '情'
}

/** 是否电台破译来源（§7.5：该来源的编制字样一律带"译电口径"弱提示） */
export function isRadioSource(source: string | null | undefined): boolean {
  return source === 'RADIO_INTERCEPT'
}

/**
 * 口径冲突检出（§7.5 冲突暴露期）：
 * 同一 subject_unit_key（经 enemy_estimates[].based_on_report_ids 关联）存在
 * ≥2 份【未 verified】且【来源不同】的情报报告 → 这些报告全部记为冲突。
 * 返回冲突报告 intel_report_id 集合。
 */
export function detectScaleConflicts(
  pv: Pick<PlayerView, 'enemy_estimates' | 'intel_reports'>,
): Set<string> {
  const out = new Set<string>()
  const byId = new Map<string, IntelReportBrief>()
  for (const r of pv.intel_reports ?? []) byId.set(r.intel_report_id, r)
  for (const est of pv.enemy_estimates ?? []) {
    const unverified: IntelReportBrief[] = []
    for (const id of est.based_on_report_ids ?? []) {
      const r = byId.get(id)
      if (r && !r.verified) unverified.push(r)
    }
    if (unverified.length < 2) continue
    const sources = new Set(unverified.map((r) => r.source))
    if (sources.size < 2) continue
    for (const r of unverified) out.add(r.intel_report_id)
  }
  return out
}

/**
 * 快照差分：verified 只在 false→true 翻转时返回该 intel_report_id
 * （新出现即 verified 的报告不算翻转；true→true / false→false 不算）。
 */
export function computeVerifiedFlips(
  prev: IntelReportBrief[] | null | undefined,
  next: IntelReportBrief[] | null | undefined,
): string[] {
  if (!next || next.length === 0) return []
  const prevVerified = new Map<string, boolean>()
  for (const r of prev ?? []) prevVerified.set(r.intel_report_id, r.verified)
  const out: string[] = []
  for (const r of next) {
    if (r.verified && prevVerified.get(r.intel_report_id) === false) out.push(r.intel_report_id)
  }
  return out
}
