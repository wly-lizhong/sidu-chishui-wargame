/**
 * 冒烟：常量注册表与坐标断言 —— 全部 ID/坐标必须与 conventions.md 一字不差。
 */
import { describe, expect, it } from 'vitest'
import { normToPx, pxToNorm } from './coords.ts'
import { INTERVENTIONS } from './interventions.ts'
import { CHISHUI_RIVER_NORM, LOCATION_BY_ID, LOCATIONS } from './locations.ts'
import { TURN_NODES } from './nodes.ts'
import { hqThreatBand, THEATER_NODES } from './theaterMap.ts'
import { UNITS } from './units.ts'

const CONVENTIONS_LOCATION_IDS = [
  'tucheng',
  'qinggangpo',
  'yingpengding',
  'yongansi',
  'loufengya',
  'hunxikou',
  'caijiatuo',
  'yuanhou',
  'bingan',
  'fuxingchang',
  'huangpidong',
  'chishuicheng',
  'gulin_exit',
  'xishui_donghuang',
]

describe('locations（conventions §2）', () => {
  it('恰好 14 个地点，location_id 与 conventions 完全一致', () => {
    expect(LOCATIONS).toHaveLength(14)
    expect(LOCATIONS.map((l) => l.location_id).sort()).toEqual(
      [...CONVENTIONS_LOCATION_IDS].sort(),
    )
  })

  it('抽查坐标逐值相等（tucheng/qinggangpo/gulin_exit/xishui_donghuang）', () => {
    expect(LOCATION_BY_ID.tucheng).toMatchObject({ x: 412, y: 700, type: 'TOWN' })
    expect(LOCATION_BY_ID.qinggangpo).toMatchObject({ x: 462, y: 667, type: 'BATTLEFIELD' })
    expect(LOCATION_BY_ID.gulin_exit).toMatchObject({ x: 62, y: 750, type: 'EXIT' })
    expect(LOCATION_BY_ID.xishui_donghuang).toMatchObject({ x: 850, y: 617, type: 'TOWN' })
    expect(LOCATION_BY_ID.hunxikou).toMatchObject({ x: 395, y: 690, type: 'FERRY' })
  })

  it('全部坐标落在 1000×1000 归一化量程内，且双名制字段齐备', () => {
    for (const l of LOCATIONS) {
      expect(l.x).toBeGreaterThanOrEqual(0)
      expect(l.x).toBeLessThanOrEqual(1000)
      expect(l.y).toBeGreaterThanOrEqual(0)
      expect(l.y).toBeLessThanOrEqual(1000)
      expect(l.name_1935.length).toBeGreaterThan(0)
      expect(l.name_modern.length).toBeGreaterThan(0)
    }
  })

  it('norm↔px 换算往返一致', () => {
    for (const l of LOCATIONS) {
      const back = pxToNorm(normToPx(l))
      expect(back.x).toBeCloseTo(l.x, 6)
      expect(back.y).toBeCloseTo(l.y, 6)
    }
  })

  it('赤水河 polyline 途经三渡口控制点（sandbox §4.4）', () => {
    const pts = CHISHUI_RIVER_NORM.map(([x, y]) => `${x},${y}`)
    expect(pts).toContain('395,690') // hunxikou
    expect(pts).toContain('375,583') // caijiatuo
    expect(pts).toContain('312,467') // yuanhou
  })
})

describe('units / nodes / theater / interventions 注册表', () => {
  it('13 个单位，红军 7 敌方 6，unit_id 与 conventions §3 一致', () => {
    expect(UNITS).toHaveLength(13)
    expect(UNITS.filter((u) => u.side === 'RED')).toHaveLength(7)
    expect(UNITS.map((u) => u.unit_id)).toContain('junwei_column')
    expect(UNITS.map((u) => u.unit_id)).toContain('guo_xunqi_group')
  })

  it('8 回合节点 node_key 与 conventions §5 一致', () => {
    expect(TURN_NODES.map((n) => n.node_key)).toEqual([
      'occupy_tucheng',
      'north_setback',
      'assess_pursuers',
      'ambush_qinggangpo',
      'tucheng_bloody_morning',
      'crisis_intervention',
      'westward_decision',
      'cross_chishui',
    ])
  })

  it('战术剧场后端七键映射齐全（conventions §6.3）', () => {
    expect(THEATER_NODES.map((n) => n.backend_key).sort()).toEqual(
      ['ferry_road', 'hq_position', 'loufengya', 'qinggangpo', 'red5_line', 'yingpengding', 'yongansi'].sort(),
    )
  })

  it('六项干预 key 全大写且与 conventions §6.2 一字不差', () => {
    expect(INTERVENTIONS.map((i) => i.key).sort()).toEqual(
      [
        'COMMIT_CADRE_REGIMENT',
        'ZHU_DE_FRONTLINE',
        'RECALL_RED_2_DIVISION',
        'CONTINUE_ASSAULT',
        'PARTIAL_WITHDRAW',
        'PREPARE_WEST_CROSSING',
      ].sort(),
    )
  })

  it('hq_threat 阈值三档（CAUTION_50/WARNING_80/BREACH_100）', () => {
    expect(hqThreatBand(0)).toBe('STEADY')
    expect(hqThreatBand(49)).toBe('STEADY')
    expect(hqThreatBand(50)).toBe('CAUTION_50')
    expect(hqThreatBand(80)).toBe('WARNING_80')
    expect(hqThreatBand(100)).toBe('BREACH_100')
  })
})
