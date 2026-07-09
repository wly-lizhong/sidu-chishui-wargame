/**
 * 命令确认卡（sandbox-visual-spec §8.1 第 3 步简化态）：
 * 选中单位 + 目标地点 → 确认动作/优先级 → POST /api/sessions/{id}/orders（结构化 items）。
 */
import { useState } from 'react'
import { ApiError, newIdempotencyKey } from '../api/client.ts'
import { submitOrder } from '../api/game.ts'
import type { OrderAction, OrderPriority } from '../api/types.ts'
import { ACTION_LABEL, PRIORITY_LABEL } from '../game/actionLabels.ts'
import { LOCATION_BY_ID } from '../game/locations.ts'
import { UNIT_BY_ID } from '../game/units.ts'
import { ACTIONS_NEED_TARGET, useOrderUiStore } from '../stores/orderUiStore.ts'
import { useSessionStore } from '../stores/sessionStore.ts'

const ALL_ACTIONS = Object.keys(ACTION_LABEL) as OrderAction[]
const ALL_PRIORITIES = Object.keys(PRIORITY_LABEL) as OrderPriority[]

export default function OrderConfirmCard() {
  const draft = useOrderUiStore((s) => s.draft)
  const submitting = useOrderUiStore((s) => s.submitting)
  const sessionId = useSessionStore((s) => s.sessionId)
  const snapshot = useSessionStore((s) => s.snapshot)
  const [idemKey, setIdemKey] = useState<string | null>(null)

  if (!draft || !sessionId) return null
  const unit = UNIT_BY_ID[draft.unitId]
  const loc = draft.locationId ? LOCATION_BY_ID[draft.locationId] : null
  const needsTarget = ACTIONS_NEED_TARGET.includes(draft.action)
  const cap = snapshot?.player_view.signal_capacity
  const canSubmit = !submitting && (!needsTarget || !!loc)

  const submit = async () => {
    const ui = useOrderUiStore.getState()
    // 重试复用同一幂等键，新意图（卡片重开）换新键
    const key = idemKey ?? newIdempotencyKey()
    setIdemKey(key)
    ui.setSubmitting(true)
    try {
      const out = await submitOrder(
        sessionId,
        {
          source: draft.via === 'MAP' ? 'MAP_ACTION' : 'BUTTON',
          items: [
            {
              target_unit: draft.unitId,
              action: draft.action,
              ...(draft.locationId ? { location: draft.locationId } : {}),
              priority: draft.priority,
            },
          ],
          map_refs: [draft.unitId, ...(draft.locationId ? [draft.locationId] : [])],
        },
        key,
      )
      const capOut = out.capacity
      ui.setNotice(
        capOut
          ? `电令已发（机要科 ${capOut.used}/${capOut.capacity}${capOut.overloaded ? '，已超载' : ''}）`
          : '电令已交机要科发出',
      )
      ui.setDraft(null)
      ui.setSubmitting(false)
      setIdemKey(null)
      void useSessionStore.getState().refresh()
    } catch (e) {
      ui.setSubmitting(false)
      ui.setNotice(e instanceof ApiError ? `电令未发出：${e.message}` : '电令未发出：网络异常')
    }
  }

  const cancel = () => {
    useOrderUiStore.getState().setDraft(null)
    setIdemKey(null)
  }

  return (
    <div className="order-card paper">
      <h4>命令确认</h4>
      <div>
        <b>{unit?.name ?? draft.unitId}</b>
        {loc ? ` → ${loc.name_1935}（${loc.name_modern}）` : '（原地）'}
      </div>
      <div className="row">
        <span>动作</span>
        <select
          value={draft.action}
          onChange={(e) =>
            useOrderUiStore.getState().patchDraft({ action: e.target.value as OrderAction })
          }
        >
          {ALL_ACTIONS.map((a) => (
            <option key={a} value={a}>
              {ACTION_LABEL[a]} {a}
            </option>
          ))}
        </select>
        <span>优先级</span>
        <select
          value={draft.priority}
          onChange={(e) =>
            useOrderUiStore.getState().patchDraft({ priority: e.target.value as OrderPriority })
          }
        >
          {ALL_PRIORITIES.map((p) => (
            <option key={p} value={p}>
              {PRIORITY_LABEL[p]}
            </option>
          ))}
        </select>
      </div>
      {cap && (
        <div className="row small-note">
          机要科容量：已用 {cap.used}/{cap.turn_capacity}
          {cap.overloaded ? '（超载，电令可能延迟或误传）' : ''}
        </div>
      )}
      {needsTarget && !loc && (
        <div className="warn-line">该动作需要目标——请在沙盘上点选目标地点</div>
      )}
      <div className="actions">
        <button type="button" className="btn btn-seal" disabled={!canSubmit} onClick={() => void submit()}>
          拟电发出
        </button>
        <button type="button" className="btn" onClick={cancel}>
          取消
        </button>
      </div>
    </div>
  )
}
