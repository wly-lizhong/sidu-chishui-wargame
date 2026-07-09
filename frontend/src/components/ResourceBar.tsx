/**
 * A 区顶部资源栏（sandbox-visual-spec §2.2）：
 * 兵力/弹药/粮食/疲劳/士气/伤员/机要科/渡船 + 回合信息。
 * NOVICE 模式只显示文字档位（noviceText.ts 映射）。
 */
import type { PlayerSnapshotOut } from '../api/types.ts'
import {
  noviceAmmo,
  noviceBoats,
  noviceFatigue,
  noviceFood,
  noviceMorale,
  noviceSignal,
  noviceTroop,
  noviceWounded,
  tierClass,
} from '../game/noviceText.ts'
import { NODE_BY_KEY } from '../game/nodes.ts'

interface Props {
  snapshot: PlayerSnapshotOut | null
  novice: boolean
}

interface Agg {
  troop: number
  troopInitial: number
  ammo: number
  food: number
  fatigue: number
  morale: number
  wounded: number
}

function aggregate(snapshot: PlayerSnapshotOut): Agg {
  const units = snapshot.player_view.units.filter((u) => !u.destroyed)
  const n = Math.max(1, units.length)
  const sum = (f: (u: (typeof units)[number]) => number) => units.reduce((s, u) => s + f(u), 0)
  return {
    troop: sum((u) => u.troop_current),
    troopInitial: sum((u) => u.troop_initial ?? u.troop_current),
    ammo: Math.round(sum((u) => u.ammo) / n),
    food: Math.round(sum((u) => u.food) / n),
    fatigue: Math.round(sum((u) => u.fatigue) / n),
    morale: Math.round(sum((u) => u.morale) / n),
    wounded: sum((u) => u.wounded),
  }
}

function fmtWan(v: number): string {
  return v >= 10000 ? `约 ${(v / 10000).toFixed(1)} 万` : `约 ${v}`
}

export default function ResourceBar({ snapshot, novice }: Props) {
  if (!snapshot) {
    return <header className="resource-bar">战况整理中…</header>
  }
  const pv = snapshot.player_view
  const agg = aggregate(snapshot)
  const cap = pv.signal_capacity
  const remaining = Math.max(0, cap.turn_capacity - cap.used)
  const boats = pv.crossing_assets.sites.reduce((s, x) => s + x.boats, 0)
  const bridgeReady = pv.crossing_assets.sites.some((x) => x.bridge_status === 'READY')
  const node = NODE_BY_KEY[snapshot.node_key]

  const troopRatio = agg.troopInitial > 0 ? agg.troop / agg.troopInitial : 1
  const woundedRatio = agg.troop > 0 ? agg.wounded / agg.troop : 0

  const items: { label: string; value: string; cls?: string; title?: string }[] = novice
    ? [
        { label: '兵力', ...lab(noviceTroop(troopRatio)) },
        { label: '弹药', ...lab(noviceAmmo(agg.ammo)) },
        { label: '粮食', ...lab(noviceFood(agg.food)) },
        { label: '疲劳', ...lab(noviceFatigue(agg.fatigue)) },
        { label: '士气', ...lab(noviceMorale(agg.morale)) },
        { label: '伤员', ...lab(noviceWounded(woundedRatio)) },
        { label: '机要科', ...lab(noviceSignal(remaining)) },
        { label: '渡船', ...lab(noviceBoats(boats, bridgeReady)) },
      ]
    : [
        { label: '兵力', value: fmtWan(agg.troop), title: '全军现员（约数）' },
        { label: '弹药', value: `${agg.ammo}`, title: '0-100 均值' },
        { label: '粮食', value: `${agg.food}`, title: '0-100 均值' },
        {
          label: '疲劳',
          value: `${agg.fatigue}`,
          cls: agg.fatigue >= 80 ? 'tier-danger' : agg.fatigue >= 60 ? 'tier-warn' : undefined,
          title: '越高越差，过高拖慢行军并加剧伤亡',
        },
        {
          label: '士气',
          value: `${agg.morale}`,
          cls: agg.morale < 25 ? 'tier-danger' : agg.morale < 50 ? 'tier-warn' : undefined,
        },
        { label: '伤员', value: `约 ${agg.wounded}` },
        {
          label: '机要科',
          value: `${cap.used}/${cap.turn_capacity}`,
          cls: cap.overloaded ? 'tier-danger' : remaining <= 2 ? 'tier-warn' : undefined,
          title: '本回合电令容量（用/总）',
        },
        {
          label: '渡船',
          value: bridgeReady ? `船 ${boats}·桥就绪` : `船 ${boats}`,
        },
      ]

  return (
    <header className="resource-bar">
      <div className="resource-items">
        {items.map((it) => (
          <span key={it.label} className="res-item" title={it.title}>
            <span className="res-label">{it.label}</span>
            <b className={it.cls ?? ''}>{it.value}</b>
          </span>
        ))}
      </div>
      <div className="resource-turninfo">
        回合 {snapshot.turn} · {node ? node.title : snapshot.node_key} · {node?.date_label ?? ''}
        {snapshot.weather !== 'CLEAR' && (
          <span className="weather-tag">
            {snapshot.weather === 'FOG' ? '雾' : snapshot.weather === 'RAIN' ? '雨' : '小雨'}
          </span>
        )}
      </div>
    </header>
  )
}

function lab(l: { text: string; tier: 0 | 1 | 2 | 3 }): { value: string; cls: string } {
  return { value: l.text, cls: tierClass(l.tier) }
}
