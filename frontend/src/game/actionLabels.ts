/**
 * 命令动作中文标签与按钮面板配置 —— sandbox-visual-spec §8.2，
 * enum 值与 conventions §6 order_action_enum 一字不差。
 */
import type { OrderAction, OrderPriority } from '../api/types.ts'

export const ACTION_LABEL: Record<OrderAction, string> = {
  MARCH: '急行军',
  ATTACK: '强攻',
  DEFEND: '设伏',
  RECON: '侦察',
  WITHDRAW: '撤退',
  PREPARE_CROSSING: '架桥',
  RESERVE: '待命',
  FEINT: '佯动',
  REST: '休整',
}

/** D2 主面板 7 键（高频）—— 施工任务书指定的七按钮 */
export const ORDER_BUTTONS: readonly { action: OrderAction; label: string }[] = [
  { action: 'ATTACK', label: '强攻' },
  { action: 'WITHDRAW', label: '撤退' },
  { action: 'DEFEND', label: '设伏' },
  { action: 'RECON', label: '侦察' },
  { action: 'MARCH', label: '急行军' },
  { action: 'PREPARE_CROSSING', label: '架桥' },
  { action: 'REST', label: '休整' },
]

export const PRIORITY_LABEL: Record<OrderPriority, string> = {
  LOW: '从缓',
  NORMAL: '常规',
  HIGH: '加急',
  URGENT: '十万火急',
}
