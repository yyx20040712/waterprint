"""WP1 case_schema 契约测试：Case、CaseVersion 与排放标准快照。

覆盖:  domain-schemas §3.3（Case）、§5.1～§5.3（边界值绑定/排放标准
       与限值快照/项目约束与评价意图）、§12.4 frozen。
"""

from __future__ import annotations

import json
import uuid

import pytest

from waterprint.contracts.case_schema import (
    AdjudicationRecord,
    BoundaryValueBinding,
    Case,
    CaseVersion,
    DischargeStandardBinding,
    EffluentStandardSnapshot,
    EvaluationMetric,
    OptimizationObjective,
    ProjectConstraint,
    SourceReference,
    StandardBindingEntry,
    StandardLimit,
)
from waterprint.contracts.engineering_quantity import EngineeringQuantity
from waterprint.contracts.schema_common import VersionedSpecRef

TS = "2026-11-23T08:00:00.000000Z"


def _load(model: object, payload: object) -> object:
    """外部 JSON 装载路径（domain §12.2）：经 JSON 文本装载（数组→tuple 语义）。"""
    return model.model_validate_json(json.dumps(payload, ensure_ascii=False))  # type: ignore[attr-defined]



def _id() -> str:
    return str(uuid.uuid4())


def _digest() -> str:
    return "ab" * 32


def _source_ref() -> SourceReference:
    return SourceReference(
        registry_key="gb18918", notice_number=None, clause="4.1.1", table="1", page=None
    )


def _binding_entry() -> StandardBindingEntry:
    return StandardBindingEntry(
        source_level="national_standard",
        standard_number="GB 18918-2002",
        standard_version="2002",
        amendments=(),
        effective_date="2003-07-01",
        source_refs=(_source_ref(),),
    )


def _limit(metric_key: str = "bod5", value: str | None = "20000") -> StandardLimit:
    return StandardLimit(
        metric_key=metric_key,
        value=EngineeringQuantity(
            value=value, scale=3, unit="mg/L", dimension="concentration"
        ),
        source=_source_ref(),
    )


def _snapshot_payload() -> dict[str, object]:
    return {
        "standard_set_id": _id(),
        "binding_entries": [json.loads(_binding_entry().model_dump_json())],
        "limits": [json.loads(_limit().model_dump_json())],
        "receiving_water": None,
        "applicability_reason": "受纳水体为 GB 3838 Ⅳ 类",
        "adjudication": [],
        "created_at": TS,
        "created_by": "设计负责人",
    }


def _metric(metric_key: str = "bod5") -> EvaluationMetric:
    return EvaluationMetric(
        metric_key=metric_key,
        label_zh="五日生化需氧量",
        unit="mg/L",
        required=True,
        definition=VersionedSpecRef(
            spec_key="metric.bod5", version="1.0.0", spec_hash=_digest()
        ),
    )


def _case_version_payload() -> dict[str, object]:
    return {
        "schema_version": "1.0.0",
        "case_version_id": _id(),
        "case_id": _id(),
        "project_id": _id(),
        "revision": 2,
        "created_at": TS,
        "case_hash": _digest(),
        "boundary_signature": _digest(),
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
        "discharge_standard": {
            "status": "bound",
            "snapshot": _snapshot_payload(),
        },
        "project_constraints": [
            ProjectConstraint(
                constraint_key="land.footprint",
                constraint_version="1.0.0",
                arguments={},
                enabled=True,
            ).model_dump(mode="json")
        ],
        "evaluation_metrics": [json.loads(_metric().model_dump_json())],
        "optimization_objectives": [
            {"metric_key": "bod5", "sense": "minimize", "target": None}
        ],
    }


# ── §3.3 Case ────────────────────────────────────────────────────────────
def test_case_roundtrip_mutable_and_strict() -> None:
    case = Case(
        schema_version="1.0.0",
        case_id=_id(),
        project_id=_id(),
        label_zh="设计工况组 A",
        case_version_ids=[],
        head_revision=None,
        created_at=TS,
        updated_at=TS,
    )
    assert _load(Case, json.loads(case.model_dump_json())) == case
    case.head_revision = 1  # 可变例外：条件更新
    with pytest.raises(Exception):
        _load(Case, {**json.loads(case.model_dump_json()), "head_revision": -1})


# ── §5.1 边界值绑定 ──────────────────────────────────────────────────────
def test_boundary_value_binding_unknown_quantity_allowed() -> None:
    binding = BoundaryValueBinding(
        boundary_key="plant_influent",
        values={
            "temperature": EngineeringQuantity(
                value=None, scale=3, unit="degC", dimension="temperature"
            )
        },
    )
    dumped = json.loads(binding.model_dump_json())
    assert dumped["values"]["temperature"]["value"] is None  # unknown 保留四槽
    assert _load(BoundaryValueBinding, dumped) == binding


# ── §5.2 排放标准与限值快照 ─────────────────────────────────────────────
def test_discharge_binding_status_snapshot_coupling() -> None:
    snapshot = _snapshot_payload()
    bound = _load(DischargeStandardBinding,
        {"status": "bound", "snapshot": snapshot}
    )
    assert bound.snapshot is not None
    with pytest.raises(Exception):  # bound ⇒ snapshot 非 null
        _load(DischargeStandardBinding, {"status": "bound", "snapshot": None})
    with pytest.raises(Exception):  # unknown ⇒ snapshot null
        _load(DischargeStandardBinding, {"status": "unknown", "snapshot": snapshot})
    assert DischargeStandardBinding(status="not_applicable", snapshot=None).status == (
        "not_applicable"
    )


def test_snapshot_and_entry_strictness() -> None:
    payload = _snapshot_payload()
    snapshot = _load(EffluentStandardSnapshot, payload)
    assert EffluentStandardSnapshot.model_validate_json(snapshot.model_dump_json()) == snapshot
    with pytest.raises(Exception):  # binding_entries 非空
        _load(EffluentStandardSnapshot, {**payload, "binding_entries": []})
    with pytest.raises(Exception):  # source_refs 非空
        _load(StandardBindingEntry,
            {**json.loads(_binding_entry().model_dump_json()), "source_refs": []}
        )
    with pytest.raises(Exception):  # source_level 枚举
        _load(StandardBindingEntry,
            {
                **json.loads(_binding_entry().model_dump_json()),
                "source_level": "internal",
            }
        )


def test_standard_limit_unknown_value_kept() -> None:
    limit = _limit(value=None)
    assert limit.value.value is None  # 缺值保持 unknown，不补零


def test_adjudication_record_index_rules() -> None:
    entry = json.loads(_binding_entry().model_dump_json())
    payload = {
        "candidates": [entry, {**entry, "standard_number": "DB 31/199-2018"}],
        "selected_candidate_indices": [0],
        "adjudicated_by": "专家甲",
        "adjudicated_at": TS,
        "reason": "地方标准更严且适用",
    }
    record = _load(AdjudicationRecord, payload)
    assert record.selected_candidate_indices == (0,)
    with pytest.raises(Exception):  # 越界
        _load(AdjudicationRecord, {**payload, "selected_candidate_indices": [2]})
    with pytest.raises(Exception):  # 至少一项
        _load(AdjudicationRecord, {**payload, "selected_candidate_indices": []})
    with pytest.raises(Exception):  # 重复
        _load(AdjudicationRecord,
            {**payload, "selected_candidate_indices": [0, 0]}
        )


# ── §5/§5.3 CaseVersion ─────────────────────────────────────────────────
def test_case_version_roundtrip_and_frozen() -> None:
    version = CaseVersion.model_validate_json(
        json.dumps(_case_version_payload(), ensure_ascii=False)
    )
    again = CaseVersion.model_validate_json(version.model_dump_json())
    assert again == version
    with pytest.raises(Exception):
        version.revision = 3  # type: ignore[misc]
    with pytest.raises(Exception):  # extra=forbid
        CaseVersion.model_validate_json(
            json.dumps({**_case_version_payload(), "ghost": 1}, ensure_ascii=False)
        )


def test_case_version_binding_key_uniqueness() -> None:
    payload = _case_version_payload()
    payload["influent_bindings"] = payload["influent_bindings"] * 2  # type: ignore[operator]
    with pytest.raises(Exception):
        _load(CaseVersion, payload)


def test_case_version_objective_must_reference_metric() -> None:
    payload = _case_version_payload()
    payload["optimization_objectives"] = [
        {"metric_key": "nh3n", "sense": "minimize", "target": None}
    ]
    with pytest.raises(Exception):
        _load(CaseVersion, payload)


def test_case_version_metric_key_uniqueness() -> None:
    payload = _case_version_payload()
    payload["evaluation_metrics"] = payload["evaluation_metrics"] * 2  # type: ignore[operator]
    with pytest.raises(Exception):
        _load(CaseVersion, payload)
