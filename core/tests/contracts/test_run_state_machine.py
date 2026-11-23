"""WP1 run_state_machine 契约测试：R01～R12 迁移表与非法补集。

覆盖:  state-machines §1.2（完整迁移表＋补充规则）、§4.2（租约与迟到写入）；
       STATE 域 R-T01～T18 决策表（纯迁移校验，无事务/调度）。
"""

from __future__ import annotations

import pytest

from waterprint.contracts.run_state_machine import (
    RUN_TRANSITIONS,
    RunTransitionId,
    RunTransitionRejected,
    plan_run_transition,
)

_ALL_STATES = ("created", "queued", "running", "succeeded", "failed", "cancelled")
_NON_TERMINAL = ("created", "queued", "running")


def _plan(transition, state, **kwargs):
    return plan_run_transition(transition, state, **kwargs)


# ── 合法迁移（R-T01～R-T11 决策面）─────────────────────────────────
def test_r01_creates_from_nothing() -> None:
    plan = _plan(RunTransitionId.R01, "created")  # 起点集空＝从 ∅ 创建
    assert plan.to_state == "created"
    assert plan.events == ("run_created",)


def test_r02_created_to_queued() -> None:
    plan = _plan(RunTransitionId.R02, "created")
    assert plan.to_state == "queued" and plan.events == ("run_state_changed",)


def test_r03_and_r05_immediate_cancellations() -> None:
    for transition, state in ((RunTransitionId.R03, "created"), (RunTransitionId.R05, "queued")):
        plan = _plan(transition, state)
        assert plan.to_state == "cancelled"
        assert plan.events == ("run_state_changed", "run_terminal")


def test_r04_requires_new_lease_shape() -> None:
    plan = _plan(RunTransitionId.R04, "queued")
    assert plan.to_state == "running"
    with pytest.raises(RunTransitionRejected) as exc:
        _plan(RunTransitionId.R04, "queued", presented_lease_generation=1)
    assert exc.value.code == "run_lease_conflict"


@pytest.mark.parametrize("kind,expected_events", [
    ("calculate", ("result_published", "run_state_changed", "run_terminal")),
    ("explore", ("result_published", "run_state_changed", "run_terminal")),
    ("spatial", ("result_published", "run_state_changed", "run_terminal")),
    ("export", ("run_state_changed", "run_terminal")),
])
def test_r06_kind_discriminated_event_order(kind, expected_events) -> None:
    plan = _plan(RunTransitionId.R06, "running", kind=kind,
                 presented_lease_generation=3, stored_lease_generation=3)
    assert plan.to_state == "succeeded"
    assert plan.events == expected_events
    with pytest.raises(RunTransitionRejected):
        _plan(RunTransitionId.R06, "running")  # 缺 kind 拒绝


@pytest.mark.parametrize("transition,target", [
    (RunTransitionId.R07, "failed"), (RunTransitionId.R08, "cancelled"),
])
def test_r07_r08_require_current_lease(transition, target) -> None:
    plan = _plan(transition, "running",
                 presented_lease_generation=2, stored_lease_generation=2)
    assert plan.to_state == target
    with pytest.raises(RunTransitionRejected) as exc:
        _plan(transition, "running",
              presented_lease_generation=1, stored_lease_generation=2)
    assert exc.value.code == "run_lease_conflict"


def test_r09_expired_lease_cas() -> None:
    plan = _plan(RunTransitionId.R09, "running",
                 presented_lease_generation=4, stored_lease_generation=4)
    assert plan.to_state == "failed"
    with pytest.raises(RunTransitionRejected):
        _plan(RunTransitionId.R09, "running",
              presented_lease_generation=3, stored_lease_generation=4)


@pytest.mark.parametrize("transition,from_states", [
    (RunTransitionId.R10, ("created", "queued", "running")),
    (RunTransitionId.R11, ("created", "queued")),
])
def test_reconciliation_transitions(transition, from_states) -> None:
    for state in from_states:
        plan = _plan(transition, state)
        assert plan.events[-1] == "reconciliation_report"


def test_r12_graceful_running_cancellation() -> None:
    plan = _plan(RunTransitionId.R12, "running",
                 presented_lease_generation=1, stored_lease_generation=1)
    assert plan.to_state == "cancelled"


# ── 非法补集：状态×迁移全展开（R-T12～T17）────────────────────────
@pytest.mark.parametrize("state", _ALL_STATES)
@pytest.mark.parametrize("transition", list(RunTransitionId))
def test_illegal_start_points_reject_with_zero_events(state, transition) -> None:
    row = RUN_TRANSITIONS[transition.value]
    if state in row.from_states or not row.from_states:
        return  # 合法组合由上方用例覆盖；创建迁移（R01）无当前态
    with pytest.raises(RunTransitionRejected) as exc:
        _plan(transition, state,
              kind="calculate",
              presented_lease_generation=1, stored_lease_generation=1)
    assert exc.value.code in ("run_state_conflict", "run_lease_conflict")


@pytest.mark.parametrize("state", ("succeeded", "failed", "cancelled"))
def test_terminal_states_never_transition(state) -> None:
    for transition in RunTransitionId:
        if transition is RunTransitionId.R01:
            continue  # 创建迁移无当前态（从 ∅）
        with pytest.raises(RunTransitionRejected) as exc:
            _plan(transition, state, kind="calculate",
                  presented_lease_generation=1, stored_lease_generation=1)
        assert exc.value.code == "run_state_conflict"


def test_skip_intermediate_and_unknown_transition_rejected() -> None:
    # R02 起点=created；running/queued→succeeded 等跳过路径不在表内
    with pytest.raises(RunTransitionRejected):
        _plan("R02", "running")
    with pytest.raises(Exception):
        _plan("R99", "created")


def test_transition_table_shape() -> None:
    assert len(RUN_TRANSITIONS) == 12
    assert set(RUN_TRANSITIONS) == {t.value for t in RunTransitionId}
