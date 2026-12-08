"""WP1 draft_schema 契约测试：本地 Draft、恢复点与 EditCommand。

覆盖:  domain-schemas §10.1～§10.2（D4：本地存储口径）；routing
       §3.1（EditCommand 形状）。
"""

from __future__ import annotations

import json
import uuid

import pytest

from waterprint.contracts.draft_schema import (
    CaseDraftContent,
    DesignDraftContent,
    Draft,
    DraftRecoveryPoint,
    EditCommand,
)

TS = "2026-11-23T08:00:00.000000Z"


def _load(model: object, payload: object) -> object:
    """外部 JSON 装载路径（domain §12.2）：经 JSON 文本装载（数组→tuple 语义）。"""
    return model.model_validate_json(json.dumps(payload, ensure_ascii=False))  # type: ignore[attr-defined]



def _id() -> str:
    return str(uuid.uuid4())


def _digest() -> str:
    return "ab" * 32


def _design_content_payload() -> dict[str, object]:
    return {
        "schema_version": "1.0.0",
        "registry_version": "municipal-structure-1.0",
        "instances": [
            {
                "instance_id": _id(),
                "unit_type": "fine_bar_screen",
                "registry_version": "municipal-structure-1.0",
                "label_zh": "细格栅",
                "parameters": {},
                "installation": {"counts": {"channel": 2}, "dimensions": {}},
            }
        ],
        "edges": [],
        "boundaries": [],
        "process_assumptions": {},
        "method_selections": [],
    }


def _case_content_payload() -> dict[str, object]:
    return {
        "schema_version": "1.0.0",
        "influent_bindings": [
            {
                "boundary_key": "plant_influent",
                "values": {
                    "q_avg_daily": {
                        "value": "129600",
                        "scale": 3,
                        "unit": "m3/d",
                        "dimension": "flow",
                    }
                },
            }
        ],
        "effluent_bindings": [],
        "discharge_standard": {"status": "unknown", "snapshot": None},
        "project_constraints": [],
        "evaluation_metrics": [],
        "optimization_objectives": [],
    }


def _draft_payload(target_type: str = "process_design") -> dict[str, object]:
    content = (
        _design_content_payload() if target_type == "process_design" else _case_content_payload()
    )
    return {
        "schema_version": "1.0.0",
        "draft_id": _id(),
        "project_id": _id(),
        "target_type": target_type,
        "target_id": _id(),
        "base_revision": None,
        "base_version_id": None,
        "base_hash": None,
        "base_version_token": None,
        "working_content": content,
        "edit_sequence": 0,
        "created_at": TS,
        "updated_at": TS,
    }


# ── §10.1 Draft ─────────────────────────────────────────────────────────
def test_draft_roundtrip_design_branch() -> None:
    draft = Draft.model_validate_json(json.dumps(_draft_payload(), ensure_ascii=False))
    assert isinstance(draft.working_content, DesignDraftContent)
    assert Draft.model_validate_json(draft.model_dump_json()) == draft


def test_draft_case_branch_and_mismatch_rejected() -> None:
    draft = Draft.model_validate_json(
        json.dumps(_draft_payload("case"), ensure_ascii=False)
    )
    assert isinstance(draft.working_content, CaseDraftContent)
    payload = _draft_payload("case")
    payload["working_content"] = _design_content_payload()
    with pytest.raises(Exception):
        _load(Draft, payload)


def test_draft_content_has_no_version_identity_fields() -> None:
    content = DesignDraftContent.model_validate_json(
        json.dumps(_design_content_payload())
    )
    keys = set(content.model_dump(mode="json"))
    assert "design_revision_id" not in keys
    assert "revision" not in keys
    assert "created_at" not in keys
    assert "process_hash" not in keys
    assert "boundary_signature" not in keys


def test_draft_baseline_triple_consistency() -> None:
    payload = _draft_payload()
    payload["base_revision"] = 3  # 有 revision 无 version_id
    with pytest.raises(Exception):
        _load(Draft, payload)
    payload = _draft_payload()
    payload["base_revision"] = 3
    payload["base_version_id"] = _id()
    payload["base_hash"] = _digest()
    payload["base_version_token"] = 'W/"v3-opaque"'
    draft = _load(Draft, payload)
    assert draft.base_version_token == 'W/"v3-opaque"'


def test_draft_mutable_with_assignment_validation() -> None:
    draft = Draft.model_validate_json(json.dumps(_draft_payload(), ensure_ascii=False))
    draft.edit_sequence = 1  # 接受编辑命令后递增（Store 行为面）
    with pytest.raises(Exception):  # validate_assignment：负值拒绝
        draft.edit_sequence = -1  # type: ignore[misc]
    with pytest.raises(Exception):
        draft.ghost = 1  # type: ignore[attr-defined]


def test_draft_target_type_closed() -> None:
    payload = _draft_payload()
    payload["target_type"] = "site_layout"
    with pytest.raises(Exception):
        _load(Draft, payload)


# ── §10.2 DraftRecoveryPoint ────────────────────────────────────────────
def test_recovery_point_roundtrip_frozen() -> None:
    payload = {
        "schema_version": "1.0.0",
        "recovery_id": _id(),
        "draft_id": _id(),
        "draft_edit_sequence": 4,
        "base_revision": 3,
        "base_version_id": _id(),
        "base_hash": _digest(),
        "content": _design_content_payload(),
        "created_at": TS,
    }
    recovery = DraftRecoveryPoint.model_validate_json(json.dumps(payload))
    assert DraftRecoveryPoint.model_validate_json(recovery.model_dump_json()) == recovery
    with pytest.raises(Exception):
        recovery.draft_edit_sequence = 5  # type: ignore[misc]
    payload["base_version_id"] = None  # 基线三元组不一致
    with pytest.raises(Exception):
        _load(DraftRecoveryPoint, payload)


# ── routing §3.1 EditCommand ────────────────────────────────────────────
def test_edit_command_shape_and_frozen() -> None:
    command = _load(EditCommand,
        {
            "id": "01JD8Z9QHVP7T5N0F3W8Y2R4KJ",
            "kind": "param.set",
            "payload": {
                "target": "parameters.sludge_age",
                "before": "12000",
                "after": "20000",
            },
            "source": "keyboard",
            "occurred_at": TS,
        }
    )
    assert command.source == "keyboard"
    with pytest.raises(Exception):
        command.kind = "param.set2"  # type: ignore[misc]
    with pytest.raises(Exception):  # source 封闭枚举
        _load(EditCommand,
            {
                "id": "01JD8Z9QHVP7T5N0F3W8Y2R4KJ",
                "kind": "param.set",
                "payload": {},
                "source": "voice",
                "occurred_at": TS,
            }
        )
    with pytest.raises(Exception):  # 额外键拒绝
        _load(EditCommand,
            {
                "id": "01JD8Z9QHVP7T5N0F3W8Y2R4KJ",
                "kind": "param.set",
                "payload": {},
                "source": "api",
                "occurred_at": TS,
                "redo": None,
            }
        )


# ── §12.4.2 深冻结（S6-R B1 整改）：编辑命令 payload 递归不可变 ───────────
def test_edit_command_payload_deep_frozen() -> None:
    import warnings

    from waterprint.contracts.schema_common import FrozenMapping

    command = _load(EditCommand, {
        "id": "e1", "kind": "set_field",
        "payload": {"fields": ["a"], "nested": {"deep": [2]}},
        "source": "api", "occurred_at": TS})
    assert isinstance(command.payload, FrozenMapping)
    assert isinstance(command.payload["fields"], tuple)
    for mutate in (
        lambda: command.payload.__setitem__("k", 1),
        lambda: command.payload["fields"].append("b"),
        lambda: command.payload["nested"].__setitem__("k", 1),
        lambda: command.payload.__ior__({"k": 1}),
    ):
        with pytest.raises((TypeError, AttributeError)):
            mutate()
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        dumped = command.model_dump(mode="json")
        command.model_dump_json()
    assert dumped["payload"] == {"fields": ["a"], "nested": {"deep": [2]}}
    assert len(caught) == 0
