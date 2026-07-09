/**
 * TheaterFxLayer —— L2 视觉演出层（sandbox §9.3，纯 DOM/CSS/SVG，无 Pixi、零依赖）：
 * - SVG：冲锋波次前锋线（蓝色短弧沿攻击轴推进）/ 击退破碎回退 / CONTESTED 火线双色曳光
 * - DOM：争夺节点火光光斑（呼吸）/ 失守烟柱（升腾渐隐）/ 全场尘霾单 div / 渡口河光 / 抵达闪光
 * 全部动画走 CSS（animation-duration/delay 按 speed 折算），组件内不设定时器；
 * 暂停（playing=false）时整层 animation-play-state 冻结。指令寿命 = 一个 tick 窗（5000/speed ms），
 * 随 currentFx 更帧自然替换。
 */
import { useMemo, type CSSProperties } from 'react'
import './theaterFx.css'
import type { BattleTickNode } from '../api/types.ts'
import { firelineEndpoints, pressureHz, type FxDirective } from '../game/theaterFx.ts'
import { TAC_H, TAC_W, tacPxToPct, THEATER_NODE_BY_BACKEND_KEY } from '../game/theaterMap.ts'

export interface TheaterFxLayerProps {
  fx: FxDirective[]
  nodes: BattleTickNode[]
  prevNodes: BattleTickNode[] | null
  speed: number
  playing: boolean
}

/** 单位方向向量 + 全程位移（沿火线/轴线段） */
function lineVectors(x1: number, y1: number, x2: number, y2: number) {
  const dx = x2 - x1
  const dy = y2 - y1
  const len = Math.hypot(dx, dy) || 1
  return { dx, dy, ux: dx / len, uy: dy / len, px: -dy / len, py: dx / len }
}

const cssVars = (o: Record<string, string>) => o as CSSProperties

export default function TheaterFxLayer({ fx, nodes, prevNodes, speed, playing }: TheaterFxLayerProps) {
  /** 一个 tick 演出窗（ms） */
  const winMs = 5000 / speed
  const prevByKey = useMemo(
    () => new Map((prevNodes ?? []).map((n) => [n.node_key, n])),
    [prevNodes],
  )
  const contested = nodes.filter((n) => n.holder === 'CONTESTED')

  // ===== SVG 指令元素 =====

  const waveEls = fx
    .filter((f) => f.type === 'WAVE')
    .flatMap((f) => {
      const line = firelineEndpoints(f.node_key ?? '')
      if (!line) return []
      const v = lineVectors(line.x1, line.y1, line.x2, line.y2)
      // 三条梯次短弧：自起点向节点推进，弧顶朝前（浪尖）
      return [0, 1, 2].map((i) => {
        const sx = line.x1 - v.ux * i * 46
        const sy = line.y1 - v.uy * i * 46
        const half = 34 - i * 6
        const d = `M ${sx - v.px * half} ${sy - v.py * half} Q ${sx + v.ux * 18} ${sy + v.uy * 18} ${sx + v.px * half} ${sy + v.py * half}`
        return (
          <path
            key={`${f.id}_w${i}`}
            className="tfx-wave"
            d={d}
            style={cssVars({
              '--fx-dx': `${v.dx}px`,
              '--fx-dy': `${v.dy}px`,
              animationDuration: `${winMs}ms`,
              animationDelay: `${(f.offset_ms + i * 240) / speed}ms`,
            })}
          />
        )
      })
    })

  const breakEls = fx
    .filter((f) => f.type === 'WAVE_BREAK')
    .flatMap((f) => {
      const line = firelineEndpoints(f.node_key ?? '')
      if (!line) return []
      const v = lineVectors(line.x1, line.y1, line.x2, line.y2)
      // 前锋线破碎成 7 段短划，反向（朝敌来向）回退渐隐
      return Array.from({ length: 7 }, (_, i) => {
        const jitter = ((i * 37) % 13) - 6 // 伪随机但渲染稳定
        const bx = line.x2 + v.px * jitter * 7 - v.ux * (i % 3) * 14
        const by = line.y2 + v.py * jitter * 7 - v.uy * (i % 3) * 14
        const d = `M ${bx - v.px * 9} ${by - v.py * 9} L ${bx + v.px * 9} ${by + v.py * 9}`
        const back = 70 + i * 16
        return (
          <path
            key={`${f.id}_b${i}`}
            className="tfx-break"
            d={d}
            style={cssVars({
              '--fx-dx': `${-v.ux * back}px`,
              '--fx-dy': `${-v.uy * back}px`,
              animationDuration: `${winMs * 0.7}ms`,
              animationDelay: `${(f.offset_ms + i * 90) / speed}ms`,
            })}
          />
        )
      })
    })

  const firelineEls = contested.map((n) => {
    const line = firelineEndpoints(n.node_key)
    const anchor = THEATER_NODE_BY_BACKEND_KEY[n.node_key]
    if (!line || !anchor) return null
    const hz = pressureHz(prevByKey.get(n.node_key)?.control ?? n.control, n.control)
    return (
      <g key={`fl_${n.node_key}`}>
        <line className="tfx-fireline-red" x1={line.x2} y1={line.y2} x2={line.x1} y2={line.y1} />
        <line className="tfx-fireline-blue" x1={line.x1} y1={line.y1} x2={line.x2} y2={line.y2} />
        {hz > 0.05 && (
          <line
            className="tfx-strain"
            x1={anchor.x - 52}
            y1={anchor.y + 34}
            x2={anchor.x + 52}
            y2={anchor.y + 34}
            style={{ animationDuration: `${Math.round(1000 / hz)}ms` }}
          />
        )}
      </g>
    )
  })

  // ===== DOM 指令元素 =====

  const glowEls = contested.flatMap((n) => {
    const a = THEATER_NODE_BY_BACKEND_KEY[n.node_key]
    if (!a) return []
    const p = tacPxToPct(a.x, a.y)
    return [0, 1].map((i) => (
      <div
        key={`glow_${n.node_key}_${i}`}
        className="tfx-glow"
        style={{
          left: `calc(${p.left}% + ${i === 0 ? -14 : 16}px)`,
          top: `calc(${p.top}% + ${i === 0 ? -8 : 10}px)`,
          animationDuration: `${1.6 + i * 0.7}s`,
        }}
      />
    ))
  })

  const smokeEls = fx
    .filter((f) => f.type === 'NODE_LOST')
    .flatMap((f) => {
      const a = THEATER_NODE_BY_BACKEND_KEY[f.node_key ?? '']
      if (!a) return []
      const p = tacPxToPct(a.x, a.y)
      return [0, 1, 2].map((i) => (
        <div
          key={`${f.id}_s${i}`}
          className="tfx-smoke"
          style={{
            left: `calc(${p.left}% + ${(i - 1) * 14}px)`,
            top: `${p.top}%`,
            animationDuration: `${winMs * 0.9}ms`,
            animationDelay: `${(f.offset_ms + i * 260) / speed}ms`,
          }}
        />
      ))
    })

  const ferryEls = fx
    .filter((f) => f.type === 'FERRY_GLOW')
    .map((f) => {
      const a = THEATER_NODE_BY_BACKEND_KEY[f.node_key ?? 'ferry_road'] ?? THEATER_NODE_BY_BACKEND_KEY.ferry_road
      const p = tacPxToPct(a.x, a.y)
      return <div key={f.id} className="tfx-ferry-glow" style={{ left: `${p.left}%`, top: `${p.top}%` }} />
    })

  const flashEls = fx
    .filter((f) => f.type === 'REINFORCE_FLASH')
    .flatMap((f) => {
      const a = THEATER_NODE_BY_BACKEND_KEY[f.node_key ?? '']
      if (!a) return []
      const p = tacPxToPct(a.x, a.y)
      return [
        <div
          key={f.id}
          className="tfx-flash"
          style={{
            left: `${p.left}%`,
            top: `${p.top}%`,
            animationDuration: `${Math.min(winMs, 1800 / speed)}ms`,
            animationDelay: `${f.offset_ms / speed}ms`,
          }}
        />,
      ]
    })

  const phaseEls = fx
    .filter((f) => f.type === 'PHASE_PULSE')
    .map((f) => (
      <div
        key={f.id}
        className="tfx-phase-pulse"
        style={{ animationDuration: `${Math.min(winMs, 2200 / speed)}ms`, animationDelay: `${f.offset_ms / speed}ms` }}
      />
    ))

  return (
    <div className={`tfx-layer${playing ? '' : ' tfx-paused'}`} aria-hidden="true">
      <svg className="tfx-svg" viewBox={`0 0 ${TAC_W} ${TAC_H}`} preserveAspectRatio="none">
        {firelineEls}
        {waveEls}
        {breakEls}
      </svg>
      <div className="tfx-dom">
        {nodes.length > 0 && <div className="tfx-haze" />}
        {glowEls}
        {smokeEls}
        {ferryEls}
        {flashEls}
        {phaseEls}
      </div>
    </div>
  )
}
