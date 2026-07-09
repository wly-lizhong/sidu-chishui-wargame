/**
 * 冒烟：api client —— 游客 token 持久化 / 幂等键生成 / 错误信封解析。
 * node 环境无 localStorage，client 内部退化为内存存储（同一进程内语义等价）。
 */
import { afterEach, describe, expect, it, vi } from 'vitest'
import {
  ApiError,
  ensureGuestToken,
  newIdempotencyKey,
  parseErrorEnvelope,
  tokenStorage,
} from './client.ts'

function jsonResponse(status: number, body: unknown): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  })
}

afterEach(() => {
  tokenStorage.clear()
  vi.unstubAllGlobals()
})

describe('newIdempotencyKey', () => {
  it('是 UUID 且每次不同（每个用户意图一个 key）', () => {
    const a = newIdempotencyKey()
    const b = newIdempotencyKey()
    expect(a).toMatch(/^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/)
    expect(a).not.toBe(b)
  })
})

describe('parseErrorEnvelope（api-contract §1.4）', () => {
  it('解析标准错误信封', () => {
    const err = parseErrorEnvelope(422, {
      error: {
        code: 'ORDER_CAPACITY_EXCEEDED',
        message: '本回合机要科容量已用尽（10/10），命令未能发出。',
        detail: { capacity: 10, used: 10 },
        request_id: 'req_x',
      },
    })
    expect(err).toBeInstanceOf(ApiError)
    expect(err.code).toBe('ORDER_CAPACITY_EXCEEDED')
    expect(err.status).toBe(422)
    expect(err.detail).toEqual({ capacity: 10, used: 10 })
    expect(err.requestId).toBe('req_x')
  })

  it('非信封响应体退化为通用错误码', () => {
    const err = parseErrorEnvelope(502, 'Bad Gateway')
    expect(err.code).toBe('HTTP_ERROR')
    expect(err.status).toBe(502)
  })
})

describe('游客 token 逻辑', () => {
  it('tokenStorage set/get/clear', () => {
    expect(tokenStorage.get()).toBeNull()
    tokenStorage.set('gt_abc')
    expect(tokenStorage.get()).toBe('gt_abc')
    tokenStorage.clear()
    expect(tokenStorage.get()).toBeNull()
  })

  it('ensureGuestToken：无 token 时签发并持久化；已有 token 不再请求', async () => {
    const fetchMock = vi.fn(async (_url: string, init?: RequestInit) => {
      void init
      return jsonResponse(201, {
        token: 'gt_test_token_1',
        token_type: 'Bearer',
        expires_at: null,
        user: { id: 'u1', kind: 'GUEST', display_name: '无名统帅', created_at: 'x' },
      })
    })
    vi.stubGlobal('fetch', fetchMock)

    const t1 = await ensureGuestToken()
    expect(t1).toBe('gt_test_token_1')
    expect(tokenStorage.get()).toBe('gt_test_token_1')
    expect(fetchMock).toHaveBeenCalledTimes(1)
    // 豁免端点不带 Authorization
    const init = fetchMock.mock.calls[0][1]
    expect(init).toBeDefined()
    expect((init!.headers as Record<string, string>).Authorization).toBeUndefined()

    const t2 = await ensureGuestToken()
    expect(t2).toBe('gt_test_token_1')
    expect(fetchMock).toHaveBeenCalledTimes(1)
  })

  it('401 时抛 ApiError 且清除本地 token（下次重新签发）', async () => {
    tokenStorage.set('gt_stale')
    vi.stubGlobal(
      'fetch',
      vi.fn(async () =>
        jsonResponse(401, {
          error: { code: 'AUTH_INVALID_TOKEN', message: '凭据无效', detail: {}, request_id: 'r' },
        }),
      ),
    )
    const { apiFetch } = await import('./client.ts')
    await expect(apiFetch('/me')).rejects.toMatchObject({ code: 'AUTH_INVALID_TOKEN' })
    expect(tokenStorage.get()).toBeNull()
  })
})
