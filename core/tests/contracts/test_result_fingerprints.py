"""WP1 result_fingerprints 契约测试：三摘要函数。

覆盖:  hashing §8.2（result_content_digest）、§8.1（result_source_set_hash
       投影/来源内容不变性）、§8.4（verification_snapshot_hash）；HASH 域
       H11～H13 向量对拍＋H20 证据字节。
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

from waterprint.contracts.artifact import NormativeClosure
from waterprint.contracts.result import (
    CalculateResult,
    InstanceObservationSummary,
    Result,
    ResultWarning,
)
from waterprint.contracts.result_fingerprints import (
    compute_result_content_digest,
    compute_result_source_set_hash,
    compute_verification_snapshot_hash,
)
from waterprint.contracts.run_options import BlobRef
from waterprint.contracts.source_set import ResultSourceSet, SourceResultRef
from waterprint.contracts.verification import (
    ActualDependencyIndex,
    DependencyEntry,
    FieldDependency,
)

VECTOR_FILE = Path(__file__).parent / "vectors" / "hashing_v1.json"
def digest(n):
    return f"{n:064x}"
RUN = "bbbbbbb1-bbbb-4bbb-8bbb-bbbbbbbbbbb1"
RESULT = "bbbbbbb2-bbbb-4bbb-8bbb-bbbbbbbbbbb2"
LAYOUT = "88888888-8888-4888-8888-888888888888"
INST = "44444444-4444-4444-8444-444444444444"


def _vectors():
    return json.loads(VECTOR_FILE.read_text(encoding="utf-8"))


def _vector(vid):
    return next(v for v in _vectors()["semantic_hash_vectors"] if v["id"] == vid)


def _load(model, payload):
    return model.model_validate_json(json.dumps(payload, ensure_ascii=False))


def _dep_index():
    return _load(ActualDependencyIndex, {
        "schema_version": "1.0.0", "run_id": RUN, "result_id": RESULT,
        "dependencies": [{
            "dependency_key": "formula/a2o.volume", "kind": "formula",
            "id": "formula.a2o.volume", "version": "1.0.0",
            "content_digest": digest(0xa1),
            "registry_version": None, "unit_definition_hash": None}],
        "field_dependencies": [
            {"field_id": "v_tank", "dependency_keys": ["formula/a2o.volume"]}],
        "unresolved_dependencies": []})


def _calculate_result(**over):
    payload = {
        "result_id": RESULT, "run_id": RUN, "result_type": "calculate",
        "schema_version": "1.0.0", "content_digest": digest(0xf6),
        "content": {
            "schema_version": "1.0.0", "engineering_status": "feasible",
            "instance_observations": [{
                "instance_id": INST, "unit_type": "a2o_tank",
                "observations": {"content_digest": digest(0xf7), "schema_version": "1.0.0"},
                "observation_count": 3}],
            "warnings": [{
                "code": "WP-A2O-001", "instance_id": INST,
                "condition_key": "design", "details_ref": None}],
            "actual_dependency_index": {"content_digest": digest(0xf3), "schema_version": "1.0.0"}},
        "created_at": "2026-01-02T00:00:00.000000Z"}
    payload.update(over)
    return _load(Result, payload)


def _source_set(**over):
    payload = {
        "schema_version": "result_source_set_preimage/v1", "kind": "spatial",
        "project_id": "33333333-3333-4333-8333-333333333333",
        "sources": [{
            "role": "calculate", "run_id": RUN, "result_id": RESULT,
            "run_fingerprint": digest(0xf1), "result_content_digest": digest(0xf2)}],
        "layout_ref": {"layout_id": LAYOUT, "revision": 1, "layout_hash": digest(0x55)},
        "layout_hash": digest(0x55),
        "condition_plan_ref": {"owner_run_id": "bbbbbbb3-bbbb-4bbb-8bbb-bbbbbbbbbbb3",
                               "condition_hash": digest(0x72)},
        "spatial_options": {
            "schema_version": "1.0.0", "kind": "spatial",
            "layout_ref": {"layout_id": LAYOUT, "revision": 1, "layout_hash": digest(0x55)},
            "projection_rule_set": {"spec_key": "projection.municipal", "version": "1.0.0",
                                    "spec_hash": digest(0x51)},
            "checks": ["geometry_projection"]},
        "export_options": None,
        "verification_policy": {"content_digest": digest(0x53), "schema_version": "1.0.0"},
        "verification_snapshot_hash": None}
    payload.update(over)
    return _load(ResultSourceSet, payload)


def _closure():
    return _load(NormativeClosure, {
        "actual_dependency_index_ref": {"content_digest": digest(0xf3), "schema_version": "1.0.0"},
        "exported_field_ids": ["effluent.bod"],
        "required_constraint_refs": [
            {"spec_key": "constraint.effluent.bod", "version": "1.0.0", "spec_hash": digest(0xa3)}],
        "coverage_plan_ref": "plan-municipal-001",
        "verification_record_refs": ["vr-001"],
        "verification_snapshot_hash": digest(0xf4),
        "entries": [{
            "dependency_key": "constraint/effluent.bod", "kind": "constraint",
            "id": "constraint.effluent.bod", "version": "1.0.0",
            "content_digest": digest(0xa3), "status": "verified",
            "evidence_content_digest": digest(0xf5)}],
        "unresolved_dependencies": []})


def test_result_content_digest_matches_h11() -> None:
    vector = _vector("H11")
    verdict = compute_result_content_digest(_calculate_result(), _dep_index())
    assert verdict.value == vector["expected_sha256"]
    assert verdict.domain_label == "waterprint/result_content.calculate/jcs-rfc8785+sha256/v1"


def test_result_content_excludes_envelope_audit_fields() -> None:
    """信封 ID/时间/状态变化不改内容摘要（§8.2 第 3 条）。"""
    base = compute_result_content_digest(_calculate_result(), _dep_index())
    renamed = compute_result_content_digest(_calculate_result(
        result_id="ccccccc2-cccc-4ccc-8ccc-ccccccccccc2",
        created_at="2027-01-01T00:00:00.000000Z"), _dep_index())
    assert base.value == renamed.value
    changed_content = compute_result_content_digest(_calculate_result().model_copy(
        update={"content": _calculate_result().content.model_copy(
            update={"engineering_status": "infeasible"})}), _dep_index())
    assert changed_content.value != base.value


def test_source_set_hash_matches_h13_and_content_invariance() -> None:
    vector = _vector("H13")
    base = compute_result_source_set_hash(_source_set())
    assert base.value == vector["expected_sha256"]
    # 来源内容不变性：改 run_id/result_id 不改摘要；改指纹/摘要/role 改变
    renamed = _source_set(sources=[dict(_source_set().sources[0].model_dump(),
                                        run_id="ccccccc3-cccc-4ccc-8ccc-ccccccccccc3",
                                        result_id="ccccccc4-cccc-4ccc-8ccc-ccccccccccc4")])
    assert compute_result_source_set_hash(renamed).value == base.value
    changed_fp = _source_set(sources=[dict(_source_set().sources[0].model_dump(),
                                           run_fingerprint=digest(0xfe))])
    assert compute_result_source_set_hash(changed_fp).value != base.value
    changed_digest = _source_set(sources=[dict(_source_set().sources[0].model_dump(),
                                               result_content_digest=digest(0xfd))])
    assert compute_result_source_set_hash(changed_digest).value != base.value


def test_verification_snapshot_hash_matches_h12() -> None:
    vector = _vector("H12")
    verdict = compute_verification_snapshot_hash(_closure())
    assert verdict.value == vector["expected_sha256"]
    assert verdict.domain_label == "waterprint/verification_snapshot/jcs-rfc8785+sha256/v1"


def test_verification_snapshot_sorts_entries_and_excludes_audit() -> None:
    """entries 按 dependency_key 排序；执行/复核时间与审计事件 ID 不入前像。"""
    vector = _vector("H12")
    dumped = json.dumps(vector["input"])
    for banned in ("executed_at", "reviewed_at", "audit_event_id", "plan-municipal-001"):
        assert banned not in dumped
    keys = [e["dependency_key"] for e in vector["input"]["entries"]]
    assert keys == sorted(keys)


def test_h20_evidence_digest_is_raw_byte_sha256() -> None:
    vector = _vectors()["evidence_digest_vectors"][0]
    proc = subprocess.run(["sha256sum"], input=vector["input_text"].encode("utf-8"),
                          capture_output=True, check=True)
    assert proc.stdout.decode().split()[0] == vector["expected_sha256"]
    from waterprint.contracts.canonical_json import hash_evidence_bytes
    assert hash_evidence_bytes(vector["input_text"].encode("utf-8")) == vector["expected_sha256"]
