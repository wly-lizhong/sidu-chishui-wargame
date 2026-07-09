/**
 * ReplayReport（AAR，sandbox-visual-spec §10.4 M1 纸质感版）：
 * 战报正文（结局横幅/六维评分/双线对照/时间线/YELLOW 水印）抽为纯展示件
 * components/ReportBody.tsx，与公开回放页共用；本页保留轮询/发布/分享逻辑。
 * 报告未生成（404 SESSION_REPLAY_NOT_READY）时每 3s 轮询。
 */
import { useEffect, useRef, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { ApiError } from '../api/client.ts'
import { getAfterActionReport, publishReplay } from '../api/game.ts'
import type { ReviewReport } from '../api/types.ts'
import ReportBody from '../components/ReportBody.tsx'

export default function ReplayReport() {
  const { id } = useParams<{ id: string }>()
  const [report, setReport] = useState<ReviewReport | null>(null)
  const [waiting, setWaiting] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [shareUrl, setShareUrl] = useState<string | null>(null)
  const [publishing, setPublishing] = useState(false)
  const timerRef = useRef<ReturnType<typeof setTimeout> | null>(null)

  useEffect(() => {
    if (!id) return
    let alive = true
    const load = async () => {
      try {
        const r = await getAfterActionReport(id)
        if (!alive) return
        setReport(r)
        setWaiting(false)
        if (r.share.is_public && r.share.share_code) setShareUrl(`/replay/${r.share.share_code}`)
      } catch (e) {
        if (!alive) return
        if (e instanceof ApiError && e.code === 'SESSION_REPLAY_NOT_READY') {
          setWaiting(true)
          timerRef.current = setTimeout(() => void load(), 3000)
        } else {
          setError(e instanceof ApiError ? e.message : '战报载入失败')
        }
      }
    }
    void load()
    return () => {
      alive = false
      if (timerRef.current) clearTimeout(timerRef.current)
    }
  }, [id])

  const publish = async () => {
    if (!id) return
    setPublishing(true)
    try {
      const out = await publishReplay(id)
      setShareUrl(out.share_url)
    } catch (e) {
      setError(e instanceof ApiError ? `发布失败：${e.message}` : '发布失败：网络异常')
    } finally {
      setPublishing(false)
    }
  }

  return (
    <>
      <div className="page-topbar">
        <Link to="/lobby">← 返回战役卷宗</Link>
        <Link to={`/session/${id}`}>战略沙盘</Link>
      </div>
      <div className="report">
        <h1>战役复盘战报</h1>

        {waiting && <p>参谋部正在整理战报（每 3 秒查询一次）…</p>}
        {error && <p style={{ color: 'var(--danger)' }}>{error}</p>}

        {report && (
          <>
            <ReportBody
              ending_type={report.ending_type}
              score={report.score}
              report={report.report}
              timeline={report.timeline}
              zone={report.counterfactual_zone}
            />

            <h2>分享</h2>
            {shareUrl ? (
              <p>
                分享链接（未登录亦可查看）：<a href={shareUrl}>{location.origin + shareUrl}</a>
              </p>
            ) : (
              <button type="button" className="btn btn-seal" disabled={publishing} onClick={() => void publish()}>
                {publishing ? '发布中…' : '发布战报，生成分享码'}
              </button>
            )}

            <p className="small-note" style={{ marginTop: 26 }}>
              复盘为推演性内容，非历史评价；伤亡一律约数+区间呈现，口径存差异处以史料来源为准。
            </p>
          </>
        )}
      </div>
    </>
  )
}
