/**
 * theaterFx 纯函数测试（node 环境，不 import react/leaflet）：
 * KIND_MAP 两套 kind 归一 / deriveFx 事件+差分各分支 / 危机一次性 / pressureHz 边界 /
 * ATTACK_AXIS 锚点存在性 / firelineEndpoints。
 */
import { describe, expect, it } from 'vitest'
import type { BattleTickNode, BattleTickPayload } from '../api/types.ts'
import {
  ATTACK_AXIS,
  axisPredecessor,
  CRISIS_TELEGRAM_NOTE,
  CRISIS_TELEGRAM_TEXT,
  deriveFx,
  firelineEndpoints,
  KIND_MAP,
  normalizeKind,
  pressureHz,
} from './theaterFx.ts'
import { THEATER_NODE_BY_BACKEND_KEY } from './theaterMap.ts'

const node = (key: string, holder: BattleTickNode['holder'], control = 0.5): BattleTickNode => ({
  node_key: key,
  holder,
  control,
})

const tick = (over: Partial<BattleTickPayload> = {}): BattleTickPayload => ({
  engagement_id: 'qgp-1',
  tick_no: 3,
  game_time: '1935-01-28T09:40',
  phase: 'ASSAULT',
  front_progress: 0.4,
  hq_threat: 40,
  hq_threat_causes: [],
  casualties: { red: 100, enemy: 90 },
  ammo_delta: {},
  morale_delta: {},
  nodes: [],
  units: [],
  events: [],
  interventions_available: [],
  is_final: false,
  ...over,
})

describe('KIND_MAP 两套 kind 归一', () => {
  it('后端大写集与规格 §9.6 小写集归一到同一 FxType', () => {
    expect(normalizeKind('CHARGE_WAVE')).toBe('WAVE')
    expect(normalizeKind('chuan_wave_started')).toBe('WAVE')
    expect(normalizeKind('COUNTER_CHARGE')).toBe('WAVE_BREAK')
    expect(normalizeKind('wave_repelled')).toBe('WAVE_BREAK')
    expect(normalizeKind('CROSSING_PREP')).toBe('FERRY_GLOW')
    expect(normalizeKind('crossing_prep_started')).toBe('FERRY_GLOW')
    expect(normalizeKind('REINFORCE_ARRIVED')).toBe('REINFORCE_FLASH')
    expect(normalizeKind('red2_arrived')).toBe('REINFORCE_FLASH')
    expect(normalizeKind('PHASE_CHANGE')).toBe('PHASE_PULSE')
  })

  it('未知 kind 返回 null 不抛；纯电文类不产视觉指令', () => {
    expect(normalizeKind('SOMETHING_NEW_FROM_BACKEND')).toBeNull()
    expect(normalizeKind('')).toBeNull()
    expect(normalizeKind('REINFORCE_ORDERED')).toBeNull()
    expect(normalizeKind('ASSAULT_ORDER')).toBeNull()
    expect(normalizeKind('WITHDRAW_ORDER')).toBeNull()
    // deriveFx 面对未知 kind 不抛、静默跳过
    const t = tick({ events: [{ offset_ms: 0, kind: 'UNKNOWN_KIND', node_key: 'loufengya' }] })
    expect(() => deriveFx(null, t, false)).not.toThrow()
    expect(deriveFx(null, t, false)).toEqual([])
  })

  it('KIND_MAP 目标 FxType 均为已知指令类型', () => {
    const legal = new Set([
      'WAVE',
      'WAVE_BREAK',
      'FERRY_GLOW',
      'REINFORCE_FLASH',
      'PHASE_PULSE',
      'FIRELINE_ON',
      'NODE_LOST',
      'CRISIS_FOCUS',
    ])
    for (const v of Object.values(KIND_MAP)) expect(legal.has(v)).toBe(true)
  })
})

describe('deriveFx 事件类', () => {
  it('五类事件映射 + offset_ms/node_key 透传', () => {
    const t = tick({
      events: [
        { offset_ms: 1200, kind: 'CHARGE_WAVE', node_key: 'loufengya' },
        { offset_ms: 400, kind: 'COUNTER_CHARGE', node_key: 'yongansi' },
        { offset_ms: 400, kind: 'CROSSING_PREP', node_key: 'ferry_road' },
        { offset_ms: 200, kind: 'REINFORCE_ARRIVED', node_key: 'qinggangpo' },
        { offset_ms: 0, kind: 'PHASE_CHANGE', node_key: 'qinggangpo' },
      ],
    })
    const fx = deriveFx(null, t, false)
    expect(fx.map((f) => f.type)).toEqual([
      'WAVE',
      'WAVE_BREAK',
      'FERRY_GLOW',
      'REINFORCE_FLASH',
      'PHASE_PULSE',
    ])
    expect(fx[0]).toMatchObject({ node_key: 'loufengya', offset_ms: 1200 })
    // id 含 tick_no，可作 React key
    expect(fx[0].id).toContain('3:')
  })

  it('同 type@node 去重（事件重复只出一条）', () => {
    const t = tick({
      events: [
        { offset_ms: 0, kind: 'CHARGE_WAVE', node_key: 'loufengya' },
        { offset_ms: 900, kind: 'chuan_wave_started', node_key: 'loufengya' },
      ],
    })
    expect(deriveFx(null, t, false)).toHaveLength(1)
  })
})

describe('deriveFx 差分类', () => {
  it('holder RED→CONTESTED 产 FIRELINE_ON；CONTESTED→CHUAN 产 NODE_LOST', () => {
    const prev = tick({ nodes: [node('yingpengding', 'RED'), node('loufengya', 'CONTESTED')] })
    const now = tick({ nodes: [node('yingpengding', 'CONTESTED'), node('loufengya', 'CHUAN')] })
    const fx = deriveFx(prev, now, false)
    expect(fx).toContainEqual(expect.objectContaining({ type: 'FIRELINE_ON', node_key: 'yingpengding' }))
    expect(fx).toContainEqual(expect.objectContaining({ type: 'NODE_LOST', node_key: 'loufengya' }))
  })

  it('无迁移 / prev 缺该节点 / 其他迁移方向不产差分指令', () => {
    const prev = tick({ nodes: [node('yingpengding', 'RED')] })
    // 同 holder 不产；CHUAN→CONTESTED（红方夺回中）不产 FIRELINE_ON；prev 无 red5_line 不产
    const now = tick({
      nodes: [node('yingpengding', 'RED'), node('red5_line', 'CONTESTED')],
    })
    expect(deriveFx(prev, now, false)).toEqual([])
    const prev2 = tick({ nodes: [node('loufengya', 'CHUAN')] })
    const now2 = tick({ nodes: [node('loufengya', 'CONTESTED')] })
    expect(deriveFx(prev2, now2, false)).toEqual([])
  })

  it('hq 首跨 WARNING_80 产 CRISIS_FOCUS（含直跳 BREACH_100 与首帧即 ≥80）', () => {
    const fx1 = deriveFx(tick({ hq_threat: 60 }), tick({ hq_threat: 85 }), false)
    expect(fx1).toContainEqual(expect.objectContaining({ type: 'CRISIS_FOCUS', node_key: 'hq_position' }))
    const fx2 = deriveFx(tick({ hq_threat: 60 }), tick({ hq_threat: 100 }), false)
    expect(fx2.some((f) => f.type === 'CRISIS_FOCUS')).toBe(true)
    // prev 为 null（首帧）也按 0 起算
    expect(deriveFx(null, tick({ hq_threat: 82 }), false).some((f) => f.type === 'CRISIS_FOCUS')).toBe(true)
  })

  it('危机一次性：crisisFired=true 不再产；band 内波动不再产', () => {
    expect(deriveFx(tick({ hq_threat: 60 }), tick({ hq_threat: 85 }), true)).toEqual([])
    // 已在 WARNING_80 band 内（85→92）不算首跨
    expect(
      deriveFx(tick({ hq_threat: 85 }), tick({ hq_threat: 92 }), false).some((f) => f.type === 'CRISIS_FOCUS'),
    ).toBe(false)
    // 未到 80 不产
    expect(deriveFx(tick({ hq_threat: 40 }), tick({ hq_threat: 79 }), false)).toEqual([])
  })
})

describe('pressureHz 承压闪烁频率', () => {
  it('drop*30，clamp [0,3]（≤3Hz 防光敏）', () => {
    expect(pressureHz(0.5, 0.5)).toBe(0) // 未降
    expect(pressureHz(0.4, 0.5)).toBe(0) // 回升 → 0
    expect(pressureHz(0.5, 0.45)).toBeCloseTo(1.5, 6)
    expect(pressureHz(0.5, 0.4)).toBeCloseTo(3, 6) // 恰好触顶
    expect(pressureHz(1, 0.2)).toBe(3) // 大跌 clamp 3
    expect(pressureHz(1, 0)).toBe(3)
  })
})

describe('ATTACK_AXIS 轴线表', () => {
  it('每段 from/to 都存在于 THEATER_NODE_BY_BACKEND_KEY', () => {
    for (const seg of ATTACK_AXIS) {
      expect(THEATER_NODE_BY_BACKEND_KEY[seg.from], `from=${seg.from}`).toBeDefined()
      expect(THEATER_NODE_BY_BACKEND_KEY[seg.to], `to=${seg.to}`).toBeDefined()
    }
  })

  it('axisPredecessor：入口无前驱，其余可回溯到敌来向', () => {
    expect(axisPredecessor('qinggangpo')).toBeNull()
    expect(axisPredecessor('yingpengding')).toBe('qinggangpo')
    expect(axisPredecessor('hq_position')).toBe('red5_line')
  })

  it('firelineEndpoints：未知键 null 不抛；入口节点自东侧图缘引入', () => {
    expect(firelineEndpoints('no_such_node')).toBeNull()
    const entrance = firelineEndpoints('qinggangpo')
    expect(entrance).not.toBeNull()
    expect(entrance!.x1).toBeGreaterThan(entrance!.x2) // 敌来向在东（x 更大）
    const lfy = firelineEndpoints('loufengya')
    expect(lfy).toMatchObject({
      x1: THEATER_NODE_BY_BACKEND_KEY.qinggangpo.x,
      y1: THEATER_NODE_BY_BACKEND_KEY.qinggangpo.y,
      x2: THEATER_NODE_BY_BACKEND_KEY.loufengya.x,
      y2: THEATER_NODE_BY_BACKEND_KEY.loufengya.y,
    })
  })
})

describe('危机急电常量（合规口径）', () => {
  it('正文与合规标注逐字（sandbox §9.3 / compliance §8）', () => {
    expect(CRISIS_TELEGRAM_TEXT).toBe('敌先头已迫近指挥所警戒线，请统帅席速决！')
    expect(CRISIS_TELEGRAM_NOTE).toBe('（剧情化系统电文，非史实原话）')
  })
})
