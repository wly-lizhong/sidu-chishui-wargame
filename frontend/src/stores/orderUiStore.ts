/**
 * orderUiStore —— 下令三合一的共享 UI 状态（sandbox-visual-spec §8）：
 * 沙盘选中单位 → 点击目标地点 / 按钮面板选动作 → 命令确认卡 → POST orders。
 */
import { create } from 'zustand'
import type { OrderAction, OrderPriority } from '../api/types.ts'

/** 需要目标地点的动作（§8.2） */
export const ACTIONS_NEED_TARGET: readonly OrderAction[] = [
  'ATTACK',
  'RECON',
  'MARCH',
  'FEINT',
  'PREPARE_CROSSING',
]

export interface OrderDraft {
  unitId: string
  action: OrderAction
  locationId: string | null
  priority: OrderPriority
  /** 下令入口（确认卡提交时区分 source） */
  via: 'MAP' | 'BUTTON'
}

export interface OrderUiState {
  /** 沙盘/面板当前选中的己方单位 */
  selectedUnitId: string | null
  /** 按钮面板待选目标的动作（进入地图选点模式） */
  pendingAction: OrderAction | null
  /** 待确认命令草稿（非空 = 确认卡打开） */
  draft: OrderDraft | null
  submitting: boolean
  notice: string | null

  selectUnit: (unitId: string | null) => void
  /** 点按钮：无需目标的动作直接出确认卡；需要目标的进入选点模式 */
  pressAction: (action: OrderAction) => void
  /** 地图点击目标地点（选中单位后） */
  pickLocation: (locationId: string) => void
  setDraft: (d: OrderDraft | null) => void
  patchDraft: (p: Partial<OrderDraft>) => void
  setSubmitting: (v: boolean) => void
  setNotice: (n: string | null) => void
  clear: () => void
}

export const useOrderUiStore = create<OrderUiState>()((set, get) => ({
  selectedUnitId: null,
  pendingAction: null,
  draft: null,
  submitting: false,
  notice: null,

  selectUnit: (unitId) => set({ selectedUnitId: unitId, pendingAction: null, draft: null }),

  pressAction: (action) => {
    const { selectedUnitId } = get()
    if (!selectedUnitId) {
      set({ notice: '请先在沙盘或列表中选中一支部队' })
      return
    }
    if (ACTIONS_NEED_TARGET.includes(action)) {
      set({ pendingAction: action, draft: null, notice: '请在沙盘上点选目标地点' })
    } else {
      set({
        pendingAction: null,
        draft: {
          unitId: selectedUnitId,
          action,
          locationId: null,
          priority: 'NORMAL',
          via: 'BUTTON',
        },
        notice: null,
      })
    }
  },

  pickLocation: (locationId) => {
    const { selectedUnitId, pendingAction, draft } = get()
    if (!selectedUnitId) return
    // 确认卡已打开：点选地点只更新目标，不重置动作
    if (draft) {
      set({ draft: { ...draft, locationId }, notice: null })
      return
    }
    set({
      draft: {
        unitId: selectedUnitId,
        action: pendingAction ?? 'MARCH',
        locationId,
        priority: 'NORMAL',
        via: pendingAction ? 'BUTTON' : 'MAP',
      },
      pendingAction: null,
      notice: null,
    })
  },

  setDraft: (d) => set({ draft: d }),
  patchDraft: (p) =>
    set((st) => ({ draft: st.draft ? { ...st.draft, ...p } : st.draft })),
  setSubmitting: (v) => set({ submitting: v }),
  setNotice: (n) => set({ notice: n }),
  clear: () =>
    set({ selectedUnitId: null, pendingAction: null, draft: null, submitting: false, notice: null }),
}))
