"""规则引擎（唯一裁判）：纯 Python 函数库，只操作 dict/list/random.Random。

铁律：
- 禁止 import ORM/数据库/FastAPI —— 本层无 IO、无全局随机、无当前时间。
- 一切随机只来自调用方注入的 rng（random.Random(f"{rng_seed}:{turn}")）。
- 产出的事件 dict 必须能被 app.services.events.reducer 消费（内部即用该 reducer 推演）。

顶层接口见 api.py：plan_turn / run_battle / check_ending / compute_score。
"""
from app.services.rules.api import (  # noqa: F401
    check_ending,
    compute_score,
    plan_turn,
    run_battle,
    run_historical_baseline,
)
