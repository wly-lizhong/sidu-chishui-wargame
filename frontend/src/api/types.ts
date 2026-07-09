/**
 * API 类型定义 —— 与 docs/api-contract.md §1.9/§2/§4、data-model §5.1、
 * sandbox-visual-spec §9.5（BATTLE_TICK v2）逐字段对齐；枚举值全大写（conventions §6）。
 */

// ===== 枚举（union type，与 PG enum 恒等） =====

export type SessionStatus =
  | 'CREATED'
  | 'BRIEFING'
  | 'ORDERING'
  | 'AI_CONSULTING'
  | 'RESOLVING'
  | 'BATTLE_THEATER'
  | 'WAITING_PLAYER'
  | 'REVIEW'
  | 'FINISHED_VICTORY'
  | 'FINISHED_FAILURE'
  | 'PLAYER_RELIEVED'

export type GameMode = 'NOVICE' | 'STANDARD' | 'HISTORICAL' | 'RESEARCH'

export type OrderAction =
  | 'MARCH'
  | 'ATTACK'
  | 'DEFEND'
  | 'RECON'
  | 'WITHDRAW'
  | 'PREPARE_CROSSING'
  | 'RESERVE'
  | 'FEINT'
  | 'REST'

export type OrderPriority = 'LOW' | 'NORMAL' | 'HIGH' | 'URGENT'

export type OrderSource =
  | 'NATURAL_LANGUAGE'
  | 'TELEGRAM_PANEL'
  | 'MAP_ACTION'
  | 'BUTTON'
  | 'COUNCIL_RESOLUTION'

export type OrderStatus =
  | 'SUBMITTED'
  | 'PARSING'
  | 'PARSED'
  | 'ACCEPTED'
  | 'REJECTED'
  | 'DISPATCHED'
  | 'DELAYED'
  | 'EXECUTED'
  | 'CANCELLED'

export type TelegramKind =
  | 'COMMANDER_REPLY'
  | 'SYSTEM_BULLETIN'
  | 'INTEL_REPORT'
  | 'COUNCIL_STATEMENT'
  | 'NARRATOR'
  | 'SAFETY_NOTICE'
  | 'ORDER_CONFIRM'

export type TelegramTone = 'CALM' | 'GRAVE' | 'INTENSE'

export type EndingType =
  | 'HISTORICAL'
  | 'EXCELLENT'
  | 'MASTERSTROKE'
  | 'PYRRHIC'
  | 'DEFEAT'
  | 'RELIEVED'

export type CounterfactualZone = 'GREEN' | 'YELLOW' | 'RED'

export type Weather = 'CLEAR' | 'LIGHT_RAIN' | 'RAIN' | 'FOG'

export type CouncilTopic =
  | 'NORTH_PLAN'
  | 'CONTINUE_ASSAULT'
  | 'WITHDRAW'
  | 'CROSS_WEST'
  | 'REDEPLOY'
  | 'INTEL_REVIEW'
  | 'OTHER'

export type CouncilStatus = 'CONVENED' | 'IN_PROGRESS' | 'RESOLVED' | 'FAILED' | 'CANCELLED'

export type UnitSide = 'RED' | 'CHUAN' | 'QIAN' | 'CENTRAL'

// ===== 错误信封（api-contract §1.4） =====

export interface ApiErrorBody {
  code: string
  message: string
  detail: Record<string, unknown>
  request_id: string
}

export interface ErrorEnvelope {
  error: ApiErrorBody
}

// ===== 认证（§2.1） =====

export interface UserOut {
  id: string
  kind: 'GUEST' | 'REGISTERED'
  display_name: string
  created_at: string
  email?: string
}

export interface GuestAuthOut {
  token: string
  token_type: 'Bearer'
  expires_at: string | null
  user: UserOut
}

// ===== SessionOut（§1.9） =====

export interface ScenarioRef {
  id: string
  code: string
  version: string
  title: string
}

export interface SessionOut {
  id: string
  scenario: ScenarioRef
  mode: GameMode
  status: SessionStatus
  current_turn: number
  current_node_key: string
  paused: boolean
  ending_type: EndingType | null
  counterfactual_zone: CounterfactualZone | null
  score: number | null
  latest_event_seq: number
  llm_degraded: boolean
  started_at: string | null
  finished_at: string | null
  created_at: string
}

export interface SessionListOut {
  items: SessionOut[]
  next_cursor: string | null
  has_more: boolean
}

// ===== player_view（data-model §5.1，玩家视图唯一结构） =====

export interface UnitStateOut {
  unit_key: string
  name?: string
  side: UnitSide
  echelon: string
  commander_key?: string | null
  posture: OrderAction
  location_key?: string | null
  march?: unknown
  troop_initial?: number
  troop_current: number
  ammo: number
  food: number
  fatigue: number
  morale: number
  wounded: number
  engaged?: boolean
  destroyed?: boolean
  crossed_river?: boolean
  is_offmap?: boolean
}

export interface EnemyEstimateOut {
  subject_unit_key: string
  scale_text: string
  troop_low?: number
  troop_high?: number
  last_known_location_key?: string
  direction?: string
  confidence: number
  based_on_report_ids: string[]
}

/** intel_source_enum（conventions §6，五源、全大写） */
export type IntelSource =
  | 'RADIO_INTERCEPT'
  | 'SCOUT'
  | 'PRISONER'
  | 'LOCAL_REPORT'
  | 'FRONTLINE_CONTACT'

export interface IntelReportBrief {
  intel_report_id: string
  turn: number
  source: string
  headline: string
  confidence: number
  verified: boolean
}

/** 情报复核手段（api-contract §2.3.10 请求体 method） */
export type IntelVerifyMethod = 'SCOUT' | 'PRISONER' | 'RADIO_INTERCEPT'

/** POST /api/sessions/{sid}/intel/{intel_report_id}/verify → 202（api-contract §2.3.10） */
export interface IntelVerifyOut {
  intel_report_id: string
  method: IntelVerifyMethod
  capacity_cost: number
  result_expected_turn: number
}

export interface SignalCapacityOut {
  turn_capacity: number
  used: number
  overloaded: boolean
  delay_chance?: number
}

export interface CrossingSiteOut {
  location_key: 'hunxikou' | 'caijiatuo' | 'yuanhou'
  boats: number
  boat_capacity_per_hour?: number
  bridge_status: 'NONE' | 'BUILDING' | 'READY' | 'DESTROYED'
  bridge_progress_hours?: number
  bridge_capacity_per_hour?: number
  blocked_by_enemy?: boolean
}

export interface CrossingAssetsOut {
  sites: CrossingSiteOut[]
}

export interface OrderItemOut {
  item_id?: string
  target_unit: string
  action: OrderAction
  location?: string | null
  priority?: OrderPriority
  assigned_commander?: string | null
  constraints?: string[]
}

export interface PendingOrderOut {
  order_id: string
  status: string
  items: OrderItemOut[]
  capacity_cost?: number
}

export interface CouncilBriefOut {
  active: boolean
  council_meeting_id?: string
  topic?: string
  status?: string
  statements_count?: number
  options?: unknown[]
}

export interface ObjectiveOut {
  key?: string
  text?: string
  done?: boolean
}

export interface PlayerView {
  units: UnitStateOut[]
  enemy_estimates: EnemyEstimateOut[]
  intel_reports: IntelReportBrief[]
  hq_threat: number
  signal_capacity: SignalCapacityOut
  crossing_assets: CrossingAssetsOut
  pending_orders: PendingOrderOut[]
  council: CouncilBriefOut
  objectives: ObjectiveOut[]
  available_interventions?: string[]
  recent_telegram_ids?: number[]
}

export interface SnapshotBasis {
  snapshot_id: string
  event_seq: number
}

export interface PlayerSnapshotOut {
  session_id: string
  turn: number
  node_key: string
  session_status: SessionStatus
  weather: Weather
  game_time: string
  basis: SnapshotBasis
  latest_event_seq: number
  player_view: PlayerView
}

// ===== TelegramOut（§1.9） =====

export interface TelegramOut {
  id: number
  turn: number
  kind: TelegramKind
  sender_commander_key: string | null
  sender_label: string
  body_md: string
  payload: Record<string, unknown>
  tone?: TelegramTone
  historical_note: string
  claim_refs: string[]
  order_id: string | null
  intel_report_id: string | null
  council_meeting_id: string | null
  is_read: boolean
  created_at: string
}

export interface TelegramListOut {
  items: TelegramOut[]
  latest_id: number | null
  has_more: boolean
}

// ===== EventOut（§1.9） =====

export interface EventOut {
  seq: number
  turn: number
  event_type: string
  actor: string
  visibility: 'PLAYER' | 'REVIEW'
  payload: Record<string, unknown>
  caused_by_seq: number | null
  created_at: string
}

export interface EventListOut {
  items: EventOut[]
  latest_seq: number
  has_more: boolean
}

// ===== OrderIn / OrderOut（§2.3.8） =====

export interface OrderItemIn {
  target_unit: string
  action: OrderAction
  location?: string
  priority?: OrderPriority
  constraints?: string[]
}

export interface OrderIn {
  source: 'NATURAL_LANGUAGE' | 'TELEGRAM_PANEL' | 'MAP_ACTION' | 'BUTTON'
  raw_text?: string
  map_refs?: string[]
  items?: OrderItemIn[]
  priority?: OrderPriority
}

export interface OrderOut {
  id: string
  turn: number
  source: OrderSource
  raw_text: string | null
  map_refs: string[]
  player_intent: Record<string, unknown> | null
  items: OrderItemOut[]
  status: OrderStatus
  priority: OrderPriority
  capacity_cost: number | null
  council_meeting_id: string | null
  reject_reason: string | null
  created_at: string
  updated_at: string
}

export interface SafetyBlock {
  action: string
  notice: string
  rewritten_text?: string | null
}

export interface OrderSubmitOut {
  order: OrderOut
  capacity?: { cost: number; used: number; capacity: number; overloaded: boolean } | null
  safety?: SafetyBlock | null
}

export interface OrderListOut {
  items: OrderOut[]
}

// ===== Council（§2.3.11/12） =====

export interface CouncilOptionOut {
  option_id: string
  label: string
  summary?: string
  supporters?: string[]
  order_items?: OrderItemOut[]
}

export interface CouncilSynthesis {
  conflicts?: string[]
  risks?: string[]
  options?: CouncilOptionOut[]
  recommendation?: string
}

export interface CouncilOut {
  id: string
  turn: number
  topic: CouncilTopic
  topic_detail: string | null
  status: CouncilStatus
  attendee_keys: string[]
  staff_summary_md: string | null
  synthesis: CouncilSynthesis | null
  resolution: Record<string, unknown> | null
  capacity_cost: number
  fallback_applied: boolean
  convened_at: string | null
  resolved_at: string | null
}

export interface CouncilConveneOut {
  council: CouncilOut
}

export interface CouncilResolveOut {
  council: CouncilOut
  order: OrderOut | null
}

// ===== advance / 干预 / surrender（§2.3.13-16） =====

export interface AdvanceOut {
  from_status: SessionStatus
  to_status: SessionStatus
  phase: 'START_TURN' | 'SHOW_BRIEFING' | 'RESOLVE_TURN'
  turn: number
  task_dispatched: boolean
}

export interface InterventionOut {
  event_seq: number
  intervention_key: string
  accepted: boolean
  effects_summary: string
}

export interface SurrenderOut {
  session_status: SessionStatus
  ending_pending: EndingType
  replay_generating: boolean
}

// ===== BATTLE_TICK v2（sandbox-visual-spec §9.5 逐字段照录） =====

/** phase 四段（PROBE 试探 / ASSAULT 强攻 / CRISIS 危机 / TURNING 转折） */
export type TheaterPhase = 'PROBE' | 'ASSAULT' | 'CRISIS' | 'TURNING'

/** nodes[].holder（conventions §6.5：RED / CHUAN / CONTESTED） */
export type TickNodeHolder = 'RED' | 'CHUAN' | 'CONTESTED'

export type TickUnitPosture = 'ATTACK' | 'DEFEND' | 'WITHDRAW' | 'MOVE' | 'ROUT'

export interface BattleTickNode {
  /** 后端七键（qinggangpo/yingpengding/yongansi/loufengya/red5_line/hq_position/ferry_road） */
  node_key: string
  holder: TickNodeHolder
  /** 0-1，红方控制度（1=红全控），状态条直读；与 front_progress 语义独立 */
  control: number
}

export interface BattleTickUnit {
  unit_id: string
  /** 战术图 1000×1000 归一化坐标 */
  x: number
  y: number
  posture: TickUnitPosture
  /** 0-1 → 战力 pips */
  strength_pct: number
  /** 敌方单位战场可见性（剧场内接敌即实体，不走虚影） */
  visible: boolean
}

export interface BattleTickEvent {
  /** 在本 tick 5s 窗口内的演出偏移 */
  offset_ms: number
  /** 演出事件类型 = sandbox-visual-spec §9.6 表第一列 */
  kind: string
  node_key?: string
  /** 落电报流的文案（后端生成，已含合规标注） */
  text?: string
}

/** WS battle.tick 的 payload（= BATTLE_TICK 事件 payload 原样，data-model §4.5-21） */
export interface BattleTickPayload {
  engagement_id: string
  /** 从 0 递增 */
  tick_no: number
  /** "1935-01-28T09:40" 模拟时刻，字幕条用 */
  game_time: string
  phase: TheaterPhase
  /** 0-1，敌向我推进度（1=我阵线被压穿）——全局战线态势，越大越危 */
  front_progress: number
  /** 0-100，仪表直读 */
  hq_threat: number
  /** ≤3 条文字 chips（后端拼好，前端不算） */
  hq_threat_causes: string[]
  /** 累计伤亡（约数展示） */
  casualties: { red: number; enemy: number }
  /** {unit_id: int} 本 tick 弹药增减 */
  ammo_delta: Record<string, number>
  /** {unit_id: int} 本 tick 士气增减 */
  morale_delta: Record<string, number>
  nodes: BattleTickNode[]
  units: BattleTickUnit[]
  events: BattleTickEvent[]
  /** 可打出的 intervention_key（全大写） */
  interventions_available: string[]
  /** true → 播完本 tick 进战报结算页 */
  is_final: boolean
}

/** §9.5 完整消息形态（type 为 WS 信封判别字段） */
export interface BattleTickMsg extends BattleTickPayload {
  type: 'battle.tick'
}

// ===== AAR / ReviewReport（§2.4.1） =====

export interface AarScore {
  total: number
  survival?: number
  casualty?: number
  timing?: number
  intel_handling?: number
  command_quality?: number
  historical_insight?: number
  anchors?: Record<string, boolean>
}

export interface AarDivergence {
  turn?: number
  key?: string
  title?: string
  player_line?: string
  historical_line?: string
  zone?: CounterfactualZone
  claim_refs?: string[]
  [k: string]: unknown
}

export interface AarTimelineItem {
  seq: number
  turn: number
  event_type: string
  summary: string
  at: string
  revealed?: boolean
}

export interface AarReportBody {
  title?: string
  summary_md?: string
  divergences?: AarDivergence[]
  casualty_presentation?: string
  [k: string]: unknown
}

/** 复盘报告（GET /api/sessions/{id}/after-action-report） */
export interface ReviewReport {
  session_id: string
  ending_type: EndingType
  counterfactual_zone: CounterfactualZone
  score: AarScore
  report: AarReportBody
  timeline: AarTimelineItem[]
  share: { is_public: boolean; share_code: string | null }
}

// ===== 剧本与档案（§2.2） =====

export interface ScenarioListItem {
  id: string
  code: string
  version: string
  title: string
  subtitle: string
  start_date: string
  end_date: string
  total_turns: number
}

export interface ScenarioListOut {
  items: ScenarioListItem[]
}

export interface ArchiveCommanderOut {
  commander_key: string
  name: string
  side: UnitSide
  role_1935: string
  public_bio_md: string
  portrait_asset: string | null
}

export interface ArchiveCommandersOut {
  items: ArchiveCommanderOut[]
}

export interface ArchiveSourceRef {
  level: 'A' | 'B' | 'C'
  title: string
  publisher?: string
  url?: string
  accessed_date?: string
  note?: string | null
}

export interface ArchiveClaimOut {
  claim_key: string
  category: string
  statement: string
  event_date?: string
  location_key?: string
  subjects?: string[]
  value?: Record<string, unknown>
  sources: ArchiveSourceRef[]
  source_level_best: 'A' | 'B' | 'C'
  confidence: number
}

export interface ArchiveSourcesOut {
  items: ArchiveClaimOut[]
  next_cursor: string | null
  has_more: boolean
}

// ===== WebSocket 信封与 payload（§4.2/§4.3） =====

export interface WsEnvelope<T = unknown> {
  type: string
  session_id?: string
  event_seq: number | null
  ts?: string
  payload: T
}

export interface StatePatchPayload {
  mode: 'FULL' | 'DELTA'
  snapshot: PlayerSnapshotOut
  delta: unknown
}

export interface SessionStatusPayload {
  old_status: SessionStatus
  new_status: SessionStatus
  turn: number
  node_key: string
  reason?: string | null
}

export interface CommanderTypingPayload {
  commander_key: string
  sender_label: string
  state: 'START' | 'STOP'
  order_id?: string | null
  council_meeting_id?: string | null
  expected_seconds?: number | null
}

export interface CouncilStatementBrief {
  commander_key: string
  stance: string
  intent: string
  telegram_id: number
}

export interface CouncilMessagePayload {
  council_meeting_id: string
  phase: 'STAFF_SUMMARY' | 'STATEMENT' | 'SYNTHESIS' | 'RESOLVED' | 'FAILED'
  staff_summary_md?: string | null
  statement?: CouncilStatementBrief | null
  synthesis?: CouncilSynthesis | null
  resolution?: Record<string, unknown> | null
  fallback_applied?: boolean
}

export interface SafetyWarningPayload {
  action: string
  direction: 'INPUT' | 'OUTPUT'
  notice: string
  telegram_id?: number | null
}

export interface AuthOkPayload {
  session_id: string
  latest_event_seq: number
  server_time: string
  resync?: boolean
}
