/** 回合节点注册表（8 回合）—— 与 conventions §5 一字不差 */

export interface TurnNode {
  turn: number
  node_key: string
  title: string
  date_label: string
}

export const TURN_NODES: readonly TurnNode[] = [
  { turn: 1, node_key: 'occupy_tucheng', title: '占土城', date_label: '1935-01-24' },
  { turn: 2, node_key: 'north_setback', title: '北取赤水受挫', date_label: '1935-01-25' },
  { turn: 3, node_key: 'assess_pursuers', title: '判断川军追兵', date_label: '1935-01-26' },
  { turn: 4, node_key: 'ambush_qinggangpo', title: '青杠坡设伏', date_label: '1935-01-27' },
  { turn: 5, node_key: 'tucheng_bloody_morning', title: '土城血战上午', date_label: '1935-01-28 上午' },
  { turn: 6, node_key: 'crisis_intervention', title: '危机干预', date_label: '1935-01-28 午后' },
  { turn: 7, node_key: 'westward_decision', title: '是否止损西渡', date_label: '1935-01-28 夜' },
  { turn: 8, node_key: 'cross_chishui', title: '架桥渡河·一渡赤水', date_label: '1935-01-29' },
]

export const NODE_BY_KEY: Record<string, TurnNode> = Object.fromEntries(
  TURN_NODES.map((n) => [n.node_key, n]),
)
