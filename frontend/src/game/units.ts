/**
 * 单位注册表（红军 7 + 敌方 6）—— unit_id / 名称 / 阵营 / 层级 / 指挥官与 conventions §3 一字不差。
 * initial 为 M1 沙盘摆位（norm 坐标）：按 conventions "初始位置" 列落点，
 * 描述性位置（"以北 / 南翼 / 外围 / 随…"）以对应地点坐标加小偏移表达。
 */
import { LOCATION_BY_ID } from './locations.ts'

export type UnitSide = 'RED' | 'CHUAN' | 'QIAN' | 'CENTRAL'
export type UnitEchelon =
  | 'HQ'
  | 'CORPS'
  | 'DIVISION'
  | 'REGIMENT'
  | 'GROUP'
  | 'GARRISON'
  | 'REMNANT'
  | 'OFFMAP'
  | 'COMMAND'

export interface GameUnit {
  unit_id: string
  name: string
  /** 牌面简称（sandbox-visual-spec §6.3） */
  short: string
  side: UnitSide
  echelon: UnitEchelon
  commander_id: string | null
  /** 初始摆位（norm）；OFFMAP/COMMAND 不上棋盘为 null */
  initial: { x: number; y: number } | null
}

const at = (locId: string, dx = 0, dy = 0) => {
  const l = LOCATION_BY_ID[locId]
  return { x: l.x + dx, y: l.y + dy }
}

export const UNITS: readonly GameUnit[] = [
  { unit_id: 'red_1_corps', name: '红一军团', short: '红一', side: 'RED', echelon: 'CORPS', commander_id: 'lin_biao', initial: at('huangpidong', 0, -33) },
  { unit_id: 'red_2_division', name: '红二师', short: '红二师', side: 'RED', echelon: 'DIVISION', commander_id: null, initial: at('huangpidong', 18, -20) },
  { unit_id: 'red_3_corps', name: '红三军团', short: '红三', side: 'RED', echelon: 'CORPS', commander_id: 'peng_dehuai', initial: at('qinggangpo') },
  { unit_id: 'red_5_corps', name: '红五军团', short: '红五', side: 'RED', echelon: 'CORPS', commander_id: 'dong_zhentang', initial: at('qinggangpo', 8, 24) },
  { unit_id: 'red_9_corps', name: '红九军团', short: '红九', side: 'RED', echelon: 'CORPS', commander_id: 'luo_binghui', initial: at('tucheng', -20, 22) },
  { unit_id: 'junwei_column', name: '军委纵队', short: '军委', side: 'RED', echelon: 'HQ', commander_id: 'liu_bocheng', initial: at('tucheng') },
  { unit_id: 'cadre_regiment', name: '干部团', short: '干部团', side: 'RED', echelon: 'REGIMENT', commander_id: 'chen_geng', initial: at('tucheng', 14, 10) },
  { unit_id: 'guo_xunqi_group', name: '郭勋祺部', short: '郭部', side: 'CHUAN', echelon: 'GROUP', commander_id: 'guo_xunqi', initial: at('xishui_donghuang') },
  { unit_id: 'pan_zuo_group', name: '潘佐部', short: '潘部', side: 'CHUAN', echelon: 'GROUP', commander_id: null, initial: at('xishui_donghuang', 16, 18) },
  { unit_id: 'chishui_garrison', name: '赤水城川军守备', short: '守备', side: 'CHUAN', echelon: 'GARRISON', commander_id: null, initial: at('chishuicheng') },
  { unit_id: 'qianjun_remnant', name: '黔军侯之担残部', short: '黔残', side: 'QIAN', echelon: 'REMNANT', commander_id: null, initial: at('tucheng', 70, 95) },
  { unit_id: 'central_pressure', name: '薛岳/中央军', short: '中央军', side: 'CENTRAL', echelon: 'OFFMAP', commander_id: 'xue_yue', initial: null },
  { unit_id: 'chuanjun_command', name: '川军统帅部', short: '川帅', side: 'CHUAN', echelon: 'COMMAND', commander_id: null, initial: null },
]

export const UNIT_BY_ID: Record<string, GameUnit> = Object.fromEntries(
  UNITS.map((u) => [u.unit_id, u]),
)

/** 玩家可下令的红军单位（下令面板/沙盘选中范围） */
export const PLAYER_UNITS: readonly GameUnit[] = UNITS.filter((u) => u.side === 'RED')
