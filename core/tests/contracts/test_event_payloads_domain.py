"""WP1 event_payloads_domain 契约测试：版本/Run/结果三域十类载荷。

覆盖:  events-errors-idempotency §2.1～§2.3（载荷字段全集/可空显式 null/
       额外字段拒绝）；EVENT 域（EV-T01 的域载荷面）。
"""

from __future__ import annotations

import json

import pytest

from waterprint.contracts.event_payloads_domain import (
    DOMAIN_EVENT_NAMES,
    CandidateEvaluationWritten,
    CaseVersionCreated,
    DesignRevisionCreated,
    ResultPublished,
    RunCancellationRequested,
    RunCreated,
    RunProgress,
    RunStateChanged,
    RunTerminal,
    SiteLayoutRevisionCreated,
)

H = "ab" * 32
ID = "11111111-1111-4111-8111-111111111111"
ID2 = "22222222-2222-4222-8222-222222222222"


def _load(model, payload):
    return model.model_validate_json(json.dumps(payload, ensure_ascii=False))


def _revision_event() -> dict:
    return {"project_id": ID, "process_design_id": ID2, "design_revision_id": ID,
            "revision": 3, "base_revision_id": ID2, "process_hash": H,
            "actor_id": "user-1", "request_id": "req-1"}


def test_version_events_roundtrip_and_explicit_null_base() -> None:
    event = _load(DesignRevisionCreated, _revision_event())
    assert event.revision == 3
    again = _load(DesignRevisionCreated, json.loads(event.model_dump_json()))
    assert event == again
    first = _revision_event() | {"base_revision_id": None}
    assert _load(DesignRevisionCreated, first).base_revision_id is None
    with pytest.raises(Exception):
        _load(DesignRevisionCreated, _revision_event() | {"extra": 1})
    with pytest.raises(Exception):
        _load(DesignRevisionCreated, _revision_event() | {"revision": 0})


def test_case_and_layout_version_events() -> None:
    case = _load(CaseVersionCreated, {
        "project_id": ID, "case_id": ID2, "case_version_id": ID, "revision": 2,
        "base_version_id": None, "case_hash": H, "boundary_signature": H,
        "actor_id": "user-1", "request_id": "req-1"})
    # 版本序号字段名=revision（a6 对齐 domain CaseVersion.revision）
    assert case.revision == 2
    layout = _load(SiteLayoutRevisionCreated, {
        "project_id": ID, "site_layout_id": ID2, "layout_revision_id": ID,
        "revision": 1, "base_revision_id": None, "layout_hash": H,
        "geometry_fingerprint": H, "actor_id": "user-1", "request_id": "req-1"})
    assert layout.geometry_fingerprint == H


def test_run_created_delivery_class_null_for_non_export() -> None:
    event = _load(RunCreated, {
        "project_id": ID, "run_id": ID2, "kind": "calculate",
        "run_fingerprint": H, "input_snapshot_ref": ID,
        "result_source_set_ref": None, "requested_delivery_class": None,
        "actor_id": "user-1", "request_id": "req-1"})
    assert event.requested_delivery_class is None
    export = _load(RunCreated, {
        "project_id": ID, "run_id": ID2, "kind": "export",
        "run_fingerprint": H, "input_snapshot_ref": ID,
        "result_source_set_ref": ID, "requested_delivery_class": "formal",
        "actor_id": "user-1", "request_id": "req-1"})
    assert export.requested_delivery_class == "formal"


def test_run_state_changed_and_cancellation() -> None:
    changed = _load(RunStateChanged, {
        "project_id": ID, "run_id": ID2, "from_state": "created",
        "to_state": "queued", "reason": "dispatch", "lease_generation": None,
        "actor_id": "dispatcher", "request_id": "req-1"})
    assert changed.lease_generation is None
    cancel = _load(RunCancellationRequested, {
        "project_id": ID, "run_id": ID2, "requested_by": "user-1",
        "requested_at": "2026-01-01T00:00:00.000000Z", "reason": "user",
        "request_id": "req-1"})
    assert cancel.requested_at is not None
    # 载荷层只执法枚举封闭；succeeded→queued 的非法性由状态机判定（本处
    # 断言六状态枚举外的值拒绝）
    with pytest.raises(Exception):
        _load(RunStateChanged, {
            "project_id": ID, "run_id": ID2, "from_state": "succeeded",
            "to_state": "restarting", "reason": "x", "lease_generation": None,
            "actor_id": "a", "request_id": "r"})


def test_run_progress_counted_vs_indeterminate() -> None:
    counted = _load(RunProgress, {
        "project_id": ID, "run_id": ID2, "progress_kind": "counted",
        "completed_count": 3, "total_count": 10, "message_code": "WP-PROG",
        "progress_ref": None})
    assert counted.completed_count == 3
    with pytest.raises(Exception):
        _load(RunProgress, {
            "project_id": ID, "run_id": ID2, "progress_kind": "counted",
            "completed_count": None, "total_count": 10, "message_code": "x",
            "progress_ref": None})
    with pytest.raises(Exception):
        _load(RunProgress, {
            "project_id": ID, "run_id": ID2, "progress_kind": "indeterminate",
            "completed_count": 1, "total_count": None, "message_code": "x",
            "progress_ref": None})


def test_run_terminal_result_ref_null_for_export() -> None:
    terminal = _load(RunTerminal, {
        "project_id": ID, "run_id": ID2, "terminal_state": "succeeded",
        "reason": "done", "result_ref": None, "error": None,
        "lease_generation": 2, "request_id": "req-1"})
    assert terminal.result_ref is None
    with pytest.raises(Exception):
        _load(RunTerminal, {
            "project_id": ID, "run_id": ID2, "terminal_state": "running",
            "reason": "x", "result_ref": None, "error": None,
            "lease_generation": None, "request_id": "r"})


def test_result_published_only_three_kinds_and_shard_event() -> None:
    published = _load(ResultPublished, {
        "project_id": ID, "run_id": ID2, "result_id": ID, "result_kind": "calculate",
        "blob_ref": ID2, "content_digest": H, "run_fingerprint": H,
        "shard_manifest_ref": None})
    assert published.result_kind == "calculate"
    with pytest.raises(Exception):
        _load(ResultPublished, {
            "project_id": ID, "run_id": ID2, "result_id": ID, "result_kind": "export",
            "blob_ref": ID2, "content_digest": H, "run_fingerprint": H,
            "shard_manifest_ref": None})
    shard = _load(CandidateEvaluationWritten, {
        "project_id": ID, "run_id": ID2, "result_id": ID, "shard_id": ID2,
        "shard_index": 0, "shard_count": 4, "candidate_range": "[0,100)",
        "content_digest": H, "commit_kind": "partial", "is_final": False})
    assert shard.commit_kind == "partial"


def test_domain_event_names_catalog() -> None:
    assert DOMAIN_EVENT_NAMES == (
        "design_revision_created", "case_version_created", "site_layout_revision_created",
        "run_created", "run_state_changed", "run_cancellation_requested",
        "run_progress", "run_terminal", "result_published",
        "candidate_evaluation_written")
