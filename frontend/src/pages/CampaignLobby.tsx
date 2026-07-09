/**
 * CampaignLobby（sandbox-visual-spec §10.2，M1 占位版）：
 * 「一渡赤水」卷宗卡（四档模式，RESEARCH 灰显）+ 继续存档列表 + 锁定章节占位。
 */
import { useEffect, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { ApiError, newIdempotencyKey, tokenStorage } from '../api/client.ts'
import { createSession, listSessions } from '../api/game.ts'
import type { GameMode, SessionOut, SessionStatus } from '../api/types.ts'
import { NODE_BY_KEY } from '../game/nodes.ts'

const MODES: { key: GameMode; label: string; disabled?: boolean }[] = [
  { key: 'NOVICE', label: '新手' },
  { key: 'STANDARD', label: '标准' },
  { key: 'HISTORICAL', label: '史实' },
  { key: 'RESEARCH', label: '研究（未开放）', disabled: true },
]

const FINISHED: SessionStatus[] = [
  'REVIEW',
  'FINISHED_VICTORY',
  'FINISHED_FAILURE',
  'PLAYER_RELIEVED',
]

const LOCKED = [
  { title: '二渡赤水', hint: '回师东进，再占遵义——待启' },
  { title: '三渡·四渡', hint: '声东击西，跳出合围——待启' },
  { title: '巧渡金沙江', hint: '金沙水拍云崖暖——待启' },
]

export default function CampaignLobby() {
  const nav = useNavigate()
  const [mode, setMode] = useState<GameMode>('STANDARD')
  const [sessions, setSessions] = useState<SessionOut[]>([])
  const [creating, setCreating] = useState(false)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    if (!tokenStorage.get()) {
      nav('/')
      return
    }
    void listSessions('ALL')
      .then((out) => setSessions(out.items))
      .catch(() => setSessions([]))
  }, [nav])

  const start = async () => {
    setCreating(true)
    setError(null)
    try {
      const out = await createSession(mode, newIdempotencyKey())
      nav(`/session/${out.session.id}`)
    } catch (e) {
      setError(e instanceof ApiError ? `开局失败：${e.message}` : '开局失败：网络异常')
    } finally {
      setCreating(false)
    }
  }

  const enterSession = (s: SessionOut) => {
    nav(FINISHED.includes(s.status) ? `/session/${s.id}/report` : `/session/${s.id}`)
  }

  return (
    <div className="lobby">
      <div className="top-links">
        <Link to="/archive">档案馆</Link>
        <Link to="/settings">设置</Link>
      </div>
      <h1>战役卷宗</h1>

      <div className="dossier-row">
        <div className="dossier">
          <h3>一渡赤水 · 统帅席</h3>
          <p>1935-01-24 至 01-29，8 个战略回合：占土城 → 青杠坡 → 一渡赤水。</p>
          <div className="mode-row">
            {MODES.map((m) => (
              <button
                type="button"
                key={m.key}
                className={`mode-chip${mode === m.key ? ' active' : ''}`}
                disabled={m.disabled}
                title={m.disabled ? '研究模式需专用构建并经确认弹窗，公开版不可用' : undefined}
                onClick={() => setMode(m.key)}
              >
                {m.label}
              </button>
            ))}
          </div>
          <button type="button" className="btn btn-seal" disabled={creating} onClick={() => void start()}>
            {creating ? '开局中…' : '开 局'}
          </button>
        </div>
        {LOCKED.map((c) => (
          <div key={c.title} className="dossier locked">
            <h3>{c.title}</h3>
            <p>{c.hint}</p>
            <span className="seal-tag">待 启</span>
          </div>
        ))}
      </div>
      {error && <p style={{ color: 'var(--danger)' }}>{error}</p>}

      <h2>继续存档</h2>
      {sessions.length === 0 && <p className="small-note">暂无存档。开一局，坐上统帅席。</p>}
      {sessions.map((s) => {
        const node = NODE_BY_KEY[s.current_node_key]
        const done = FINISHED.includes(s.status)
        return (
          <div key={s.id} className="save-item">
            <span className="grow">
              {s.scenario.title} · 第 {s.current_turn} 回合 {node ? `· ${node.title}` : ''} ·{' '}
              {s.mode}
              {done ? '（已终局）' : ''}
            </span>
            <span className="small-note">{new Date(s.created_at).toLocaleString()}</span>
            <button type="button" className="btn" onClick={() => enterSession(s)}>
              {done ? '看复盘' : '继续'}
            </button>
          </div>
        )
      })}

      <p className="small-note" style={{ marginTop: 30 }}>
        历史战役艺术化沙盘，非测绘导航地图 · AI 内容均为剧情化演绎，非史实原话
      </p>
    </div>
  )
}
