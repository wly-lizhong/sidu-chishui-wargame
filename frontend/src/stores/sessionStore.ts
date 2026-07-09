/**
 * sessionStore —— 当前战局：SessionOut + PlayerSnapshotOut（player_view）+ advance 动作。
 * WS state.patch(FULL) / 轮询 snapshot 都经 setSnapshot 收敛；last_event_seq 只取 max。
 */
import { create } from 'zustand'
import { ApiError, newIdempotencyKey } from '../api/client.ts'
import { advanceSession, getSession, getSnapshot } from '../api/game.ts'
import type {
  AdvanceOut,
  PlayerSnapshotOut,
  SessionOut,
  SessionStatus,
  SessionStatusPayload,
} from '../api/types.ts'

export interface SessionStoreState {
  sessionId: string | null
  session: SessionOut | null
  snapshot: PlayerSnapshotOut | null
  lastEventSeq: number
  wsStatus: string
  loading: boolean
  advancing: boolean
  error: string | null

  init: (sessionId: string) => Promise<void>
  refresh: () => Promise<void>
  setSnapshot: (snap: PlayerSnapshotOut) => void
  applySessionStatus: (p: SessionStatusPayload) => void
  bumpSeq: (seq: number | null | undefined) => void
  setWsStatus: (s: string) => void
  advance: () => Promise<AdvanceOut | null>
  setError: (e: string | null) => void
  reset: () => void
}

/** 快照只前进不后退（乱序/迟到帧防护）：以 latest_event_seq 判新旧 */
export function shouldReplaceSnapshot(
  current: PlayerSnapshotOut | null,
  incoming: PlayerSnapshotOut,
): boolean {
  if (!current) return true
  return incoming.latest_event_seq >= current.latest_event_seq
}

export const useSessionStore = create<SessionStoreState>()((set, get) => ({
  sessionId: null,
  session: null,
  snapshot: null,
  lastEventSeq: 0,
  wsStatus: 'idle',
  loading: false,
  advancing: false,
  error: null,

  init: async (sessionId: string) => {
    const prev = get().sessionId
    if (prev !== sessionId) {
      set({
        sessionId,
        session: null,
        snapshot: null,
        lastEventSeq: 0,
        error: null,
      })
    }
    set({ loading: true })
    try {
      const [s, snap] = await Promise.all([getSession(sessionId), getSnapshot(sessionId)])
      set({ session: s.session, loading: false })
      get().setSnapshot(snap)
      get().bumpSeq(s.session.latest_event_seq)
    } catch (e) {
      set({ loading: false, error: e instanceof Error ? e.message : String(e) })
    }
  },

  refresh: async () => {
    const id = get().sessionId
    if (!id) return
    try {
      const snap = await getSnapshot(id)
      get().setSnapshot(snap)
    } catch {
      /* 轮询失败静默，下一拍再试 */
    }
  },

  setSnapshot: (snap) => {
    const cur = get().snapshot
    if (!shouldReplaceSnapshot(cur, snap)) return
    set((st) => ({
      snapshot: snap,
      lastEventSeq: Math.max(st.lastEventSeq, snap.latest_event_seq),
      session: st.session
        ? {
            ...st.session,
            status: snap.session_status,
            current_turn: snap.turn,
            current_node_key: snap.node_key,
          }
        : st.session,
    }))
  },

  applySessionStatus: (p) => {
    set((st) => ({
      session: st.session
        ? {
            ...st.session,
            status: p.new_status,
            current_turn: p.turn,
            current_node_key: p.node_key,
          }
        : st.session,
      snapshot: st.snapshot
        ? { ...st.snapshot, session_status: p.new_status, turn: p.turn, node_key: p.node_key }
        : st.snapshot,
    }))
  },

  bumpSeq: (seq) => {
    if (seq === null || seq === undefined) return
    set((st) => ({ lastEventSeq: Math.max(st.lastEventSeq, seq) }))
  },

  setWsStatus: (s) => set({ wsStatus: s }),

  advance: async () => {
    const { sessionId, session, advancing } = get()
    if (!sessionId || !session || advancing) return null
    set({ advancing: true, error: null })
    try {
      const out = await advanceSession(
        sessionId,
        { expected_turn: session.current_turn, expected_status: session.status },
        newIdempotencyKey(),
      )
      set((st) => ({
        advancing: false,
        session: st.session
          ? { ...st.session, status: out.to_status as SessionStatus, current_turn: out.turn }
          : st.session,
      }))
      // 同步分支立即刷新快照；异步分支由 WS/轮询接管
      void get().refresh()
      return out
    } catch (e) {
      const msg =
        e instanceof ApiError ? `${e.message}` : e instanceof Error ? e.message : String(e)
      set({ advancing: false, error: msg })
      // 状态可能已被别处推进：刷新一次对齐
      void get().refresh()
      return null
    }
  },

  setError: (e) => set({ error: e }),

  reset: () =>
    set({
      sessionId: null,
      session: null,
      snapshot: null,
      lastEventSeq: 0,
      wsStatus: 'idle',
      loading: false,
      advancing: false,
      error: null,
    }),
}))
