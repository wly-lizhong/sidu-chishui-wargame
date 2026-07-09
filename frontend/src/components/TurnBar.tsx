/**
 * E 区回合条（sandbox-visual-spec §2.5）：8 节点轴 + 推进按钮（三义）+ 剧场入口。
 * 未来节点只显示日期不剧透（HISTORICAL 模式例外，全部显示）。
 */
import { useNavigate } from 'react-router-dom'
import type { SessionStatus } from '../api/types.ts'
import { TURN_NODES } from '../game/nodes.ts'
import { useSessionStore } from '../stores/sessionStore.ts'

const FINISHED_STATUSES: SessionStatus[] = [
  'REVIEW',
  'FINISHED_VICTORY',
  'FINISHED_FAILURE',
  'PLAYER_RELIEVED',
]

const STATUS_LABEL: Record<SessionStatus, string> = {
  CREATED: '待开局',
  BRIEFING: '简报',
  ORDERING: '下令期',
  AI_CONSULTING: '将领拟电中',
  RESOLVING: '结算中',
  BATTLE_THEATER: '战术剧场',
  WAITING_PLAYER: '待推进',
  REVIEW: '复盘',
  FINISHED_VICTORY: '战役告捷',
  FINISHED_FAILURE: '战役失利',
  PLAYER_RELIEVED: '已解除指挥权',
}

export function advanceLabel(status: SessionStatus): { label: string; disabled: boolean } {
  switch (status) {
    case 'CREATED':
    case 'WAITING_PLAYER':
      return { label: '开始回合', disabled: false }
    case 'BRIEFING':
      return { label: '查看简报', disabled: false }
    case 'ORDERING':
    case 'AI_CONSULTING':
      return { label: '结算回合', disabled: false }
    case 'RESOLVING':
      return { label: '参谋部整理战况中…', disabled: true }
    case 'BATTLE_THEATER':
      return { label: '战术剧场进行中', disabled: true }
    default:
      return { label: '查看复盘', disabled: false }
  }
}

export default function TurnBar() {
  const nav = useNavigate()
  const session = useSessionStore((s) => s.session)
  const advancing = useSessionStore((s) => s.advancing)
  if (!session) return <footer className="turn-bar">战局装载中…</footer>

  const status = session.status
  const isHistorical = session.mode === 'HISTORICAL'
  const finished = FINISHED_STATUSES.includes(status)
  const adv = advanceLabel(status)
  const councilOk = status === 'ORDERING' || status === 'AI_CONSULTING'

  const onMain = () => {
    if (finished) {
      nav(`/session/${session.id}/report`)
      return
    }
    void useSessionStore.getState().advance()
  }

  return (
    <footer className="turn-bar">
      <div className="turn-nodes">
        {TURN_NODES.map((n) => {
          const cls =
            n.turn === session.current_turn
              ? 'current'
              : n.turn < session.current_turn
                ? 'past'
                : 'future'
          const showTitle = cls !== 'future' || isHistorical
          return (
            <span key={n.node_key} className={`turn-node ${cls}`} title={n.date_label}>
              {showTitle ? `${n.turn} ${n.title}` : `${n.turn} ？`}
              <span className="tn-date">{n.date_label}</span>
            </span>
          )
        })}
      </div>
      <div className="turn-actions">
        <span className="status-badge">{STATUS_LABEL[status]}</span>
        <button type="button" className="btn-ghost" style={{ color: 'inherit', borderColor: '#8a6d43' }} disabled={!councilOk} onClick={() => nav(`/session/${session.id}/council`)}>
          军委会议
        </button>
        {status === 'BATTLE_THEATER' && (
          <button type="button" className="btn btn-seal" onClick={() => nav(`/session/${session.id}/theater`)}>
            进入战术剧场
          </button>
        )}
        <button type="button" className="btn btn-seal" disabled={adv.disabled || advancing} onClick={onMain}>
          {advancing ? '呈报中…' : adv.label}
        </button>
      </div>
    </footer>
  )
}
