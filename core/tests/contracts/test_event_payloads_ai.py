"""WP1 event_payloads_ai 契约测试：AI 十类事件载荷。

覆盖:  events-errors-idempotency §2.5（正典字段）＋ai-contracts §1.4 补充
       约束；EVENT 域（EV-T01 AI 面；TP-O06 字段名冻结）。
"""

from __future__ import annotations

import json

import pytest

from waterprint.contracts.event_payloads_ai import (
    AI_EVENT_NAMES,
    AiApprovalRequested,
    AiApprovalResolved,
    AiRunLinked,
    AiTerminal,
    AiTextDelta,
    AiToolCallDelta,
    AiToolExecuted,
    AiTurnCreated,
    AiTurnStateChanged,
    AiUsage,
)

H = "ab" * 32
ID = "11111111-1111-4111-8111-111111111111"
ID2 = "22222222-2222-4222-8222-222222222222"


def _load(model, payload):
    return model.model_validate_json(json.dumps(payload, ensure_ascii=False))


def _context_version() -> dict:
    return {
        "refs": [{"object_kind": "design_revision", "object_id": ID2, "content_hash": H}],
        "operation_context": {"project_id": ID, "tool_name": "create_calculate_run",
                              "tool_schema_version": "1.0.0"},
        "approval_context_hash": H,
    }


def test_turn_lifecycle_payloads() -> None:
    created = _load(AiTurnCreated, {
        "project_id": ID, "ai_session_id": ID2, "ai_turn_id": ID,
        "provider": "openai-compat", "model": "fixture-model",
        "privacy_snapshot_ref": ID2, "actor_id": "user-1", "request_id": "r"})
    assert created.provider == "openai-compat"
    changed = _load(AiTurnStateChanged, {
        "project_id": ID, "ai_session_id": ID2, "ai_turn_id": ID,
        "from_state": "created", "to_state": "streaming", "reason": "启动流",
        "request_id": "r"})
    assert changed.to_state == "streaming"
    with pytest.raises(Exception):
        _load(AiTurnStateChanged, {
            "project_id": ID, "ai_session_id": ID2, "ai_turn_id": ID,
            "from_state": "created", "to_state": "succeeded", "reason": "x",
            "request_id": "r"})


def test_terminal_payload_states_and_error() -> None:
    error = {"code": "provider_upstream_error", "message": "上游错误",
             "details": {}, "request_id": "r", "retryable": False}
    terminal = _load(AiTerminal, {
        "project_id": ID, "ai_session_id": ID2, "ai_turn_id": ID,
        "terminal_state": "failed", "reason": "分类错误",
        "final_message_ref": None, "usage_ref": None, "error": error})
    assert terminal.terminal_state == "failed"
    with pytest.raises(Exception):
        _load(AiTerminal, {
            "project_id": ID, "ai_session_id": ID2, "ai_turn_id": ID,
            "terminal_state": "created", "reason": "x",
            "final_message_ref": None, "usage_ref": None, "error": None})


def test_delta_payloads_keep_order_semantics() -> None:
    text = _load(AiTextDelta, {
        "project_id": ID, "ai_session_id": ID2, "ai_turn_id": ID,
        "delta_id": "d-1", "delta_index": 0, "text": "你"})
    assert text.delta_index == 0
    tool = _load(AiToolCallDelta, {
        "project_id": ID, "ai_session_id": ID2, "ai_turn_id": ID,
        "tool_call_id": "call-1", "delta_id": "d-2", "delta_index": 1,
        "tool_name": "create_calculate_run", "arguments_delta": "{\"ki"})
    assert tool.arguments_delta == "{\"ki"
    with pytest.raises(Exception):
        _load(AiTextDelta, {
            "project_id": ID, "ai_session_id": ID2, "ai_turn_id": ID,
            "delta_id": "d", "delta_index": -1, "text": "x"})


def test_usage_payload_counts_are_nonneg_ints() -> None:
    usage = _load(AiUsage, {
        "project_id": ID, "ai_session_id": ID2, "ai_turn_id": ID,
        "usage_id": "u-1", "usage": {"input_tokens": 12, "output_tokens": 7},
        "is_final": True})
    assert usage.usage["input_tokens"] == 12
    with pytest.raises(Exception):
        _load(AiUsage, {
            "project_id": ID, "ai_session_id": ID2, "ai_turn_id": ID,
            "usage_id": "u", "usage": {"input_tokens": -1}, "is_final": False})


def test_approval_payloads() -> None:
    requested = _load(AiApprovalRequested, {
        "project_id": ID, "approval_id": ID2, "ai_session_id": ID, "ai_turn_id": ID,
        "tool_call_id": "call-1", "tool_name": "create_calculate_run",
        "tool_schema_version": "1.0.0", "normalized_params_hash": H,
        "context_version": _context_version(), "diff_ref": None,
        "risk": {"level": "low", "reasons": ["x"], "side_effect_summary": "y"},
        "expires_at": "2026-01-01T01:00:00.000000Z", "idempotency_key": "k"})
    # TP-O06：参数摘要字段名冻结为 normalized_params_hash
    assert requested.normalized_params_hash == H
    resolved = _load(AiApprovalResolved, {
        "project_id": ID, "approval_id": ID2, "ai_turn_id": ID,
        "from_state": "pending", "to_state": "approved", "actor_id": "user-1",
        "resolution_reason": "批准", "result_ref": ID, "request_id": "r"})
    assert resolved.to_state == "approved"
    executed = _load(AiToolExecuted, {
        "project_id": ID, "approval_id": ID2, "ai_turn_id": ID,
        "tool_call_id": "call-1", "tool_name": "create_calculate_run",
        "tool_result_ref": ID, "request_id": "r"})
    assert executed.tool_result_ref == ID
    linked = _load(AiRunLinked, {
        "project_id": ID, "ai_run_link_id": ID2, "ai_turn_id": ID,
        "run_id": ID2, "approval_id": ID})
    assert linked.ai_run_link_id == ID2  # 与 aggregate.id 均取 link_id


def test_ai_event_names_catalog() -> None:
    assert len(AI_EVENT_NAMES) == 10
    assert AI_EVENT_NAMES[0] == "ai_turn_created" and AI_EVENT_NAMES[-1] == "ai_run_linked"


# ── §12.4.2 深冻结（S6-R B1 整改）：usage 计费映射不可变 ──────────────────
def test_ai_usage_usage_mapping_frozen() -> None:
    from waterprint.contracts.event_payloads_ai import AiUsage
    from waterprint.contracts.schema_common import FrozenMapping

    usage = AiUsage(project_id=ID, ai_session_id=ID, ai_turn_id=ID2,
                    usage_id="u", usage={"prompt": 5}, is_final=True)
    assert isinstance(usage.usage, FrozenMapping)
    for mutate in (
        lambda: usage.usage.__setitem__("completion", 9),
        lambda: usage.usage.pop("prompt"),
        lambda: usage.usage.__ior__({"completion": 9}),
    ):
        with pytest.raises(TypeError):
            mutate()
    assert usage.model_dump(mode="json")["usage"] == {"prompt": 5}
