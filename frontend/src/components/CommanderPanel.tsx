/**
 * B 区将领面板（sandbox-visual-spec §2.3）：7 行，只列可收玩家电令的红军将领。
 * mao_zedong / zhou_enlai 结构性不在 PANEL_COMMANDERS（conventions §8-2），无对话入口。
 * commander.typing WS 帧 → "正在拟电…"；未读复电数 → 红点。
 */
import { useEffect, useMemo, useState } from 'react'
import type { CommanderTypingPayload } from '../api/types.ts'
import { PANEL_COMMANDERS } from '../game/commanders.ts'
import { UNIT_BY_ID } from '../game/units.ts'
import { useOrderUiStore } from '../stores/orderUiStore.ts'
import { useTelegramStore } from '../stores/telegramStore.ts'
import { onWsMessage } from '../ws/connection.ts'

export default function CommanderPanel() {
  const items = useTelegramStore((s) => s.items)
  const selectedUnitId = useOrderUiStore((s) => s.selectedUnitId)
  const [typing, setTyping] = useState<Record<string, boolean>>({})

  useEffect(
    () =>
      onWsMessage('commander.typing', (msg) => {
        const p = msg.payload as CommanderTypingPayload
        setTyping((t) => ({ ...t, [p.commander_key]: p.state === 'START' }))
      }),
    [],
  )

  const unreadBy = useMemo(() => {
    const m: Record<string, number> = {}
    for (const t of items) {
      if (!t.is_read && t.sender_commander_key) {
        m[t.sender_commander_key] = (m[t.sender_commander_key] ?? 0) + 1
      }
    }
    return m
  }, [items])

  return (
    <aside className="commander-panel">
      {PANEL_COMMANDERS.map((c) => {
        const unit = c.unit_id ? UNIT_BY_ID[c.unit_id] : null
        const selected = !!c.unit_id && c.unit_id === selectedUnitId
        return (
          <button
            type="button"
            key={c.commander_id}
            className={`cmd-row${selected ? ' selected' : ''}`}
            onClick={() => {
              const ui = useOrderUiStore.getState()
              if (c.unit_id) {
                ui.selectUnit(selected ? null : c.unit_id)
              } else {
                ui.setNotice(`${c.name}不直接统辖某一部，请以电报形式下达全军令`)
              }
            }}
          >
            <span className="cmd-avatar">{c.name[0]}</span>
            <span className="cmd-main">
              <b>{c.name}</b>
              {unit && <span className="unit-tag">{unit.name}</span>}
              <small>{c.role}</small>
              {typing[c.commander_id] && <span className="cmd-typing">正在拟电…</span>}
            </span>
            {(unreadBy[c.commander_id] ?? 0) > 0 && (
              <i className="cmd-dot">{unreadBy[c.commander_id]}</i>
            )}
          </button>
        )
      })}
    </aside>
  )
}
