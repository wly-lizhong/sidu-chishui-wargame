"""游戏集成服务层（规则引擎是唯一裁判，本包是它与 DB/API/WS 之间的接线）。

纪律：
- 写 units/game_sessions/intel_reports 等投影必须与写 game_events 同一 DB 事务；
- 玩家视图唯一出口 = player_view.get_player_view()；
- engine 真值区只在本包（服务端内存）流转，永不进任何响应模型；
- 一切随机来自 rng.turn_rng(session.rng_seed, turn)。
"""
