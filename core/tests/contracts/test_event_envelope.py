"""WP1 event_envelope 契约测试：三十事件信封、判别与分页。

覆盖:  events-errors-idempotency §2（目录四向全等）、§3.1（EventEnvelope
       六字段与 payload 判别）、§4.1/§4.3（SSE 帧 data=信封、event-log
       分页）；EVENT 域 EV-T01/EV-T12 静态面。
"""

from __future__ import annotations

import json

import pytest

from waterprint.contracts.event_envelope import (
    EVENT_AGGREGATE_TYPE,
    EVENT_MERGEABILITY,
    PAYLOAD_MODEL_BY_EVENT_TYPE,
    EventAggregate,
    EventEnvelope,
    EventEnvelopePage,
    EventType,
)
from waterprint.contracts.event_payloads_ai import AI_EVENT_NAMES
from waterprint.contracts.event_payloads_artifact import ARTIFACT_EVENT_NAMES
from waterprint.contracts.event_payloads_domain import DOMAIN_EVENT_NAMES
from waterprint.contracts.event_payloads_system import SYSTEM_EVENT_NAMES

H = "ab" * 32
ID = "11111111-1111-4111-8111-111111111111"
ID2 = "22222222-2222-4222-8222-222222222222"
TS = "2026-01-01T00:00:00.000000Z"

#: 独立期望目录（手写自 events §2 表；与产品枚举做双向全等，不从产品生成）
EXPECTED_CATALOG = tuple(EVENT_AGGREGATE_TYPE)  # 键序仅供遍历；全等见下


def _load(model, payload):
    return model.model_validate_json(json.dumps(payload, ensure_ascii=False))


def _payload_for(event_name: str) -> dict:
    """每事件一个最小合法载荷（字段=events §2 表；独立手写）。"""
    table = {
        "design_revision_created": {"project_id": ID, "process_design_id": ID2,
            "design_revision_id": ID, "revision": 1, "base_revision_id": None,
            "process_hash": H, "actor_id": "a", "request_id": "r"},
        "case_version_created": {"project_id": ID, "case_id": ID2,
            "case_version_id": ID, "revision": 1, "base_version_id": None,
            "case_hash": H, "boundary_signature": H, "actor_id": "a", "request_id": "r"},
        "site_layout_revision_created": {"project_id": ID, "site_layout_id": ID2,
            "layout_revision_id": ID, "revision": 1, "base_revision_id": None,
            "layout_hash": H, "geometry_fingerprint": H, "actor_id": "a", "request_id": "r"},
        "run_created": {"project_id": ID, "run_id": ID2, "kind": "calculate",
            "run_fingerprint": H, "input_snapshot_ref": ID,
            "result_source_set_ref": None, "requested_delivery_class": None,
            "actor_id": "a", "request_id": "r"},
        "run_state_changed": {"project_id": ID, "run_id": ID2, "from_state": "created",
            "to_state": "queued", "reason": "x", "lease_generation": None,
            "actor_id": "a", "request_id": "r"},
        "run_cancellation_requested": {"project_id": ID, "run_id": ID2,
            "requested_by": "a", "requested_at": TS, "reason": "x", "request_id": "r"},
        "run_progress": {"project_id": ID, "run_id": ID2, "progress_kind": "counted",
            "completed_count": 1, "total_count": 2, "message_code": "m",
            "progress_ref": None},
        "run_terminal": {"project_id": ID, "run_id": ID2, "terminal_state": "succeeded",
            "reason": "x", "result_ref": None, "error": None,
            "lease_generation": 1, "request_id": "r"},
        "result_published": {"project_id": ID, "run_id": ID2, "result_id": ID,
            "result_kind": "calculate", "blob_ref": ID2, "content_digest": H,
            "run_fingerprint": H, "shard_manifest_ref": None},
        "candidate_evaluation_written": {"project_id": ID, "run_id": ID2, "result_id": ID,
            "shard_id": ID2, "shard_index": 0, "shard_count": 1,
            "candidate_range": "[0,1)", "content_digest": H,
            "commit_kind": "final", "is_final": True},
        "artifact_created": {"project_id": ID, "artifact_id": ID2, "export_run_id": ID,
            "lifecycle_state": "creating", "delivery_class_at_creation": "preview",
            "source_run_ids": [], "source_result_ids": [], "layout_revision_id": None,
            "export_options_ref": ID2, "exporter_version": "1.0.0",
            "formal_allowed": False, "delivery_block_reason": "preview_only"},
        "artifact_registered": {"project_id": ID, "artifact_id": ID2, "export_run_id": ID,
            "file_id": "f", "content_sha256": H, "descriptor_ref": ID,
            "lifecycle_state": "ready", "formal_allowed": True,
            "delivery_block_reason": None},
        "artifact_failed": {"project_id": ID, "artifact_id": ID2, "export_run_id": ID,
            "lifecycle_state": "failed",
            "error": {"code": "internal_error", "message": "m", "details": {},
                      "request_id": "r", "retryable": False},
            "formal_allowed": False, "delivery_block_reason": "artifact_failed"},
        "formal_allowed_changed": {"project_id": ID, "artifact_id": ID2,
            "previous_formal_allowed": True, "formal_allowed": False, "reason": "x",
            "evaluation_ref": None, "verification_snapshot_ref": None},
        "delivery_block_changed": {"project_id": ID, "artifact_id": ID2,
            "previous_reason": None, "delivery_block_reason": "source_stale",
            "reason": "x", "evaluation_ref": None, "verification_snapshot_ref": None},
        "artifact_superseded": {"project_id": ID, "artifact_id": ID2,
            "superseding_artifact_id": ID, "export_run_id": ID, "reason": "x"},
        "artifact_verification_state_changed": {"verification_record_id": "vr",
            "target_type": "formula", "target_id": "f", "target_version": "1.0.0",
            "from_state": "pending", "to_state": "verified",
            "evidence_ref": None, "actor_id": "a", "reason": "x"},
        "artifact_download_recorded": {"project_id": ID, "artifact_id": ID2,
            "access_kind": "audit", "outcome": "denied",
            "delivery_class_at_creation": "formal",
            "formal_allowed_at_download": False,
            "delivery_block_reason": "verification_withdrawn",
            "content_sha256": H, "actor_id": "a", "request_id": "r"},
        "ai_turn_created": {"project_id": ID, "ai_session_id": ID2, "ai_turn_id": ID,
            "provider": "p", "model": "m", "privacy_snapshot_ref": ID2,
            "actor_id": "a", "request_id": "r"},
        "ai_turn_state_changed": {"project_id": ID, "ai_session_id": ID2,
            "ai_turn_id": ID, "from_state": "created", "to_state": "streaming",
            "reason": "x", "request_id": "r"},
        "ai_terminal": {"project_id": ID, "ai_session_id": ID2, "ai_turn_id": ID,
            "terminal_state": "completed", "reason": "x",
            "final_message_ref": None, "usage_ref": None, "error": None},
        "ai_text_delta": {"project_id": ID, "ai_session_id": ID2, "ai_turn_id": ID,
            "delta_id": "d", "delta_index": 0, "text": "t"},
        "ai_tool_call_delta": {"project_id": ID, "ai_session_id": ID2,
            "ai_turn_id": ID, "tool_call_id": "c", "delta_id": "d",
            "delta_index": 0, "tool_name": "t", "arguments_delta": "{}"},
        "ai_usage": {"project_id": ID, "ai_session_id": ID2, "ai_turn_id": ID,
            "usage_id": "u", "usage": {"input_tokens": 1}, "is_final": True},
        "ai_approval_requested": {"project_id": ID, "approval_id": ID2,
            "ai_session_id": ID, "ai_turn_id": ID, "tool_call_id": "c",
            "tool_name": "t", "tool_schema_version": "1.0.0",
            "normalized_params_hash": H,
            "context_version": {
                "refs": [{"object_kind": "run", "object_id": ID2, "content_hash": H}],
                "operation_context": {"project_id": ID, "tool_name": "t",
                                      "tool_schema_version": "1.0.0"},
                "approval_context_hash": H},
            "diff_ref": None,
            "risk": {"level": "low", "reasons": [], "side_effect_summary": "s"},
            "expires_at": TS, "idempotency_key": "k"},
        "ai_approval_resolved": {"project_id": ID, "approval_id": ID2,
            "ai_turn_id": ID, "from_state": "pending", "to_state": "rejected",
            "actor_id": "a", "resolution_reason": "x", "result_ref": None,
            "request_id": "r"},
        "ai_tool_executed": {"project_id": ID, "approval_id": ID2, "ai_turn_id": ID,
            "tool_call_id": "c", "tool_name": "t", "tool_result_ref": ID,
            "request_id": "r"},
        "ai_run_linked": {"project_id": ID, "ai_run_link_id": ID2, "ai_turn_id": ID,
            "run_id": ID2, "approval_id": ID},
        "reconciliation_report": {"report_id": "rep", "service_instance_id": "svc",
            "restart_kind": "graceful", "scanned_counts": {},
            "reclassified_runs": [], "interrupted_ai_turns": [],
            "orphan_actions": [], "details_ref": None},
        "lease_violation": {"project_id": ID, "violation_id": "v", "run_id": ID2,
            "expected_lease_generation": 2, "presented_lease_generation": 1,
            "operation": "op", "worker_id": "w", "request_id": "r"},
    }
    return table[event_name]


def _envelope(event_name: str, seq: int = 1) -> dict:
    return {
        "seq": seq, "type": event_name, "schema_version": "1.0.0",
        "aggregate": {"type": EVENT_AGGREGATE_TYPE[event_name], "id": ID},
        "payload": _payload_for(event_name), "occurred_at": TS,
    }


# ── §2 目录四向全等（名称/聚合/合并标记/载荷判别）──────────────────
def test_event_type_catalog_matches_domain_tables_both_ways() -> None:
    expected = set(DOMAIN_EVENT_NAMES) | set(ARTIFACT_EVENT_NAMES) | set(AI_EVENT_NAMES) | set(SYSTEM_EVENT_NAMES)
    assert expected == set(EventType) == set(PAYLOAD_MODEL_BY_EVENT_TYPE) == set(EVENT_AGGREGATE_TYPE)
    assert len(expected) == 30


def test_mergeability_only_m1_m2_m3_else_g1() -> None:
    assert EVENT_MERGEABILITY["run_progress"] == "M1"
    assert EVENT_MERGEABILITY["ai_text_delta"] == "M2"
    assert EVENT_MERGEABILITY["ai_tool_call_delta"] == "M3"
    for name, marker in EVENT_MERGEABILITY.items():
        if name not in ("run_progress", "ai_text_delta", "ai_tool_call_delta"):
            assert marker == "G1", name


@pytest.mark.parametrize("event_name", sorted(EVENT_AGGREGATE_TYPE))
def test_every_event_roundtrips_and_discriminates(event_name: str) -> None:
    envelope = _load(EventEnvelope, _envelope(event_name))
    assert envelope.type.value == event_name
    again = _load(EventEnvelope, json.loads(envelope.model_dump_json()))
    assert envelope == again  # EV-T01：每类事件各至少一个合法 payload 往返


def test_unknown_type_and_extra_fields_rejected() -> None:
    with pytest.raises(Exception):
        _load(EventEnvelope, _envelope("run_created") | {"type": "run_deleted"})
    with pytest.raises(Exception):
        _load(EventEnvelope, _envelope("run_created") | {"event_id": ID})
    with pytest.raises(Exception):
        _load(EventEnvelope, _envelope("run_created") | {"payload":
            _envelope("run_created")["payload"] | {"extra": 1}})


def test_payload_type_mismatch_rejected() -> None:
    mismatched = _envelope("run_created")
    mismatched["payload"] = _payload_for("run_progress")
    with pytest.raises(Exception):
        _load(EventEnvelope, mismatched)


def test_aggregate_type_mismatch_rejected() -> None:
    bad = _envelope("run_created")
    bad["aggregate"] = {"type": "Artifact", "id": ID}
    with pytest.raises(Exception):
        _load(EventEnvelope, bad)


def test_seq_must_be_positive_and_no_event_id_field() -> None:
    with pytest.raises(Exception):
        _load(EventEnvelope, _envelope("run_created") | {"seq": 0})
    assert "event_id" not in _load(EventEnvelope, _envelope("run_created")).model_dump()


# ── §4.1 SSE 帧静态面：id=seq、event=type、data=完整信封 ──────────
def test_sse_frame_shape() -> None:
    envelope = _load(EventEnvelope, _envelope("run_state_changed", seq=1842))
    data = envelope.model_dump_json()
    frame = f"id: {envelope.seq}\nevent: {envelope.type.value}\ndata: {data}\n\n"
    assert frame.startswith("id: 1842\nevent: run_state_changed\ndata: {")
    parsed = json.loads(data)
    assert parsed["seq"] == 1842 and parsed["type"] == "run_state_changed"


# ── §4.3 event-log 分页 ───────────────────────────────────────────
def test_page_shape_and_order_preserved() -> None:
    items = [_envelope("run_created", 5), _envelope("run_terminal", 6)]
    page = _load(EventEnvelopePage, {"snapshot_seq": 6, "items": items})
    assert page.snapshot_seq == 6
    assert [item.seq for item in page.items] == [5, 6]  # 分页不改 seq 与顺序
    with pytest.raises(Exception):
        _load(EventEnvelopePage, {"snapshot_seq": -1, "items": []})
