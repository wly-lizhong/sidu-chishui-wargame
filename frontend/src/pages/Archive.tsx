/**
 * Archive 档案馆（M1 占位版，sandbox-visual-spec §10.5）：
 * 人物 / 地点 / 来源 三 tab。人物与来源优先读 /api/archive/*（失败用前端注册表兜底），
 * 地点直接用 conventions §2 注册表（双名制）。
 */
import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { getArchiveCommanders, getArchiveSources } from '../api/game.ts'
import type { ArchiveClaimOut, ArchiveCommanderOut } from '../api/types.ts'
import { ARCHIVE_COMMANDERS_FALLBACK } from '../game/commanders.ts'
import { LOCATIONS } from '../game/locations.ts'

type Tab = 'people' | 'places' | 'sources'

const TYPE_LABEL: Record<string, string> = {
  TOWN: '城镇',
  BATTLEFIELD: '战场',
  HIGHGROUND: '制高点',
  STRONGPOINT: '要点',
  PASS: '垭口',
  FERRY: '渡口',
  CITY: '县城',
  EXIT: '出口方向',
}

export default function Archive() {
  const [tab, setTab] = useState<Tab>('people')
  const [commanders, setCommanders] = useState<ArchiveCommanderOut[] | null>(null)
  const [claims, setClaims] = useState<ArchiveClaimOut[] | null>(null)
  const [offline, setOffline] = useState(false)

  useEffect(() => {
    void getArchiveCommanders()
      .then((out) => setCommanders(out.items))
      .catch(() => setOffline(true))
    void getArchiveSources()
      .then((out) => setClaims(out.items))
      .catch(() => setClaims(null))
  }, [])

  return (
    <div className="archive">
      <div className="page-topbar" style={{ padding: 0, margin: '0 0 10px' }}>
        <Link to="/lobby">← 返回战役卷宗</Link>
      </div>
      <h1>档案馆</h1>
      <div className="tab-row">
        <button type="button" className={tab === 'people' ? 'active' : ''} onClick={() => setTab('people')}>
          人物
        </button>
        <button type="button" className={tab === 'places' ? 'active' : ''} onClick={() => setTab('places')}>
          地点
        </button>
        <button type="button" className={tab === 'sources' ? 'active' : ''} onClick={() => setTab('sources')}>
          史料来源
        </button>
      </div>

      {tab === 'people' && (
        <>
          {offline && (
            <p className="small-note">
              指挥部档案库未连接，以下为随包简表；完整生平与来源请连接后端后查阅。
            </p>
          )}
          <div className="card-grid">
            {commanders
              ? commanders.map((c) => (
                  <div key={c.commander_key} className="arch-card paper">
                    <h3>
                      {c.name}
                      <span className={`side-tag side-${c.side}`}>{c.side}</span>
                    </h3>
                    <p>{c.role_1935}</p>
                    <p className="small-note">{c.public_bio_md}</p>
                  </div>
                ))
              : ARCHIVE_COMMANDERS_FALLBACK.map((c) => (
                  <div key={c.commander_id} className="arch-card paper">
                    <h3>
                      {c.name}
                      <span className={`side-tag side-${c.side}`}>{c.side}</span>
                    </h3>
                    <p>{c.role}</p>
                  </div>
                ))}
          </div>
        </>
      )}

      {tab === 'places' && (
        <div className="card-grid">
          {LOCATIONS.map((l) => (
            <div key={l.location_id} className="arch-card paper">
              <h3>{l.name_1935}</h3>
              <p>
                今：{l.name_modern} · {TYPE_LABEL[l.type] ?? l.type}
              </p>
              <p className="small-note">
                沙盘坐标（示意）：{l.x}, {l.y} —— 历史战役艺术化沙盘，非测绘导航地图
              </p>
            </div>
          ))}
        </div>
      )}

      {tab === 'sources' && (
        <>
          {!claims && (
            <p className="small-note">史料 claim 库需连接指挥部（后端 /api/archive/sources）后查阅。</p>
          )}
          <div className="card-grid">
            {(claims ?? []).map((c) => (
              <div key={c.claim_key} className="arch-card paper" style={{ width: 300 }}>
                <h3 style={{ fontSize: 14 }}>{c.statement}</h3>
                <p className="small-note">
                  类别 {c.category} · 置信 {c.confidence}
                </p>
                <p>
                  {c.sources.map((s, i) => (
                    <span key={i} style={{ display: 'block', fontSize: 12 }}>
                      <span className="level-badge">{s.level}</span>
                      {s.title}
                      {s.publisher ? ` · ${s.publisher}` : ''}
                    </span>
                  ))}
                </p>
              </div>
            ))}
          </div>
        </>
      )}
    </div>
  )
}
