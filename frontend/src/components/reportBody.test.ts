/**
 * ReportBody 常量冒烟（常量抽在 reportBodyConstants.ts 纯模块，node 测试不 import react）：
 * 六维评分键与 api-contract §2.4.1 score 六维一致；结局印章覆盖 ending_type_enum 六型。
 */
import { describe, expect, it } from 'vitest'
import { ENDING_LABEL, SCORE_DIMS } from './reportBodyConstants.ts'

describe('ReportBody 常量', () => {
  it('SCORE_DIMS 六键 = survival/casualty/timing/intel_handling/command_quality/historical_insight', () => {
    expect(SCORE_DIMS.map((d) => d.key)).toEqual([
      'survival',
      'casualty',
      'timing',
      'intel_handling',
      'command_quality',
      'historical_insight',
    ])
  })

  it('ENDING_LABEL 覆盖六型结局（conventions §6 ending_type_enum）', () => {
    expect(Object.keys(ENDING_LABEL).sort()).toEqual(
      ['DEFEAT', 'EXCELLENT', 'HISTORICAL', 'MASTERSTROKE', 'PYRRHIC', 'RELIEVED'],
    )
    for (const label of Object.values(ENDING_LABEL)) {
      expect(label.length).toBeGreaterThan(0)
    }
  })
})
