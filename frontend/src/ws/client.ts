/**
 * WebSocket 客户端 —— api-contract §4：
 * - URL /ws/sessions/{id}（token 不进 URL）
 * - 首帧 {"type":"auth","token":...,"last_event_seq":N}（5s 内）
 * - 心跳：应答服务端 ping；前台 25s 主动 ping
 * - 断线重连带 last_event_seq；连接失败自动降级为 5s 轮询（M1 兜底，由调用方提供 poll 回调）
 * - 乱序容忍：last_event_seq 只取 max
 */
import type { WsEnvelope } from '../api/types.ts'

export interface GameSocketHandlers {
  /** 任一业务消息（含 event.replay），按 type 分发由上层做 */
  onMessage: (msg: WsEnvelope) => void
  /** 连接/降级状态变化 */
  onStatusChange?: (status: GameSocketStatus) => void
  /** 降级轮询节拍（连接不可用期间每 pollIntervalMs 调一次） */
  onPollTick?: () => void
}

export type GameSocketStatus = 'connecting' | 'open' | 'reconnecting' | 'polling' | 'closed'

/** 乱序容忍：游标只取 max（api-contract §4.2） */
export function nextEventSeq(current: number, incoming: number | null | undefined): number {
  if (incoming === null || incoming === undefined) return current
  return Math.max(current, incoming)
}

const seqStorageKey = (sessionId: string) => `sdcs_les_${sessionId}`

export function loadLastEventSeq(sessionId: string): number {
  try {
    const v = localStorage.getItem(seqStorageKey(sessionId))
    return v ? Number(v) || 0 : 0
  } catch {
    return 0
  }
}

export function saveLastEventSeq(sessionId: string, seq: number): void {
  try {
    localStorage.setItem(seqStorageKey(sessionId), String(seq))
  } catch {
    /* ignore */
  }
}

export class GameSocket {
  private sessionId: string
  private token: string
  private handlers: GameSocketHandlers
  private ws: WebSocket | null = null
  private lastEventSeq: number
  private status: GameSocketStatus = 'closed'
  private closedByUser = false
  private retryCount = 0
  private pingTimer: ReturnType<typeof setInterval> | null = null
  private pollTimer: ReturnType<typeof setInterval> | null = null
  private reconnectTimer: ReturnType<typeof setTimeout> | null = null
  private pollIntervalMs = 5000

  constructor(sessionId: string, token: string, handlers: GameSocketHandlers) {
    this.sessionId = sessionId
    this.token = token
    this.handlers = handlers
    this.lastEventSeq = loadLastEventSeq(sessionId)
  }

  get currentSeq(): number {
    return this.lastEventSeq
  }

  bumpSeq(seq: number | null | undefined): void {
    const next = nextEventSeq(this.lastEventSeq, seq)
    if (next !== this.lastEventSeq) {
      this.lastEventSeq = next
      saveLastEventSeq(this.sessionId, next)
    }
  }

  connect(): void {
    this.closedByUser = false
    this.open()
  }

  private setStatus(s: GameSocketStatus): void {
    if (this.status === s) return
    this.status = s
    this.handlers.onStatusChange?.(s)
  }

  private open(): void {
    this.clearTimers(false)
    this.setStatus(this.retryCount === 0 ? 'connecting' : 'reconnecting')
    const proto = location.protocol === 'https:' ? 'wss' : 'ws'
    let ws: WebSocket
    try {
      ws = new WebSocket(`${proto}://${location.host}/ws/sessions/${this.sessionId}`)
    } catch {
      this.scheduleRetry()
      return
    }
    this.ws = ws

    ws.onopen = () => {
      ws.send(
        JSON.stringify({ type: 'auth', token: this.token, last_event_seq: this.lastEventSeq }),
      )
    }

    ws.onmessage = (ev: MessageEvent) => {
      let msg: WsEnvelope
      try {
        msg = JSON.parse(String(ev.data)) as WsEnvelope
      } catch {
        return
      }
      if (msg.type === 'ping') {
        ws.send(JSON.stringify({ type: 'pong' }))
        return
      }
      if (msg.type === 'pong') return
      if (msg.type === 'auth.ok') {
        this.retryCount = 0
        this.stopPolling()
        this.setStatus('open')
        this.startHeartbeat()
      }
      this.bumpSeq(msg.event_seq)
      this.handlers.onMessage(msg)
    }

    ws.onclose = () => {
      this.ws = null
      this.stopHeartbeat()
      if (!this.closedByUser) this.scheduleRetry()
    }

    ws.onerror = () => {
      // onclose 会跟着触发，统一在 onclose 里处理
    }
  }

  /** 断线：进入降级轮询 + 指数退避重连（M1 兜底策略） */
  private scheduleRetry(): void {
    if (this.closedByUser) return
    this.retryCount += 1
    this.startPolling()
    const delay = Math.min(15000, 1000 * 2 ** Math.min(this.retryCount, 4))
    this.reconnectTimer = setTimeout(() => this.open(), delay)
  }

  private startPolling(): void {
    if (this.pollTimer) return
    this.setStatus('polling')
    // 立刻打一发，随后每 5s 一次
    this.handlers.onPollTick?.()
    this.pollTimer = setInterval(() => this.handlers.onPollTick?.(), this.pollIntervalMs)
  }

  private stopPolling(): void {
    if (this.pollTimer) {
      clearInterval(this.pollTimer)
      this.pollTimer = null
    }
  }

  private startHeartbeat(): void {
    this.stopHeartbeat()
    this.pingTimer = setInterval(() => {
      if (this.ws && this.ws.readyState === WebSocket.OPEN) {
        this.ws.send(JSON.stringify({ type: 'ping' }))
      }
    }, 25000)
  }

  private stopHeartbeat(): void {
    if (this.pingTimer) {
      clearInterval(this.pingTimer)
      this.pingTimer = null
    }
  }

  private clearTimers(includePoll: boolean): void {
    if (this.reconnectTimer) {
      clearTimeout(this.reconnectTimer)
      this.reconnectTimer = null
    }
    this.stopHeartbeat()
    if (includePoll) this.stopPolling()
  }

  close(): void {
    this.closedByUser = true
    this.clearTimers(true)
    if (this.ws) {
      try {
        this.ws.close(1000)
      } catch {
        /* ignore */
      }
      this.ws = null
    }
    this.setStatus('closed')
  }
}
