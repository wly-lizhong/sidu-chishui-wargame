/**
 * Settings（M1 本地版）：演出速度 / 新手模式开关；
 * 研究模式项显示但禁用（公开版领袖无实时 LLM 代码路径，conventions §8-2 / compliance §6）。
 */
import { Link } from 'react-router-dom'
import { THEATER_SPEEDS } from '../game/theaterMap.ts'
import { useSettingsStore } from '../stores/settingsStore.ts'

export default function Settings() {
  const noviceMode = useSettingsStore((s) => s.noviceMode)
  const theaterSpeed = useSettingsStore((s) => s.theaterSpeed)

  return (
    <div className="settings-page">
      <div className="page-topbar" style={{ padding: 0, margin: '0 0 10px' }}>
        <Link to="/lobby">← 返回战役卷宗</Link>
      </div>
      <h1>机要科登记簿 · 设置</h1>

      <div className="settings-item paper">
        <input
          id="novice"
          type="checkbox"
          checked={noviceMode}
          onChange={(e) => useSettingsStore.getState().setNoviceMode(e.target.checked)}
        />
        <div className="grow">
          <h3>
            <label htmlFor="novice">新手模式（文字化资源档位）</label>
          </h3>
          <p>顶部资源栏以「兵力尚可 / 弹药紧张」等文字档位呈现，代替数值条；不改变战局难度。</p>
        </div>
      </div>

      <div className="settings-item paper">
        <div className="grow">
          <h3>战术剧场演出速度</h3>
          <p>基准 1× = 每 5 秒一拍战报；进入剧场时按此初始化，演出中可随时调整。</p>
          <p>
            {THEATER_SPEEDS.map((s) => (
              <button
                type="button"
                key={s}
                className={s === theaterSpeed ? 'btn btn-seal' : 'btn'}
                style={{ marginRight: 8 }}
                onClick={() => useSettingsStore.getState().setTheaterSpeed(s)}
              >
                {s}×
              </button>
            ))}
          </p>
        </div>
      </div>

      <div className="settings-item paper" style={{ opacity: 0.65 }}>
        <input type="checkbox" checked={false} disabled readOnly />
        <div className="grow">
          <h3>研究模式（不可用）</h3>
          <p>
            公开版本中，毛泽东 / 周恩来无实时 AI 对话代码路径（其内容为预写文案 + 规则触发，属结构性限制而非开关）。
            研究模式仅面向专用研究构建，开启前需逐字确认研究用途声明（compliance §6），本版本不提供该路径。
          </p>
        </div>
      </div>

      <p className="small-note">
        本作 AI 台词均为剧情化演绎（非史实原话）；沙盘为历史战役艺术化沙盘，非测绘导航地图。
      </p>
    </div>
  )
}
