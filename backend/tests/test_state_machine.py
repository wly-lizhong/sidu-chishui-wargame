# -*- coding: utf-8 -*-
"""session_status 状态机测试：合法链路 / 非法转换 / 终局不可转出 / 叠加规则。"""
from __future__ import annotations

import pytest

from app.models.enums import SessionStatus
from app.services.events.state_machine import (
    REVIEW_VISIBLE_STATUSES,
    TERMINAL_STATUSES,
    InvalidTransition,
    allowed_targets,
    assert_transition,
    can_transition,
)

S = SessionStatus


def test_happy_path_chain():
    """典型一局：CREATED→…→REVIEW→FINISHED_VICTORY 全链路合法。"""
    chain = [
        S.CREATED, S.BRIEFING, S.ORDERING, S.AI_CONSULTING, S.RESOLVING,
        S.BATTLE_THEATER, S.RESOLVING, S.WAITING_PLAYER, S.BRIEFING, S.ORDERING,
        S.RESOLVING, S.WAITING_PLAYER, S.REVIEW, S.FINISHED_VICTORY,
    ]
    for cur, tgt in zip(chain, chain[1:]):
        assert_transition(cur, tgt)  # 不抛即合法


@pytest.mark.parametrize(
    ("current", "target"),
    [
        (S.CREATED, S.ORDERING),          # 跳过 BRIEFING
        (S.CREATED, S.RESOLVING),
        (S.CREATED, S.FINISHED_VICTORY),
        (S.BRIEFING, S.RESOLVING),        # 未经 ORDERING
        (S.BRIEFING, S.BATTLE_THEATER),
        (S.ORDERING, S.BATTLE_THEATER),   # 战术剧场只能从 RESOLVING 进
        (S.ORDERING, S.WAITING_PLAYER),
        (S.AI_CONSULTING, S.BATTLE_THEATER),
        (S.WAITING_PLAYER, S.ORDERING),   # 新回合必须先过 BRIEFING
        (S.WAITING_PLAYER, S.RESOLVING),
        (S.BATTLE_THEATER, S.ORDERING),
        (S.REVIEW, S.BRIEFING),           # 复盘不可回战局
        (S.REVIEW, S.ORDERING),
    ],
)
def test_illegal_transitions_raise(current, target):
    assert not can_transition(current, target)
    with pytest.raises(InvalidTransition):
        assert_transition(current, target)


@pytest.mark.parametrize("terminal", sorted(TERMINAL_STATUSES, key=lambda s: s.value))
def test_terminal_statuses_cannot_exit(terminal):
    """终局三态（FINISHED_VICTORY / FINISHED_FAILURE / PLAYER_RELIEVED）不可再转出。"""
    assert allowed_targets(terminal) == frozenset()
    for target in S:
        if target == terminal:
            continue
        assert not can_transition(terminal, target), f"{terminal} -> {target} 不应合法"


def test_relieved_not_overwritable_by_finish():
    """RELIEVED 结局保持 PLAYER_RELIEVED，不被洗成 FINISHED_*（BLOCKER-6）。"""
    assert not can_transition(S.PLAYER_RELIEVED, S.FINISHED_FAILURE)
    assert not can_transition(S.PLAYER_RELIEVED, S.FINISHED_VICTORY)
    assert not can_transition(S.PLAYER_RELIEVED, S.REVIEW)


def test_same_state_is_idempotent():
    for status in S:
        assert can_transition(status, status)


@pytest.mark.parametrize(
    "current", [s for s in S if s not in TERMINAL_STATUSES], ids=lambda s: s.value
)
def test_overlay_surrender_and_relieve(current):
    """任意非终局态可 surrender → REVIEW、可 L4 → PLAYER_RELIEVED（叠加规则）。"""
    assert can_transition(current, S.REVIEW)
    assert can_transition(current, S.PLAYER_RELIEVED)


def test_accepts_plain_strings():
    """reducer/端点常以字符串传状态：字符串入参等价于枚举。"""
    assert can_transition("CREATED", "BRIEFING")
    assert not can_transition("CREATED", "ORDERING")
    with pytest.raises(InvalidTransition):
        assert_transition("REVIEW", "ORDERING")


def test_review_visible_statuses_cover_terminal_and_review():
    """复盘可见集合 = REVIEW + 三个终局态（data-model §4.4）。"""
    assert REVIEW_VISIBLE_STATUSES == frozenset(
        {S.REVIEW, S.FINISHED_VICTORY, S.FINISHED_FAILURE, S.PLAYER_RELIEVED}
    )
