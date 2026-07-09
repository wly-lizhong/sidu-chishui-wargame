/**
 * TacticalTheater 青杠坡战术剧场（M2：L1 + L2 演出，纯 DOM/CSS/SVG）：
 * - 7 战术节点（后端七键 → theaterMap qgp_* 视觉锚，sandbox §9.1 映射表）
 * - tick.units 1000×1000 归一化坐标 → 容器百分比，CSS transition（--tween-s 随速度折算，≤4s）
 * - hq_threat 仪表（CAUTION_50 / WARNING_80 / BREACH_100 变色，≥80 危急 vignette）
 * - L2：TheaterFxLayer（波次线/火线/氛围光效）+ 危机聚焦（§9.3：推近 qgp_hq → 基线抬升不回全景）
 * - 事件电报滚动条 + 6 张干预卡（大写 key，POST interventions）+ 暂停/0.5-4× 四档/跳过
 * - tick 来源：WS battle.tick / 轮询 events?after_seq 过滤 BATTLE_TICK（connection.ts）
 */
import { useEffect, useState, type CSSProperties } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { ApiError, newIdempotencyKey, tokenStorage } from '../api/client.ts'
import { playIntervention } from '../api/game.ts'
import TheaterFxLayer from '../components/TheaterFxLayer.tsx'
import '../components/theaterFx.css'
import { INTERVENTIONS } from '../game/interventions.ts'
import { CRISIS_TELEGRAM_NOTE, CRISIS_TELEGRAM_TEXT } from '../game/theaterFx.ts'
import {
  hqThreatBand,
  tacNormToPct,
  tacPxToPct,
  THEATER_NODE_BY_BACKEND_KEY,
  THEATER_NODES,
  THEATER_SPEEDS,
} from '../game/theaterMap.ts'
import { UNIT_BY_ID } from '../game/units.ts'
import { useSessionStore } from '../stores/sessionStore.ts'
import { useSettingsStore } from '../stores/settingsStore.ts'
import { useTheaterStore } from '../stores/theaterStore.ts'
import { backfillBattleTicks, ensureGameConnection } from '../ws/connection.ts'

const PHASE_LABEL: Record<string, string> = {
  PROBE: '试探',
  ASSAULT: '强攻',
  CRISIS: '危机',
  TURNING: '转折',
}

const POSTURE_LABEL: Record<string, string> = {
  ATTACK: '攻',
  DEFEND: '守',
  WITHDRAW: '撤',
  MOVE: '动',
  ROUT: '溃',
}

/** 伤亡克制口径：约数（百位取整），不给精确数（compliance §8） */
export function casualtyApprox(n: number): string {
  if (n <= 0) return '尚无确报'
  if (n < 100) return '约百人以内'
  return `约 ${Math.round(n / 100) * 100} 上下`
}

export default function TacticalTheater() {
  const { id } = useParams<{ id: string }>()
  const nav = useNavigate()
  const current = useTheaterStore((s) => s.current)
  const queueLen = useTheaterStore((s) => s.queue.length)
  const playing = useTheaterStore((s) => s.playing)
  const speed = useTheaterStore((s) => s.speed)
  const finished = useTheaterStore((s) => s.finished)
  const log = useTheaterStore((s) => s.log)
  const playedInterventions = useTheaterStore((s) => s.playedInterventions)
  const currentFx = useTheaterStore((s) => s.currentFx)
  const prevTick = useTheaterStore((s) => s.prevTick)
  const crisisFired = useTheaterStore((s) => s.crisisFired)
  const settingsSpeed = useSettingsStore((s) => s.theaterSpeed)
  const [note, setNote] = useState<string | null>(null)
  // 危机聚焦运镜（§9.3 一次性演出 → §9.4 基线抬升不回全景）
  const [crisisStage, setCrisisStage] = useState<'none' | 'focus' | 'hold'>('none')

  // 进场：连接 + 回补历史 tick + 用设置里的速度初始化
  useEffect(() => {
    if (!id) return
    if (!tokenStorage.get()) {
      nav('/')
      return
    }
    if (!useSessionStore.getState().session) void useSessionStore.getState().init(id)
    ensureGameConnection(id)
    void backfillBattleTicks(id)
    useTheaterStore.getState().setSpeed(settingsSpeed)
    // settingsSpeed 只作进场初值，不随设置页热更（演出中用页内控制）
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [id, nav])

  // 播放循环：5s/tick @1×
  useEffect(() => {
    if (!playing || finished) return
    const st = useTheaterStore.getState()
    if (st.current === null && st.queue.length > 0) st.playNext()
    const iv = setInterval(() => useTheaterStore.getState().playNext(), 5000 / speed)
    return () => clearInterval(iv)
  }, [playing, speed, finished, queueLen])

  // 危机聚焦：CRISIS_FOCUS 指令 → 1.2s 推近（scale 1.4）→ 2s 后落回 hold（scale 1.15）保持
  useEffect(() => {
    if (!currentFx.some((f) => f.type === 'CRISIS_FOCUS')) return
    setCrisisStage('focus')
    const t = window.setTimeout(() => setCrisisStage('hold'), 2000)
    return () => window.clearTimeout(t)
  }, [currentFx])

  // store reset（换局/重进）后镜头回全景
  useEffect(() => {
    if (!crisisFired) setCrisisStage('none')
  }, [crisisFired])

  const band = hqThreatBand(current?.hq_threat ?? 0)
  const available = new Set(current?.interventions_available ?? [])
  // 镜头原点 = qgp_hq 锚点的容器百分比；单位 tween 时长随速度折算且 ≤4s（§9.5）
  const hqAnchor = THEATER_NODE_BY_BACKEND_KEY.hq_position
  const hqPct = tacPxToPct(hqAnchor.x, hqAnchor.y)
  const tweenS = `${Math.min(4, 4 / speed).toFixed(2)}s`

  const play = async (key: string, confirmText: string) => {
    if (!id) return
    if (!window.confirm(confirmText)) return
    try {
      const out = await playIntervention(id, key, newIdempotencyKey())
      useTheaterStore.getState().markInterventionPlayed(key)
      setNote(out.effects_summary)
    } catch (e) {
      setNote(e instanceof ApiError ? `干预未被受理：${e.message}` : '干预未送达：网络异常')
    }
  }

  const skip = () => {
    if (window.confirm('跳过将直接结算并进入战报，确认跳过演出？')) {
      useTheaterStore.getState().skipAll()
    }
  }

  return (
    <div className="theater">
      <div className="theater-head">
        <Link to={`/session/${id}`}>← 战略沙盘</Link>
        <span className="gtime">
          {current ? current.game_time.replace('T', ' ') : '1935-01-28 晨 · 青杠坡'}
        </span>
        {current && <span className="phase-tag">{PHASE_LABEL[current.phase] ?? current.phase}</span>}
        {current && (
          <span className="small-note">
            战线承压 {Math.round(current.front_progress * 100)}%（越高越危）
          </span>
        )}
        <span style={{ flex: 1 }} />
        <div className="theater-controls">
          {playing ? (
            <button type="button" className="btn" onClick={() => useTheaterStore.getState().pause()}>
              暂停
            </button>
          ) : (
            <button type="button" className="btn" disabled={finished} onClick={() => useTheaterStore.getState().resume()}>
              继续
            </button>
          )}
          {THEATER_SPEEDS.map((s) => (
            <button
              type="button"
              key={s}
              className={s === speed ? 'btn btn-seal' : 'btn'}
              onClick={() => useTheaterStore.getState().setSpeed(s)}
            >
              {s}×
            </button>
          ))}
          <button type="button" className="btn" disabled={finished} onClick={skip}>
            跳过
          </button>
          {finished && (
            <button type="button" className="btn btn-seal" onClick={() => nav(`/session/${id}`)}>
              演出结束 · 返回战略沙盘
            </button>
          )}
        </div>
      </div>

      <div
        className={`theater-stage${band === 'WARNING_80' || band === 'BREACH_100' ? ' danger-vignette' : ''}${
          crisisStage === 'focus' ? ' crisis-focus' : ''
        }${crisisStage === 'hold' ? ' crisis-hold' : ''}`}
        style={{ '--tween-s': tweenS } as CSSProperties}
      >
        {!current && (
          <div className="stage-empty">
            战报接入中…（结算尚未推进到交战，或等待电台回传）
          </div>
        )}

        {/* 镜头层：危机聚焦 scale 作用于此，仪表/伤亡注记留在外层不随镜头缩放 */}
        <div className="stage-camera" style={{ transformOrigin: `${hqPct.left}% ${hqPct.top}%` }}>
          {/* L2 演出层（波次线/火线/光效，SVG+DOM） */}
          <TheaterFxLayer
            fx={currentFx}
            nodes={current?.nodes ?? []}
            prevNodes={prevTick?.nodes ?? null}
            speed={speed}
            playing={playing}
          />

          {/* 7 战术节点 */}
          {THEATER_NODES.map((n) => {
            const data = current?.nodes.find((x) => x.node_key === n.backend_key)
            const pos = tacPxToPct(n.x, n.y)
            const contested = data?.holder === 'CONTESTED'
            const hqFlash = n.backend_key === 'hq_position' && crisisStage === 'focus'
            return (
              <div
                key={n.backend_key}
                className={`tac-node${contested ? ' contested' : ''}${hqFlash ? ' hq-flash' : ''}`}
                style={{ left: `${pos.left}%`, top: `${pos.top}%` }}
              >
                <div className="tn-name">{n.name}</div>
                <div className="ctrl-bar" title={data ? `红方控制度 ${Math.round(data.control * 100)}%` : '未接敌'}>
                  <i style={{ width: `${(data?.control ?? 1) * 100}%` }} />
                </div>
                <div className="holder-flag">
                  {data ? (data.holder === 'RED' ? '红军据守' : data.holder === 'CHUAN' ? '川军占据' : '激烈争夺') : ''}
                </div>
              </div>
            )
          })}

          {/* 单位（tick.units 归一化坐标 → 容器 %） */}
          {current?.units
            .filter((u) => u.visible)
            .map((u) => {
              const meta = UNIT_BY_ID[u.unit_id]
              const pos = tacNormToPct(u.x, u.y)
              const side = meta?.side ?? 'CHUAN'
              const cls = side === 'RED' ? 'piece-red' : side === 'QIAN' ? 'piece-qian' : 'piece-chuan'
              const filled = Math.max(0, Math.min(5, Math.round((u.strength_pct > 1 ? u.strength_pct / 100 : u.strength_pct) * 5)))
              return (
                <div key={u.unit_id} className="tac-unit" style={{ left: `${pos.left}%`, top: `${pos.top}%` }}>
                  <div className={`piece ${cls}`}>
                    {meta?.short ?? u.unit_id}·{POSTURE_LABEL[u.posture] ?? u.posture}
                    <span className="pips">{'●'.repeat(filled) + '○'.repeat(5 - filled)}</span>
                  </div>
                </div>
              )
            })}
        </div>

        {/* hq_threat 仪表 */}
        <div className={`hq-gauge hq-${band}`}>
          <div>军委指挥所威胁</div>
          <div className="hq-num">{current?.hq_threat ?? 0}</div>
          <div className="hq-track">
            <i
              style={{
                width: `${Math.min(100, current?.hq_threat ?? 0)}%`,
                background:
                  band === 'STEADY' ? 'var(--ink)' : band === 'CAUTION_50' ? 'var(--warn)' : 'var(--danger)',
              }}
            />
          </div>
          <div>
            {band === 'STEADY' && '稳'}
            {band === 'CAUTION_50' && '承压'}
            {band === 'WARNING_80' && '危急！'}
            {band === 'BREACH_100' && '突破'}
          </div>
          {(current?.hq_threat_causes ?? []).slice(0, 3).map((c) => (
            <span key={c} className="cause-chip">
              {c}
            </span>
          ))}
        </div>

        {current && (
          <div className="casualty-note">
            我军伤亡{casualtyApprox(current.casualties.red)} · 敌伤亡{casualtyApprox(current.casualties.enemy)}
            <br />
            <span className="small-note">（约数口径，具体数字复盘对照史料）</span>
          </div>
        )}
      </div>

      {/* 右侧事件电报滚动条 */}
      <div className="theater-log paper">
        <div className="stream-head" style={{ fontFamily: 'var(--serif)', borderBottom: '1px solid #c9b98e', paddingBottom: 5 }}>
          战场电讯
        </div>
        {crisisFired && (
          <article className="tg-card unread crisis-card">
            <div className="tg-meta">
              <span className="tg-kind">危机急电 · 置顶</span>
            </div>
            <div className="tg-body">{CRISIS_TELEGRAM_TEXT}</div>
            <div className="tg-note">{CRISIS_TELEGRAM_NOTE}</div>
          </article>
        )}
        {note && (
          <article className="tg-card unread">
            <div className="tg-body">{note}</div>
            <div className="tg-note">（剧情化描述，非史实原话）</div>
          </article>
        )}
        {[...log].reverse().map((e, i) => (
          <article key={`${e.tick_no}_${i}`} className="tg-card">
            <div className="tg-meta">
              <span className="tg-kind">{e.kind}</span>
              <span>{e.game_time.replace('T', ' ')}</span>
            </div>
            <div className="tg-body">{e.text}</div>
          </article>
        ))}
        {log.length === 0 && !note && <div className="small-note">战场电讯将随演出滚动送达。</div>}
      </div>

      {/* 6 张干预卡 */}
      <div className="theater-cards">
        {INTERVENTIONS.map((card) => {
          const played = playedInterventions.includes(card.key)
          const usable = available.has(card.key) && !played
          return (
            <button
              type="button"
              key={card.key}
              className={`iv-card${played ? ' played' : ''}`}
              disabled={!usable}
              title={played ? '已执行' : usable ? card.confirm : '当前不可用（时机未到或条件不满足）'}
              onClick={() => void play(card.key, card.confirm)}
            >
              <b>{card.name}</b>
              <small>{card.desc}</small>
              <small className="small-note">{played ? '已执行' : usable ? '可打出' : '不可用'}</small>
            </button>
          )
        })}
      </div>
    </div>
  )
}
