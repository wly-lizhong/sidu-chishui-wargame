/**
 * 14 地点注册表 —— 与 docs/conventions.md §2 一字不差、坐标逐值相等。
 * 沙盘归一化坐标 1000×1000，x 向东，y 向南，原点西北角。
 */

export type LocationType =
  | 'TOWN'
  | 'BATTLEFIELD'
  | 'HIGHGROUND'
  | 'STRONGPOINT'
  | 'PASS'
  | 'FERRY'
  | 'CITY'
  | 'EXIT'

export interface GameLocation {
  location_id: string
  /** 1935 历史名（主名） */
  name_1935: string
  /** 今名/备注（副名，双名制） */
  name_modern: string
  x: number
  y: number
  type: LocationType
}

export const LOCATIONS: readonly GameLocation[] = [
  { location_id: 'tucheng', name_1935: '土城', name_modern: '习水县土城镇', x: 412, y: 700, type: 'TOWN' },
  { location_id: 'qinggangpo', name_1935: '青杠坡', name_modern: '土城东北约3km', x: 462, y: 667, type: 'BATTLEFIELD' },
  { location_id: 'yingpengding', name_1935: '营棚顶', name_modern: '青杠坡制高点', x: 475, y: 675, type: 'HIGHGROUND' },
  { location_id: 'yongansi', name_1935: '永安寺', name_modern: '青杠坡战场要点', x: 456, y: 650, type: 'STRONGPOINT' },
  { location_id: 'loufengya', name_1935: '漏风垭', name_modern: '青杠坡战场要点', x: 481, y: 692, type: 'PASS' },
  { location_id: 'hunxikou', name_1935: '浑溪口', name_modern: '土城渡口', x: 395, y: 690, type: 'FERRY' },
  { location_id: 'caijiatuo', name_1935: '蔡家沱', name_modern: '渡口', x: 375, y: 583, type: 'FERRY' },
  { location_id: 'yuanhou', name_1935: '猿猴场', name_modern: '今元厚镇，渡口', x: 312, y: 467, type: 'FERRY' },
  { location_id: 'bingan', name_1935: '丙安', name_modern: '丙安古镇', x: 225, y: 300, type: 'TOWN' },
  { location_id: 'fuxingchang', name_1935: '复兴场', name_modern: '赤水受挫点之一', x: 187, y: 250, type: 'TOWN' },
  { location_id: 'huangpidong', name_1935: '黄陂洞', name_modern: '赤水受挫点之一', x: 275, y: 333, type: 'PASS' },
  { location_id: 'chishuicheng', name_1935: '赤水城', name_modern: '赤水县城方向', x: 250, y: 183, type: 'CITY' },
  { location_id: 'gulin_exit', name_1935: '古蔺方向', name_modern: '西渡后出口（河西）', x: 62, y: 750, type: 'EXIT' },
  { location_id: 'xishui_donghuang', name_1935: '习水/东皇', name_modern: '敌东侧方向', x: 850, y: 617, type: 'TOWN' },
]

export const LOCATION_BY_ID: Record<string, GameLocation> = Object.fromEntries(
  LOCATIONS.map((l) => [l.location_id, l]),
)

/**
 * 赤水河 polyline 控制点（norm 坐标，自南向北，sandbox-visual-spec §4.4；首尾为出图边缘延伸）。
 */
export const CHISHUI_RIVER_NORM: readonly (readonly [number, number])[] = [
  [335, 955],
  [370, 820],
  [402, 706],
  [395, 690],
  [375, 583],
  [312, 467],
  [225, 300],
  [250, 183],
  [268, 40],
]
