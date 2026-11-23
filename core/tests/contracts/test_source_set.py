"""WP1 source_set 契约测试：显式来源集、三色防环与错误族。

覆盖:  hashing §8.1（字段表/交叉校验）、§8.3（校验时点、错误与防环
       伪代码）、§12.1（正典签名）；domain §8.1 末（role 登记）；
       SOURCE 域 S01～S06 的 Schema 面。
"""

from __future__ import annotations

import json
import uuid

import pytest

from waterprint.contracts.run_options import ExportOptions
from waterprint.contracts.schema_common import ConditionPlanRef, SiteLayoutRef
from waterprint.contracts.source_set import (
    ResultRef,
    ResultSourceSet,
    SourceResultRef,
    SourceSetValidationError,
    validate_result_source_set,
)


def _load(model: object, payload: object) -> object:
    """外部 JSON 装载路径（domain §12.2）：经 JSON 文本装载（数组→tuple 语义）。"""
    return model.model_validate_json(json.dumps(payload, ensure_ascii=False))  # type: ignore[attr-defined]



def _id() -> str:
    return str(uuid.uuid4())


def _digest() -> str:
    return "ab" * 32


def _source(role: str = "calculate") -> dict[str, object]:
    return {
        "role": role,
        "run_id": _id(),
        "result_id": _id(),
        "run_fingerprint": _digest(),
        "result_content_digest": _digest(),
    }


def _spatial_options_payload(layout: dict[str, object] | None = None) -> dict[str, object]:
    ref = layout or {"layout_id": _id(), "revision": 1, "layout_hash": _digest()}
    return {
        "schema_version": "1.0.0",
        "kind": "spatial",
        "layout_ref": ref,
        "projection_rule_set": {
            "spec_key": "projection.municipal",
            "version": "1.0.0",
            "spec_hash": _digest(),
        },
        "checks": ["geometry_projection"],
    }


def _set_payload(kind: str = "spatial") -> dict[str, object]:
    layout_ref = (
        {"layout_id": _id(), "revision": 1, "layout_hash": _digest()}
        if kind == "spatial"
        else None
    )
    return {
        "schema_version": "result_source_set_preimage/v1",
        "kind": kind,
        "project_id": _id(),
        "sources": [_source("calculate") if kind == "spatial" else _source("spatial")],
        "layout_ref": layout_ref,
        "layout_hash": layout_ref["layout_hash"] if layout_ref else None,
        "condition_plan_ref": (
            {"owner_run_id": _id(), "condition_hash": _digest()}
            if kind == "spatial"
            else None
        ),
        "spatial_options": (
            _spatial_options_payload(
                {"layout_id": layout_ref["layout_id"], "revision": 1,
                 "layout_hash": layout_ref["layout_hash"]}
                if layout_ref
                else None
            )
            if kind == "spatial"
            else None
        ),
        "export_options": None,
        "verification_policy": {"content_digest": _digest(), "schema_version": "1.0.0"},
        "verification_snapshot_hash": None,
    }


def _export_options_payload() -> dict[str, object]:
    return {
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
        "verification_policy_ref": {"content_digest": _digest(), "schema_version": "1.0.0"},
    }


class _FakeRepository:
    """内存 fake（implementation-plan §6.1）：edges 可注入环。"""

    def __init__(
        self,
        records: dict[tuple[str, str], object],
        edges: dict[str, list[str]] | None = None,
    ) -> None:
        self._records = records
        self._edges = edges or {}

    def all_run_source_edges(self) -> dict[str, list[str]]:
        return self._edges

    def get_explicit_result(self, run_id: str, result_id: str):
        return self._records.get((run_id, result_id))


class _Record:
    def __init__(
        self,
        *,
        project_id: str,
        run_succeeded: bool = True,
        result_immutable: bool = True,
        run_fingerprint: str | None = None,
        result_content_digest: str | None = None,
    ) -> None:
        self.project_id = project_id
        self.result_run_id = "set-later"
        self.run_succeeded = run_succeeded
        self.result_immutable = result_immutable
        self.run_fingerprint = run_fingerprint
        self.result_content_digest = result_content_digest


# ── §8.1 字段面与交叉校验 ────────────────────────────────────────────────
def test_result_ref_and_source_ref_keys() -> None:
    plain = _load(ResultRef, {k: v for k, v in _source().items() if k != "role"})
    assert set(plain.model_dump(mode="json")) == {
        "run_id", "result_id", "run_fingerprint", "result_content_digest",
    }
    source = _load(SourceResultRef, _source())
    assert set(source.model_dump(mode="json")) == {
        "role", "run_id", "result_id", "run_fingerprint", "result_content_digest",
    }


def test_role_closed_enum() -> None:
    with pytest.raises(Exception):
        _load(SourceResultRef, _source("export"))  # 未登记 role 拒绝


def test_spatial_set_requires_calculate_role_and_layout_coupling() -> None:
    payload = _set_payload("spatial")
    payload["spatial_options"] = None
    with pytest.raises(Exception):  # spatial ⇒ spatial_options 必填（哈希 §8.1）
        _load(ResultSourceSet, payload)
    bad_role = _set_payload("spatial")
    bad_role["sources"] = [_source("spatial")]
    with pytest.raises(Exception):
        _load(ResultSourceSet, bad_role)
    mismatch = _set_payload("spatial")
    mismatch["layout_hash"] = "cd" * 32
    with pytest.raises(Exception):
        _load(ResultSourceSet, mismatch)
    dangling = _set_payload("spatial")
    dangling["layout_ref"] = None
    dangling["layout_hash"] = _digest()
    with pytest.raises(Exception):
        _load(ResultSourceSet, dangling)


def test_export_set_requires_spatial_role_and_snapshot() -> None:
    payload = _set_payload("export")
    with pytest.raises(Exception):  # export ⇒ export_options 必填
        _load(ResultSourceSet, payload)
    payload["export_options"] = _export_options_payload()
    with pytest.raises(Exception):  # export ⇒ verification_snapshot_hash 必填
        _load(ResultSourceSet, payload)
    payload["verification_snapshot_hash"] = _digest()
    value = _load(ResultSourceSet, payload)
    assert isinstance(value.export_options, ExportOptions)
    assert value.verification_policy == value.export_options.verification_policy_ref
    cross_role = _set_payload("export")
    cross_role["export_options"] = _export_options_payload()
    cross_role["verification_snapshot_hash"] = _digest()
    cross_role["sources"] = [_source("calculate")]
    with pytest.raises(Exception):
        _load(ResultSourceSet, cross_role)


def test_duplicate_role_rejected() -> None:
    payload = _set_payload("spatial")
    payload["sources"] = [_source("calculate"), _source("calculate")]
    with pytest.raises(Exception):
        _load(ResultSourceSet, payload)


def test_extra_keys_rejected_no_latest_selector() -> None:
    payload = _set_payload("spatial")
    payload["latest"] = True  # type: ignore[typeddict-unknown-key]
    with pytest.raises(Exception):
        _load(ResultSourceSet, payload)


# ── §8.3 validate_result_source_set ─────────────────────────────────────
def _repo_for(value: ResultSourceSet, **overrides: object) -> _FakeRepository:
    source = value.sources[0]
    fields: dict[str, object] = {
        "project_id": value.project_id,
        "run_fingerprint": source.run_fingerprint,
        "result_content_digest": source.result_content_digest,
    }
    fields.update(overrides)
    record = _Record(**fields)  # type: ignore[arg-type]
    record.result_run_id = source.run_id
    return _FakeRepository({(source.run_id, source.result_id): record})


def _spatial_set() -> ResultSourceSet:
    return _load(ResultSourceSet, _set_payload("spatial"))


def test_validate_ok_returns_preimage_object() -> None:
    value = _spatial_set()
    preimage = validate_result_source_set("run-candidate", value, _repo_for(value))
    assert preimage["kind"] == "spatial"
    assert preimage["layout_hash"] == value.layout_hash
    source = value.sources[0]
    assert preimage["sources"] == [  # 只投影 role/指纹/摘要，不含 ID
        {
            "role": "calculate",
            "run_fingerprint": source.run_fingerprint,
            "result_content_digest": source.result_content_digest,
        }
    ]
    assert preimage["condition_hash"] == value.condition_plan_ref.condition_hash


def test_validate_rejects_self_reference() -> None:
    payload = _set_payload("spatial")
    bad = _load(ResultSourceSet, payload)
    with pytest.raises(SourceSetValidationError) as excinfo:
        validate_result_source_set(bad.sources[0].run_id, bad, _repo_for(bad))
    assert excinfo.value.code == "source_self_reference"


def test_validate_rejects_missing_record_and_project_mismatch() -> None:
    value = _spatial_set()
    with pytest.raises(SourceSetValidationError) as excinfo:
        validate_result_source_set("run-x", value, _FakeRepository({}))
    assert excinfo.value.code == "source_result_run_mismatch"
    other_project = _repo_for(value, project_id=str(_id()))
    with pytest.raises(SourceSetValidationError) as excinfo:
        validate_result_source_set("run-x", value, other_project)
    assert excinfo.value.code == "source_project_mismatch"


def test_validate_rejects_fingerprint_and_digest_mismatch() -> None:
    value = _spatial_set()
    bad_fp = _repo_for(value, run_fingerprint="cd" * 32)
    with pytest.raises(SourceSetValidationError) as excinfo:
        validate_result_source_set("run-x", value, bad_fp)
    assert excinfo.value.code == "source_fingerprint_mismatch"
    bad_digest = _repo_for(value, result_content_digest="cd" * 32)
    with pytest.raises(SourceSetValidationError) as excinfo:
        validate_result_source_set("run-x", value, bad_digest)
    assert excinfo.value.code == "source_content_digest_mismatch"


def test_validate_rejects_unsucceeded_or_mutable_source() -> None:
    value = _spatial_set()
    not_done = _repo_for(value, run_succeeded=False)
    with pytest.raises(SourceSetValidationError) as excinfo:
        validate_result_source_set("run-x", value, not_done)
    assert excinfo.value.code == "source_result_run_mismatch"
    mutable = _repo_for(value, result_immutable=False)
    with pytest.raises(SourceSetValidationError):
        validate_result_source_set("run-x", value, mutable)


def test_validate_detects_cycle_through_existing_edges() -> None:
    value = _spatial_set()
    source_run = value.sources[0].run_id
    record = _Record(
        project_id=value.project_id,
        run_fingerprint=value.sources[0].run_fingerprint,
        result_content_digest=value.sources[0].result_content_digest,
    )
    record.result_run_id = source_run
    repo = _FakeRepository(
        {(source_run, value.sources[0].result_id): record},
        edges={source_run: [source_run]},  # 已有图自成环：visit 深入后命中 visiting
    )
    with pytest.raises(SourceSetValidationError) as excinfo:
        validate_result_source_set("run-candidate", value, repo)
    assert excinfo.value.code == "source_cycle"


def test_validate_detects_cycle_back_to_candidate() -> None:
    value = _spatial_set()
    source_run = value.sources[0].run_id
    record = _Record(
        project_id=value.project_id,
        run_fingerprint=value.sources[0].run_fingerprint,
        result_content_digest=value.sources[0].result_content_digest,
    )
    record.result_run_id = source_run
    repo = _FakeRepository(
        {(source_run, value.sources[0].result_id): record},
        edges={source_run: ["run-candidate"]},  # 父图指回候选 Run
    )
    with pytest.raises(SourceSetValidationError) as excinfo:
        validate_result_source_set("run-candidate", value, repo)
    assert excinfo.value.code == "source_cycle"


def test_validate_ok_on_diamond_graph() -> None:
    value = _spatial_set()
    source_run = value.sources[0].run_id
    record = _Record(
        project_id=value.project_id,
        run_fingerprint=value.sources[0].run_fingerprint,
        result_content_digest=value.sources[0].result_content_digest,
    )
    record.result_run_id = source_run
    repo = _FakeRepository(
        {(source_run, value.sources[0].result_id): record},
        edges={source_run: ["run-a", "run-b"], "run-a": ["run-c"], "run-b": ["run-c"]},
    )
    preimage = validate_result_source_set("run-candidate", value, repo)
    assert isinstance(preimage, dict)
