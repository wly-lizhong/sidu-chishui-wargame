/**
 * 新手模式（NOVICE）数值→文字映射 —— sandbox-visual-spec §2.2 前端唯一映射表。
 * tier：0/1=好（--ink）、2=中（--warn）、3=差（--danger）；三档资源用 0/2/3。
 */

export interface NoviceLabel {
  text: string
  /** 0 最好 … 3 最差 */
  tier: 0 | 1 | 2 | 3
}

/** 兵力（现/满编比 0-1）：≥85% / 60-85% / 35-60% / <35% */
export function noviceTroop(ratio: number): NoviceLabel {
  if (ratio >= 0.85) return { text: '兵力充足', tier: 0 }
  if (ratio >= 0.6) return { text: '兵力尚可', tier: 1 }
  if (ratio >= 0.35) return { text: '兵力吃紧', tier: 2 }
  return { text: '伤亡惨重', tier: 3 }
}

/** 弹药 0-100：≥70 / 40-70 / 15-40 / <15 */
export function noviceAmmo(v: number): NoviceLabel {
  if (v >= 70) return { text: '弹药充足', tier: 0 }
  if (v >= 40) return { text: '弹药尚可', tier: 1 }
  if (v >= 15) return { text: '弹药紧张', tier: 2 }
  return { text: '弹药将尽', tier: 3 }
}

/** 粮食 0-100：≥70 / 40-70 / 15-40 / <15 */
export function noviceFood(v: number): NoviceLabel {
  if (v >= 70) return { text: '粮秣充足', tier: 0 }
  if (v >= 40) return { text: '粮秣尚可', tier: 1 }
  if (v >= 15) return { text: '粮秣趋紧', tier: 2 }
  return { text: '粮秣告急', tier: 3 }
}

/** 疲劳 0-100（越高越差）：<30 / 30-60 / 60-80 / ≥80 */
export function noviceFatigue(v: number): NoviceLabel {
  if (v < 30) return { text: '体力充沛', tier: 0 }
  if (v < 60) return { text: '略有疲态', tier: 1 }
  if (v < 80) return { text: '疲劳明显', tier: 2 }
  return { text: '疲劳严重', tier: 3 }
}

/** 士气 0-100：≥75 / 50-75 / 25-50 / <25（<25 与失败条件对齐） */
export function noviceMorale(v: number): NoviceLabel {
  if (v >= 75) return { text: '士气高昂', tier: 0 }
  if (v >= 50) return { text: '士气稳定', tier: 1 }
  if (v >= 25) return { text: '士气低落', tier: 2 }
  return { text: '士气濒溃', tier: 3 }
}

/** 伤员/兵力比 0-1：<10% / 10-25% / ≥25% */
export function noviceWounded(ratio: number): NoviceLabel {
  if (ratio < 0.1) return { text: '伤员少量', tier: 0 }
  if (ratio < 0.25) return { text: '伤员渐增', tier: 2 }
  return { text: '伤员压力沉重', tier: 3 }
}

/** 机要科余量（turn_capacity - used）：≥6 / 3-5 / 1-2 / 0 */
export function noviceSignal(remaining: number): NoviceLabel {
  if (remaining >= 6) return { text: '通信从容', tier: 0 }
  if (remaining >= 3) return { text: '通信趋紧', tier: 1 }
  if (remaining >= 1) return { text: '通信拥堵', tier: 2 }
  return { text: '机要科超载', tier: 3 }
}

/** 渡具（M1 简化：有船=可用 / 无船=无渡具；桥就绪视为可用） */
export function noviceBoats(boats: number, bridgeReady: boolean): NoviceLabel {
  if (bridgeReady || boats > 0) return { text: '渡具可用', tier: 0 }
  return { text: '无渡具', tier: 3 }
}

/** tier → css class（好→ink、中→warn、差→danger） */
export function tierClass(tier: NoviceLabel['tier']): string {
  if (tier >= 3) return 'tier-danger'
  if (tier === 2) return 'tier-warn'
  return 'tier-ink'
}
