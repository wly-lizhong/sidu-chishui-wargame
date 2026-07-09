/**
 * 公开回放 API（api-contract §2.4，GET /api/replays/{share_code} 鉴权豁免端点）。
 * 独立于 api/game.ts：请求不带 Authorization 头（未登录可读；也避免走 apiFetch
 * 的 401 清 token 副作用）。错误信封解析复用 api/client.ts 导出的公共工具。
 */
import { API_BASE, parseErrorEnvelope } from './client.ts'
import type {
  AarReportBody,
  AarScore,
  AarTimelineItem,
  CounterfactualZone,
  EndingType,
} from './types.ts'

/** 字段对照 backend/app/schemas/common.py::PublicReplayOut（score/published_at 可空） */
export interface PublicReplayOut {
  share_code: string
  title: string
  summary_md: string
  ending_type: EndingType
  counterfactual_zone: CounterfactualZone
  score: AarScore | null
  report: AarReportBody
  timeline: AarTimelineItem[]
  view_count: number
  published_at: string | null
}

/** 公开回放：无 Authorization；404（不存在或未公开，防探测统一口径）由调用方展示友好页 */
export async function getPublicReplay(code: string): Promise<PublicReplayOut> {
  const resp = await fetch(`${API_BASE}/replays/${encodeURIComponent(code)}`, {
    headers: { 'X-Request-Id': crypto.randomUUID() },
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
  if (!resp.ok) throw parseErrorEnvelope(resp.status, data)
  return data as PublicReplayOut
}
