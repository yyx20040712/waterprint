"""WP1 artifact 契约测试：ArtifactDescriptor、闭包与资格更新命令。

覆盖:  evaluation §5（字段全集/创建事实冻结/资格耦合）、§5.1（block 枚举
       与 PreviewMarker）、§6.3（preview 分离）；EVAL/STATE 域。
"""

from __future__ import annotations

import json

import pytest

from waterprint.contracts.artifact import (
    ArtifactDescriptor,
    ArtifactEligibilityUpdate,
    NormativeClosure,
)

H = "ab" * 32
IDS = {
    "project": "11111111-1111-4111-8111-111111111111",
    "artifact": "22222222-2222-4222-8222-222222222222",
    "export_run": "33333333-3333-4333-8333-333333333333",
    "source_run": "44444444-4444-4444-8444-444444444444",
    "source_result": "55555555-5555-4555-8555-555555555555",
    "layout": "88888888-8888-4888-8888-888888888888",
}


def _load(model, payload):
    return model.model_validate_json(json.dumps(payload, ensure_ascii=False))


def _closure() -> dict:
    return {
        "actual_dependency_index_ref": {"content_digest": H, "schema_version": "1.0.0"},
        "exported_field_ids": ["effluent.bod"],
        "required_constraint_refs": [
            {"spec_key": "constraint.bod", "version": "1.0.0", "spec_hash": H}],
        "coverage_plan_ref": "plan-1",
        "verification_record_refs": ["vr-001"],
        "verification_snapshot_hash": H,
        "entries": [{"dependency_key": "constraint/bod", "kind": "constraint",
                     "id": "constraint.bod", "version": "1.0.0", "content_digest": H,
                     "status": "verified", "evidence_content_digest": H}],
        "unresolved_dependencies": [],
    }


def _source_set() -> dict:
    return {
        "schema_version": "result_source_set_preimage/v1", "kind": "export",
        "project_id": IDS["project"],
        "sources": [{"role": "spatial", "run_id": IDS["source_run"],
                     "result_id": IDS["source_result"],
                     "run_fingerprint": H, "result_content_digest": H}],
        "layout_ref": {"layout_id": IDS["layout"], "revision": 1, "layout_hash": H},
        "layout_hash": H, "condition_plan_ref": None,
        "spatial_options": None,
        "export_options": {
            "schema_version": "1.0.0", "kind": "export",
            "exporter": {"dependency_type": "exporter", "key": "exporter.dxf",
                         "version": "1.0.0", "content_digest": H},
            "option_set": {"format": "dxf", "delivery_class_at_creation": "formal",
                           "renderer": None, "template_ref": None},
            "verification_policy_ref": {"content_digest": H, "schema_version": "1.0.0"}},
        "verification_policy": {"content_digest": H, "schema_version": "1.0.0"},
        "verification_snapshot_hash": H,
    }


def _descriptor(**over) -> dict:
    payload = {
        "schema_version": "1.0.0", "lifecycle_state": "ready",
        "artifact_id": IDS["artifact"], "file_id": "file-1",
        "export_run_id": IDS["export_run"], "artifact_type": "drawing",
        "file_format": "dxf", "source_set": _source_set(),
        "export_options": _source_set()["export_options"],
        "exporter_version": "1.0.0", "content_sha256": H, "run_fingerprint": H,
        "normative_closure": _closure(), "delivery_class_at_creation": "formal",
        "formal_allowed": True, "delivery_block_reason": None, "stale": False,
        "error": None, "preview": None,
        "retention": {"retention_policy_id": "ret-default", "version": "1.0.0"},
        "supersedes": None,
    }
    payload.update(over)
    return payload


def test_descriptor_roundtrip_and_frozen() -> None:
    d = _load(ArtifactDescriptor, _descriptor())
    again = _load(ArtifactDescriptor, json.loads(d.model_dump_json()))
    assert d == again
    with pytest.raises(Exception):
        d.content_sha256 = "cd" * 32  # type: ignore[misc]


def test_eligibility_coupling() -> None:
    with pytest.raises(Exception):
        _load(ArtifactDescriptor, _descriptor(delivery_block_reason="source_stale"))
    with pytest.raises(Exception):
        _load(ArtifactDescriptor, _descriptor(formal_allowed=False, delivery_block_reason=None))
    ok = _load(ArtifactDescriptor, _descriptor(
        formal_allowed=False, delivery_block_reason="verification_withdrawn"))
    assert ok.delivery_block_reason == "verification_withdrawn"


def test_preview_class_never_formal_and_marker_required() -> None:
    with pytest.raises(Exception):
        _load(ArtifactDescriptor, _descriptor(delivery_class_at_creation="preview"))
    marker = {"machine_code": "internal_research_preview",
              "limitations_ref": "lim-1", "unverified_dependencies_ref": "unv-1"}
    preview = _load(ArtifactDescriptor, _descriptor(
        delivery_class_at_creation="preview", preview=marker,
        formal_allowed=False, delivery_block_reason="preview_only"))
    assert preview.preview is not None
    with pytest.raises(Exception):
        _load(ArtifactDescriptor, _descriptor(
            delivery_class_at_creation="preview", preview=marker | {"machine_code": "other"}))


def test_failed_lifecycle_requires_error() -> None:
    with pytest.raises(Exception):
        _load(ArtifactDescriptor, _descriptor(lifecycle_state="failed"))
    error = {"code": "internal_error", "message": "导出工具失败",
             "details": {}, "request_id": "r1", "retryable": False}
    failed = _load(ArtifactDescriptor, _descriptor(
        lifecycle_state="failed", error=error, formal_allowed=False,
        delivery_block_reason="artifact_failed"))
    assert failed.lifecycle_state == "failed"


def test_two_digests_are_separate_fields() -> None:
    d = _load(ArtifactDescriptor, _descriptor())
    # 两字段分列不互推（§5 表结构面）：可独立取不同值且互不覆盖
    assert d.content_sha256 == H and d.run_fingerprint == H
    other = _load(ArtifactDescriptor, _descriptor(run_fingerprint="cd" * 32))
    assert other.content_sha256 == H and other.run_fingerprint == "cd" * 32


def test_closure_shape_and_entry_uniqueness() -> None:
    closure = _load(NormativeClosure, _closure())
    assert closure.verification_snapshot_hash == H
    dup = _closure()
    dup["entries"] = dup["entries"] * 2
    with pytest.raises(Exception):
        _load(NormativeClosure, dup)
    empty = _closure() | {"exported_field_ids": []}
    with pytest.raises(Exception):
        _load(NormativeClosure, empty)


def test_eligibility_update_is_narrow_command() -> None:
    ok = _load(ArtifactEligibilityUpdate, {
        "artifact_id": IDS["artifact"], "formal_allowed": False,
        "delivery_block_reason": "verification_withdrawn", "stale": True,
        "reason": "验证撤回", "evaluation_ref": None,
        "verification_snapshot_ref": "vs-1", "actor_id": "gate-svc"})
    assert ok.formal_allowed is False
    with pytest.raises(Exception):
        _load(ArtifactEligibilityUpdate, {
            "artifact_id": IDS["artifact"], "formal_allowed": True,
            "delivery_block_reason": "source_stale", "stale": False,
            "reason": "x", "evaluation_ref": None,
            "verification_snapshot_ref": None, "actor_id": "a"})
    # 窄面：无文件/来源/创建类别参数（额外键拒绝）
    with pytest.raises(Exception):
        _load(ArtifactEligibilityUpdate, {
            "artifact_id": IDS["artifact"], "formal_allowed": False,
            "delivery_block_reason": "artifact_stale", "stale": False,
            "reason": "x", "evaluation_ref": None,
            "verification_snapshot_ref": None, "actor_id": "a",
            "content_sha256": H})
