"""WP1 run_schema 契约测试：Run、快照、租约、十二槽与 RunCreateRequest。

覆盖:  domain-schemas §8.1/§8.2/§8.3/§8.4（kind 适用性矩阵）/§8.5；
       hashing §6.1（十二槽键集）；evaluation §460（RunCreateRequest）。
"""

from __future__ import annotations

import json
import uuid

import pytest

from waterprint.contracts.error_catalog import ErrorCode
from waterprint.contracts.run_schema import (
    Run,
    RunCreateRequest,
    RunFailure,
    RunFingerprintSlots,
    RunInputSnapshot,
    RunLease,
)

TS = "2026-11-23T08:00:00.000000Z"


def _load(model: object, payload: object) -> object:
    """外部 JSON 装载路径（domain §12.2）：经 JSON 文本装载（数组→tuple 语义）。"""
    return model.model_validate_json(json.dumps(payload, ensure_ascii=False))  # type: ignore[attr-defined]



def _id() -> str:
    return str(uuid.uuid4())


def _digest() -> str:
    return "ab" * 32


def _snapshot_payload(kind: str = "calculate") -> dict[str, object]:
    return {
        "schema_version": "1.0.0",
        "design_revision": {
            "design_revision_id": _id(),
            "design_id": _id(),
            "revision": 1,
            "process_hash": _digest(),
        }
        if kind != "spatial"
        else None,
        "design_space": (
            {
                "design_space_id": _id(),
                "revision": 1,
                "design_space_hash": _digest(),
            }
            if kind == "explore"
            else None
        ),
        "case_version": {
            "case_version_id": _id(),
            "case_id": _id(),
            "revision": 1,
            "case_hash": _digest(),
        }
        if kind != "spatial"
        else None,
        "condition_plan": (
            {
                "schema_version": "1.0.0",
                "conditions": [
                    {"condition_key": "design", "entry_type": "base", "flow_case": "design"},
                    {"condition_key": "avg", "entry_type": "base", "flow_case": "avg"},
                ],
            }
            if kind in ("calculate", "explore")
            else None
        ),
        "site_layout": (
            {"layout_id": _id(), "revision": 1, "layout_hash": _digest()}
            if kind == "spatial"
            else None
        ),
        "dependencies": [
            {
                "dependency_type": "engine",
                "key": "engine.core",
                "version": "1.0.0",
                "content_digest": _digest(),
            }
        ],
        "kind_options_ref": {"content_digest": _digest(), "schema_version": "1.0.0"},
    }


def _slots_payload(kind: str = "calculate") -> dict[str, object]:
    required = {
        "calculate": {"process_hash", "case_hash", "condition_hash"},
        "explore": {
            "process_hash", "design_space_hash", "case_hash", "condition_hash",
            "comparison_semantics_hash",
        },
        "spatial": {"layout_hash", "result_source_set_hash"},
        "export": {"result_source_set_hash", "verification_snapshot_hash"},
    }[kind]
    keys = [
        "process_hash", "design_space_hash", "case_hash", "layout_hash",
        "condition_hash", "result_source_set_hash", "comparison_semantics_hash",
        "verification_snapshot_hash",
    ]
    values = {key: (_digest() if key in required else None) for key in keys}
    return {
        "schema_version": "run_fingerprint_preimage/v1",
        "kind": kind,
        **values,
        "evaluation_hash": _digest(),
        "view_hash": None,
    }


def _source_set_payload(kind: str = "spatial") -> dict[str, object]:
    source = {
        "role": "calculate" if kind == "spatial" else "spatial",
        "run_id": _id(),
        "result_id": _id(),
        "run_fingerprint": _digest(),
        "result_content_digest": _digest(),
    }
    layout_ref = (
        {"layout_id": _id(), "revision": 1, "layout_hash": _digest()}
        if kind == "spatial"
        else None
    )
    spatial_options = None
    if kind == "spatial":
        spatial_options = {
            "schema_version": "1.0.0",
            "kind": "spatial",
            "layout_ref": {
                "layout_id": layout_ref["layout_id"],
                "revision": 1,
                "layout_hash": layout_ref["layout_hash"],
            },
            "projection_rule_set": {
                "spec_key": "projection.municipal",
                "version": "1.0.0",
                "spec_hash": _digest(),
            },
            "checks": ["geometry_projection"],
        }
    export_options = None
    if kind == "export":
        export_options = {
            "schema_version": "1.0.0",
            "kind": "export",
            "exporter": {
                "dependency_type": "exporter",
                "key": "exporter.ifc4",
                "version": "1.0.0",
                "content_digest": _digest(),
            },
            "option_set": {
                "format": "ifc4",
                "delivery_class_at_creation": "preview",
                "renderer": None,
                "template_ref": None,
            },
            "verification_policy_ref": {
                "content_digest": _digest(),
                "schema_version": "1.0.0",
            },
        }
    return {
        "schema_version": "result_source_set_preimage/v1",
        "kind": kind,
        "project_id": _id(),
        "sources": [source],
        "layout_ref": layout_ref,
        "layout_hash": layout_ref["layout_hash"] if layout_ref else None,
        "condition_plan_ref": None,
        "spatial_options": spatial_options,
        "export_options": export_options,
        "verification_policy": {"content_digest": _digest(), "schema_version": "1.0.0"},
        "verification_snapshot_hash": _digest() if kind == "export" else None,
    }


def _run_payload(kind: str = "calculate") -> dict[str, object]:
    return {
        "schema_version": "1.0.0",
        "run_id": _id(),
        "project_id": _id(),
        "kind": kind,
        "mode": "search" if kind == "explore" else None,
        "status": "created",
        "input_snapshot": _snapshot_payload(kind),
        "result_source_set": _source_set_payload(kind) if kind in ("spatial", "export") else None,
        "fingerprint_slots": _slots_payload(kind),
        "run_fingerprint": _digest(),
        "idempotency_key": "req-20261123-0001",
        "lease": None,
        "result_id": None,
        "created_at": TS,
        "queued_at": None,
        "started_at": None,
        "finished_at": None,
        "error": None,
        "cancel_requested_at": None,
        "cancel_requested_by": None,
        "cancel_reason": None,
    }


# ── §8.2 RunInputSnapshot ───────────────────────────────────────────────
def test_snapshot_roundtrip_and_strictness() -> None:
    snapshot = RunInputSnapshot.model_validate_json(json.dumps(_snapshot_payload()))
    assert RunInputSnapshot.model_validate_json(snapshot.model_dump_json()) == snapshot
    with pytest.raises(Exception):  # extra=forbid
        _load(RunInputSnapshot, {**_snapshot_payload(), "ghost": 1})
    with pytest.raises(Exception):  # 可空不等于可省略
        payload = _snapshot_payload()
        payload.pop("dependencies")
        _load(RunInputSnapshot, payload)


# ── §8.3 RunLease ───────────────────────────────────────────────────────
def test_lease_expiry_after_acquisition() -> None:
    lease = RunLease(
        lease_id=_id(),
        lease_generation=1,
        worker_id="worker-1",
        acquired_at=TS,
        expires_at="2026-11-23T08:05:00.000000Z",
    )
    assert lease.lease_generation == 1
    with pytest.raises(Exception):
        _load(RunLease,
            {
                "lease_id": _id(),
                "lease_generation": 0,
                "worker_id": "worker-1",
                "acquired_at": TS,
                "expires_at": "2026-11-23T07:59:00.000000Z",
            }
        )


# ── §8.4 十二槽与 kind 矩阵 ─────────────────────────────────────────────
def test_slots_twelve_keys_and_view_hash_null_only() -> None:
    slots = RunFingerprintSlots.model_validate_json(json.dumps(_slots_payload("calculate")))
    assert set(slots.model_dump(mode="json")) == {
        "schema_version", "kind", "process_hash", "design_space_hash", "case_hash",
        "layout_hash", "condition_hash", "evaluation_hash", "result_source_set_hash",
        "comparison_semantics_hash", "verification_snapshot_hash", "view_hash",
    }
    assert slots.view_hash is None
    payload = _slots_payload("calculate")
    payload["view_hash"] = _digest()  # type: ignore[assignment]
    with pytest.raises(Exception):
        _load(RunFingerprintSlots, payload)


@pytest.mark.parametrize("kind", ["calculate", "explore", "spatial", "export"])
def test_slots_kind_matrix_null_violations(kind: str) -> None:
    RunFingerprintSlots.model_validate_json(json.dumps(_slots_payload(kind)))
    payload = _slots_payload(kind)
    payload["layout_hash"] = _digest()
    if kind in ("calculate", "explore"):
        with pytest.raises(Exception):  # 不适用槽非 null 拒绝
            _load(RunFingerprintSlots, payload)
    elif kind == "spatial":
        _load(RunFingerprintSlots, payload)  # spatial 本就必需，允许重赋


@pytest.mark.parametrize("kind", ["calculate", "explore", "spatial", "export"])
def test_slots_kind_matrix_required_missing(kind: str) -> None:
    payload = _slots_payload(kind)
    payload["evaluation_hash"] = None  # type: ignore[assignment]
    with pytest.raises(Exception):
        _load(RunFingerprintSlots, payload)


def test_slots_explore_requires_design_space_hash() -> None:
    payload = _slots_payload("explore")
    payload["design_space_hash"] = None
    with pytest.raises(Exception):
        _load(RunFingerprintSlots, payload)


def test_slots_export_requires_verification_snapshot() -> None:
    payload = _slots_payload("export")
    payload["verification_snapshot_hash"] = None
    with pytest.raises(Exception):
        _load(RunFingerprintSlots, payload)


# ── §8.5 RunFailure ─────────────────────────────────────────────────────
def test_run_failure_is_envelope_plus_occurred_at() -> None:
    failure = _load(RunFailure,
        {
            "code": "run_execution_error",
            "message": "worker 执行失败",
            "details": {"stage": "assembly"},
            "request_id": "req-1",
            "retryable": True,
            "occurred_at": TS,
        }
    )
    assert failure.code == ErrorCode.RUN_EXECUTION_ERROR
    assert set(failure.model_dump(mode="json")) == {
        "code", "message", "details", "request_id", "retryable", "occurred_at",
    }
    assert "engineering_status" not in failure.model_dump(mode="json")
    with pytest.raises(Exception):  # extra=forbid
        _load(RunFailure,
            {**json.loads(failure.model_dump_json()), "engineering_status": "unknown"}
        )


# ── §8.1 Run ────────────────────────────────────────────────────────────
@pytest.mark.parametrize("kind", ["calculate", "explore", "spatial", "export"])
def test_run_roundtrip_all_kinds(kind: str) -> None:
    run = Run.model_validate_json(json.dumps(_run_payload(kind), ensure_ascii=False))
    assert Run.model_validate_json(run.model_dump_json()) == run


def test_run_calculate_consistency_rules() -> None:
    payload = _run_payload("calculate")
    payload["input_snapshot"]["condition_plan"] = None  # type: ignore[index]
    with pytest.raises(Exception):
        _load(Run, payload)
    payload = _run_payload("calculate")
    payload["result_source_set"] = _source_set_payload("spatial")  # type: ignore[assignment]
    with pytest.raises(Exception):
        _load(Run, payload)
    payload = _run_payload("calculate")
    payload["mode"] = "scan"  # type: ignore[assignment]
    with pytest.raises(Exception):
        _load(Run, payload)


def test_run_explore_requires_design_space_and_mode() -> None:
    payload = _run_payload("explore")
    payload["input_snapshot"]["design_space"] = None  # type: ignore[index]
    with pytest.raises(Exception):
        _load(Run, payload)
    payload = _run_payload("explore")
    payload["mode"] = None  # type: ignore[assignment]
    with pytest.raises(Exception):
        _load(Run, payload)


def test_run_spatial_requires_source_set_and_layout() -> None:
    payload = _run_payload("spatial")
    payload["result_source_set"] = None  # type: ignore[assignment]
    with pytest.raises(Exception):
        _load(Run, payload)
    payload = _run_payload("spatial")
    payload["input_snapshot"]["site_layout"] = None  # type: ignore[index]
    with pytest.raises(Exception):
        _load(Run, payload)
    payload = _run_payload("spatial")
    payload["fingerprint_slots"] = _slots_payload("export")  # type: ignore[assignment]
    with pytest.raises(Exception):  # 槽位 kind 与 Run.kind 必须一致
        _load(Run, payload)


def test_run_mutable_control_fields_frozen_subobjects() -> None:
    run = Run.model_validate_json(json.dumps(_run_payload("calculate"), ensure_ascii=False))
    run.status = "queued"  # 控制字段可变（状态机服务更新）
    with pytest.raises(Exception):  # 冻结子对象不可变
        run.input_snapshot.dependencies = ()  # type: ignore[misc]
    with pytest.raises(Exception):  # validate_assignment 拒绝非法状态
        run.status = "paused"  # type: ignore[assignment]


# ── RunCreateRequest（evaluation §460/api #17 推导面）────────────────────
def test_run_create_request_branch_rules() -> None:
    request = RunCreateRequest.model_validate_json(
        json.dumps(
            {
                "schema_version": "1.0.0",
                "kind": "calculate",
                "input_snapshot": _snapshot_payload("calculate"),
                "result_source_set": None,
            }
        )
    )
    assert request.kind == "calculate" and request.result_source_set is None
    with pytest.raises(Exception):  # calculate 拒绝携带来源集
        _load(RunCreateRequest,
            {
                "schema_version": "1.0.0",
                "kind": "calculate",
                "input_snapshot": _snapshot_payload("calculate"),
                "result_source_set": _source_set_payload("spatial"),
            }
        )
    with pytest.raises(Exception):  # export 必须携带来源集
        _load(RunCreateRequest,
            {
                "schema_version": "1.0.0",
                "kind": "export",
                "input_snapshot": _snapshot_payload("export"),
                "result_source_set": None,
            }
        )
    spatial = _load(RunCreateRequest,
        {
            "schema_version": "1.0.0",
            "kind": "spatial",
            "input_snapshot": _snapshot_payload("spatial"),
            "result_source_set": _source_set_payload("spatial"),
        }
    )
    assert spatial.result_source_set is not None
