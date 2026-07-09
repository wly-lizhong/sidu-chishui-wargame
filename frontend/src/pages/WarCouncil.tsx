/**
 * WarCouncil（M1 简版，sandbox-visual-spec §10.3 / api-contract §2.3.11-12）：
 * 议题选择 → 发起（POST council）→ 参谋汇总 + 将领发言（WS council.message 逐帧）
 * → synthesis 方案卡 → 拍板（resolve）/ 搁置（dismiss）。
 * mao_zedong / zhou_enlai 公开模式无发言位（SCRIPTED 文案由后端下发电文，无输入入口）。
 */
import { useEffect, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { ApiError, newIdempotencyKey, tokenStorage } from '../api/client.ts'
import { conveneCouncil, resolveCouncil } from '../api/game.ts'
import type {
  CouncilMessagePayload,
  CouncilStatementBrief,
  CouncilSynthesis,
  CouncilTopic,
} from '../api/types.ts'
import { COMMANDER_NAME } from '../game/commanders.ts'
import { useSessionStore } from '../stores/sessionStore.ts'
import { ensureGameConnection, onWsMessage } from '../ws/connection.ts'

const TOPICS: { key: CouncilTopic; label: string }[] = [
  { key: 'NORTH_PLAN', label: '北进方案' },
  { key: 'CONTINUE_ASSAULT', label: '是否继续强攻' },
  { key: 'WITHDRAW', label: '撤出战斗' },
  { key: 'CROSS_WEST', label: '西渡赤水' },
  { key: 'REDEPLOY', label: '重新部署' },
  { key: 'INTEL_REVIEW', label: '敌情研判' },
  { key: 'OTHER', label: '其他议题' },
]

const INTENT_LABEL: Record<string, string> = {
  ACCEPT: '赞同',
  ADVISE: '建议',
  OBJECT: '异议',
  REQUEST_INTEL: '求证敌情',
  REQUEST_MEETING: '请再议',
  SPLIT_ORDER: '分步执行',
  DELAY: '缓行',
  REFUSE: '碍难从命',
}

export default function WarCouncil() {
  const { id } = useParams<{ id: string }>()
  const nav = useNavigate()
  const session = useSessionStore((s) => s.session)
  const snapshot = useSessionStore((s) => s.snapshot)

  const [topic, setTopic] = useState<CouncilTopic>('CROSS_WEST')
  const [topicDetail, setTopicDetail] = useState('')
  const [councilId, setCouncilId] = useState<string | null>(null)
  const [staffSummary, setStaffSummary] = useState<string | null>(null)
  const [statements, setStatements] = useState<CouncilStatementBrief[]>([])
  const [synthesis, setSynthesis] = useState<CouncilSynthesis | null>(null)
  const [fallback, setFallback] = useState(false)
  const [busy, setBusy] = useState(false)
  const [note, setNote] = useState<string | null>(null)

  useEffect(() => {
    if (!id) return
    if (!tokenStorage.get()) {
      nav('/')
      return
    }
    if (!useSessionStore.getState().session) void useSessionStore.getState().init(id)
    ensureGameConnection(id)
  }, [id, nav])

  // 已有活跃会议（刷新页面/中途进入）：从快照恢复会议 id
  useEffect(() => {
    const c = snapshot?.player_view.council
    if (c?.active && c.council_meeting_id && !councilId) {
      setCouncilId(c.council_meeting_id)
      setNote('会议进行中——正在接收发言…')
    }
  }, [snapshot, councilId])

  useEffect(
    () =>
      onWsMessage('council.message', (msg) => {
        const p = msg.payload as CouncilMessagePayload
        setCouncilId((cur) => cur ?? p.council_meeting_id)
        if (p.fallback_applied) setFallback(true)
        switch (p.phase) {
          case 'STAFF_SUMMARY':
            if (p.staff_summary_md) setStaffSummary(p.staff_summary_md)
            break
          case 'STATEMENT':
            if (p.statement) {
              const st = p.statement
              setStatements((arr) =>
                arr.some((x) => x.telegram_id === st.telegram_id) ? arr : [...arr, st],
              )
            }
            break
          case 'SYNTHESIS':
            if (p.synthesis) setSynthesis(p.synthesis)
            if (p.staff_summary_md) setStaffSummary(p.staff_summary_md)
            setNote('参谋部已汇总方案，请统帅拍板。')
            break
          case 'RESOLVED':
            setNote('决议已成，正式电文已发。')
            break
          case 'FAILED':
            setNote('会议未能形成结论（通讯不畅），可返回沙盘直接下令。')
            break
        }
      }),
    [],
  )

  const convene = async () => {
    if (!id) return
    setBusy(true)
    setNote(null)
    try {
      const out = await conveneCouncil(
        id,
        topic,
        topic === 'OTHER' ? topicDetail.trim() || undefined : undefined,
        newIdempotencyKey(),
      )
      setCouncilId(out.council.id)
      setStatements([])
      setSynthesis(null)
      setStaffSummary(out.council.staff_summary_md)
      setNote('会议已召开，将领正在陆续到席发言…')
    } catch (e) {
      setNote(e instanceof ApiError ? `召开失败：${e.message}` : '召开失败：网络异常')
    } finally {
      setBusy(false)
    }
  }

  const resolve = async (chosenOptionId: string | null) => {
    if (!id || !councilId) return
    setBusy(true)
    try {
      await resolveCouncil(
        id,
        councilId,
        chosenOptionId ? { chosen_option_id: chosenOptionId } : { dismiss: true },
      )
      setNote(chosenOptionId ? '已依此定策，决议电文已发出。' : '已搁置本次会议。')
      void useSessionStore.getState().refresh()
      setTimeout(() => nav(`/session/${id}`), 900)
    } catch (e) {
      setNote(e instanceof ApiError ? `拍板失败：${e.message}` : '拍板失败：网络异常')
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="council">
      <div className="page-topbar" style={{ padding: 0, margin: '0 0 8px' }}>
        <Link to={`/session/${id}`}>← 返回战略沙盘</Link>
        <span className="small-note">
          {session ? `第 ${session.current_turn} 回合 · ${session.status}` : ''}
        </span>
      </div>
      <h1>军委会议</h1>
      <p className="small-note">
        与会将领发言为剧情化演绎，非史实原话；军委书面意见由预写文案库给出（公开模式无领袖实时对话）。
      </p>

      {!councilId && (
        <div className="paper">
          <h3>选定议题</h3>
          <div className="topic-row">
            {TOPICS.map((t) => (
              <button
                type="button"
                key={t.key}
                className={`mode-chip${topic === t.key ? ' active' : ''}`}
                onClick={() => setTopic(t.key)}
              >
                {t.label}
              </button>
            ))}
          </div>
          {topic === 'OTHER' && (
            <p>
              <input
                value={topicDetail}
                onChange={(e) => setTopicDetail(e.target.value)}
                maxLength={200}
                placeholder="议题概述（≤200 字）"
                style={{ width: '100%', padding: '6px 8px', border: '1px solid #b39d6d', borderRadius: 3 }}
              />
            </p>
          )}
          <p className="small-note">召开会议消耗机要科容量 3 点。</p>
          <button type="button" className="btn btn-seal" disabled={busy} onClick={() => void convene()}>
            {busy ? '召集中…' : '召开会议'}
          </button>
        </div>
      )}

      {note && <p style={{ color: 'var(--lamp-amber)' }}>{note}</p>}
      {fallback && (
        <p className="small-note">参谋部通讯不畅，本次会议以参谋摘要与既定方案呈报（降级模式）。</p>
      )}

      {staffSummary && (
        <div className="paper">
          <h3>参谋部汇总</h3>
          <p style={{ whiteSpace: 'pre-wrap', fontSize: 13 }}>{staffSummary}</p>
          <p className="small-note">（剧情化会议纪要，非史实记录）</p>
        </div>
      )}

      {statements.length > 0 && (
        <div className="paper">
          <h3>将领发言</h3>
          {statements.map((st) => (
            <div key={st.telegram_id} className="statement-card">
              <b>{COMMANDER_NAME[st.commander_key] ?? st.commander_key}</b>
              {st.stance}
              <span className={`intent-tag ${st.intent}`}>{INTENT_LABEL[st.intent] ?? st.intent}</span>
            </div>
          ))}
          <p className="small-note">（剧情化发言，非史实原话）</p>
        </div>
      )}

      {synthesis && (
        <div className="paper">
          <h3>方案拍板</h3>
          {(synthesis.conflicts?.length ?? 0) > 0 && (
            <p style={{ fontSize: 13 }}>
              <b>争点：</b>
              {synthesis.conflicts!.join('；')}
            </p>
          )}
          {(synthesis.risks?.length ?? 0) > 0 && (
            <p style={{ fontSize: 13 }}>
              <b>风险：</b>
              {synthesis.risks!.join('；')}
            </p>
          )}
          {(synthesis.options ?? []).map((o) => (
            <div key={o.option_id} className="option-card">
              <h4>
                {o.label}
                {synthesis.recommendation === o.option_id && (
                  <span className="intent-tag ACCEPT">参谋部推荐</span>
                )}
              </h4>
              {o.summary && <p style={{ margin: '2px 0 6px' }}>{o.summary}</p>}
              {(o.supporters?.length ?? 0) > 0 && (
                <p className="small-note">
                  持此议者：{o.supporters!.map((k) => COMMANDER_NAME[k] ?? k).join('、')}
                </p>
              )}
              <button type="button" className="btn btn-seal" disabled={busy} onClick={() => void resolve(o.option_id)}>
                依此定策
              </button>
            </div>
          ))}
          <p style={{ marginTop: 10 }}>
            <button type="button" className="btn" disabled={busy} onClick={() => void resolve(null)}>
              搁置不决（返回下令期）
            </button>
          </p>
        </div>
      )}
    </div>
  )
}
