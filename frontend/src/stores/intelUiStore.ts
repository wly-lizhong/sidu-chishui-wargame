/**
 * intelUiStore —— 情报复核 UI 记账（sandbox-visual-spec §7.4/§7.5）。
 * 事实约束：engine.pending_verifications 不进玩家视图（api-contract §2.3.10）→
 * "复核在途"状态由前端本地记账：
 * - POST verify 202 受理 → pending[reportId] = {method, resultTurn}；
 * - 模块级订阅 sessionStore 快照差分：verified false→true 翻转 → 入 verifiedFlash 队列
 *   （沙盘虚影一次性脉冲 + 情报卡朱红章）并清账；
 * - 超过 result_expected_turn + 1 仍未翻真（掷骰失败/迟到）→ 静默清账，按钮恢复可用。
 */
import { create } from 'zustand'
import { ApiError } from '../api/client.ts'
import { verifyIntel } from '../api/game.ts'
import type { IntelReportBrief, IntelVerifyMethod } from '../api/types.ts'
import { computeVerifiedFlips } from '../game/intelViz.ts'
import { useSessionStore } from './sessionStore.ts'

export interface PendingVerification {
  method: IntelVerifyMethod
  /** 后端预告的出结果回合（result_expected_turn） */
  resultTurn: number
}

export interface IntelUiState {
  /** intel_report_id → 在途复核记账 */
  pending: Record<string, PendingVerification>
  /** verified 刚翻真的 intel_report_id 队列（消费方播完动画后 clearFlash） */
  verifiedFlash: string[]
  /** intel_report_id → 最近一次复核请求的提示文案（202/422/409 文案化） */
  noticeById: Record<string, string>
  /** 正在请求中的 reportId（防连点） */
  requestingId: string | null

  requestVerify: (
    sessionId: string,
    reportId: string,
    method: IntelVerifyMethod,
  ) => Promise<boolean>
  /** 快照差分入口（模块级订阅调用；导出供测试/复用） */
  applySnapshotDiff: (
    prevReports: IntelReportBrief[] | null,
    nextReports: IntelReportBrief[],
    currentTurn: number,
  ) => void
  clearFlash: (ids: string[]) => void
  reset: () => void
}

export const useIntelUiStore = create<IntelUiState>()((set, get) => ({
  pending: {},
  verifiedFlash: [],
  noticeById: {},
  requestingId: null,

  requestVerify: async (sessionId, reportId, method) => {
    const st = get()
    if (st.requestingId) return false
    if (st.pending[reportId]) {
      set((s) => ({ noticeById: { ...s.noticeById, [reportId]: '复核已在途，静候回报' } }))
      return false
    }
    set({ requestingId: reportId })
    try {
      const out = await verifyIntel(sessionId, reportId, method)
      set((s) => ({
        requestingId: null,
        pending: {
          ...s.pending,
          [reportId]: { method: out.method, resultTurn: out.result_expected_turn },
        },
        noticeById: {
          ...s.noticeById,
          [reportId]: `复核已派出，预计第 ${out.result_expected_turn} 回合回报（机要科消耗 ${out.capacity_cost}）`,
        },
      }))
      return true
    } catch (e) {
      let msg = '复核请求未送达：网络异常，请稍后再试'
      if (e instanceof ApiError) {
        if (e.status === 422 && e.code === 'ORDER_VERIFY_NOT_VERIFIABLE') {
          msg =
            e.detail['reason'] === 'pending'
              ? '该情报已有复核在途'
              : '该情报当前不可复核（已复核或已被新情报替代）'
        } else if (e.status === 422 && e.code === 'ORDER_CAPACITY_EXCEEDED') {
          msg = '机要科容量不足，本回合无法再派复核'
        } else if (e.status === 409) {
          msg = '当前阶段不可复核（待进入下令阶段再试）'
        } else {
          msg = `复核请求被驳回：${e.message}`
        }
      }
      set((s) => ({ requestingId: null, noticeById: { ...s.noticeById, [reportId]: msg } }))
      return false
    }
  },

  applySnapshotDiff: (prevReports, nextReports, currentTurn) => {
    const flips = computeVerifiedFlips(prevReports, nextReports)
    set((s) => {
      const pending = { ...s.pending }
      const verifiedNow = new Set(
        nextReports.filter((r) => r.verified).map((r) => r.intel_report_id),
      )
      let changed = false
      for (const id of Object.keys(pending)) {
        const p = pending[id]
        if (verifiedNow.has(id) || (p && currentTurn > p.resultTurn + 1)) {
          delete pending[id]
          changed = true
        }
      }
      const newFlips = flips.filter((id) => !s.verifiedFlash.includes(id))
      if (!changed && newFlips.length === 0) return s
      return {
        ...s,
        pending,
        verifiedFlash:
          newFlips.length > 0 ? [...s.verifiedFlash, ...newFlips] : s.verifiedFlash,
      }
    })
  },

  clearFlash: (ids) => {
    if (ids.length === 0) return
    const drop = new Set(ids)
    set((s) => ({ verifiedFlash: s.verifiedFlash.filter((id) => !drop.has(id)) }))
  },

  reset: () => set({ pending: {}, verifiedFlash: [], noticeById: {}, requestingId: null }),
}))

// 模块级差分订阅：快照更替时驱动 verifiedFlash 与在途清账（组件无须各自 diff）
useSessionStore.subscribe((state, prevState) => {
  const next = state.snapshot
  if (!next || next === prevState.snapshot) return
  useIntelUiStore
    .getState()
    .applySnapshotDiff(
      prevState.snapshot?.player_view.intel_reports ?? null,
      next.player_view.intel_reports ?? [],
      next.turn,
    )
})
