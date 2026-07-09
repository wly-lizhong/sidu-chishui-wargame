/**
 * 情报卡（sandbox-visual-spec §7.2/§7.4/§7.5）：
 * - 来源火漆章 chip + 迷你可信度环（复用 intelViz.ringArcPath）
 * - §7.5 编制字样两态：所有 RADIO_INTERCEPT 的规模字样一律虚线下划线 +
 *   hover「电文编制译法存在惯例差异，可复核」——不区分是否真被误译，绝不暴露；
 *   检出口径冲突 → 「口径冲突」红章 + 存疑样式（--warn 虚线，禁用删除线）
 * - 复核区三态：可复核按钮×3（method） → 已派出·预计第 N 回合 → 已复核朱红章 stamp-in
 * 数据纪律：只消费 player_view 情报口径字段（工程铁律 h），troop 精确数字不上卡面。
 */
import { useMemo } from 'react'
import type { IntelReportBrief, IntelVerifyMethod, TelegramOut } from '../api/types.ts'
import {
  detectScaleConflicts,
  intelSourceSeal,
  isRadioSource,
  normalizeConfidence,
  ringArcPath,
  ringColor,
} from '../game/intelViz.ts'
import { useIntelUiStore } from '../stores/intelUiStore.ts'
import { useSessionStore } from '../stores/sessionStore.ts'
import '../styles/intel.css'

const METHOD_BUTTONS: { method: IntelVerifyMethod; label: string }[] = [
  { method: 'SCOUT', label: '派侦察复核' },
  { method: 'PRISONER', label: '审俘复核' },
  { method: 'RADIO_INTERCEPT', label: '电台复核' },
]

const METHOD_LABEL: Record<IntelVerifyMethod, string> = {
  SCOUT: '侦察',
  PRISONER: '审俘',
  RADIO_INTERCEPT: '电台',
}

export interface IntelCardProps {
  /** pv.intel_reports 里的简报行（缺省时仅按电报呈现，复核区隐藏） */
  report?: IntelReportBrief | null
  /** 关联电报（D1 流内渲染时传入，附带正文与史实小注） */
  telegram?: TelegramOut | null
}

export default function IntelCard({ report = null, telegram = null }: IntelCardProps) {
  const sessionId = useSessionStore((s) => s.sessionId)
  const pv = useSessionStore((s) => s.snapshot?.player_view ?? null)
  const reportId = report?.intel_report_id ?? telegram?.intel_report_id ?? null
  const pending = useIntelUiStore((s) => (reportId ? s.pending[reportId] : undefined))
  const notice = useIntelUiStore((s) => (reportId ? s.noticeById[reportId] : undefined))
  const requestingId = useIntelUiStore((s) => s.requestingId)

  const conflictIds = useMemo(
    () => (pv ? detectScaleConflicts(pv) : new Set<string>()),
    [pv],
  )
  const estimate = useMemo(
    () =>
      reportId && pv
        ? (pv.enemy_estimates.find((e) => (e.based_on_report_ids ?? []).includes(reportId)) ??
          null)
        : null,
    [pv, reportId],
  )

  const source = report?.source ?? null
  const c01 = report ? normalizeConfidence(report.confidence) : null
  const verified = report?.verified ?? false
  const conflict = reportId != null && conflictIds.has(reportId)
  const radio = isRadioSource(source)
  const turn = report?.turn ?? telegram?.turn ?? null
  const headline = report?.headline ?? '敌情通报'
  const scaleText = estimate?.scale_text ?? null

  const verify = (method: IntelVerifyMethod) => {
    if (!sessionId || !reportId) return
    void useIntelUiStore.getState().requestVerify(sessionId, reportId, method)
  }

  return (
    <article className={`tg-card intel-card${telegram && !telegram.is_read ? ' unread' : ''}`}>
      <div className="intel-head">
        <span className="intel-seal" title={source ?? '敌情来源'}>
          {intelSourceSeal(source)}
        </span>
        {c01 !== null && (
          <svg className="conf-ring" width="18" height="18" viewBox="0 0 18 18" aria-hidden="true">
            <path
              d={ringArcPath(9, 9, 6.5, c01)}
              stroke={ringColor(c01)}
              strokeWidth="2.5"
              fill="none"
              strokeLinecap="round"
            />
          </svg>
        )}
        <span className="intel-headline">{headline}</span>
        {turn !== null && <span>第 {turn} 回合</span>}
        {conflict && <span className="conflict-stamp">口径冲突</span>}
        {c01 !== null && <span className="intel-conf-num">可信度 {Math.round(c01 * 100)}%</span>}
      </div>

      {scaleText && (
        <div className="tg-body">
          规模研判：
          {conflict ? (
            <span className="scale-conflict">?{scaleText}</span>
          ) : radio ? (
            <span className="scale-radio" title="电文编制译法存在惯例差异，可复核">
              {scaleText}（编制按译电口径）
            </span>
          ) : (
            <span>{scaleText}</span>
          )}
        </div>
      )}

      {telegram && <div className="tg-body">{telegram.body_md}</div>}
      {telegram && <div className="tg-note">（{telegram.historical_note}）</div>}

      {reportId != null && (
        <div className="verify-row">
          {verified ? (
            <span className="verify-stamp">已复核</span>
          ) : pending ? (
            <span className="verify-pending">
              复核已派出（{METHOD_LABEL[pending.method]}）· 预计第 {pending.resultTurn} 回合回报
            </span>
          ) : (
            <>
              <span className="verify-hint">复核：</span>
              {METHOD_BUTTONS.map((b) => (
                <button
                  type="button"
                  key={b.method}
                  className="verify-btn"
                  disabled={!sessionId || requestingId === reportId}
                  onClick={() => verify(b.method)}
                >
                  {b.label}
                </button>
              ))}
            </>
          )}
        </div>
      )}
      {notice && <div className="verify-notice">{notice}</div>}
    </article>
  )
}
