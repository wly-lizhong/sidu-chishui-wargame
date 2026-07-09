/**
 * 战术剧场六项干预卡 —— intervention_key 全大写，
 * 与 conventions §6.2 / api-contract §2.3.13 一字不差。
 */

export interface InterventionCard {
  key: string
  name: string
  desc: string
  /** 打出前的确认文案（强提示） */
  confirm: string
}

export const INTERVENTIONS: readonly InterventionCard[] = [
  {
    key: 'COMMIT_CADRE_REGIMENT',
    name: '投入干部团',
    desc: '最后预备队自军委指挥所方向反冲击。',
    confirm: '干部团是最后预备队，用掉即无兜底。确认投入？',
  },
  {
    key: 'ZHU_DE_FRONTLINE',
    name: '朱德亲临前线',
    desc: '总司令上前线，稳军心振士气。',
    confirm: '总司令亲临火线，责任重大。确认？',
  },
  {
    key: 'RECALL_RED_2_DIVISION',
    name: '调红二师回援',
    desc: '红二师自北线兼程回援青杠坡。',
    confirm: '红二师回援需时，途中北线空虚。确认调回？',
  },
  {
    key: 'CONTINUE_ASSAULT',
    name: '继续强攻',
    desc: '全线转攻，力求当面击破。',
    confirm: '继续强攻将付出更大伤亡。确认？',
  },
  {
    key: 'PARTIAL_WITHDRAW',
    name: '局部撤出',
    desc: '交替掩护撤出，收束当面压力。',
    confirm: '部分阵地将主动放弃。确认撤出？',
  },
  {
    key: 'PREPARE_WEST_CROSSING',
    name: '准备西渡',
    desc: '工兵先行，向赤水河渡口方向准备架桥。',
    confirm: '着手西渡准备，战场将转入收束。确认？',
  },
]

export const INTERVENTION_BY_KEY: Record<string, InterventionCard> = Object.fromEntries(
  INTERVENTIONS.map((i) => [i.key, i]),
)
