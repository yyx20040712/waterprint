"""WP1 provider_adapter 契约测试：五类规范事件、能力三态与 FakeProvider。

覆盖:  ai-contracts §2.1（签名与请求边界）、§2.2（ProviderEvent 五类）、
       §2.4（取消）、§2.5（FakeProvider 同签名同事件）；AI 域（无网络）。
"""

from __future__ import annotations

import asyncio
import json

import pytest

from waterprint.contracts.provider_adapter import (
    CancellationToken,
    CompletedEvent,
    FakeProvider,
    ProviderCapabilities,
    ProviderErrorEvent,
    ProviderMessage,
    ProviderProbeRequest,
    ProviderStreamRequest,
    TextDelta,
    ToolCallDelta,
    UsageEvent,
)

H = "ab" * 32


def _load(model, payload):
    return model.model_validate_json(json.dumps(payload, ensure_ascii=False))


def _request(**over) -> dict:
    payload = {
        "request_id": "11111111-1111-4111-8111-111111111111",
        "context_hash": H, "model": "fixture-model",
        "messages": [{"role": "user", "content": "评估", "name": None, "tool_call_id": None}],
        "tools": [{"name": "create_calculate_run", "description": None,
                   "input_schema": {"type": "object"}}],
        "max_output_tokens": 128,
        "timeout": {"connect_ms": 1000, "read_ms": 1000, "write_ms": 1000,
                    "pool_ms": 1000, "total_budget_ms": 10000},
        "attempt_index": 0,
    }
    payload.update(over)
    return payload


def test_stream_request_requires_messages_and_nonneg_counts() -> None:
    req = _load(ProviderStreamRequest, _request())
    assert req.max_output_tokens == 128
    with pytest.raises(Exception):
        _load(ProviderStreamRequest, _request(messages=[]))
    with pytest.raises(Exception):
        _load(ProviderStreamRequest, _request(attempt_index=-1))
    with pytest.raises(Exception):
        _load(ProviderStreamRequest, _request(max_output_tokens=0))


def test_five_event_kinds_discriminate() -> None:
    text = _load(TextDelta, {"kind": "text_delta", "text": "你"})
    assert text.text == "你"
    shard = _load(ToolCallDelta, {
        "kind": "tool_call_delta", "index": 0, "tool_call_id": "call-1",
        "name_delta": "create_", "arguments_delta": "{\"ki"})
    assert shard.index == 0
    usage = _load(UsageEvent, {"kind": "usage", "usage": {
        "input_tokens": 12, "output_tokens": 7, "total_tokens": 19}})
    assert usage.usage.total_tokens == 19
    done = _load(CompletedEvent, {"kind": "completed", "finish_reason": "stop"})
    assert done.finish_reason == "stop"
    err = _load(ProviderErrorEvent, {
        "kind": "error", "category": "rate_limited", "http_status": 429,
        "provider_code": "RL", "message": "限流", "retry_after_ms": 1000})
    assert err.category == "rate_limited"
    with pytest.raises(Exception):
        _load(ProviderErrorEvent, {"kind": "error", "category": "unknown_category",
                                   "http_status": None, "provider_code": None,
                                   "message": "x", "retry_after_ms": None})
    with pytest.raises(Exception):
        _load(TextDelta, {"kind": "text_delta", "text": "x", "extra": 1})


def test_capabilities_three_states() -> None:
    caps = _load(ProviderCapabilities, {
        "protocol": "openai-chat", "streaming": "supported",
        "tool_call": "unknown", "usage": "supported",
        "server_cancellation_confirmation": "unsupported"})
    assert caps.tool_call == "unknown"
    with pytest.raises(Exception):
        _load(ProviderCapabilities, {
            "protocol": "x", "streaming": "maybe", "tool_call": "unknown",
            "usage": "unknown", "server_cancellation_confirmation": "unknown"})


def _run(coro):
    return asyncio.run(coro)


async def _collect(stream, cancellation):
    return [event async for event in stream]


def test_fake_provider_scripts_events_without_network() -> None:
    events = [
        _load(TextDelta, {"kind": "text_delta", "text": "a"}),
        _load(UsageEvent, {"kind": "usage", "usage": {
            "input_tokens": 1, "output_tokens": 1, "total_tokens": 2}}),
        _load(CompletedEvent, {"kind": "completed", "finish_reason": "stop"}),
    ]
    provider = FakeProvider(events)
    request = _load(ProviderStreamRequest, _request())
    cancellation = CancellationToken()
    got = _run(_collect(provider.stream(request, cancellation=cancellation), cancellation))
    assert got == events
    assert provider.stream_requests == [request]
    assert _run(provider.probe(
        _load(ProviderProbeRequest, {
            "request_id": "11111111-1111-4111-8111-111111111112",
            "model": "fixture-model"}),
        cancellation=cancellation)).reachable is False
    assert _run(provider.capabilities()).streaming == "supported"


def test_fake_provider_stops_after_cancellation() -> None:
    events = [
        _load(TextDelta, {"kind": "text_delta", "text": "a"}),
        _load(TextDelta, {"kind": "text_delta", "text": "b"}),
        _load(CompletedEvent, {"kind": "completed", "finish_reason": "stop"}),
    ]
    provider = FakeProvider(events)
    cancellation = CancellationToken()
    cancellation.cancel()
    got = _run(_collect(
        provider.stream(_load(ProviderStreamRequest, _request()), cancellation=cancellation),
        cancellation))
    assert got == []


def test_fake_provider_matches_protocol_shape() -> None:
    provider = FakeProvider()
    for name in ("stream", "probe", "capabilities"):
        assert callable(getattr(provider, name))


# ── §12.4.2 深冻结（S6-R B1 整改）：input_schema 值域递归不可变 ───────────
def test_provider_tool_decl_input_schema_deep_frozen() -> None:
    import warnings

    from waterprint.contracts.provider_adapter import ProviderToolDecl
    from waterprint.contracts.schema_common import FrozenMapping

    decl = ProviderToolDecl(name="save", description=None,
                            input_schema={"type": "obj", "any": [1, {"k": 2}]})
    assert isinstance(decl.input_schema, FrozenMapping)
    assert isinstance(decl.input_schema["any"], tuple)
    for mutate in (
        lambda: decl.input_schema.__setitem__("k", 1),
        lambda: decl.input_schema["any"].append(2),
        lambda: decl.input_schema.__ior__({"k": 1}),
    ):
        with pytest.raises((TypeError, AttributeError)):
            mutate()
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        dumped = decl.model_dump(mode="json")
        decl.model_dump_json()
    assert dumped["input_schema"] == {"type": "obj", "any": [1, {"k": 2}]}
    assert len(caught) == 0
