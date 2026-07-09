/**
 * D 区电报中心：D1 收发流 + D2 三合一下令入口（sandbox-visual-spec §2.1/§8）。
 * - D1：电报卡（kind/署名/historical_note 小字标注，未读高亮）；
 *       流顶部「敌情速报」区渲染 pv.intel_reports（倒序，IntelCard）；
 *       kind=INTEL_REPORT 或挂 intel_report_id 的电报走 IntelCard（§7 迷雾语言）
 * - D2：自然语言 textarea（POST orders source=NATURAL_LANGUAGE）
 *       + 7 按钮命令面板（选中单位后走确认卡）
 *       + 地图选择联动（提示条来自 orderUiStore.notice）
 */
import { useMemo, useState } from 'react'
import { ApiError, newIdempotencyKey } from '../api/client.ts'
import { submitOrder } from '../api/game.ts'
import type { IntelReportBrief, TelegramKind } from '../api/types.ts'
import { ORDER_BUTTONS } from '../game/actionLabels.ts'
import { useOrderUiStore } from '../stores/orderUiStore.ts'
import { useSessionStore } from '../stores/sessionStore.ts'
import { useTelegramStore } from '../stores/telegramStore.ts'
import IntelCard from './IntelCard.tsx'

const KIND_LABEL: Record<TelegramKind, string> = {
  COMMANDER_REPLY: '将领复电',
  SYSTEM_BULLETIN: '军委通报',
  INTEL_REPORT: '敌情通报',
  COUNCIL_STATEMENT: '会议发言',
  NARRATOR: '战地纪事',
  SAFETY_NOTICE: '机要提示',
  ORDER_CONFIRM: '电令回执',
}

export default function TelegramCenter() {
  const items = useTelegramStore((s) => s.items)
  const unread = useTelegramStore((s) => s.unread)
  const sessionId = useSessionStore((s) => s.sessionId)
  const intelReports = useSessionStore(
    (s) => s.snapshot?.player_view.intel_reports ?? null,
  )
  const notice = useOrderUiStore((s) => s.notice)
  const [raw, setRaw] = useState('')
  const [sending, setSending] = useState(false)
  const [sendNote, setSendNote] = useState<string | null>(null)

  const sendNl = async () => {
    if (!sessionId) return
    const text = raw.trim()
    if (text.length < 2) {
      setSendNote('电文太短（至少 2 字）')
      return
    }
    setSending(true)
    setSendNote(null)
    try {
      const out = await submitOrder(
        sessionId,
        { source: 'NATURAL_LANGUAGE', raw_text: text },
        newIdempotencyKey(),
      )
      setRaw('')
      setSendNote(out.safety?.notice ?? '电文已交机要科译电，静候将领复电')
    } catch (e) {
      setSendNote(e instanceof ApiError ? `未发出：${e.message}` : '未发出：网络异常')
    } finally {
      setSending(false)
    }
  }

  const newestFirst = [...items].reverse()
  const reportById = useMemo(() => {
    const m = new Map<string, IntelReportBrief>()
    for (const r of intelReports ?? []) m.set(r.intel_report_id, r)
    return m
  }, [intelReports])
  /** 敌情速报倒序（最新在前） */
  const intelNewestFirst = intelReports ? [...intelReports].reverse() : []

  return (
    <section className="telegram-center">
      <div className="telegram-stream paper">
        <div className="stream-head">
          <span>电报中心{unread > 0 ? `（${unread} 未读）` : ''}</span>
          <button
            type="button"
            className="btn-ghost"
            style={{ color: '#6b5b3a', borderColor: '#b39d6d', fontSize: 12 }}
            disabled={unread === 0 || !sessionId}
            onClick={() => sessionId && void useTelegramStore.getState().markAllRead(sessionId)}
          >
            全部已读
          </button>
        </div>
        {intelNewestFirst.length > 0 && (
          <div className="intel-brief-strip">
            <div className="strip-title">敌情速报（{intelNewestFirst.length}）</div>
            {intelNewestFirst.map((r) => (
              <IntelCard key={r.intel_report_id} report={r} />
            ))}
          </div>
        )}
        {newestFirst.length === 0 && (
          <div className="small-note">尚无电文。推进回合后，简报与敌情将陆续送达。</div>
        )}
        {newestFirst.map((t) =>
          t.kind === 'INTEL_REPORT' || t.intel_report_id != null ? (
            <IntelCard
              key={t.id}
              telegram={t}
              report={
                t.intel_report_id != null ? (reportById.get(t.intel_report_id) ?? null) : null
              }
            />
          ) : (
            <article key={t.id} className={`tg-card${t.is_read ? '' : ' unread'}`}>
              <div className="tg-meta">
                <span className="tg-kind">{KIND_LABEL[t.kind] ?? t.kind}</span>
                <span>{t.sender_label}</span>
                <span>第 {t.turn} 回合</span>
              </div>
              <div className="tg-body">{t.body_md}</div>
              <div className="tg-note">（{t.historical_note}）</div>
            </article>
          ),
        )}
      </div>

      <div className="order-composer paper">
        <h4>拟电下令（三合一）</h4>
        <textarea
          value={raw}
          onChange={(e) => setRaw(e.target.value)}
          maxLength={500}
          placeholder="以统帅席名义拟电，如：令红一军团主力于明晨前回援青杠坡…"
        />
        <div className="actions" style={{ display: 'flex', justifyContent: 'space-between' }}>
          <span className="composer-notice">{sendNote ?? notice ?? ''}</span>
          <button type="button" className="btn btn-seal" disabled={sending || !sessionId} onClick={() => void sendNl()}>
            发 报
          </button>
        </div>
        <div className="order-btn-grid">
          {ORDER_BUTTONS.map((b) => (
            <button
              type="button"
              key={b.action}
              title={b.action}
              onClick={() => useOrderUiStore.getState().pressAction(b.action)}
            >
              {b.label}
            </button>
          ))}
        </div>
        <div className="small-note">
          按钮/沙盘下令：先选部队（左侧将领或沙盘棋子）→ 选动作 → 点目标地点 → 确认拟电。
        </div>
      </div>
    </section>
  )
}
