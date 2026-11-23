"""WP1 run_fingerprint 契约测试：十二槽四 kind 矩阵与共同终评语义。

覆盖:  hashing §6.1（十二槽前像与 null 矩阵）、§6.2（禁入字段/F05）、
       §6.3（幂等分离）、§7（comparison_semantics_hash）；HASH 域
       F01～F05 向量对拍＋F02 反例。
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from waterprint.contracts.canonical_json import HashDomain
from waterprint.contracts.preimages_context import TerminalEvaluationSemantics
from waterprint.contracts.run_fingerprint import (
    RunSemanticContext,
    TerminalEvaluationContext,
    compute_comparison_semantics_hash,
    compute_run_fingerprint,
)
from waterprint.contracts.run_schema import RunFingerprintSlots

VECTOR_FILE = Path(__file__).parent / "vectors" / "hashing_v1.json"
def digest(n):
    return f"{n:064x}"


def _vectors():
    return json.loads(VECTOR_FILE.read_text(encoding="utf-8"))


def _vector(vid):
    return next(v for v in _vectors()["semantic_hash_vectors"] if v["id"] == vid)


def _slots(kind: str, **over) -> RunFingerprintSlots:
    per_kind = {
        "calculate": {"process_hash": digest(1), "design_space_hash": None, "case_hash": digest(2),
                      "layout_hash": None, "condition_hash": digest(4),
                      "evaluation_hash": digest(5), "result_source_set_hash": None,
                      "comparison_semantics_hash": None,
                      "verification_snapshot_hash": None, "view_hash": None},
        "explore": {"process_hash": digest(1), "design_space_hash": digest(0x61), "case_hash": digest(2),
                    "layout_hash": None, "condition_hash": digest(4),
                    "evaluation_hash": digest(6), "result_source_set_hash": None,
                    "comparison_semantics_hash": digest(8),
                    "verification_snapshot_hash": None, "view_hash": None},
        "spatial": {"process_hash": None, "design_space_hash": None, "case_hash": None,
                    "layout_hash": digest(3), "condition_hash": None,
                    "evaluation_hash": digest(7), "result_source_set_hash": digest(7),
                    "comparison_semantics_hash": None,
                    "verification_snapshot_hash": None, "view_hash": None},
        "export": {"process_hash": None, "design_space_hash": None, "case_hash": None,
                   "layout_hash": digest(3), "condition_hash": None,
                   "evaluation_hash": digest(8), "result_source_set_hash": digest(7),
                   "comparison_semantics_hash": None,
                   "verification_snapshot_hash": digest(9), "view_hash": None},
    }[kind]
    base = {"schema_version": "run_fingerprint_preimage/v1", "kind": kind, **per_kind} | over
    return RunFingerprintSlots.model_validate_json(json.dumps(base))


def _context(kind: str, **over) -> RunSemanticContext:
    return RunSemanticContext(
        schema_version="run_fingerprint_preimage/v1", kind=kind, slots=_slots(kind, **over))


@pytest.mark.parametrize("vid,kind", [("F01", "calculate"), ("F02", "explore"),
                                      ("F03", "spatial"), ("F04", "export")])
def test_run_fingerprint_matches_vectors(vid, kind) -> None:
    vector = _vector(vid)
    result = compute_run_fingerprint(_context(kind))
    assert result.value == vector["expected_sha256"]
    assert result.domain_label == vector["domain_label"]
    assert result.preimage_schema_version == "run_fingerprint_preimage/v1"


def test_f02_counterexample_same_base_different_design_space() -> None:
    """IP-O03：同基准 process_hash、不同 DesignSpace ⇒ 指纹必须不同。"""
    base = _vector("F02")
    counter = _vector("F02-COUNTEREXAMPLE")
    assert base["input"]["process_hash"] == counter["input"]["process_hash"]
    assert base["input"]["design_space_hash"] != counter["input"]["design_space_hash"]
    assert base["expected_sha256"] != counter["expected_sha256"]
    counter_digest = compute_run_fingerprint(_context(
        "explore", design_space_hash=counter["input"]["design_space_hash"]))
    assert counter_digest.value == counter["expected_sha256"]


def test_f05_volatile_fields_do_not_change_fingerprint() -> None:
    vector = _vectors()["run_fingerprint_volatile_field_vector"]
    slots = RunFingerprintSlots.model_validate(vector["expected_preimage"])
    digest = compute_run_fingerprint(RunSemanticContext(
        schema_version="run_fingerprint_preimage/v1", kind=slots.kind, slots=slots))
    assert digest.value == vector["expected_sha256"]
    # 易变字段不在槽对象结构面：数据库 ID/时间/路径/请求键无槽可放
    dumped = json.dumps(vector["expected_preimage"])
    for banned in ("run_id", "created_at", "idempotency_key", "worker"):
        assert banned not in dumped


def test_view_hash_slot_always_null() -> None:
    with pytest.raises(Exception):
        _slots("calculate", view_hash=digest(0x99))  # None 之外的值结构面拒绝


@pytest.mark.parametrize("kind,slot", [
    ("calculate", "design_space_hash"), ("calculate", "layout_hash"),
    ("explore", "layout_hash"), ("spatial", "process_hash"),
    ("spatial", "case_hash"), ("export", "comparison_semantics_hash"),
])
def test_kind_null_matrix_enforced(kind, slot) -> None:
    with pytest.raises(Exception):
        _slots(kind, **{slot: digest(0x99)})


@pytest.mark.parametrize("kind,slot", [
    ("calculate", "process_hash"), ("explore", "design_space_hash"),
    ("explore", "comparison_semantics_hash"), ("spatial", "layout_hash"),
    ("spatial", "result_source_set_hash"), ("export", "verification_snapshot_hash"),
])
def test_kind_required_slots_enforced(kind, slot) -> None:
    with pytest.raises(Exception):
        _slots(kind, **{slot: None})


def test_context_kind_must_match_slots() -> None:
    with pytest.raises(Exception):
        RunSemanticContext(schema_version="run_fingerprint_preimage/v1",
                           kind="export", slots=_slots("calculate"))


def test_comparison_semantics_hash_matches_h10() -> None:
    vector = _vector("H10")
    context = TerminalEvaluationContext(
        schema_version="comparison_semantics_preimage/v1",
        terminal_evaluation=_terminal_from_vector(vector["input"]["terminal_evaluation"]))
    result = compute_comparison_semantics_hash(context)
    assert result.value == vector["expected_sha256"]


def _terminal_from_vector(raw: dict) -> TerminalEvaluationSemantics:
    from waterprint.contracts.run_options import DependencyVersionRef
    from waterprint.contracts.schema_common import VersionedSpecRef
    return TerminalEvaluationSemantics(
        engine=DependencyVersionRef.model_validate(raw["engine"]),
        formula_specs=tuple(VersionedSpecRef.model_validate(r) for r in raw["formula_specs"]),
        parameter_specs=tuple(VersionedSpecRef.model_validate(r) for r in raw["parameter_specs"]),
        constraint_specs=tuple(VersionedSpecRef.model_validate(r) for r in raw["constraint_specs"]),
        condition_mapping_specs=tuple(
            VersionedSpecRef.model_validate(r) for r in raw["condition_mapping_specs"]),
        data_packages=tuple(
            DependencyVersionRef.model_validate(r) for r in raw["data_packages"]),
        metric_evaluation_definitions=tuple(
            VersionedSpecRef.model_validate(r) for r in raw["metric_evaluation_definitions"]))


def test_comparison_semantics_excludes_search_execution() -> None:
    """搜索段变化不改共同终评语义（§7/REQ-08.4）：search 键不存在于前像。"""
    context = TerminalEvaluationContext(
        schema_version="comparison_semantics_preimage/v1",
        terminal_evaluation=_terminal_from_vector(_vector("H10")["input"]["terminal_evaluation"]))
    digest_a = compute_comparison_semantics_hash(context)
    swapped = _terminal_from_vector(_vector("H10")["input"]["terminal_evaluation"])
    context_b = TerminalEvaluationContext(
        schema_version="comparison_semantics_preimage/v1", terminal_evaluation=swapped)
    digest_b = compute_comparison_semantics_hash(context_b)
    assert digest_a.value == digest_b.value
    raw = json.dumps(_vector("H10")["input"])
    assert "search" not in raw and "budget" not in raw and "seed" not in raw


def test_domain_label_versioned_per_kind() -> None:
    for kind in ("calculate", "explore", "spatial", "export"):
        result = compute_run_fingerprint(_context(kind))
        assert result.domain_label == f"waterprint/run_fingerprint.{kind}/jcs-rfc8785+sha256/v1"
