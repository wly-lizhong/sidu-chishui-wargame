/**
 * 人物注册表（前端消费子集）—— commander_id/姓名/阵营与 conventions §4 一字不差。
 *
 * 合规要点（conventions §8-2 / sandbox-visual-spec §2.3）：
 * `mao_zedong` / `zhou_enlai` 公开模式无实时 LLM，不出现在将领面板，
 * 前端不为二人提供任何输入框/对话入口——PANEL_COMMANDERS 中结构性不含二人。
 */

export interface CommanderInfo {
  commander_id: string
  name: string
  side: 'RED' | 'CHUAN' | 'QIAN' | 'CENTRAL'
  /** 1935 职务（面板展示用） */
  role: string
  /** 所率 unit_id（无则 null） */
  unit_id: string | null
}

/** 将领面板 7 行：只列可收玩家电令的红军将领（sandbox-visual-spec §2.3） */
export const PANEL_COMMANDERS: readonly CommanderInfo[] = [
  { commander_id: 'zhu_de', name: '朱德', side: 'RED', role: '红军总司令', unit_id: null },
  { commander_id: 'liu_bocheng', name: '刘伯承', side: 'RED', role: '军委纵队司令员', unit_id: 'junwei_column' },
  { commander_id: 'peng_dehuai', name: '彭德怀', side: 'RED', role: '红三军团军团长', unit_id: 'red_3_corps' },
  { commander_id: 'lin_biao', name: '林彪', side: 'RED', role: '红一军团军团长', unit_id: 'red_1_corps' },
  { commander_id: 'dong_zhentang', name: '董振堂', side: 'RED', role: '红五军团军团长', unit_id: 'red_5_corps' },
  { commander_id: 'luo_binghui', name: '罗炳辉', side: 'RED', role: '红九军团军团长', unit_id: 'red_9_corps' },
  { commander_id: 'chen_geng', name: '陈赓', side: 'RED', role: '干部团团长', unit_id: 'cadre_regiment' },
]

/** 档案馆兜底数据（API 不可用时占位；16 人全量姓名，详情以 /api/archive/commanders 为准） */
export const ARCHIVE_COMMANDERS_FALLBACK: readonly CommanderInfo[] = [
  { commander_id: 'mao_zedong', name: '毛泽东', side: 'RED', role: '中央政治局委员', unit_id: null },
  { commander_id: 'zhou_enlai', name: '周恩来', side: 'RED', role: '军委副主席', unit_id: null },
  ...PANEL_COMMANDERS,
  { commander_id: 'nie_rongzhen', name: '聂荣臻', side: 'RED', role: '红一军团政委', unit_id: null },
  { commander_id: 'guo_xunqi', name: '郭勋祺', side: 'CHUAN', role: '川军旅长', unit_id: 'guo_xunqi_group' },
  { commander_id: 'liu_xiang', name: '刘湘', side: 'CHUAN', role: '川军统帅', unit_id: null },
  { commander_id: 'pan_wenhua', name: '潘文华', side: 'CHUAN', role: '川军将领', unit_id: null },
  { commander_id: 'xue_yue', name: '薛岳', side: 'CENTRAL', role: '中央军前敌总指挥', unit_id: null },
  { commander_id: 'jiang_jieshi', name: '蒋介石', side: 'CENTRAL', role: '国民政府军事委员会委员长', unit_id: null },
  { commander_id: 'wang_jialie', name: '王家烈', side: 'QIAN', role: '黔军军长', unit_id: null },
]

export const COMMANDER_NAME: Record<string, string> = Object.fromEntries(
  ARCHIVE_COMMANDERS_FALLBACK.map((c) => [c.commander_id, c.name]),
)
