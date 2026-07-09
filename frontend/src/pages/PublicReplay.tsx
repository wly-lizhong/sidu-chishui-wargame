/**
 * PublicReplay（公开回放页，/replay/:code）—— 分享链接落地页，鉴权豁免：
 * 挂载即 fetch，不做 token 检查、不重定向、不 ensureGuestToken（未登录可看）。
 * 404 → 「回放不存在或未公开」友好页；成功渲染标题/发布时间/浏览数/摘要 +
 * <ReportBody/>（YELLOW 水印由组件内部强制）+ 合规页脚 + 「入席开局」CTA。
 */
import { useEffect, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { ApiError } from '../api/client.ts'
import { getPublicReplay } from '../api/replays.ts'
import type { PublicReplayOut } from '../api/replays.ts'
import ReportBody from '../components/ReportBody.tsx'
import './publicReplay.css'

export default function PublicReplay() {
  const { code } = useParams<{ code: string }>()
  const [replay, setReplay] = useState<PublicReplayOut | null>(null)
  const [notFound, setNotFound] = useState(false)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    if (!code) return
    let alive = true
    getPublicReplay(code)
      .then((r) => {
        if (alive) setReplay(r)
      })
      .catch((e) => {
        if (!alive) return
        if (e instanceof ApiError && e.status === 404) setNotFound(true)
        else setError(e instanceof ApiError ? e.message : '回放载入失败，请稍后重试')
      })
    return () => {
      alive = false
    }
  }, [code])

  if (notFound) {
    return (
      <div className="report public-replay">
        <h1>回放不存在或未公开</h1>
        <p className="small-note" style={{ marginTop: 14 }}>
          该分享码对应的战报可能尚未发布、已被撤回，或链接有误。
        </p>
        <p style={{ marginTop: 24 }}>
          <Link className="btn btn-seal pr-cta" to="/">入席开局</Link>
        </p>
      </div>
    )
  }

  return (
    <div className="report public-replay">
      {!replay && !error && <p>战报调取中…</p>}
      {error && <p style={{ color: 'var(--danger)' }}>{error}</p>}

      {replay && (
        <>
          <h1>{replay.title || '战役复盘战报'}</h1>
          <p className="pr-meta">
            {replay.published_at ? `发布于 ${replay.published_at.slice(0, 10)} · ` : ''}
            浏览 {replay.view_count} 次
          </p>
          {replay.summary_md && <p className="pr-summary">{replay.summary_md}</p>}

          <ReportBody
            ending_type={replay.ending_type}
            score={replay.score}
            report={replay.report}
            timeline={replay.timeline}
            zone={replay.counterfactual_zone}
          />

          <footer className="pr-footer">
            <p className="small-note">
              剧情化推演内容，非历史评价；伤亡一律约数+区间呈现，口径存差异处以史料来源为准。
            </p>
            <Link className="btn btn-seal pr-cta" to="/">
              入席开局 —— 你也来执掌统帅席
            </Link>
          </footer>
        </>
      )}
    </div>
  )
}
