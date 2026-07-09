/**
 * WS 连接管理单例 —— 把 GameSocket 消息分发进各 store；
 * 连接失败/断线期间自动降级为 5s 轮询 snapshot + telegrams（+ BATTLE_TICK 事件）。
 * 页面路由切换（战略桌 ↔ 剧场 ↔ 会议）复用同一连接。
 */
import { tokenStorage } from '../api/client.ts'
import { getEvents } from '../api/game.ts'
import type {
  BattleTickPayload,
  SessionStatusPayload,
  StatePatchPayload,
  TelegramOut,
  WsEnvelope,
} from '../api/types.ts'
import { useSessionStore } from '../stores/sessionStore.ts'
import { useTelegramStore } from '../stores/telegramStore.ts'
import { useTheaterStore } from '../stores/theaterStore.ts'
import { GameSocket } from './client.ts'
import { classifyReplayEvent } from './replayApply.ts'

// ---- 轻量事件总线（council.message / commander.typing / safety.warning 等页面级订阅） ----

type BusHandler = (msg: WsEnvelope) => void
const busHandlers = new Map<string, Set<BusHandler>>()

export function onWsMessage(type: string, handler: BusHandler): () => void {
  let set = busHandlers.get(type)
  if (!set) {
    set = new Set()
    busHandlers.set(type, set)
  }
  set.add(handler)
  return () => {
    set.delete(handler)
  }
}

function emit(msg: WsEnvelope): void {
  const set = busHandlers.get(msg.type)
  if (set) for (const h of set) h(msg)
}

// ---- 单例连接 ----

let socket: GameSocket | null = null
let connectedSessionId: string | null = null
/** 轮询时 BATTLE_TICK 事件游标（与 lastEventSeq 独立，防止漏 tick） */
let tickPollSeq = 0
/** 本轮 event.replay 补发中出现过状态类帧（终局/回合结算/解职）→ done 时需二次 refresh */
let replayNeedRefresh = false

function handleMessage(msg: WsEnvelope): void {
  const session = useSessionStore.getState()
  const telegrams = useTelegramStore.getState()
  const theater = useTheaterStore.getState()

  switch (msg.type) {
    case 'auth.ok': {
      session.setWsStatus('open')
      // resync 或首连：全量对齐一次
      void session.refresh()
      break
    }
    case 'state.patch': {
      const p = msg.payload as StatePatchPayload
      if (p.mode === 'FULL' && p.snapshot) session.setSnapshot(p.snapshot)
      break
    }
    case 'telegram.new': {
      telegrams.add(msg.payload as TelegramOut)
      break
    }
    case 'battle.tick': {
      const p = msg.payload as BattleTickPayload
      theater.enqueue(p)
      if (msg.event_seq) tickPollSeq = Math.max(tickPollSeq, msg.event_seq)
      break
    }
    case 'session.status': {
      session.applySessionStatus(msg.payload as SessionStatusPayload)
      break
    }
    case 'event.replay': {
      // 补发事实帧逐帧分类落地（电文正文不在帧内，仍靠 telegrams 轮询/分页补）
      const act = classifyReplayEvent(msg.payload)
      if (act.kind === 'TICK') {
        // enqueueTick 按 tick_no 去重，重复补发天然幂等
        theater.enqueue(act.payload)
        if (msg.event_seq) tickPollSeq = Math.max(tickPollSeq, msg.event_seq)
      } else if (act.kind === 'INTEL_VERIFIED') {
        // 扩展点：intelUiStore（F2 并行在建）接线后在此按 act.id 标记情报已核实（集成阶段接线）
      } else if (act.kind === 'STATUS') {
        // auth.ok 的 refresh 发生在补发前，终局/结算帧可能在补发中 → done 时二次对齐
        replayNeedRefresh = true
      }
      break
    }
    case 'event.replay.done': {
      if (session.sessionId) void telegrams.pollIncremental(session.sessionId)
      if (replayNeedRefresh) {
        replayNeedRefresh = false
        void session.refresh()
      }
      break
    }
    default:
      break
  }
  session.bumpSeq(msg.event_seq)
  emit(msg)
}

/** 降级轮询（api-contract 无 WS 时的 M1 兜底）：snapshot + telegrams 增量 + BATTLE_TICK 事件 */
async function pollOnce(): Promise<void> {
  const session = useSessionStore.getState()
  const id = session.sessionId
  if (!id) return
  await session.refresh()
  await useTelegramStore.getState().pollIncremental(id)
  // 剧场演出中（或即将进入）补 tick
  const status = useSessionStore.getState().session?.status
  if (status === 'BATTLE_THEATER' || status === 'RESOLVING') {
    try {
      const out = await getEvents(id, tickPollSeq, 'BATTLE_TICK', 100)
      for (const ev of out.items) {
        useTheaterStore.getState().enqueue(ev.payload as unknown as BattleTickPayload)
      }
      tickPollSeq = Math.max(tickPollSeq, out.latest_seq)
    } catch {
      /* 静默 */
    }
  }
}

/** 确保对指定 session 建立连接（重复调用幂等；换局自动重建） */
export function ensureGameConnection(sessionId: string): void {
  if (socket && connectedSessionId === sessionId) return
  disconnectGame()
  const token = tokenStorage.get()
  if (!token) return
  connectedSessionId = sessionId
  tickPollSeq = 0
  replayNeedRefresh = false
  socket = new GameSocket(sessionId, token, {
    onMessage: handleMessage,
    onStatusChange: (s) => useSessionStore.getState().setWsStatus(s),
    onPollTick: () => void pollOnce(),
  })
  socket.connect()
}

export function disconnectGame(): void {
  if (socket) {
    socket.close()
    socket = null
  }
  connectedSessionId = null
}

/** 剧场页开场回补历史 tick（WS 中途加入 / 纯轮询模式都适用） */
export async function backfillBattleTicks(sessionId: string): Promise<void> {
  try {
    const out = await getEvents(sessionId, 0, 'BATTLE_TICK', 500)
    for (const ev of out.items) {
      useTheaterStore.getState().enqueue(ev.payload as unknown as BattleTickPayload)
    }
    tickPollSeq = Math.max(tickPollSeq, out.latest_seq)
  } catch {
    /* 静默 */
  }
}
