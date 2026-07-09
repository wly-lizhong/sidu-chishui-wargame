/**
 * ReportBody 纯常量（结局印章文案 / 六维评分键）。
 * 独立成无 react 依赖的纯模块：node 环境 vitest 可直接 import 断言
 * （测试纪律：测试文件禁止 import react/leaflet）。
 * 枚举值对齐 docs/conventions.md §6 ending_type_enum；六维键对齐 api-contract §2.4.1 score。
 */
import type { EndingType } from '../api/types.ts'

export const ENDING_LABEL: Record<EndingType, string> = {
  HISTORICAL: '历史达成',
  EXCELLENT: '优秀达成',
  MASTERSTROKE: '奇谋达成',
  PYRRHIC: '惨胜',
  DEFEAT: '失败',
  RELIEVED: '解除指挥权',
}

export const SCORE_DIMS: { key: string; label: string }[] = [
  { key: 'survival', label: '存活保全' },
  { key: 'casualty', label: '伤亡控制' },
  { key: 'timing', label: '时机把握' },
  { key: 'intel_handling', label: '情报运用' },
  { key: 'command_quality', label: '指挥质量' },
  { key: 'historical_insight', label: '历史洞察' },
]
