"""WP1 ai_schema 契约测试：AiSession/AiTurn/AiRunLink/ValidatedToolCall。

覆盖:  ai-contracts §0.2（本域无连续工程数值）、§1.1（AiObjectRef）、§1.2
       （AiSession）、§1.3（AiTurn 状态/时间耦合）、§1.6（AiRunLink）；
       §3.1（ValidatedToolCall 承接面）；AI 域。
"""

from __future__ import annotations

import json

import pytest

from waterprint.contracts.ai_schema import (
    AiObjectRef,
    AiRunLink,
    AiSession,
    AiTurn,
    StructuredError,
    ValidatedToolCall,
)

H = "ab" * 32
IDS = {
    "project": "11111111-1111-4111-8111-111111111111",
    "session": "22222222-2222-4222-8222-222222222222",
    "turn": "33333333-3333-4333-8333-333333333333",
    "run": "44444444-4444-4444-8444-444444444444",
    "approval": "55555555-5555-4555-8555-555555555555",
    "object": "66666666-6666-4666-8666-666666666666",
    "consent": "77777777-7777-4777-8777-777777777777",
}


def _load(model, payload):
    return model.model_validate_json(json.dumps(payload, ensure_ascii=False))


def _object_ref(content_hash=H) -> dict:
    return {"object_kind": "design_revision", "object_id": IDS["object"],
            "content_hash": content_hash}


def _turn(**over) -> dict:
    payload = {
        "schema_version": "1.0.0", "turn_id": IDS["turn"], "session_id": IDS["session"],
        "status": "created", "user_text": "评估该设计",
        "context_snapshot": [_object_ref()], "context_hash": H,
        "provider": "openai-compat", "origin": "https://api.example.com",
        "model": "fixture-model", "consent_receipt_id": IDS["consent"],
        "turn_confirmation_receipt_id": None,
        "created_at": "2026-01-01T00:00:00.000000Z",
        "started_at": None, "ended_at": None, "error": None,
    }
    payload.update(over)
    return payload


def test_object_ref_rejects_unregistered_kind() -> None:
    with pytest.raises(Exception):
        _load(AiObjectRef, _object_ref() | {"object_kind": "database_table"})
    assert _load(AiObjectRef, _object_ref(content_hash=None)).content_hash is None


def test_session_roundtrip_and_bindings_mutable() -> None:
    session = _load(AiSession, {
        "schema_version": "1.0.0", "session_id": IDS["session"],
        "project_id": IDS["project"], "created_at": "2026-01-01T00:00:00.000000Z",
        "bindings": [_object_ref()]})
    session.bindings.append(_load(AiObjectRef, _object_ref()))
    assert len(session.bindings) == 2


def test_turn_created_has_no_times_and_error_requires_failed() -> None:
    with pytest.raises(Exception):
        _load(AiTurn, _turn(status="created", started_at="2026-01-01T00:01:00.000000Z"))
    error = {"code": "provider_upstream_error", "message": "上游错误",
             "details": {}, "request_id": "r1", "retryable": False}
    with pytest.raises(Exception):
        _load(AiTurn, _turn(status="failed", ended_at="2026-01-01T00:05:00.000000Z",
                            error=None))
    with pytest.raises(Exception):
        _load(AiTurn, _turn(status="completed", ended_at="2026-01-01T00:05:00.000000Z",
                            error=error))
    failed = _load(AiTurn, _turn(
        status="failed", started_at="2026-01-01T00:01:00.000000Z",
        ended_at="2026-01-01T00:05:00.000000Z", error=error))
    assert failed.error is not None and isinstance(failed.error, StructuredError)


@pytest.mark.parametrize("status", ["completed", "cancelled", "failed", "interrupted"])
def test_terminal_requires_ended_at(status) -> None:
    with pytest.raises(Exception):
        _load(AiTurn, _turn(status=status, ended_at=None))


def test_turn_status_enum_closed() -> None:
    with pytest.raises(Exception):
        _load(AiTurn, _turn(status="succeeded"))


def test_run_link_frozen_and_field_set() -> None:
    link = _load(AiRunLink, {"link_id": IDS["approval"], "ai_turn_id": IDS["turn"],
                             "run_id": IDS["run"], "approval_id": IDS["approval"]})
    assert link.link_id == link.approval_id  # 夹具巧合，非语义；字段四键全存在
    with pytest.raises(Exception):
        link.run_id = IDS["project"]  # type: ignore[misc]
    with pytest.raises(Exception):
        _load(AiRunLink, {"link_id": IDS["approval"], "ai_turn_id": IDS["turn"],
                          "run_id": IDS["run"]})


def test_validated_tool_call_rejects_bare_float() -> None:
    ok = {"tool_call_id": "call-1", "tool_name": "create_calculate_run",
          "tool_schema_version": "1.0.0",
          "parameters": {"kind": "calculate", "max_conditions": 2}}
    call = _load(ValidatedToolCall, ok)
    assert call.parameters["kind"] == "calculate"
    for bad in ({"x": 1.5}, {"x": [1, 2.5]}, {"x": {"y": 0.1}}):
        with pytest.raises(Exception):
            _load(ValidatedToolCall, ok | {"parameters": bad})


# ── §12.4.2 深冻结（S6-R B1 整改）：parameters 值域递归不可变 ─────────────
def test_validated_tool_call_parameters_deep_frozen() -> None:
    import warnings

    from waterprint.contracts.schema_common import FrozenMapping

    call = _load(ValidatedToolCall, {
        "tool_call_id": "call-2", "tool_name": "create_calculate_run",
        "tool_schema_version": "1.0.0",
        "parameters": {"kind": "calculate", "opts": [1, {"deep": [2]}]}})
    assert isinstance(call.parameters, FrozenMapping)
    assert isinstance(call.parameters["opts"], tuple)
    for mutate in (
        lambda: call.parameters.__setitem__("k", 1),
        lambda: call.parameters["opts"].append(2),
        lambda: call.parameters.__ior__({"k": 1}),
    ):
        with pytest.raises((TypeError, AttributeError)):
            mutate()
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        dumped = call.model_dump(mode="json")
        call.model_dump_json()
    assert dumped["parameters"]["opts"] == [1, {"deep": [2]}]
    assert len(caught) == 0
