/**
 * sandboxPieces 测试：敌方虚影接 intelViz（可信度环/透明度/误差圈/冲突章）+
 * 【工程铁律 h 回归】敌军精确数字（troop_low/high 等真值）绝不出现在 html/tooltip。
 * 纪律：node 环境，不 import react/leaflet。
 */
import { describe, expect, it } from 'vitest'
import type { EnemyEstimateOut, IntelReportBrief, PlayerView } from '../api/types.ts'
import { errRadiusPx, estimateErrorKm, ghostAlpha } from './intelViz.ts'
import { buildPieces, pips } from './sandboxPieces.ts'

const report = (
  id: string,
  source: string,
  verified = false,
  confidence = 67,
): IntelReportBrief => ({
  intel_report_id: id,
  turn: 2,
  source,
  headline: '郭部动向',
  confidence,
  verified,
})

const estimate = (over: Partial<EnemyEstimateOut> = {}): EnemyEstimateOut => ({
  subject_unit_key: 'guo_xunqi_group',
  scale_text: '川军·约 4 个团?',
  troop_low: 3000,
  troop_high: 5200,
  last_known_location_key: 'xishui_donghuang',
  confidence: 67,
  based_on_report_ids: ['r1'],
  ...over,
})

const pv = (
  estimates: EnemyEstimateOut[],
  reports: IntelReportBrief[],
): PlayerView => ({
  units: [],
  enemy_estimates: estimates,
  intel_reports: reports,
  hq_threat: 0,
  signal_capacity: { turn_capacity: 12, used: 0, overloaded: false },
  crossing_assets: { sites: [] },
  pending_orders: [],
  council: { active: false },
  objectives: [],
})

describe('敌方虚影接 intelViz（sandbox-visual-spec §7.2）', () => {
  it('estimate 棋子 html 含 conf-ring，intel 参数与映射公式一致（confidence=67 按 0-100 归一）', () => {
    const pieces = buildPieces(pv([estimate()], [report('r1', 'RADIO_INTERCEPT')]), null)
    const ghost = pieces.find((p) => p.key === 'est_guo_xunqi_group')
    expect(ghost).toBeDefined()
    expect(ghost!.html).toContain('conf-ring')
    expect(ghost!.selectable).toBe(false)
    expect(ghost!.intel).toBeDefined()
    const intel = ghost!.intel!
    expect(intel.alpha).toBeCloseTo(ghostAlpha(0.67), 10)
    expect(intel.ringColor).toBe('#C9A227') // 0.67 < 0.7 → 琥珀档
    expect(intel.errPx).toBeCloseTo(errRadiusPx(estimateErrorKm(0.67)), 10)
    expect(intel.conflict).toBe(false)
    expect(intel.reportIds).toEqual(['r1'])
    // 虚影透明度走内联 style（ghostAlpha），不再依赖固定 .ghost opacity
    expect(ghost!.html).toContain(`style="opacity:${intel.alpha}"`)
  })

  it('tooltip 可信度显示 67% 而非 6700%（0-100 口径归一修复）', () => {
    const pieces = buildPieces(pv([estimate()], [report('r1', 'RADIO_INTERCEPT')]), null)
    const ghost = pieces.find((p) => p.key === 'est_guo_xunqi_group')!
    expect(ghost.tooltip).toContain('可信度 67%')
    expect(ghost.tooltip).not.toContain('6700')
  })

  it('0-1 口径 confidence=0.67 同样显示 67%（双口径归一）', () => {
    const pieces = buildPieces(
      pv([estimate({ confidence: 0.67 })], [report('r1', 'RADIO_INTERCEPT')]),
      null,
    )
    const ghost = pieces.find((p) => p.key === 'est_guo_xunqi_group')!
    expect(ghost.tooltip).toContain('可信度 67%')
  })

  it('【铁律 h 回归】html/tooltip 不含 troop 精确数字（troop_low/high 真值）', () => {
    const pieces = buildPieces(pv([estimate()], [report('r1', 'RADIO_INTERCEPT')]), null)
    for (const p of pieces) {
      expect(p.html).not.toContain('3000')
      expect(p.html).not.toContain('5200')
      expect(p.tooltip).not.toContain('3000')
      expect(p.tooltip).not.toContain('5200')
    }
  })

  it('同敌两份未复核异源报告 → 冲突：intel.conflict=true、html 带 intel-conflict、tooltip 提示复核', () => {
    const pieces = buildPieces(
      pv(
        [estimate({ based_on_report_ids: ['r1', 'r2'] })],
        [report('r1', 'RADIO_INTERCEPT'), report('r2', 'PRISONER')],
      ),
      null,
    )
    const ghost = pieces.find((p) => p.key === 'est_guo_xunqi_group')!
    expect(ghost.intel!.conflict).toBe(true)
    expect(ghost.html).toContain('intel-conflict')
    expect(ghost.tooltip).toContain('口径冲突待复核')
  })

  it('无快照兜底：红军按常量初始位、满 pips；静态敌影无 intel 也无 conf-ring', () => {
    const pieces = buildPieces(null, null)
    const red = pieces.find((p) => p.key === 'red_3_corps')
    expect(red).toBeDefined()
    expect(red!.selectable).toBe(true)
    expect(red!.html).toContain('●●●●●')
    const staticGhost = pieces.find((p) => p.key === 'guo_xunqi_group')
    expect(staticGhost).toBeDefined()
    expect(staticGhost!.intel).toBeUndefined()
    expect(staticGhost!.html).not.toContain('conf-ring')
    expect(staticGhost!.html).toContain('?')
  })

  it('pips 战力刻度端点', () => {
    expect(pips(1)).toBe('●●●●●')
    expect(pips(0)).toBe('○○○○○')
    expect(pips(0.5)).toBe('●●●○○')
  })
})
