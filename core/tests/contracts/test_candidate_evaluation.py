"""WP1 candidate_evaluation 契约测试：四态判定真值表与候选评价模型。

覆盖:  evaluation §2.1～§2.4（判定函数输入边界/优先级真值表/类型隔离）、
       §3.1～§3.4（CandidateEvaluation 条件必填与值对象）；EVAL 域。
"""

from __future__ import annotations

import json

import pytest

from waterprint.contracts.candidate_evaluation import (
    CandidateEvaluation,
    ConstraintObservation,
    EvaluationDeterminationInput,
    determine_engineering_status,
)

H = "ab" * 32
IDS = {
    "project": "11111111-1111-4111-8111-111111111111",
    "design_revision": "22222222-2222-4222-8222-222222222222",
    "design": "33333333-3333-4333-8333-333333333333",
    "case_version": "44444444-4444-4444-8444-444444444444",
    "case": "55555555-5555-4555-8555-555555555555",
    "run": "66666666-6666-4666-8666-666666666666",
    "result": "77777777-7777-4777-8777-777777777777",
    "owner_run": "88888888-8888-4888-8888-888888888888",
}
def qty(v=None):
    return {"value": v, "scale": 1, "unit": "mg/L", "dimension": "concentration"}


def _load(model, payload):
    return model.model_validate_json(json.dumps(payload, ensure_ascii=False))


def _observation(result="passed", strength="hard", applicability="applicable") -> dict:
    return {
        "constraint": {"spec_key": "c.bod", "version": "1.0.0", "spec_hash": H},
        "instance_id": None, "applicability": applicability, "strength": strength,
        "result": None if applicability == "not_applicable" else result,
        "raw_value": None if applicability == "not_applicable" else qty("15"),
        "threshold": {"lower": None, "upper": qty("20"), "lower_inclusive": True, "upper_inclusive": True},
        "unit": "mg/L", "direction": "le",
        "tolerance": {"kind": "none", "absolute_value": None, "relative_value": None, "unit": "mg/L"},
        "worst_condition_key": "design", "margin": None if applicability == "not_applicable" else {"value": qty("5")},
        "condition_results": [],
    }


def _unknown() -> dict:
    return {"unknown_id": "u1", "reason": "engineering_data_insufficient",
            "subject_kind": "objective", "subject_id": "metric.cost",
            "condition_key": None, "detail": "缺目标轴"}


# ── §2.2 真值表四行＋优先级补集 ───────────────────────────────────
def test_truth_table_invalid_wins_everything() -> None:
    inp = EvaluationDeterminationInput(
        design_snapshot_validity="invalid",
        hard_constraint_observations=(_load(ConstraintObservation, _observation(result="violated")),),
        unknowns=(),
        final_evaluation_completed=False,
    )
    assert determine_engineering_status(inp) == "invalid"


def test_truth_table_infeasible_beats_unknown() -> None:
    observation = _load(ConstraintObservation, _observation(result="violated"))
    inp = EvaluationDeterminationInput(
        design_snapshot_validity="valid",
        hard_constraint_observations=(observation,),
        unknowns=(_load_json_unknown(),),
        final_evaluation_completed=False,
    )
    assert determine_engineering_status(inp) == "infeasible"


def _load_json_unknown():
    from waterprint.contracts.candidate_evaluation import UnknownDetail
    return _load(UnknownDetail, _unknown())


def test_truth_table_unknown_covers_three_faces() -> None:
    observation = _load(ConstraintObservation, _observation(result="passed"))
    base = {"design_snapshot_validity": "valid", "hard_constraint_observations": (observation,)}
    assert determine_engineering_status(EvaluationDeterminationInput(
        **base, unknowns=(), final_evaluation_completed=False)) == "unknown"
    assert determine_engineering_status(EvaluationDeterminationInput(
        **base, unknowns=(_load_json_unknown(),), final_evaluation_completed=True)) == "unknown"
    hard_unknown = _load(ConstraintObservation, _observation(result="unknown"))
    assert determine_engineering_status(EvaluationDeterminationInput(
        design_snapshot_validity="valid", hard_constraint_observations=(hard_unknown,),
        unknowns=(), final_evaluation_completed=True)) == "unknown"


def test_truth_table_feasible_requires_full_completeness() -> None:
    observation = _load(ConstraintObservation, _observation(result="passed"))
    assert determine_engineering_status(EvaluationDeterminationInput(
        design_snapshot_validity="valid", hard_constraint_observations=(observation,),
        unknowns=(), final_evaluation_completed=True)) == "feasible"
    # 空约束集＋未完整终评不自动 feasible（§2.2 末句）
    assert determine_engineering_status(EvaluationDeterminationInput(
        design_snapshot_validity="valid", hard_constraint_observations=(),
        unknowns=(), final_evaluation_completed=False)) == "unknown"


def test_advisory_and_not_applicable_do_not_enter_determination() -> None:
    advisory = _load(ConstraintObservation, _observation(result="violated", strength="advisory"))
    not_applicable = _load(ConstraintObservation, _observation(applicability="not_applicable"))
    assert determine_engineering_status(EvaluationDeterminationInput(
        design_snapshot_validity="valid",
        hard_constraint_observations=(advisory, not_applicable),
        unknowns=(), final_evaluation_completed=True)) == "feasible"


# ── §3 CandidateEvaluation 条件必填 ───────────────────────────────
def _evaluation(**over) -> dict:
    payload = {
        "schema_version": "1.0.0", "candidate_id": "cand-1",
        "owner_explore_run_id": IDS["owner_run"],
        "source": {
            "design_revision": {"design_revision_id": IDS["design_revision"],
                                "design_id": IDS["design"], "revision": 1, "process_hash": H},
            "case_version": {"case_version_id": IDS["case_version"],
                             "case_id": IDS["case"], "revision": 1, "case_hash": H},
            "condition_plan_ref": {"owner_run_id": IDS["owner_run"], "condition_hash": H},
        },
        "engineering_status": "unknown", "invalid_reasons": [],
        "screening_pass": None, "evaluation_stage": "partial_final",
        "objective_values": [], "constraint_observations": [], "unknowns": [_unknown()],
        "comparison_semantics_hash": None,
        "final_evaluation_result": None,
    }
    payload.update(over)
    return payload


def test_candidate_evaluation_roundtrip_and_frozen() -> None:
    ce = _load(CandidateEvaluation, _evaluation())
    again = _load(CandidateEvaluation, json.loads(ce.model_dump_json()))
    assert ce == again
    with pytest.raises(Exception):
        ce.candidate_id = "x"  # type: ignore[misc]


def test_invalid_reasons_coupling() -> None:
    with pytest.raises(Exception):
        _load(CandidateEvaluation, _evaluation(engineering_status="invalid", invalid_reasons=[]))
    with pytest.raises(Exception):
        _load(CandidateEvaluation, _evaluation(invalid_reasons=["design_snapshot_invalid"]))


def test_complete_final_requires_comparison_and_result() -> None:
    payload = _evaluation(evaluation_stage="complete_final", unknowns=[])
    with pytest.raises(Exception):
        _load(CandidateEvaluation, payload)
    payload["comparison_semantics_hash"] = H
    payload["final_evaluation_result"] = {
        "run_id": IDS["run"], "result_id": IDS["result"],
        "run_fingerprint": H, "result_content_digest": H}
    assert _load(CandidateEvaluation, payload).evaluation_stage == "complete_final"


def test_feasible_forbids_unknowns_and_objective_unknown_ref_binding() -> None:
    final_ref = {"run_id": IDS["run"], "result_id": IDS["result"],
                 "run_fingerprint": H, "result_content_digest": H}
    # feasible 携带 unknowns 拒绝（§3.1）
    with pytest.raises(Exception):
        _load(CandidateEvaluation, _evaluation(engineering_status="feasible",
                                               evaluation_stage="complete_final",
                                               comparison_semantics_hash=H,
                                               final_evaluation_result=final_ref))
    # feasible＋空 unknowns＋完整终评合法
    ok = _evaluation(engineering_status="feasible", unknowns=[],
                     evaluation_stage="complete_final", comparison_semantics_hash=H,
                     final_evaluation_result=final_ref)
    assert _load(CandidateEvaluation, ok).engineering_status == "feasible"
    # unknown_ref 必须命中 unknowns 条目（§3.3）
    dangling = _evaluation(objective_values=[{
        "metric_key": "cost", "value": qty(), "unit": "mg/L", "sense": "minimize",
        "unknown_ref": "u-missing"}])
    with pytest.raises(Exception):
        _load(CandidateEvaluation, dangling)


def test_observation_not_applicable_null_coupling() -> None:
    bad = _observation(applicability="not_applicable") | {"result": "passed"}
    with pytest.raises(Exception):
        _load(ConstraintObservation, bad)
    bad_margin = _observation(applicability="not_applicable") | {"margin": {"value": qty("5")}}
    with pytest.raises(Exception):
        _load(ConstraintObservation, bad_margin)
    ok = _load(ConstraintObservation, _observation(applicability="not_applicable"))
    assert ok.raw_value is None and ok.margin is None
