/**
 * ReportBody —— 战报正文纯展示件（私有页 ReplayReport 与公开页 PublicReplay 共用）：
 * 结局横幅（六型印章）/ 六维评分格 / divergences 双线对照 / 伤亡口径 / 战役时间线。
 * zone==='YELLOW' 时组件内部无条件渲染斜置「非史实推演」水印（调用方关不掉，compliance 硬约束）。
 * 依赖 index.css 的 .report 系列样式（须渲染在 .report 容器内，水印定位锚 .report 的 relative）。
 */
import type {
  AarReportBody,
  AarScore,
  AarTimelineItem,
  CounterfactualZone,
  EndingType,
} from '../api/types.ts'
import { ENDING_LABEL, SCORE_DIMS } from './reportBodyConstants.ts'

export interface ReportBodyProps {
  ending_type: EndingType
  /** 公开回放接口 score 可为 null（backend PublicReplayOut）：整格降级为「—」 */
  score: AarScore | null
  report: AarReportBody
  timeline: AarTimelineItem[]
  zone: CounterfactualZone
}

export default function ReportBody({ ending_type, score, report, timeline, zone }: ReportBodyProps) {
  return (
    <>
      {zone === 'YELLOW' && <div className="watermark">非史实推演</div>}

      <div className="ending-banner">
        <span className="ending-seal">{ENDING_LABEL[ending_type]}</span>
        <div>
          <div style={{ fontSize: 22, fontFamily: 'var(--serif)' }}>
            总评 {score ? score.total : '—'} 分
          </div>
          <span className="zone-tag">反事实评估：{zone}</span>
        </div>
      </div>

      <h2>六维评分</h2>
      <div className="score-grid">
        {SCORE_DIMS.map((d) => {
          const v = score ? score[d.key as keyof AarScore] : undefined
          return (
            <div key={d.key} className="score-cell">
              {d.label}
              <b>{typeof v === 'number' ? v : '—'}</b>
            </div>
          )
        })}
      </div>

      <h2>双线对照 · 关键分歧点</h2>
      {(report.divergences ?? []).length === 0 && (
        <p className="small-note">本局与史实进程基本重合，未记录到显著分歧点。</p>
      )}
      {(report.divergences ?? []).map((d, i) => (
        <div key={i} className="divergence">
          <b>
            {d.turn ? `回合 ${d.turn} · ` : ''}
            {d.title ?? d.key ?? `分歧点 ${i + 1}`}
          </b>
          {d.zone && d.zone !== 'GREEN' && <span className="zone-tag" style={{ marginLeft: 8 }}>非史实推演</span>}
          {d.player_line && <p className="line-player">你的抉择：{d.player_line}</p>}
          {d.historical_line && <p className="line-history">史实进程：{d.historical_line}</p>}
        </div>
      ))}

      {report.casualty_presentation && (
        <>
          <h2>伤亡口径</h2>
          <p style={{ fontSize: 13 }}>{report.casualty_presentation}</p>
        </>
      )}

      <h2>战役时间线</h2>
      {timeline.map((t) => (
        <div key={t.seq} className={`timeline-item${t.revealed ? ' revealed' : ''}`}>
          <span className="seq">
            回合{t.turn}
          </span>
          <span style={{ flex: 1 }}>{t.summary}</span>
          {t.revealed && <span className="reveal-tag">复盘揭示</span>}
        </div>
      ))}
    </>
  )
}
