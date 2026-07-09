/**
 * 沙盘棋子拼装（自 SandboxMap.tsx 原样迁出，纯函数、不 import react/leaflet）。
 * - 红军位置以 player_view.units.location_key 为准（无快照时按 units 常量初始位）；
 * - 敌方一律"情报口径"：enemy_estimates 优先（接 intelViz：虚影透明度/可信度环/误差圈/冲突章），
 *   其余按剧本初始位画虚影（带 ? 标记），绝不消费任何敌军真实数值（工程铁律 h）。
 */
import type { PlayerView } from '../api/types.ts'
import {
  detectScaleConflicts,
  errRadiusPx,
  estimateErrorKm,
  ghostAlpha,
  normalizeConfidence,
  ringArcPath,
  ringColor,
} from './intelViz.ts'
import { LOCATION_BY_ID } from './locations.ts'
import { UNITS, UNIT_BY_ID, type GameUnit } from './units.ts'

export function sideClass(side: string): string {
  if (side === 'RED') return 'piece-red'
  if (side === 'QIAN') return 'piece-qian'
  return 'piece-chuan'
}

export function pips(strengthRatio: number): string {
  const filled = Math.max(0, Math.min(5, Math.round(strengthRatio * 5)))
  return '●'.repeat(filled) + '○'.repeat(5 - filled)
}

/** 敌方虚影的情报可视化参数（sandbox-visual-spec §7.2） */
export interface PieceIntel {
  /** 虚影透明度（ghostAlpha） */
  alpha: number
  /** 可信度环 270° 弧 path（DivIcon 内联 SVG 用，20×20 viewBox） */
  ringPath: string
  /** 可信度环三档色 */
  ringColor: string
  /** 误差圈半径（底图 px，CRS.Simple 下即 L.circle radius） */
  errPx: number
  /** 同一敌军存在口径冲突情报（§7.5 冲突暴露期） */
  conflict: boolean
  /** 该虚影所依据的情报 id（INTEL_VERIFIED 翻转脉冲匹配用） */
  reportIds: string[]
}

export interface PieceSpec {
  key: string
  norm: { x: number; y: number }
  html: string
  side: string
  selectable: boolean
  tooltip: string
  intel?: PieceIntel
}

/** 按玩家视图 + 常量拼出本帧全部棋子（导出供测试） */
export function buildPieces(
  pv: PlayerView | null,
  selectedUnitId: string | null,
): PieceSpec[] {
  const out: PieceSpec[] = []
  const stack = new Map<string, number>()
  const place = (norm: { x: number; y: number }): { x: number; y: number } => {
    const k = `${Math.round(norm.x / 24)},${Math.round(norm.y / 24)}`
    const n = stack.get(k) ?? 0
    stack.set(k, n + 1)
    return { x: norm.x + (n % 3) * 16, y: norm.y + Math.floor(n / 3) * 14 }
  }

  // 红军：优先服务端 player_view.units（只含 RED）
  const served = new Set<string>()
  if (pv) {
    for (const u of pv.units) {
      const meta: GameUnit | undefined = UNIT_BY_ID[u.unit_key]
      if (!meta || meta.side !== 'RED') continue
      if (u.destroyed || u.is_offmap) {
        served.add(u.unit_key)
        continue
      }
      const loc = u.location_key ? LOCATION_BY_ID[u.location_key] : null
      const norm = loc ? { x: loc.x, y: loc.y } : meta.initial
      if (!norm) continue
      served.add(u.unit_key)
      const ratio =
        u.troop_initial && u.troop_initial > 0 ? u.troop_current / u.troop_initial : 1
      out.push({
        key: u.unit_key,
        norm: place(norm),
        html:
          `<div class="piece piece-red${meta.echelon === 'HQ' ? ' piece-hq' : ''}${u.unit_key === selectedUnitId ? ' selected' : ''}">` +
          `${meta.short}<span class="pips">${pips(ratio)}</span></div>`,
        side: 'RED',
        selectable: true,
        tooltip: `${meta.name} · ${loc ? loc.name_1935 : '行军中'}`,
      })
    }
  }
  // 无快照（或缺行）时红军按常量初始位兜底
  for (const meta of UNITS) {
    if (meta.side !== 'RED' || served.has(meta.unit_id) || !meta.initial) continue
    out.push({
      key: meta.unit_id,
      norm: place(meta.initial),
      html:
        `<div class="piece piece-red${meta.echelon === 'HQ' ? ' piece-hq' : ''}${meta.unit_id === selectedUnitId ? ' selected' : ''}">` +
        `${meta.short}<span class="pips">●●●●●</span></div>`,
      side: 'RED',
      selectable: true,
      tooltip: meta.name,
    })
  }

  // 敌方：enemy_estimates（情报虚影）优先 —— 接 intelViz 三层（虚影/可信度环/误差圈）
  const estimated = new Set<string>()
  if (pv) {
    const conflictIds = detectScaleConflicts(pv)
    for (const est of pv.enemy_estimates) {
      const meta = UNIT_BY_ID[est.subject_unit_key]
      const loc = est.last_known_location_key
        ? LOCATION_BY_ID[est.last_known_location_key]
        : null
      const norm = loc ? { x: loc.x, y: loc.y } : (meta?.initial ?? null)
      if (!norm) continue
      estimated.add(est.subject_unit_key)
      const side = meta?.side ?? 'CHUAN'
      // confidence 后端口径 0-100 整数（历史 bug：曾按 0-1 处理），统一归一
      const c01 = normalizeConfidence(est.confidence)
      const reportIds = est.based_on_report_ids ?? []
      const conflict = reportIds.some((id) => conflictIds.has(id))
      const alpha = ghostAlpha(c01)
      const color = ringColor(c01)
      const intel: PieceIntel = {
        alpha,
        ringPath: ringArcPath(10, 10, 7.5, c01),
        ringColor: color,
        errPx: errRadiusPx(estimateErrorKm(c01)),
        conflict,
        reportIds,
      }
      out.push({
        key: `est_${est.subject_unit_key}`,
        norm: place(norm),
        html:
          `<div class="intel-ghost${conflict ? ' intel-conflict' : ''}">` +
          `<svg class="conf-ring" width="20" height="20" viewBox="0 0 20 20" aria-hidden="true">` +
          `<path d="${intel.ringPath}" stroke="${color}" stroke-width="2.5" fill="none" stroke-linecap="round"/></svg>` +
          `<div class="piece ${sideClass(side)} ghost" style="opacity:${alpha}">${meta?.short ?? '敌'}?` +
          `${conflict ? '<span class="conflict-mark">!</span>' : ''}</div></div>`,
        side,
        selectable: false,
        tooltip: `${est.scale_text}（情报推测，可信度 ${Math.round(c01 * 100)}%${conflict ? '，口径冲突待复核' : ''}）`,
        intel,
      })
    }
  }
  // 其余敌军按剧本初始位画虚影（静态开局常识，非真实战局数据）
  for (const meta of UNITS) {
    if (meta.side === 'RED' || estimated.has(meta.unit_id) || !meta.initial) continue
    out.push({
      key: meta.unit_id,
      norm: place(meta.initial),
      html: `<div class="piece ${sideClass(meta.side)} ghost">${meta.short}?</div>`,
      side: meta.side,
      selectable: false,
      tooltip: `${meta.name}（敌情推测）`,
    })
  }
  return out
}
