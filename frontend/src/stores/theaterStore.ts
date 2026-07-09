/**
 * theaterStore —— 战术剧场播放器状态：tick 队列 / 播放状态 / 速度。
 * tick 来源：WS battle.tick 或轮询 events?after_seq 过滤 BATTLE_TICK。
 * 播放节奏基准 5s/tick @1×（sandbox-visual-spec §9.5）。
 */
import { create } from 'zustand'
import type { BattleTickEvent, BattleTickPayload } from '../api/types.ts'
import { deriveFx, type FxDirective } from '../game/theaterFx.ts'
import { normalizeSpeed } from '../game/theaterMap.ts'

export interface TheaterLogEntry {
  tick_no: number
  game_time: string
  kind: string
  text: string
}

/** 入队纯函数：按 tick_no 去重 + 升序 —— 供测试直接断言 */
export function enqueueTick(
  queue: BattleTickPayload[],
  incoming: BattleTickPayload,
  playedUpTo: number,
): BattleTickPayload[] {
  // 已播放过的 tick 不再入队（重连重放场景）
  if (incoming.tick_no <= playedUpTo) return queue
  if (queue.some((t) => t.tick_no === incoming.tick_no)) return queue
  return [...queue, incoming].sort((a, b) => a.tick_no - b.tick_no)
}

function logOf(tick: BattleTickPayload): TheaterLogEntry[] {
  return tick.events
    .filter((e: BattleTickEvent) => !!e.text)
    .map((e) => ({ tick_no: tick.tick_no, game_time: tick.game_time, kind: e.kind, text: e.text! }))
}

export interface TheaterStoreState {
  queue: BattleTickPayload[]
  current: BattleTickPayload | null
  /** 上一帧 tick（L2 差分演出用；skip/未开始时为 null） */
  prevTick: BattleTickPayload | null
  /** 本帧演出指令（deriveFx 产物；skipAll 直落终帧不产 fx） */
  currentFx: FxDirective[]
  /** 危机聚焦已触发（一次性，sandbox §9.3；reset 清） */
  crisisFired: boolean
  /** 已播放到的 tick_no（-1 = 未开始） */
  playedUpTo: number
  playing: boolean
  /** 演出速度倍率（THEATER_SPEEDS 四档，setSpeed 过 normalizeSpeed） */
  speed: number
  finished: boolean
  log: TheaterLogEntry[]
  playedInterventions: string[]

  enqueue: (tick: BattleTickPayload) => void
  playNext: () => void
  pause: () => void
  resume: () => void
  setSpeed: (s: number) => void
  skipAll: () => void
  markInterventionPlayed: (key: string) => void
  reset: () => void
}

export const useTheaterStore = create<TheaterStoreState>()((set, get) => ({
  queue: [],
  current: null,
  prevTick: null,
  currentFx: [],
  crisisFired: false,
  playedUpTo: -1,
  playing: true,
  speed: 1,
  finished: false,
  log: [],
  playedInterventions: [],

  enqueue: (tick) => {
    set((st) => ({ queue: enqueueTick(st.queue, tick, st.playedUpTo) }))
  },

  playNext: () => {
    const { queue, finished } = get()
    if (finished || queue.length === 0) return
    const [next, ...rest] = queue
    set((st) => {
      const fx = deriveFx(st.current, next, st.crisisFired)
      return {
        queue: rest,
        current: next,
        prevTick: st.current,
        currentFx: fx,
        crisisFired: st.crisisFired || fx.some((f) => f.type === 'CRISIS_FOCUS'),
        playedUpTo: next.tick_no,
        log: [...st.log, ...logOf(next)].slice(-200),
        finished: next.is_final,
        playing: next.is_final ? false : st.playing,
      }
    })
  },

  pause: () => set({ playing: false }),
  resume: () => set({ playing: true }),
  setSpeed: (s) => set({ speed: normalizeSpeed(s) }),

  /** 跳过演出：一次性吃完队列，直接落到最后一帧（不产 fx，不做差分演出） */
  skipAll: () => {
    const { queue } = get()
    if (queue.length === 0) return
    const last = queue[queue.length - 1]
    const allLogs = queue.flatMap(logOf)
    set((st) => ({
      queue: [],
      current: last,
      prevTick: null,
      currentFx: [],
      playedUpTo: last.tick_no,
      log: [...st.log, ...allLogs].slice(-200),
      finished: st.finished || last.is_final,
    }))
  },

  markInterventionPlayed: (key) =>
    set((st) => ({
      playedInterventions: st.playedInterventions.includes(key)
        ? st.playedInterventions
        : [...st.playedInterventions, key],
    })),

  reset: () =>
    set({
      queue: [],
      current: null,
      prevTick: null,
      currentFx: [],
      crisisFired: false,
      playedUpTo: -1,
      playing: true,
      speed: 1,
      finished: false,
      log: [],
      playedInterventions: [],
    }),
}))
