"""WP1 verification 契约测试：VerificationRecord、依赖索引与覆盖计划。

覆盖:  evaluation §4.5（五状态语义/独立性）、§4.6（actual_dependency_
       index）、§4.7（VerificationCoveragePlan）；SCHEMA/EVAL 域。
"""

from __future__ import annotations

import json

import pytest

from waterprint.contracts.verification import (
    ActualDependencyIndex,
    DependencyEntry,
    FieldDependency,
    VerificationCoverageEntry,
    VerificationCoveragePlan,
    VerificationRecord,
)

H = "ab" * 32


def _load(model, payload):
    return model.model_validate_json(json.dumps(payload, ensure_ascii=False))


def _tol() -> dict:
    return {"kind": "none", "absolute_value": None, "relative_value": None, "unit": "mg/L"}


def _record(**over) -> dict:
    payload = {
        "verification_id": "vr-001",
        "target": {"spec_key": "formula.a2o.volume", "version": "1.0.0", "spec_hash": H},
        "target_kind": "formula",
        "evidence_type": "independent_calc",
        "independence": "independent",
        "evidence_content_digest": H,
        "normative_source": None,
        "calculation_steps": [{"description": "手算中间量", "evidence_ref": None}],
        "tolerance": _tol(),
        "executed_by": "eng-a", "reviewed_by": "eng-b",
        "executed_at": "2026-01-01T00:00:00.000000Z",
        "reviewed_at": "2026-01-02T00:00:00.000000Z",
        "status": "verified",
        "plan_ref": None,
        "deviations": [],
        "withdrawal": None,
    }
    payload.update(over)
    return payload


def test_record_roundtrip_and_frozen() -> None:
    record = _load(VerificationRecord, _record())
    again = _load(VerificationRecord, json.loads(record.model_dump_json()))
    assert record == again
    with pytest.raises(Exception):
        record.status = "failed"  # type: ignore[misc]


def test_status_semantics_no_mixing() -> None:
    # verified/failed/withdrawn 需要 evidence_content_digest
    with pytest.raises(Exception):
        _load(VerificationRecord, _record(evidence_content_digest=None))
    # verified 需要执行/复核身份与时间，且复核人独立
    with pytest.raises(Exception):
        _load(VerificationRecord, _record(reviewed_by=None))
    with pytest.raises(Exception):
        _load(VerificationRecord, _record(executed_by="eng-a", reviewed_by="eng-a"))
    # failed 需要 deviations
    with pytest.raises(Exception):
        _load(VerificationRecord, _record(status="failed"))
    # pending 需要 plan_ref
    with pytest.raises(Exception):
        _load(VerificationRecord, _record(status="pending", evidence_content_digest=None))
    # withdrawal 只出现在 withdrawn
    with pytest.raises(Exception):
        _load(VerificationRecord, _record(withdrawal={
            "reason": "r", "actor": "a", "at": "2026-01-03T00:00:00.000000Z", "audit_event_id": "e1"}))


def test_evidence_type_source_coupling() -> None:
    with pytest.raises(Exception):
        _load(VerificationRecord, _record(evidence_type="normative_text", normative_source=None))
    with pytest.raises(Exception):
        _load(VerificationRecord, _record(evidence_type="public_example", calculation_steps=None))


def test_dependency_index_unique_keys_and_registry_slots() -> None:
    entry = {"dependency_key": "formula/a2o.volume", "kind": "formula",
             "id": "formula.a2o.volume", "version": "1.0.0", "content_digest": H,
             "registry_version": None, "unit_definition_hash": None}
    payload = {
        "schema_version": "1.0.0",
        "run_id": "66666666-6666-4666-8666-666666666666",
        "result_id": "77777777-7777-4777-8777-777777777777",
        "dependencies": [entry], "field_dependencies": [
            {"field_id": "v_tank", "dependency_keys": ["formula/a2o.volume"]}],
        "unresolved_dependencies": [],
    }
    index = _load(ActualDependencyIndex, payload)
    assert index.dependencies[0].dependency_key == "formula/a2o.volume"
    dup = dict(payload) | {"dependencies": [entry, entry]}
    with pytest.raises(Exception):
        _load(ActualDependencyIndex, dup)
    empty_keys = dict(payload) | {"field_dependencies": [{"field_id": "v", "dependency_keys": []}]}
    with pytest.raises(Exception):
        _load(ActualDependencyIndex, empty_keys)


def test_dependency_entry_rejects_pending_shapes() -> None:
    # PendingSpecRef 形状（ref_kind/expected_spec_key）不得进入依赖索引（§4.6 承接）
    with pytest.raises(Exception):
        _load(DependencyEntry, {"dependency_key": "k", "kind": "formula",
                                "id": "f", "version": "1.0.0", "content_digest": H,
                                "registry_version": None, "unit_definition_hash": None,
                                "ref_kind": "PendingSpecRef"})


def test_coverage_plan_conditions() -> None:
    entry = {
        "entry_id": "e1", "unit_type": "a2o_tank",
        "target": {"spec_key": "formula.a2o.volume", "version": "1.0.0", "spec_hash": H},
        "methods": ["analysis"], "independent_evidence": [],
        "executed_by": None, "reviewed_by": None, "status": "pending",
        "verification_record_refs": [], "deviations": [],
    }
    plan = _load(VerificationCoveragePlan, {
        "schema_version": "1.0.0", "plan_id": "plan-1", "version": 1,
        "route_id": "route-municipal-a2o", "entries": [entry]})
    assert plan.entries[0].status == "pending"
    with pytest.raises(Exception):
        _load(VerificationCoverageEntry, entry | {"status": "verified"})
    with pytest.raises(Exception):
        _load(VerificationCoverageEntry, entry | {"status": "failed"})
    with pytest.raises(Exception):
        _load(VerificationCoveragePlan, {
            "schema_version": "1.0.0", "plan_id": "p", "version": 1, "route_id": "r",
            "entries": [entry, entry]})
