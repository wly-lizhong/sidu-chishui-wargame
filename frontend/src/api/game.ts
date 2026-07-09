/** 战局相关端点的类型化封装（api-contract §2）。 */
import { apiFetch } from './client.ts'
import type {
  AdvanceOut,
  ArchiveCommandersOut,
  ArchiveSourcesOut,
  CouncilConveneOut,
  CouncilResolveOut,
  CouncilTopic,
  EventListOut,
  IntelVerifyMethod,
  IntelVerifyOut,
  InterventionOut,
  OrderIn,
  OrderSubmitOut,
  PlayerSnapshotOut,
  ReviewReport,
  ScenarioListOut,
  SessionListOut,
  SessionOut,
  SurrenderOut,
  TelegramListOut,
} from './types.ts'

export const getScenarios = () => apiFetch<ScenarioListOut>('/scenarios')

export const createSession = (mode: string, idempotencyKey: string) =>
  apiFetch<{ session: SessionOut }>('/sessions', {
    method: 'POST',
    body: { scenario_code: 'yidu_chishui', mode },
    idempotencyKey,
  })

export const listSessions = (statusGroup: 'ACTIVE' | 'FINISHED' | 'ALL' = 'ACTIVE') =>
  apiFetch<SessionListOut>(`/sessions?status_group=${statusGroup}`)

export const getSession = (id: string) =>
  apiFetch<{ session: SessionOut }>(`/sessions/${id}`)

export const getSnapshot = (id: string) =>
  apiFetch<PlayerSnapshotOut>(`/sessions/${id}/snapshot`)

export const getEvents = (id: string, afterSeq: number, types?: string, limit = 200) => {
  const t = types ? `&types=${encodeURIComponent(types)}` : ''
  return apiFetch<EventListOut>(`/sessions/${id}/events?after_seq=${afterSeq}&limit=${limit}${t}`)
}

export const getTelegrams = (id: string, afterId?: number, limit = 100) => {
  const a = afterId !== undefined ? `&after_id=${afterId}` : ''
  return apiFetch<TelegramListOut>(`/sessions/${id}/telegrams?limit=${limit}${a}`)
}

export const markTelegramsRead = (id: string, upToId: number) =>
  apiFetch<{ updated: number }>(`/sessions/${id}/telegrams/read`, {
    method: 'POST',
    body: { up_to_id: upToId },
  })

export const submitOrder = (id: string, order: OrderIn, idempotencyKey: string) =>
  apiFetch<OrderSubmitOut>(`/sessions/${id}/orders`, {
    method: 'POST',
    body: order,
    idempotencyKey,
  })

export const advanceSession = (
  id: string,
  expected: { expected_turn?: number; expected_status?: string },
  idempotencyKey: string,
) =>
  apiFetch<AdvanceOut>(`/sessions/${id}/advance`, {
    method: 'POST',
    body: expected,
    idempotencyKey,
  })

export const conveneCouncil = (
  id: string,
  topic: CouncilTopic,
  topicDetail: string | undefined,
  idempotencyKey: string,
) =>
  apiFetch<CouncilConveneOut>(`/sessions/${id}/council`, {
    method: 'POST',
    body: topicDetail ? { topic, topic_detail: topicDetail } : { topic },
    idempotencyKey,
  })

export const resolveCouncil = (
  id: string,
  councilId: string,
  body: { chosen_option_id?: string; decree_text?: string; dismiss?: boolean },
) =>
  apiFetch<CouncilResolveOut>(`/sessions/${id}/council/${councilId}/resolve`, {
    method: 'POST',
    body,
  })

/**
 * 情报复核（api-contract §2.3.10）→ 202 受理。
 * 幂等由后端"同一情报只允许一个未决复核"保证（重复 → 422 reason=pending），不带 Idempotency-Key。
 */
export const verifyIntel = (id: string, intelReportId: string, method: IntelVerifyMethod) =>
  apiFetch<IntelVerifyOut>(`/sessions/${id}/intel/${intelReportId}/verify`, {
    method: 'POST',
    body: { method },
  })

export const playIntervention = (id: string, interventionKey: string, idempotencyKey: string) =>
  apiFetch<InterventionOut>(`/sessions/${id}/interventions`, {
    method: 'POST',
    body: { intervention_key: interventionKey },
    idempotencyKey,
  })

export const surrenderSession = (id: string, idempotencyKey: string) =>
  apiFetch<SurrenderOut>(`/sessions/${id}/surrender`, {
    method: 'POST',
    body: { confirm: true },
    idempotencyKey,
  })

export const getAfterActionReport = (id: string) =>
  apiFetch<ReviewReport>(`/sessions/${id}/after-action-report`)

export interface PublishReplayOut {
  share_code: string
  share_url: string
  is_public: boolean
  published_at: string
}

export const publishReplay = (id: string, title?: string) =>
  apiFetch<PublishReplayOut>(`/sessions/${id}/replay`, {
    method: 'POST',
    body: title ? { publish: true, title } : { publish: true },
  })

export const getArchiveCommanders = () =>
  apiFetch<ArchiveCommandersOut>('/archive/commanders')

export const getArchiveSources = () => apiFetch<ArchiveSourcesOut>('/archive/sources')
