/**
 * C 区中央沙盘 —— Leaflet CRS.Simple + M1 占位底图（public/map-base.svg，2048×1536）。
 * - 14 地点交互热区（双名 tooltip），坐标来自 src/game/locations.ts（= conventions §2）
 * - 单位棋子拼装迁至 src/game/sandboxPieces.ts（纯函数，可测）；本组件只管 Leaflet 摆渲染
 * - 迷雾三层（sandbox-visual-spec §7.2）：敌方虚影 opacity=ghostAlpha 内联 style、
 *   DivIcon 内联可信度环 SVG、intelLayer 画虚线误差圈（CRS.Simple 下 radius 即底图 px）
 * - INTEL_VERIFIED 翻转（intelUiStore.verifiedFlash）→ 对应虚影加一次性 .intel-pulse
 * - 选中己方棋子 → 点击目标地点 → orderUiStore 弹命令确认卡（§8.1 简化态）
 */
import { useEffect, useRef } from 'react'
import * as L from 'leaflet'
import 'leaflet/dist/leaflet.css'
import { MAP_H, MAP_W, NATIVE_ZOOM, normToLatLng } from '../game/coords.ts'
import { LOCATIONS } from '../game/locations.ts'
import { buildPieces } from '../game/sandboxPieces.ts'
import { useIntelUiStore } from '../stores/intelUiStore.ts'
import { useOrderUiStore } from '../stores/orderUiStore.ts'
import { useSessionStore } from '../stores/sessionStore.ts'
import '../styles/intel.css'

/** 误差圈内部淡填充的阵营色（§7.2：8% 透明度阵营色） */
function sideFillColor(side: string): string {
  if (side === 'QIAN') return '#9c8437'
  return '#4a6b8a'
}

export default function SandboxMap() {
  const containerRef = useRef<HTMLDivElement | null>(null)
  const mapRef = useRef<L.Map | null>(null)
  const unitLayerRef = useRef<L.LayerGroup | null>(null)
  const intelLayerRef = useRef<L.LayerGroup | null>(null)
  const snapshot = useSessionStore((s) => s.snapshot)
  const selectedUnitId = useOrderUiStore((s) => s.selectedUnitId)
  const verifiedFlash = useIntelUiStore((s) => s.verifiedFlash)

  // 初始化地图（一次）
  useEffect(() => {
    const el = containerRef.current
    if (!el || mapRef.current) return
    const map = L.map(el, {
      crs: L.CRS.Simple,
      zoomSnap: 0.25,
      zoomControl: true,
      attributionControl: false,
      minZoom: -3,
    })
    const sw = map.unproject([0, MAP_H], NATIVE_ZOOM)
    const ne = map.unproject([MAP_W, 0], NATIVE_ZOOM)
    const bounds = new L.LatLngBounds(sw, ne)
    L.imageOverlay('/map-base.svg', bounds).addTo(map)
    map.setMaxBounds(bounds.pad(0.05))
    map.fitBounds(bounds)
    map.setMinZoom(map.getBoundsZoom(bounds))
    map.setMaxZoom(2)

    // 14 地点交互热区（底图已烘焙双名标签，热区提供 hover 高亮与点击选点）
    for (const loc of LOCATIONS) {
      const marker = L.circleMarker(normToLatLng(map, loc), {
        radius: 15,
        color: '#e8a13c',
        weight: 1.5,
        opacity: 0,
        fillColor: '#e8a13c',
        fillOpacity: 0.02,
      })
      marker.bindTooltip(`${loc.name_1935}／${loc.name_modern}`, { direction: 'top' })
      marker.on('mouseover', () => marker.setStyle({ opacity: 0.9, fillOpacity: 0.18 }))
      marker.on('mouseout', () => marker.setStyle({ opacity: 0, fillOpacity: 0.02 }))
      marker.on('click', (e: L.LeafletMouseEvent) => {
        L.DomEvent.stopPropagation(e.originalEvent)
        const ui = useOrderUiStore.getState()
        if (!ui.selectedUnitId) {
          ui.setNotice('先点选一支红军部队，再点目标地点下令')
          return
        }
        ui.pickLocation(loc.location_id)
      })
      marker.addTo(map)
    }

    // 误差圈层在棋子层之下
    intelLayerRef.current = L.layerGroup().addTo(map)
    unitLayerRef.current = L.layerGroup().addTo(map)
    mapRef.current = map
    return () => {
      map.remove()
      mapRef.current = null
      unitLayerRef.current = null
      intelLayerRef.current = null
    }
  }, [])

  // 棋子层 + 误差圈层：快照 / 选中态 / 复核翻转闪烁 变化时重摆
  useEffect(() => {
    const map = mapRef.current
    const unitLayer = unitLayerRef.current
    const intelLayer = intelLayerRef.current
    if (!map || !unitLayer || !intelLayer) return
    unitLayer.clearLayers()
    intelLayer.clearLayers()
    const pieces = buildPieces(snapshot?.player_view ?? null, selectedUnitId)
    const flashSet = new Set(verifiedFlash)
    const consumedFlash = new Set<string>()
    for (const p of pieces) {
      // §7.2 误差圈：虚线圆，CRS.Simple 下 radius 即底图 px（NATIVE_ZOOM=0 时 1 unit = 1 px）
      if (p.intel) {
        L.circle(normToLatLng(map, p.norm), {
          radius: p.intel.errPx,
          color: p.intel.ringColor,
          weight: 1.2,
          dashArray: '6 6',
          fillColor: sideFillColor(p.side),
          fillOpacity: 0.08,
          interactive: false,
        }).addTo(intelLayer)
      }
      // INTEL_VERIFIED 翻转 → 该虚影本次渲染加一次性 .intel-pulse
      const flashed =
        p.intel != null && p.intel.reportIds.some((id) => flashSet.has(id))
      if (flashed && p.intel) {
        for (const id of p.intel.reportIds) if (flashSet.has(id)) consumedFlash.add(id)
      }
      const icon = L.divIcon({
        className: 'piece-wrap',
        html: flashed ? p.html.replace('intel-ghost', 'intel-ghost intel-pulse') : p.html,
        iconSize: [48, 34],
        iconAnchor: [24, 17],
      })
      const m = L.marker(normToLatLng(map, p.norm), { icon })
      m.bindTooltip(p.tooltip, { direction: 'top', offset: [0, -14] })
      m.on('click', (e: L.LeafletMouseEvent) => {
        L.DomEvent.stopPropagation(e.originalEvent)
        const ui = useOrderUiStore.getState()
        if (p.selectable) {
          ui.selectUnit(p.key === ui.selectedUnitId ? null : p.key)
        } else {
          ui.setNotice('该部不受统帅席直接指挥（敌情为推测口径）')
        }
      })
      m.addTo(unitLayer)
    }
    // 脉冲动画播完后清队列（清账触发一次无脉冲重渲染，动画不重播）
    if (consumedFlash.size > 0) {
      const ids = [...consumedFlash]
      const timer = window.setTimeout(() => {
        useIntelUiStore.getState().clearFlash(ids)
      }, 1600)
      return () => window.clearTimeout(timer)
    }
  }, [snapshot, selectedUnitId, verifiedFlash])

  return <div ref={containerRef} className="leaflet-root" />
}
