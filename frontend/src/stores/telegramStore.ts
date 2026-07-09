/**
 * telegramStore —— 电报中心 D1 收发流：列表（按 id 升序、去重合并）+ 未读数。
 * 数据来源：GET telegrams 分页 / WS telegram.new / 轮询增量补齐。
 */
import { create } from 'zustand'
import { getTelegrams, markTelegramsRead } from '../api/game.ts'
import type { TelegramOut } from '../api/types.ts'

/** 纯函数合并：按 id 去重（新值覆盖旧值），升序排列 —— 供测试直接断言 */
export function mergeTelegrams(existing: TelegramOut[], incoming: TelegramOut[]): TelegramOut[] {
  if (incoming.length === 0) return existing
  const byId = new Map<number, TelegramOut>()
  for (const t of existing) byId.set(t.id, t)
  for (const t of incoming) byId.set(t.id, t)
  return [...byId.values()].sort((a, b) => a.id - b.id)
}

export function countUnread(items: TelegramOut[]): number {
  return items.reduce((n, t) => (t.is_read ? n : n + 1), 0)
}

export interface TelegramStoreState {
  items: TelegramOut[]
  unread: number
  latestId: number
  loading: boolean

  loadInitial: (sessionId: string) => Promise<void>
  pollIncremental: (sessionId: string) => Promise<void>
  add: (t: TelegramOut) => void
  merge: (incoming: TelegramOut[]) => void
  markAllRead: (sessionId: string) => Promise<void>
  reset: () => void
}

export const useTelegramStore = create<TelegramStoreState>()((set, get) => ({
  items: [],
  unread: 0,
  latestId: 0,
  loading: false,

  loadInitial: async (sessionId) => {
    set({ loading: true })
    try {
      const out = await getTelegrams(sessionId, 0)
      get().merge(out.items)
    } catch {
      /* 静默：进场失败由轮询兜底 */
    } finally {
      set({ loading: false })
    }
  },

  pollIncremental: async (sessionId) => {
    try {
      const out = await getTelegrams(sessionId, get().latestId)
      if (out.items.length > 0) get().merge(out.items)
    } catch {
      /* 静默 */
    }
  },

  add: (t) => get().merge([t]),

  merge: (incoming) => {
    set((st) => {
      const items = mergeTelegrams(st.items, incoming)
      return {
        items,
        unread: countUnread(items),
        latestId: items.length > 0 ? items[items.length - 1].id : st.latestId,
      }
    })
  },

  markAllRead: async (sessionId) => {
    const { items, latestId } = get()
    if (items.length === 0 || countUnread(items) === 0) return
    set({
      items: items.map((t) => (t.is_read ? t : { ...t, is_read: true })),
      unread: 0,
    })
    try {
      await markTelegramsRead(sessionId, latestId)
    } catch {
      /* 已读回写失败不回滚（幂等，下次再报） */
    }
  },

  reset: () => set({ items: [], unread: 0, latestId: 0, loading: false }),
}))
