/**
 * 冒烟：store 纯函数 reducer —— 电报合并/未读、tick 入队、快照新旧判定、WS 游标、
 * 新手文案阈值、下令状态机（选中→选点→确认卡草稿）。
 */
import { describe, expect, it } from 'vitest'
import type { BattleTickPayload, PlayerSnapshotOut, TelegramOut } from '../api/types.ts'
import { noviceMorale, noviceSignal } from '../game/noviceText.ts'
import { normalizeSpeed, THEATER_SPEEDS } from '../game/theaterMap.ts'
import { nextEventSeq } from '../ws/client.ts'
import { useOrderUiStore } from './orderUiStore.ts'
import { shouldReplaceSnapshot } from './sessionStore.ts'
import { countUnread, mergeTelegrams } from './telegramStore.ts'
import { enqueueTick, useTheaterStore } from './theaterStore.ts'

const tg = (id: number, read = false): TelegramOut => ({
  id,
  turn: 1,
  kind: 'COMMANDER_REPLY',
  sender_commander_key: 'peng_dehuai',
  sender_label: '彭德怀',
  body_md: `电文${id}`,
  payload: {},
  historical_note: '剧情化回电，非史实原话',
  claim_refs: [],
  order_id: null,
  intel_report_id: null,
  council_meeting_id: null,
  is_read: read,
  created_at: 'x',
})

const tick = (no: number, isFinal = false): BattleTickPayload => ({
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
  is_final: isFinal,
})

describe('telegramStore reducer', () => {
  it('mergeTelegrams 按 id 去重升序，新值覆盖旧值', () => {
    const merged = mergeTelegrams([tg(1), tg(3)], [tg(2), tg(3, true)])
    expect(merged.map((t) => t.id)).toEqual([1, 2, 3])
    expect(merged[2].is_read).toBe(true)
  })

  it('countUnread 只数未读', () => {
    expect(countUnread([tg(1), tg(2, true), tg(3)])).toBe(2)
  })
})

describe('theaterStore.enqueueTick', () => {
  it('按 tick_no 去重 + 升序；已播放过的不再入队', () => {
    let q = enqueueTick([], tick(2), -1)
    q = enqueueTick(q, tick(1), -1)
    q = enqueueTick(q, tick(2), -1) // 重复
    q = enqueueTick(q, tick(0), 0) // 已播放（playedUpTo=0）
    expect(q.map((t) => t.tick_no)).toEqual([1, 2])
  })
})

describe('theaterMap.normalizeSpeed（变速四档，非法落 1）', () => {
  it('THEATER_SPEEDS 四档原样通过', () => {
    expect([...THEATER_SPEEDS]).toEqual([0.5, 1, 2, 4])
    for (const s of THEATER_SPEEDS) expect(normalizeSpeed(s)).toBe(s)
  })
  it('非法/越界/NaN 一律落 1', () => {
    expect(normalizeSpeed(3)).toBe(1)
    expect(normalizeSpeed(0)).toBe(1)
    expect(normalizeSpeed(-2)).toBe(1)
    expect(normalizeSpeed(8)).toBe(1)
    expect(normalizeSpeed(Number.NaN)).toBe(1)
  })
})

describe('theaterStore L2：setSpeed 归一 + playNext 产 fx + 危机一次性 + skipAll 不产 fx', () => {
  it('setSpeed 过 normalizeSpeed', () => {
    useTheaterStore.getState().setSpeed(3)
    expect(useTheaterStore.getState().speed).toBe(1)
    useTheaterStore.getState().setSpeed(0.5)
    expect(useTheaterStore.getState().speed).toBe(0.5)
    useTheaterStore.getState().reset()
  })

  it('playNext 计算 deriveFx：hq 首跨 80 产 CRISIS_FOCUS 且 crisisFired 置位、之后不再产', () => {
    const st = useTheaterStore.getState()
    st.reset()
    st.enqueue({ ...tick(0), hq_threat: 85 })
    useTheaterStore.getState().playNext()
    let s = useTheaterStore.getState()
    expect(s.crisisFired).toBe(true)
    expect(s.currentFx.some((f) => f.type === 'CRISIS_FOCUS')).toBe(true)
    expect(s.prevTick).toBeNull() // 首帧无前帧

    s.enqueue({ ...tick(1), hq_threat: 92 })
    useTheaterStore.getState().playNext()
    s = useTheaterStore.getState()
    expect(s.currentFx.some((f) => f.type === 'CRISIS_FOCUS')).toBe(false)
    expect(s.prevTick?.tick_no).toBe(0)
    useTheaterStore.getState().reset()
    expect(useTheaterStore.getState().crisisFired).toBe(false)
  })

  it('skipAll 直落终帧：currentFx 清空不产演出', () => {
    const st = useTheaterStore.getState()
    st.reset()
    st.enqueue({ ...tick(0), hq_threat: 85 })
    st.enqueue({ ...tick(1), hq_threat: 92, is_final: true })
    useTheaterStore.getState().skipAll()
    const s = useTheaterStore.getState()
    expect(s.current?.tick_no).toBe(1)
    expect(s.finished).toBe(true)
    expect(s.currentFx).toEqual([])
    expect(s.prevTick).toBeNull()
    useTheaterStore.getState().reset()
  })
})

describe('sessionStore.shouldReplaceSnapshot（乱序/迟到帧防护）', () => {
  const snap = (seq: number) =>
    ({ latest_event_seq: seq }) as unknown as PlayerSnapshotOut
  it('空快照直接接受；旧帧拒绝、新帧接受', () => {
    expect(shouldReplaceSnapshot(null, snap(5))).toBe(true)
    expect(shouldReplaceSnapshot(snap(10), snap(9))).toBe(false)
    expect(shouldReplaceSnapshot(snap(10), snap(10))).toBe(true)
    expect(shouldReplaceSnapshot(snap(10), snap(12))).toBe(true)
  })
})

describe('ws 游标（api-contract §4.2 乱序容忍取 max）', () => {
  it('nextEventSeq 只前进不后退，null 不变', () => {
    expect(nextEventSeq(10, 12)).toBe(12)
    expect(nextEventSeq(10, 8)).toBe(10)
    expect(nextEventSeq(10, null)).toBe(10)
    expect(nextEventSeq(10, undefined)).toBe(10)
  })
})

describe('noviceText 阈值（sandbox §2.2 映射表）', () => {
  it('士气 <25 = 濒溃（与失败条件对齐）', () => {
    expect(noviceMorale(24).text).toBe('士气濒溃')
    expect(noviceMorale(25).text).toBe('士气低落')
    expect(noviceMorale(75).text).toBe('士气高昂')
  })
  it('机要科余量档位', () => {
    expect(noviceSignal(6).text).toBe('通信从容')
    expect(noviceSignal(0).text).toBe('机要科超载')
  })
})

describe('orderUiStore 下令状态机', () => {
  it('未选单位按动作 → 提示；选中后选点 → 生成草稿；再次选点只改目标', () => {
    const s = useOrderUiStore.getState()
    s.clear()
    s.pressAction('ATTACK')
    expect(useOrderUiStore.getState().notice).toContain('先')
    expect(useOrderUiStore.getState().draft).toBeNull()

    s.selectUnit('red_3_corps')
    s.pressAction('ATTACK')
    expect(useOrderUiStore.getState().pendingAction).toBe('ATTACK')
    s.pickLocation('qinggangpo')
    const draft1 = useOrderUiStore.getState().draft
    expect(draft1).toMatchObject({
      unitId: 'red_3_corps',
      action: 'ATTACK',
      locationId: 'qinggangpo',
      via: 'BUTTON',
    })

    // 确认卡打开期间再点地点：只更新目标，不重置动作
    s.pickLocation('yingpengding')
    const draft2 = useOrderUiStore.getState().draft
    expect(draft2).toMatchObject({ action: 'ATTACK', locationId: 'yingpengding' })

    // 无目标动作直接出确认卡
    s.clear()
    s.selectUnit('red_5_corps')
    s.pressAction('REST')
    expect(useOrderUiStore.getState().draft).toMatchObject({
      unitId: 'red_5_corps',
      action: 'REST',
      locationId: null,
    })
    s.clear()
  })
})
