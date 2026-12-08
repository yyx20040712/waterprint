"""WP1 lifecycle_state_machines 契约测试：AiTurn/Approval/Artifact/verification。

覆盖:  state-machines §5.1（A01～A08）、§5.2（P01～P05）、§5.3（F01～F08
       生命周期与资格分轴）、§5.4（V01～V06）；STATE 域 A/P/F/V 用例组
       （纯决策表；A-T13 取消隔离＝Turn 迁移不含 Run 取消事件）。
"""

from __future__ import annotations

import pytest

from waterprint.contracts.lifecycle_state_machines import (
    AI_TURN_TRANSITIONS,
    APPROVAL_TRANSITIONS,
    ARTIFACT_LIFECYCLE_TRANSITIONS,
    ARTIFACT_QUALIFICATION_TRANSITIONS,
    VERIFICATION_TRANSITIONS,
    AiTurnTransitionId,
    ApprovalTransitionId,
    ArtifactTransitionId,
    LifecycleTransitionRejected,
    VerificationTransitionId,
    plan_ai_turn_transition,
    plan_approval_transition,
    plan_artifact_transition,
    plan_verification_transition,
)

_AI_TURN_STATES = ("created", "streaming", "completed", "cancelled", "failed", "interrupted")
_APPROVAL_STATES = ("pending", "approved", "rejected", "expired", "context_stale")
_ARTIFACT_STATES = ("creating", "ready", "failed", "superseded")
_VERIFICATION_STATES = ("not_run", "pending", "verified", "failed", "withdrawn")


# ── AiTurn（A-T01～A-T08 决策面）──────────────────────────────────
def test_creation_transitions_from_nothing() -> None:
    """A01/P01/F01：从 ∅ 创建（无当前态），事件计划为首事件。"""
    assert plan_ai_turn_transition("A01", "created").events == ("ai_turn_created",)
    assert plan_approval_transition("P01", "pending").events == ("ai_approval_requested",)
    assert plan_artifact_transition("F01", "creating").events == ("artifact_created",)


def test_ai_turn_transitions_table() -> None:
    assert set(AI_TURN_TRANSITIONS) == {t.value for t in AiTurnTransitionId}
    assert len(AI_TURN_TRANSITIONS) == 8


@pytest.mark.parametrize("transition,state,expected", [
    (AiTurnTransitionId.A02, "created", "streaming"),
    (AiTurnTransitionId.A03, "created", "cancelled"),
    (AiTurnTransitionId.A04, "created", "failed"),
    (AiTurnTransitionId.A05, "streaming", "completed"),
    (AiTurnTransitionId.A06, "streaming", "cancelled"),
    (AiTurnTransitionId.A07, "streaming", "failed"),
])
def test_ai_turn_legal_paths(transition, state, expected) -> None:
    plan = plan_ai_turn_transition(transition, state)
    assert plan.to_state == expected
    if transition is AiTurnTransitionId.A02:
        assert plan.events == ("ai_turn_state_changed",)  # 非终态迁移
    else:
        assert plan.events[-1] == "ai_terminal"  # 终态迁移带 ai_terminal


@pytest.mark.parametrize("state", ("created", "streaming"))
def test_a08_interruption_from_active_states(state) -> None:
    plan = plan_ai_turn_transition(AiTurnTransitionId.A08, state)
    assert plan.to_state == "interrupted"
    assert "reconciliation_report" in plan.events


@pytest.mark.parametrize("state", _AI_TURN_STATES)
@pytest.mark.parametrize("transition", list(AiTurnTransitionId))
def test_ai_turn_illegal_complement(state, transition) -> None:
    row = AI_TURN_TRANSITIONS[transition.value]
    if state in row.from_states or not row.from_states:
        return
    with pytest.raises(LifecycleTransitionRejected):
        plan_ai_turn_transition(transition, state)


def test_turn_cancellation_does_not_touch_run() -> None:
    """A-T13 取消隔离：Turn 迁移事件计划不含任何 run_* 事件。"""
    for transition in AiTurnTransitionId:
        for state in _AI_TURN_STATES:
            row = AI_TURN_TRANSITIONS[transition.value]
            if state not in row.from_states:
                continue
            assert not [e for e in row.events if e.startswith("run_")]


# ── Approval（P-T01～P-T11 决策面）────────────────────────────────
def test_p02_event_plan_contains_resolved_and_executed() -> None:
    plan = plan_approval_transition(ApprovalTransitionId.P02, "pending")
    assert plan.to_state == "approved"
    assert plan.events[:2] == ("ai_approval_resolved", "ai_tool_executed")


def test_approval_guard_expiry_and_context() -> None:
    with pytest.raises(LifecycleTransitionRejected) as exc:
        plan_approval_transition(ApprovalTransitionId.P02, "pending", guard="expiry")
    assert exc.value.code == "approval_expired"
    with pytest.raises(LifecycleTransitionRejected) as exc:
        plan_approval_transition(ApprovalTransitionId.P02, "pending", guard="context")
    assert exc.value.code == "approval_context_stale"
    assert plan_approval_transition(
        ApprovalTransitionId.P04, "pending", guard="expiry").to_state == "expired"
    assert plan_approval_transition(
        ApprovalTransitionId.P05, "pending", guard="context").to_state == "context_stale"


@pytest.mark.parametrize("state", _APPROVAL_STATES)
@pytest.mark.parametrize("transition", list(ApprovalTransitionId))
def test_approval_illegal_complement(state, transition) -> None:
    row = APPROVAL_TRANSITIONS[transition.value]
    if state in row.from_states or not row.from_states:
        return
    with pytest.raises(LifecycleTransitionRejected):
        plan_approval_transition(transition, state)


# ── Artifact 生命周期＋资格轴（F-T01～T12 决策面）──────────────────
@pytest.mark.parametrize("transition,state,expected", [
    (ArtifactTransitionId.F02, "creating", "ready"),
    (ArtifactTransitionId.F03, "creating", "failed"),
    (ArtifactTransitionId.F04, "ready", "superseded"),
])
def test_artifact_lifecycle_legal(transition, state, expected) -> None:
    plan = plan_artifact_transition(transition, state)
    assert plan.to_state == expected


@pytest.mark.parametrize("state", ("ready", "superseded"))
def test_f05_withdrawal_covers_ready_and_superseded(state) -> None:
    plan = plan_artifact_transition(ArtifactTransitionId.F05, state)
    assert plan.events == ("formal_allowed_changed", "delivery_block_changed")


def test_f08_only_ready_and_keeps_state() -> None:
    plan = plan_artifact_transition(ArtifactTransitionId.F08, "ready")
    assert plan.to_state == "ready"
    assert plan.events == ("artifact_download_recorded",)
    with pytest.raises(LifecycleTransitionRejected):
        plan_artifact_transition(ArtifactTransitionId.F08, "creating")


@pytest.mark.parametrize("state", _ARTIFACT_STATES)
@pytest.mark.parametrize("transition", [ArtifactTransitionId.F01, ArtifactTransitionId.F02,
                                        ArtifactTransitionId.F03, ArtifactTransitionId.F04])
def test_artifact_lifecycle_illegal_complement(state, transition) -> None:
    row = ARTIFACT_LIFECYCLE_TRANSITIONS[transition.value]
    if state in row.from_states or not row.from_states:
        return
    with pytest.raises(LifecycleTransitionRejected):
        plan_artifact_transition(transition, state)


def test_qualification_axis_separate_from_lifecycle() -> None:
    """三轴分立：资格轴事件不改变 lifecycle（F05～F07 to_state=from_state 语义）。"""
    assert set(ARTIFACT_QUALIFICATION_TRANSITIONS) == {"F05", "F06", "F07", "F08"}
    plan = plan_artifact_transition(ArtifactTransitionId.F06, "ready")
    assert plan.events == ("delivery_block_changed",)  # 资格不变只换原因


# ── verification（V-T01～V-T11 决策面）────────────────────────────
@pytest.mark.parametrize("transition,state,expected", [
    (VerificationTransitionId.V01, "not_run", "pending"),
    (VerificationTransitionId.V02, "pending", "verified"),
    (VerificationTransitionId.V03, "pending", "failed"),
    (VerificationTransitionId.V04, "verified", "withdrawn"),
    (VerificationTransitionId.V05, "failed", "pending"),
    (VerificationTransitionId.V06, "withdrawn", "pending"),
])
def test_verification_legal_paths(transition, state, expected) -> None:
    plan = plan_verification_transition(transition, state)
    assert plan.to_state == expected


@pytest.mark.parametrize("state", _VERIFICATION_STATES)
@pytest.mark.parametrize("transition", list(VerificationTransitionId))
def test_verification_illegal_complement(state, transition) -> None:
    row = VERIFICATION_TRANSITIONS[transition.value]
    if state in row.from_states or not row.from_states:
        return
    with pytest.raises(LifecycleTransitionRejected):
        plan_verification_transition(transition, state)


def test_recovery_must_go_through_pending() -> None:
    """V-T06/V-T09：withdrawn/failed 不得直接 verified（起点封闭集执法）。"""
    for state in ("failed", "withdrawn"):
        with pytest.raises(LifecycleTransitionRejected):
            plan_verification_transition(VerificationTransitionId.V02, state)


# ── S6-R m/F07 整改：拼写、状态集一致性与资格轴守卫断言 ──────────────────
def test_verification_state_public_alias_spelling() -> None:
    """公开别名恰为 withdrawn（原 withdrawed 系笔误）；迁移表/事件面不变。"""
    from typing import get_args

    from waterprint.contracts.lifecycle_state_machines import VerificationState

    values = set(get_args(VerificationState))
    assert values == set(_VERIFICATION_STATES)
    assert "withdrawn" in values and "withdrawed" not in values
    assert plan_verification_transition("V06", "withdrawn").to_state == "pending"
    with pytest.raises(LifecycleTransitionRejected):
        plan_verification_transition("V06", "withdrawed")  # type: ignore[arg-type]


def test_public_state_sets_match_transition_tables() -> None:
    """公开状态集与迁移表值集双向一致（S6-R m 整改：一致性断言）。"""
    from typing import get_args

    from waterprint.contracts.lifecycle_state_machines import (
        ApprovalState,
        ArtifactLifecycleState,
        VerificationState,
        _APPROVAL_TERMINAL,
        _ARTIFACT_TERMINAL,
        _AI_TURN_TERMINAL,
        AiTurnState,
    )

    for states, table, terminal in (
        (AiTurnState, AI_TURN_TRANSITIONS, _AI_TURN_TERMINAL),
        (ApprovalState, APPROVAL_TRANSITIONS, _APPROVAL_TERMINAL),
        (ArtifactLifecycleState, ARTIFACT_LIFECYCLE_TRANSITIONS, _ARTIFACT_TERMINAL),
        (VerificationState, VERIFICATION_TRANSITIONS, ()),
    ):
        values = set(get_args(states))
        for row in table.values():
            assert set(row.from_states) <= values, row.transition_id
            assert row.to_state in values, row.transition_id
        assert set(terminal) <= values


def test_f07_guard_ready_and_superseded_f08_ready_only() -> None:
    """C-20 两态口径：F05～F07 守卫 lifecycle∈{ready,superseded}；F08 仅 ready
    （superseded 仅审计路径，不因资格重评原地回 ready——F08 superseded 拒）。"""
    for state in ("ready", "superseded"):
        for transition in ("F05", "F06", "F07"):
            plan = plan_artifact_transition(transition, state)
            assert plan.to_state == state  # 资格轴不改变 lifecycle
    for state in ("creating", "failed"):
        for transition in ("F05", "F06", "F07", "F08"):
            with pytest.raises(LifecycleTransitionRejected):
                plan_artifact_transition(transition, state)
    plan_artifact_transition("F08", "ready")
    with pytest.raises(LifecycleTransitionRejected):
        plan_artifact_transition("F08", "superseded")
