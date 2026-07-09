/**
 * intelViz 纯函数测试（sandbox-visual-spec §7.2/§7.4/§7.5 映射公式与冲突/翻转差分）。
 * 纪律：node 环境，不 import react/leaflet。
 */
import { describe, expect, it } from 'vitest'
import type { IntelReportBrief } from '../api/types.ts'
import { PX_PER_KM } from './coords.ts'
import {
  computeVerifiedFlips,
  detectScaleConflicts,
  errRadiusPx,
  estimateErrorKm,
  ghostAlpha,
  INTEL_SOURCE_LABEL,
  intelSourceSeal,
  isRadioSource,
  normalizeConfidence,
  ringArcPath,
  ringColor,
} from './intelViz.ts'

const report = (
  id: string,
  source: string,
  verified = false,
  confidence = 60,
): IntelReportBrief => ({
  intel_report_id: id,
  turn: 2,
  source,
  headline: `${id} 头条`,
  confidence,
  verified,
})

describe('normalizeConfidence（0-100 与 0-1 双口径）', () => {
  it('0-100 整数口径（后端事实口径）→ /100', () => {
    expect(normalizeConfidence(67)).toBeCloseTo(0.67, 10)
    expect(normalizeConfidence(100)).toBe(1)
    expect(normalizeConfidence(40)).toBeCloseTo(0.4, 10)
  })
  it('0-1 口径原样通过（1 视为已归一）', () => {
    expect(normalizeConfidence(0.67)).toBeCloseTo(0.67, 10)
    expect(normalizeConfidence(1)).toBe(1)
    expect(normalizeConfidence(0)).toBe(0)
  })
  it('越界收敛：负数→0，>100→1，非有限→0', () => {
    expect(normalizeConfidence(-5)).toBe(0)
    expect(normalizeConfidence(150)).toBe(1)
    expect(normalizeConfidence(Number.NaN)).toBe(0)
  })
})

describe('ghostAlpha = clamp(0.25+0.55c, 0.25, 0.80)', () => {
  it('端点与中值', () => {
    expect(ghostAlpha(0)).toBe(0.25)
    expect(ghostAlpha(1)).toBeCloseTo(0.8, 10)
    expect(ghostAlpha(0.5)).toBeCloseTo(0.525, 10)
  })
  it('越界钳制', () => {
    expect(ghostAlpha(-1)).toBe(0.25)
    expect(ghostAlpha(2)).toBe(0.8)
  })
})

describe('ringColor 三档边界', () => {
  it('c≥0.7 铜绿', () => {
    expect(ringColor(0.7)).toBe('#4F8A6B')
    expect(ringColor(1)).toBe('#4F8A6B')
  })
  it('0.4≤c<0.7 琥珀', () => {
    expect(ringColor(0.69)).toBe('#C9A227')
    expect(ringColor(0.4)).toBe('#C9A227')
  })
  it('c<0.4 灰', () => {
    expect(ringColor(0.39)).toBe('#8A8F98')
    expect(ringColor(0)).toBe('#8A8F98')
  })
})

describe('estimateErrorKm = clamp(6-5c, 1, 6)（pos_error_km 前端收口点）', () => {
  it('全可信 1km / 全不可信 6km / 中值 3.5km', () => {
    expect(estimateErrorKm(1)).toBe(1)
    expect(estimateErrorKm(0)).toBe(6)
    expect(estimateErrorKm(0.5)).toBeCloseTo(3.5, 10)
  })
})

describe('errRadiusPx = max(24, km*PX_PER_KM)', () => {
  it('下限 24px（1km=20.48px < 24 被抬到下限）', () => {
    expect(PX_PER_KM).toBeCloseTo(20.48, 10)
    expect(errRadiusPx(1)).toBe(24)
  })
  it('6km → 122.88px', () => {
    expect(errRadiusPx(6)).toBeCloseTo(122.88, 6)
  })
})

describe('ringArcPath 270° 弧（缺口朝下）', () => {
  it('fill=0 → 空串不画', () => {
    expect(ringArcPath(10, 10, 8, 0)).toBe('')
    expect(ringArcPath(10, 10, 8, -0.5)).toBe('')
  })
  it('fill=1 → 起点 135°、终点 45°、large-arc=1', () => {
    expect(ringArcPath(10, 10, 8, 1)).toBe('M 4.34 15.66 A 8 8 0 1 1 15.66 15.66')
  })
  it('fill=0.5 → 扫 135°、终点正上方、large-arc=0', () => {
    expect(ringArcPath(10, 10, 8, 0.5)).toBe('M 4.34 15.66 A 8 8 0 0 1 10 2')
  })
  it('fill>1 钳到 1', () => {
    expect(ringArcPath(10, 10, 8, 5)).toBe(ringArcPath(10, 10, 8, 1))
  })
})

describe('来源章五源文案（conventions §6 intel_source_enum）', () => {
  it('五源逐字：译/侦/俘/乡/战', () => {
    expect(INTEL_SOURCE_LABEL['RADIO_INTERCEPT']).toBe('译')
    expect(INTEL_SOURCE_LABEL['SCOUT']).toBe('侦')
    expect(INTEL_SOURCE_LABEL['PRISONER']).toBe('俘')
    expect(INTEL_SOURCE_LABEL['LOCAL_REPORT']).toBe('乡')
    expect(INTEL_SOURCE_LABEL['FRONTLINE_CONTACT']).toBe('战')
    expect(Object.keys(INTEL_SOURCE_LABEL)).toHaveLength(5)
  })
  it('未知来源兜底"情"', () => {
    expect(intelSourceSeal('UNKNOWN_SOURCE')).toBe('情')
    expect(intelSourceSeal(null)).toBe('情')
    expect(intelSourceSeal('SCOUT')).toBe('侦')
  })
  it('isRadioSource 只认 RADIO_INTERCEPT', () => {
    expect(isRadioSource('RADIO_INTERCEPT')).toBe(true)
    expect(isRadioSource('SCOUT')).toBe(false)
    expect(isRadioSource(null)).toBe(false)
  })
})

describe('detectScaleConflicts（§7.5 冲突暴露期）', () => {
  const estOf = (subject: string, ids: string[]) => ({
    subject_unit_key: subject,
    scale_text: '约若干团?',
    confidence: 60,
    based_on_report_ids: ids,
  })

  it('同 subject 两份未复核且来源不同 → 两份都入冲突集', () => {
    const pv = {
      enemy_estimates: [estOf('guo_xunqi_group', ['r1', 'r2'])],
      intel_reports: [report('r1', 'RADIO_INTERCEPT'), report('r2', 'PRISONER')],
    }
    const c = detectScaleConflicts(pv)
    expect(c.has('r1')).toBe(true)
    expect(c.has('r2')).toBe(true)
    expect(c.size).toBe(2)
  })
  it('其中一份已 verified → 不构成冲突', () => {
    const pv = {
      enemy_estimates: [estOf('guo_xunqi_group', ['r1', 'r2'])],
      intel_reports: [report('r1', 'RADIO_INTERCEPT', true), report('r2', 'PRISONER')],
    }
    expect(detectScaleConflicts(pv).size).toBe(0)
  })
  it('两份同来源 → 不构成冲突', () => {
    const pv = {
      enemy_estimates: [estOf('guo_xunqi_group', ['r1', 'r2'])],
      intel_reports: [report('r1', 'SCOUT'), report('r2', 'SCOUT')],
    }
    expect(detectScaleConflicts(pv).size).toBe(0)
  })
  it('单份报告 / 空视图 → 空集', () => {
    const pv = {
      enemy_estimates: [estOf('guo_xunqi_group', ['r1'])],
      intel_reports: [report('r1', 'RADIO_INTERCEPT')],
    }
    expect(detectScaleConflicts(pv).size).toBe(0)
    expect(detectScaleConflicts({ enemy_estimates: [], intel_reports: [] }).size).toBe(0)
  })
})

describe('computeVerifiedFlips（只报 false→true）', () => {
  it('false→true 检出', () => {
    const prev = [report('r1', 'SCOUT', false)]
    const next = [report('r1', 'SCOUT', true)]
    expect(computeVerifiedFlips(prev, next)).toEqual(['r1'])
  })
  it('新出现即 verified 不算翻转；true→true / false→false 不算', () => {
    const prev = [report('r1', 'SCOUT', true), report('r2', 'PRISONER', false)]
    const next = [
      report('r1', 'SCOUT', true),
      report('r2', 'PRISONER', false),
      report('r3', 'LOCAL_REPORT', true),
    ]
    expect(computeVerifiedFlips(prev, next)).toEqual([])
  })
  it('prev 为空/缺省 → 无翻转', () => {
    expect(computeVerifiedFlips(null, [report('r1', 'SCOUT', true)])).toEqual([])
    expect(computeVerifiedFlips([], [report('r1', 'SCOUT', true)])).toEqual([])
  })
})
