/**
 * classifyReplayEvent 分支覆盖：TICK/TELEGRAM/INTEL_VERIFIED/STATUS/NOOP，
 * 未知 event_type 与畸形输入一律 NOOP 且不抛（前向兼容纪律）。
 */
import { describe, expect, it } from 'vitest'
import type { BattleTickPayload } from '../api/types.ts'
import { classifyReplayEvent } from './replayApply.ts'

const tickPayload = (no: number): BattleTickPayload => ({
  engagement_id: 'qgp-1',
  tick_no: no,
  game_time: '1935-01-28T09:40',
  phase: 'ASSAULT',
  front_progress: 0.4,
  hq_threat: 55,
  hq_threat_causes: [],
  casualties: { red: 100, enemy: 90 },
  ammo_delta: {},
  morale_delta: {},
  nodes: [],
  units: [],
  events: [],
  interventions_available: [],
  is_final: false,
})

const frame = (event_type: string, payload: unknown = {}) => ({
  seq: 42,
  turn: 3,
  event_type,
  actor: 'RULE_ENGINE',
  visibility: 'PLAYER',
  payload,
  caused_by_seq: null,
  created_at: '2026-01-01T00:00:00Z',
})

describe('classifyReplayEvent', () => {
  it('BATTLE_TICK → TICK 且 payload 直通', () => {
    const p = tickPayload(7)
    const act = classifyReplayEvent(frame('BATTLE_TICK', p))
    expect(act.kind).toBe('TICK')
    if (act.kind === 'TICK') {
      expect(act.payload.tick_no).toBe(7)
      expect(act.payload).toBe(p)
    }
  })

  it('BATTLE_TICK 但 payload 缺失/非对象 → NOOP（防御，不抛）', () => {
    expect(classifyReplayEvent(frame('BATTLE_TICK', null)).kind).toBe('NOOP')
    expect(classifyReplayEvent(frame('BATTLE_TICK', 'oops')).kind).toBe('NOOP')
  })

  it('TELEGRAM_SENT → TELEGRAM', () => {
    expect(classifyReplayEvent(frame('TELEGRAM_SENT', { telegram_id: 12 })).kind).toBe('TELEGRAM')
  })

  it('INTEL_VERIFIED → 携 intel_report_id；缺失时 id=null', () => {
    const act = classifyReplayEvent(frame('INTEL_VERIFIED', { intel_report_id: 'r1' }))
    expect(act).toEqual({ kind: 'INTEL_VERIFIED', id: 'r1' })
    const noId = classifyReplayEvent(frame('INTEL_VERIFIED', {}))
    expect(noId).toEqual({ kind: 'INTEL_VERIFIED', id: null })
    const badId = classifyReplayEvent(frame('INTEL_VERIFIED', { intel_report_id: 99 }))
    expect(badId).toEqual({ kind: 'INTEL_VERIFIED', id: null })
  })

  it('SESSION_FINISHED / TURN_RESOLVED / PLAYER_RELIEVED → STATUS', () => {
    for (const et of ['SESSION_FINISHED', 'TURN_RESOLVED', 'PLAYER_RELIEVED']) {
      expect(classifyReplayEvent(frame(et)).kind).toBe('STATUS')
    }
  })

  it('基础集内其他事件与未知新事件 → NOOP 不抛', () => {
    for (const et of ['ORDER_ACCEPTED', 'WEATHER_CHANGED', 'HQ_THREAT_CHANGED', 'FUTURE_EVENT_X']) {
      expect(() => classifyReplayEvent(frame(et))).not.toThrow()
      expect(classifyReplayEvent(frame(et)).kind).toBe('NOOP')
    }
  })

  it('畸形输入（null/标量/缺 event_type/event_type 非字符串）→ NOOP 不抛', () => {
    for (const bad of [null, undefined, 42, 'str', true, {}, { event_type: 5 }, { payload: {} }]) {
      expect(() => classifyReplayEvent(bad)).not.toThrow()
      expect(classifyReplayEvent(bad).kind).toBe('NOOP')
    }
  })
})
