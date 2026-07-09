/**
 * REST 客户端 —— api-contract §1 全局约定的前端落地：
 * - BASE = /api（vite dev 代理到 :8000）
 * - 游客 token localStorage 持久化（gt_ 前缀，原文仅签发时返回一次）
 * - 统一错误信封解析（{error:{code,message,detail,request_id}}）→ ApiError
 * - Idempotency-Key 由 crypto.randomUUID() 生成（每个用户意图一个 key，重试复用）
 */
import type { ErrorEnvelope, GuestAuthOut } from './types.ts'

export const API_BASE = '/api'

const TOKEN_KEY = 'sdcs_guest_token'
const FP_KEY = 'sdcs_device_fp'

// ---- 安全存储封装（node 测试环境无 localStorage 时退化为内存 Map） ----

const memStore = new Map<string, string>()

function storageGet(key: string): string | null {
  try {
    if (typeof localStorage !== 'undefined') return localStorage.getItem(key)
  } catch {
    /* ignore */
  }
  return memStore.get(key) ?? null
}

function storageSet(key: string, value: string): void {
  try {
    if (typeof localStorage !== 'undefined') {
      localStorage.setItem(key, value)
      return
    }
  } catch {
    /* ignore */
  }
  memStore.set(key, value)
}

function storageRemove(key: string): void {
  try {
    if (typeof localStorage !== 'undefined') localStorage.removeItem(key)
  } catch {
    /* ignore */
  }
  memStore.delete(key)
}

/** 游客 token 持久化访问器 */
export const tokenStorage = {
  get(): string | null {
    return storageGet(TOKEN_KEY)
  },
  set(token: string): void {
    storageSet(TOKEN_KEY, token)
  },
  clear(): void {
    storageRemove(TOKEN_KEY)
  },
}

/** 幂等键：每次用户意图生成一个（重试复用同 key，新意图换 key） */
export function newIdempotencyKey(): string {
  return crypto.randomUUID()
}

/** 设备指纹（M1 简版：首次生成随机串并持久化，服务端只存 sha256） */
export function getDeviceFingerprint(): string {
  let fp = storageGet(FP_KEY)
  if (!fp) {
    fp = `fp_${crypto.randomUUID().replace(/-/g, '')}`
    storageSet(FP_KEY, fp)
  }
  return fp
}

// ---- 统一错误 ----

export class ApiError extends Error {
  code: string
  status: number
  detail: Record<string, unknown>
  requestId: string | null

  constructor(
    status: number,
    code: string,
    message: string,
    detail: Record<string, unknown> = {},
    requestId: string | null = null,
  ) {
    super(message)
    this.name = 'ApiError'
    this.status = status
    this.code = code
    this.detail = detail
    this.requestId = requestId
  }
}

/** 从非 2xx 响应体解析错误信封（解析失败给通用码） */
export function parseErrorEnvelope(status: number, body: unknown): ApiError {
  const env = body as Partial<ErrorEnvelope> | null
  const err = env && typeof env === 'object' ? env.error : undefined
  if (err && typeof err.code === 'string') {
    return new ApiError(
      status,
      err.code,
      typeof err.message === 'string' ? err.message : `请求失败（HTTP ${status}）`,
      (err.detail as Record<string, unknown>) ?? {},
      typeof err.request_id === 'string' ? err.request_id : null,
    )
  }
  return new ApiError(status, 'HTTP_ERROR', `请求失败（HTTP ${status}）`)
}

export interface ApiFetchOptions {
  method?: 'GET' | 'POST' | 'PATCH' | 'DELETE'
  body?: unknown
  idempotencyKey?: string
  /** 豁免端点（auth/guest、公开回放）不带 Authorization */
  noAuth?: boolean
  signal?: AbortSignal
}

/**
 * 统一 fetch 封装。非 2xx 抛 ApiError；204/空体返回 undefined。
 * 401 时清除本地 token（下次进入重新签发游客身份）。
 */
export async function apiFetch<T>(path: string, opts: ApiFetchOptions = {}): Promise<T> {
  const headers: Record<string, string> = {
    'X-Request-Id': crypto.randomUUID(),
  }
  if (!opts.noAuth) {
    const token = tokenStorage.get()
    if (token) headers['Authorization'] = `Bearer ${token}`
  }
  if (opts.body !== undefined) headers['Content-Type'] = 'application/json'
  if (opts.idempotencyKey) headers['Idempotency-Key'] = opts.idempotencyKey

  const resp = await fetch(`${API_BASE}${path}`, {
    method: opts.method ?? (opts.body !== undefined ? 'POST' : 'GET'),
    headers,
    body: opts.body !== undefined ? JSON.stringify(opts.body) : undefined,
    signal: opts.signal,
  })

  let data: unknown = undefined
  const text = await resp.text()
  if (text) {
    try {
      data = JSON.parse(text)
    } catch {
      data = undefined
    }
  }

  if (!resp.ok) {
    const err = parseErrorEnvelope(resp.status, data)
    if (resp.status === 401) tokenStorage.clear()
    throw err
  }
  return data as T
}

/**
 * 确保存在游客 token：无则 POST /api/auth/guest 签发并持久化。
 * 返回 token 原文。
 */
export async function ensureGuestToken(): Promise<string> {
  const existing = tokenStorage.get()
  if (existing) return existing
  const out = await apiFetch<GuestAuthOut>('/auth/guest', {
    method: 'POST',
    noAuth: true,
    body: {
      device_fingerprint: getDeviceFingerprint(),
      user_agent_summary:
        typeof navigator !== 'undefined' ? navigator.userAgent.slice(0, 200) : 'test',
    },
  })
  tokenStorage.set(out.token)
  return out.token
}
