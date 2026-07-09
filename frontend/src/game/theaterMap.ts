/**
 * 战术剧场地图映射 —— sandbox-visual-spec §9.1：
 * battle.tick payload 的 nodes[].node_key 用后端七键（conventions §6.3 权威），
 * 前端按本表映射到 qgp_* 视觉锚点渲染。qgp_* 仅本文件内部使用，不进后端 payload。
 */

/** 战术底图基准尺寸（px，§9.1：2048×1536） */
export const TAC_W = 2048
export const TAC_H = 1536

export interface TheaterNodeAnchor {
  /** 后端 node_key（payload 收到的键，conventions §6.3 七键） */
  backend_key: string
  /** 前端视觉锚点键（仅 theaterMap 内部） */
  qgp_key: string
  name: string
  /** 战术图 px 坐标（@2048×1536） */
  x: number
  y: number
}

export const THEATER_NODES: readonly TheaterNodeAnchor[] = [
  { backend_key: 'qinggangpo', qgp_key: 'qgp_entrance', name: '青杠坡入口', x: 1840, y: 620 },
  { backend_key: 'yingpengding', qgp_key: 'qgp_yingpengding', name: '营棚顶制高点', x: 1420, y: 420 },
  { backend_key: 'yongansi', qgp_key: 'qgp_yongansi', name: '永安寺', x: 980, y: 300 },
  { backend_key: 'loufengya', qgp_key: 'qgp_loufengya', name: '漏风垭', x: 1560, y: 1080 },
  { backend_key: 'red5_line', qgp_key: 'qgp_red5_line', name: '红五军团阵地', x: 1150, y: 900 },
  { backend_key: 'hq_position', qgp_key: 'qgp_hq', name: '军委指挥所', x: 520, y: 760 },
  { backend_key: 'ferry_road', qgp_key: 'qgp_ferry_west', name: '赤水河渡口方向', x: 140, y: 980 },
]

export const THEATER_NODE_BY_BACKEND_KEY: Record<string, TheaterNodeAnchor> =
  Object.fromEntries(THEATER_NODES.map((n) => [n.backend_key, n]))

/** 战术图 px → 容器百分比定位（left/top %） */
export const tacPxToPct = (x: number, y: number) => ({
  left: (x / TAC_W) * 100,
  top: (y / TAC_H) * 100,
})

/** tick.units 的 1000×1000 归一化坐标 → 容器百分比定位 */
export const tacNormToPct = (x: number, y: number) => ({
  left: x / 10,
  top: y / 10,
})

/** 剧场变速四档（sandbox §9.2-6：0.5-4×）——Settings 与剧场共用的唯一速度档位来源 */
export const THEATER_SPEEDS = [0.5, 1, 2, 4] as const
export type TheaterSpeed = (typeof THEATER_SPEEDS)[number]

/** 非法/越界速度一律落回 1×（防持久化脏值、防手改 localStorage 拖垮播放循环） */
export function normalizeSpeed(s: number): TheaterSpeed {
  return (THEATER_SPEEDS as readonly number[]).includes(s) ? (s as TheaterSpeed) : 1
}

/** hq_threat 阈值三档（conventions §6.5：CAUTION_50 / WARNING_80 / BREACH_100） */
export function hqThreatBand(v: number): 'STEADY' | 'CAUTION_50' | 'WARNING_80' | 'BREACH_100' {
  if (v >= 100) return 'BREACH_100'
  if (v >= 80) return 'WARNING_80'
  if (v >= 50) return 'CAUTION_50'
  return 'STEADY'
}
