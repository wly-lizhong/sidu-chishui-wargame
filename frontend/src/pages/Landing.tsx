/**
 * Landing（sandbox-visual-spec §10.1，M1 占位版）：
 * 书法标题 + 单一主 CTA「入席」（游客一键进入 → POST /api/auth/guest → CampaignLobby）。
 */
import { useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { ApiError, ensureGuestToken } from '../api/client.ts'

export default function Landing() {
  const nav = useNavigate()
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const enter = async () => {
    setBusy(true)
    setError(null)
    try {
      await ensureGuestToken()
      nav('/lobby')
    } catch (e) {
      setError(
        e instanceof ApiError
          ? `进入失败：${e.message}`
          : '无法连接指挥部服务——请确认后端已在 :8000 启动',
      )
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="landing">
      <div>
        <h1>四渡赤水 · 统帅席</h1>
        <p className="sub">1935 年 1 月，黔北。土城之侧，赤水之滨——统帅席上，是你。</p>
      </div>
      <button type="button" className="btn btn-seal" style={{ fontSize: 20, padding: '12px 48px' }} disabled={busy} onClick={() => void enter()}>
        {busy ? '入席中…' : '入 席（以游客身份进入）'}
      </button>
      {error && <p style={{ color: 'var(--danger)' }}>{error}</p>}
      <div className="features">
        <div className="feature-card">
          <h3>AI 将领电报往来</h3>
          <p>彭德怀、林彪、刘伯承……将领各有主见，会建议、会异议。一切命令皆电报。</p>
        </div>
        <div className="feature-card">
          <h3>情报迷雾</h3>
          <p>敌情只有口径与可信度，没有真值。旅与团的一字之差，足以改写一场战斗。</p>
        </div>
        <div className="feature-card">
          <h3>史实复盘</h3>
          <p>终局双线对照：你的每一步 vs 历史的每一步，误译真相复盘时揭示。</p>
        </div>
      </div>
      <p>
        <Link to="/archive">档案馆</Link>
      </p>
      <footer>
        本作为历史推演游戏：沙盘为历史战役艺术化沙盘，非测绘导航地图；
        <br />
        全部 AI 台词均为剧情化演绎（非史实原话），复盘提供史实对照与来源。
      </footer>
    </div>
  )
}
