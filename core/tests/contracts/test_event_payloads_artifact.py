"""WP1 event_payloads_artifact 契约测试：Artifact/verification 八类载荷。

覆盖:  events-errors-idempotency §2.4（含表后注下载审计语义）；EVENT 域。
"""

from __future__ import annotations

import json

import pytest

from waterprint.contracts.event_payloads_artifact import (
    ARTIFACT_EVENT_NAMES,
    ArtifactCreated,
    ArtifactDownloadRecorded,
    ArtifactFailed,
    ArtifactRegistered,
    ArtifactSuperseded,
    ArtifactVerificationStateChanged,
    DeliveryBlockChanged,
    FormalAllowedChanged,
)

H = "ab" * 32
ID = "11111111-1111-4111-8111-111111111111"
ID2 = "22222222-2222-4222-8222-222222222222"


def _load(model, payload):
    return model.model_validate_json(json.dumps(payload, ensure_ascii=False))


def test_artifact_created_and_registered() -> None:
    created = _load(ArtifactCreated, {
        "project_id": ID, "artifact_id": ID2, "export_run_id": ID,
        "lifecycle_state": "creating", "delivery_class_at_creation": "preview",
        "source_run_ids": [ID2], "source_result_ids": [ID],
        "layout_revision_id": None, "export_options_ref": ID2,
        "exporter_version": "1.0.0", "formal_allowed": False,
        "delivery_block_reason": "preview_only"})
    assert created.lifecycle_state == "creating"
    with pytest.raises(Exception):
        _load(ArtifactCreated, {
            "project_id": ID, "artifact_id": ID2, "export_run_id": ID,
            "lifecycle_state": "ready", "delivery_class_at_creation": "preview",
            "source_run_ids": [], "source_result_ids": [],
            "layout_revision_id": None, "export_options_ref": ID2,
            "exporter_version": "1.0.0", "formal_allowed": True,
            "delivery_block_reason": None})
    registered = _load(ArtifactRegistered, {
        "project_id": ID, "artifact_id": ID2, "export_run_id": ID,
        "file_id": "file-1", "content_sha256": H, "descriptor_ref": ID,
        "lifecycle_state": "ready", "formal_allowed": True,
        "delivery_block_reason": None})
    assert registered.content_sha256 == H


def test_artifact_failed_requires_error_envelope() -> None:
    error = {"code": "internal_error", "message": "写入失败",
             "details": {}, "request_id": "r", "retryable": False}
    failed = _load(ArtifactFailed, {
        "project_id": ID, "artifact_id": ID2, "export_run_id": ID,
        "lifecycle_state": "failed", "error": error, "formal_allowed": False,
        "delivery_block_reason": "artifact_failed"})
    assert failed.error is not None
    with pytest.raises(Exception):
        _load(ArtifactFailed, {
            "project_id": ID, "artifact_id": ID2, "export_run_id": ID,
            "lifecycle_state": "failed", "error": error | {"engineering_status": "unknown"},
            "formal_allowed": False, "delivery_block_reason": "artifact_failed"})


def test_qualification_events_carry_previous_values() -> None:
    formal = _load(FormalAllowedChanged, {
        "project_id": ID, "artifact_id": ID2, "previous_formal_allowed": True,
        "formal_allowed": False, "reason": "verification_withdrawn",
        "evaluation_ref": None, "verification_snapshot_ref": ID})
    assert formal.previous_formal_allowed is True
    block = _load(DeliveryBlockChanged, {
        "project_id": ID, "artifact_id": ID2, "previous_reason": None,
        "delivery_block_reason": "verification_withdrawn", "reason": "撤回",
        "evaluation_ref": None, "verification_snapshot_ref": ID})
    assert block.previous_reason is None


def test_superseded_and_verification_state_changed() -> None:
    superseded = _load(ArtifactSuperseded, {
        "project_id": ID, "artifact_id": ID2, "superseding_artifact_id": ID,
        "export_run_id": ID, "reason": "新交付替代"})
    assert superseded.superseding_artifact_id == ID
    verification = _load(ArtifactVerificationStateChanged, {
        "verification_record_id": "vr-1", "target_type": "constraint",
        "target_id": "constraint.bod", "target_version": "1.0.0",
        "from_state": "verified", "to_state": "withdrawn",
        "evidence_ref": None, "actor_id": "expert-1", "reason": "复核撤回"})
    assert verification.to_state == "withdrawn"
    with pytest.raises(Exception):
        _load(ArtifactVerificationStateChanged, {
            "verification_record_id": "vr-1", "target_type": "artifact",
            "target_id": "x", "target_version": "1",
            "from_state": "verified", "to_state": "withdrawn",
            "evidence_ref": None, "actor_id": "a", "reason": "r"})


def test_download_recorded_outcome_semantics() -> None:
    allowed = _load(ArtifactDownloadRecorded, {
        "project_id": ID, "artifact_id": ID2, "access_kind": "normal_formal",
        "outcome": "allowed", "delivery_class_at_creation": "formal",
        "formal_allowed_at_download": True, "delivery_block_reason": None,
        "content_sha256": H, "actor_id": "user-1", "request_id": "r"})
    assert allowed.outcome == "allowed"
    denied = _load(ArtifactDownloadRecorded, {
        "project_id": ID, "artifact_id": ID2, "access_kind": "audit",
        "outcome": "denied", "delivery_class_at_creation": "formal",
        "formal_allowed_at_download": False,
        "delivery_block_reason": "verification_withdrawn",
        "content_sha256": H, "actor_id": "user-1", "request_id": "r"})
    assert denied.outcome == "denied"  # 拒绝也写审计（§2.4 表后注）


def test_artifact_event_names_catalog() -> None:
    assert len(ARTIFACT_EVENT_NAMES) == 8
    assert "artifact_verification_state_changed" in ARTIFACT_EVENT_NAMES
