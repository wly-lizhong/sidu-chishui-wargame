"""session_status 状态机（technical-design §6 / api-contract §3）。

典型流程：
CREATED -> BRIEFING -> ORDERING -> AI_CONSULTING -> RESOLVING
-> BATTLE_THEATER? -> ORDERING/WAITING_PLAYER -> REVIEW -> FINISHED_*

叠加规则：
- 任意非终局态可 surrender → REVIEW；可 L4 → PLAYER_RELIEVED。
- 终局三态（FINISHED_VICTORY / FINISHED_FAILURE / PLAYER_RELIEVED）不可再转出。
- RELIEVED 结局保持 PLAYER_RELIEVED，不被 SESSION_FINISHED 洗成 FINISHED_*（BLOCKER-6）。
"""
from __future__ import annotations

from app.models.enums import SessionStatus

S = SessionStatus

TERMINAL_STATUSES: frozenset[SessionStatus] = frozenset(
    {S.FINISHED_VICTORY, S.FINISHED_FAILURE, S.PLAYER_RELIEVED}
)

# 复盘/终局可见 REVIEW 级事件的状态集合（data-model §4.4 / api-contract §2.3.5）
REVIEW_VISIBLE_STATUSES: frozenset[SessionStatus] = frozenset(
    {S.REVIEW, S.FINISHED_VICTORY, S.FINISHED_FAILURE, S.PLAYER_RELIEVED}
)

_BASE_TRANSITIONS: dict[SessionStatus, frozenset[SessionStatus]] = {
    S.CREATED: frozenset({S.BRIEFING}),
    S.BRIEFING: frozenset({S.ORDERING}),
    S.ORDERING: frozenset({S.AI_CONSULTING, S.RESOLVING}),
    S.AI_CONSULTING: frozenset({S.ORDERING, S.RESOLVING}),
    S.RESOLVING: frozenset({S.BATTLE_THEATER, S.WAITING_PLAYER, S.REVIEW}),
    S.BATTLE_THEATER: frozenset({S.RESOLVING, S.WAITING_PLAYER}),
    S.WAITING_PLAYER: frozenset({S.BRIEFING, S.REVIEW}),
    S.REVIEW: frozenset({S.FINISHED_VICTORY, S.FINISHED_FAILURE}),
    S.FINISHED_VICTORY: frozenset(),
    S.FINISHED_FAILURE: frozenset(),
    S.PLAYER_RELIEVED: frozenset(),
}


def allowed_targets(current: SessionStatus | str) -> frozenset[SessionStatus]:
    cur = SessionStatus(current)
    base = _BASE_TRANSITIONS[cur]
    if cur in TERMINAL_STATUSES:
        return base
    # 非终局态叠加：surrender → REVIEW；L4 → PLAYER_RELIEVED
    return base | frozenset({S.REVIEW, S.PLAYER_RELIEVED})


def can_transition(current: SessionStatus | str, target: SessionStatus | str) -> bool:
    cur, tgt = SessionStatus(current), SessionStatus(target)
    if cur == tgt:
        return True  # 幂等重放：同态不视为转换
    return tgt in allowed_targets(cur)


class InvalidTransition(Exception):
    def __init__(self, current: SessionStatus, target: SessionStatus) -> None:
        super().__init__(f"illegal session_status transition: {current.value} -> {target.value}")
        self.current = current
        self.target = target


def assert_transition(current: SessionStatus | str, target: SessionStatus | str) -> None:
    cur, tgt = SessionStatus(current), SessionStatus(target)
    if not can_transition(cur, tgt):
        raise InvalidTransition(cur, tgt)
