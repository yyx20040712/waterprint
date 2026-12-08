"""WP1 ai_approval 契约测试：审批票据、基线版本与执行回执。

覆盖:  ai-contracts §1.5（ApprovalRequest/ApprovalContextVersion/diff/risk/
       持久执行回执）、§4.1～§4.2（回执互斥/上下文一致性）；AI/CMD 域。
"""

from __future__ import annotations

import json

import pytest

from waterprint.contracts.ai_approval import (
    ApprovalContextVersion,
    ApprovalDiff,
    ApprovalRequest,
    ApprovalRisk,
    DiffOperation,
)

H = "ab" * 32
IDS = {
    "project": "11111111-1111-4111-8111-111111111111",
    "approval": "22222222-2222-4222-8222-222222222222",
    "session": "33333333-3333-4333-8333-333333333333",
    "turn": "44444444-4444-4444-8444-444444444444",
    "object": "55555555-5555-4555-8555-555555555555",
}


def _load(model, payload):
    return model.model_validate_json(json.dumps(payload, ensure_ascii=False))


def _ref(object_kind="design_revision", object_id=IDS["object"]) -> dict:
    return {"object_kind": object_kind, "object_id": object_id, "content_hash": H}


def _context() -> dict:
    return {
        "refs": [_ref()],
        "operation_context": {"project_id": IDS["project"],
                              "tool_name": "create_calculate_run",
                              "tool_schema_version": "1.0.0"},
        "approval_context_hash": H,
    }


def _request(**over) -> dict:
    payload = {
        "schema_version": "1.0.0", "approval_id": IDS["approval"],
        "session_id": IDS["session"], "turn_id": IDS["turn"],
        "tool_call_id": "call-1", "tool_name": "create_calculate_run",
        "tool_schema_version": "1.0.0", "normalized_params_hash": H,
        "context_version": _context(),
        "diff": None,
        "parameter_summary": {"kind": "calculate"},
        "risk": {"level": "low", "reasons": ["只读 Run 创建"], "side_effect_summary": "创建 Run"},
        "created_at": "2026-01-01T00:00:00.000000Z",
        "expires_at": "2026-01-01T01:00:00.000000Z",
        "status": "pending", "idempotency_key": "k-1",
        "resolved_at": None, "executed_at": None,
        "execution_result": None, "execution_error": None,
    }
    payload.update(over)
    return payload


def test_context_version_requires_content_hash_and_unique_refs() -> None:
    ctx = _load(ApprovalContextVersion, _context())
    assert ctx.approval_context_hash == H
    with pytest.raises(Exception):
        _load(ApprovalContextVersion, _context() | {"refs": [_ref(content_hash=None)]})
    with pytest.raises(Exception):
        _load(ApprovalContextVersion, _context() | {"refs": [_ref(), _ref()]})
    with pytest.raises(Exception):
        _load(ApprovalContextVersion, _context() | {"refs": []})
    # operation_context 固定三键（extra=forbid）
    with pytest.raises(Exception):
        _load(ApprovalContextVersion, _context() | {
            "operation_context": _context()["operation_context"] | {"extra": 1}})


def test_request_roundtrip_and_expiry_order() -> None:
    req = _load(ApprovalRequest, _request())
    again = _load(ApprovalRequest, json.loads(req.model_dump_json()))
    assert req == again
    with pytest.raises(Exception):
        _load(ApprovalRequest, _request(expires_at="2025-12-31T23:59:59.000000Z"))


def test_receipt_mutex_and_pending_nulls() -> None:
    result = {"run_id": IDS["turn"]}
    error = {"code": "run_execution_error", "message": "业务失败",
             "details": {}, "request_id": "r1", "retryable": False}
    with pytest.raises(Exception):
        _load(ApprovalRequest, _request(
            status="approved", resolved_at="2026-01-01T00:10:00.000000Z",
            executed_at="2026-01-01T00:10:00.000000Z",
            execution_result=result, execution_error=error))
    with pytest.raises(Exception):
        _load(ApprovalRequest, _request(
            status="approved", resolved_at="2026-01-01T00:10:00.000000Z",
            executed_at=None, execution_result=result))
    ok = _load(ApprovalRequest, _request(
        status="approved", resolved_at="2026-01-01T00:10:00.000000Z",
        executed_at="2026-01-01T00:10:00.000000Z", execution_result=result))
    assert ok.execution_result is not None and ok.execution_error is None
    with pytest.raises(Exception):
        _load(ApprovalRequest, _request(resolved_at="2026-01-01T00:10:00.000000Z"))
    with pytest.raises(Exception):
        _load(ApprovalRequest, _request(executed_at="2026-01-01T00:10:00.000000Z"))


def test_tool_identity_must_match_context() -> None:
    with pytest.raises(Exception):
        _load(ApprovalRequest, _request(tool_name="other_tool"))
    with pytest.raises(Exception):
        _load(ApprovalRequest, _request(tool_schema_version="2.0.0"))


def test_diff_shapes() -> None:
    diff = _load(ApprovalDiff, {
        "format_version": "1.0.0",
        "operations": [{"op": "update", "target_kind": "process_design",
                        "target_id": IDS["object"], "field_path": "/label",
                        "before": "a", "after": "b"}]})
    assert diff.operations[0].op == "update"
    with pytest.raises(Exception):
        _load(DiffOperation, {"op": "rename", "target_kind": "x",
                              "target_id": "y", "field_path": None,
                              "before": None, "after": None})
    with pytest.raises(Exception):
        _load(ApprovalRisk, {"level": "extreme", "reasons": [], "side_effect_summary": "x"})


# ── §12.4.2 深冻结（S6-R B1 整改）：diff before/after 递归不可变 ──────────
def test_diff_operation_json_values_deep_frozen() -> None:
    import warnings

    from waterprint.contracts.schema_common import FrozenMapping

    operation = _load(DiffOperation, {"op": "update", "target_kind": "x",
                                      "target_id": "y", "field_path": "/a",
                                      "before": [1, {"k": [2]}], "after": None})
    assert isinstance(operation.before, tuple)  # list→tuple 存储
    assert isinstance(operation.before[1], FrozenMapping)
    with pytest.raises((TypeError, AttributeError)):
        operation.before.append(3)  # type: ignore[union-attr]
    with pytest.raises(TypeError):
        operation.before[1].__setitem__("k2", 1)
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        dumped = operation.model_dump(mode="json")
        raw = operation.model_dump_json()
    assert dumped["before"] == [1, {"k": [2]}]  # dump 复原普通 list/dict
    assert len(caught) == 0  # 零新增序列化警告
    assert DiffOperation.model_validate_json(raw).before == operation.before
