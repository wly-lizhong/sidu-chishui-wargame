"""玩家侧响应白名单模型（api-contract §1.9 / data-model §5.1 player_view 分支）。

铁律（data-model §6.2-2）：全部 `extra="forbid"`；模型中**不存在**任何 engine
真值字段（敌军 troop/morale/位置真值、real_troop、multiplier、rng_state、
mistranslation_ledger、enemy_ai_memo……）——想泄漏连字段都没有。
"""
from app.schemas.player.snapshot import (
    CouncilView,
    CrossingAssets,
    CrossingSite,
    EnemyEstimate,
    IntelReportBrief,
    MarchState,
    Objective,
    PendingOrder,
    PendingOrderItem,
    PlayerSnapshotOut,
    PlayerUnit,
    PlayerView,
    SignalCapacity,
    SnapshotBasis,
)

__all__ = [
    "PlayerSnapshotOut",
    "PlayerView",
    "PlayerUnit",
    "MarchState",
    "EnemyEstimate",
    "IntelReportBrief",
    "SignalCapacity",
    "CrossingAssets",
    "CrossingSite",
    "PendingOrder",
    "PendingOrderItem",
    "CouncilView",
    "Objective",
    "SnapshotBasis",
]
