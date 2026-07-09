/**
 * 坐标换算（M1 占位版）。
 * 归一化坐标 norm：1000×1000，x 向东，y 向南，原点西北角（conventions §2，后端唯一传输格式）。
 * M1 占位底图 public/map-base.svg 为 2048×1536（施工任务书口径；正式版 4096×4096 时仅改常量）。
 * latlng 只经 map.unproject / map.project 产生，禁止手写 lat=-y 之类的展开式（sandbox-visual-spec §3.2）。
 */
import type * as L from 'leaflet'

/** 战略占位底图宽（px） */
export const MAP_W = 2048
/** 战略占位底图高（px） */
export const MAP_H = 1536
/** conventions 归一化坐标满量程 */
export const NORM_MAX = 1000
/** 底图在 Leaflet 该 zoom 值下 1:1 像素 */
export const NATIVE_ZOOM = 0

export const PX_PER_NORM_X = MAP_W / NORM_MAX
export const PX_PER_NORM_Y = MAP_H / NORM_MAX

/**
 * 距离换算口径：1 norm ≈ 0.1 km（全图 1000 norm ≈ 100 km 战区跨度，M1 占位标定）。
 * 情报误差圈等"公里→底图像素"换算唯一入口，正式底图标定变更时只改这里。
 */
export const KM_PER_NORM = 0.1
/** 底图像素 / 公里（x 轴推导：PX_PER_NORM_X ÷ KM_PER_NORM = 20.48） */
export const PX_PER_KM = PX_PER_NORM_X / KM_PER_NORM

export interface NormPt {
  x: number
  y: number
}

export interface PxPt {
  x: number
  y: number
}

export const normToPx = (p: NormPt): PxPt => ({
  x: p.x * PX_PER_NORM_X,
  y: p.y * PX_PER_NORM_Y,
})

export const pxToNorm = (p: PxPt): NormPt => ({
  x: p.x / PX_PER_NORM_X,
  y: p.y / PX_PER_NORM_Y,
})

export const pxToLatLng = (map: L.Map, p: PxPt): L.LatLng =>
  map.unproject([p.x, p.y], NATIVE_ZOOM)

export const latLngToPx = (map: L.Map, ll: L.LatLng): PxPt => {
  const pt = map.project(ll, NATIVE_ZOOM)
  return { x: pt.x, y: pt.y }
}

export const normToLatLng = (map: L.Map, p: NormPt): L.LatLng =>
  pxToLatLng(map, normToPx(p))

export const latLngToNorm = (map: L.Map, ll: L.LatLng): NormPt =>
  pxToNorm(latLngToPx(map, ll))
