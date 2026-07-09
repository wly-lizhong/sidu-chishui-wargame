/**
 * StrategicTable 主界面 —— 五区布局（sandbox-visual-spec §2）：
 * A 顶部资源栏 / B 将领面板 / C 中央 Leaflet 沙盘 / D 电报中心 / E 回合条。
 * 数据：init snapshot+telegrams → WS（断线自动降级 5s 轮询）。
 */
import { useEffect } from 'react'
import { useNavigate, useParams } from 'react-router-dom'
import { tokenStorage } from '../api/client.ts'
import CommanderPanel from '../components/CommanderPanel.tsx'
import OrderConfirmCard from '../components/OrderConfirmCard.tsx'
import ResourceBar from '../components/ResourceBar.tsx'
import SandboxMap from '../components/SandboxMap.tsx'
import TelegramCenter from '../components/TelegramCenter.tsx'
import TurnBar from '../components/TurnBar.tsx'
import { useOrderUiStore } from '../stores/orderUiStore.ts'
import { useSessionStore } from '../stores/sessionStore.ts'
import { useSettingsStore } from '../stores/settingsStore.ts'
import { useTelegramStore } from '../stores/telegramStore.ts'
import { ensureGameConnection } from '../ws/connection.ts'

export default function StrategicTable() {
  const { id } = useParams<{ id: string }>()
  const nav = useNavigate()
  const session = useSessionStore((s) => s.session)
  const snapshot = useSessionStore((s) => s.snapshot)
  const wsStatus = useSessionStore((s) => s.wsStatus)
  const error = useSessionStore((s) => s.error)
  const noviceLocal = useSettingsStore((s) => s.noviceMode)
  const pendingAction = useOrderUiStore((s) => s.pendingAction)

  useEffect(() => {
    if (!id) return
    if (!tokenStorage.get()) {
      nav('/')
      return
    }
    void useSessionStore.getState().init(id)
    void useTelegramStore.getState().loadInitial(id)
    ensureGameConnection(id)
  }, [id, nav])

  const novice = session?.mode === 'NOVICE' || noviceLocal

  return (
    <div className="strategic">
      <ResourceBar snapshot={snapshot} novice={novice} />
      <CommanderPanel />
      <div className="map-zone">
        <SandboxMap />
        <OrderConfirmCard />
        {wsStatus === 'polling' && (
          <div className="ws-degraded">电台失联，改为每 5 秒轮询战况（自动重连中）</div>
        )}
        {pendingAction && <div className="map-pick-hint">请在沙盘上点选目标地点</div>}
        <div className="map-scale-note">约十里（示意） · 北 ↑</div>
        <div className="map-corner-note">历史战役艺术化沙盘，非测绘导航地图</div>
      </div>
      <TelegramCenter />
      <TurnBar />
      {error && <div className="toast-error">{error}</div>}
    </div>
  )
}
