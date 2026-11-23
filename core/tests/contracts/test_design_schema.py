"""WP1 design_schema 契约测试：五主对象前半、实例/边/边界与方法选择。

覆盖:  domain-schemas §3.1～§3.2（Project/ProcessDesign）、§4～§4.4、
       §12.4（frozen/深不可变/可变例外）；schema_common 基座/容器行为
       （C-05 §7.8.4 公开命名面由本文件作为首个深容器消费方承载）。
"""

from __future__ import annotations

import json
import uuid

import pytest

from waterprint.contracts.design_schema import (
    BoundaryDefinition,
    BoundaryMetric,
    BoundaryPort,
    DesignRevision,
    InstallationScale,
    MethodSelection,
    ParameterValue,
    ProcessDesign,
    ProcessEdge,
    Project,
    UnitInstance,
    UnitInstanceRef,
)
from waterprint.contracts.engineering_quantity import EngineeringQuantity
from waterprint.contracts.schema_common import (
    FrozenMapping,
    StrictFrozenModel,
    StrictMutableModel,
)

TS = "2026-11-23T08:00:00.000000Z"


def _load(model: object, payload: object) -> object:
    """外部 JSON 装载路径（domain §12.2）：经 JSON 文本装载（数组→tuple 语义）。"""
    return model.model_validate_json(json.dumps(payload, ensure_ascii=False))  # type: ignore[attr-defined]



def _id() -> str:
    return str(uuid.uuid4())


def _digest() -> str:
    return "ab" * 32


def _quantity(value: str | None = "1500") -> EngineeringQuantity:
    return EngineeringQuantity(
        value=value, scale=3, unit="m", dimension="length"
    )


def _instance(instance_id: str | None = None) -> UnitInstance:
    return _load(UnitInstance,
        {
            "instance_id": instance_id or _id(),
            "unit_type": "aao_bioreactor",
            "registry_version": "municipal-structure-1.0",
            "label_zh": "AAO 一组",
            "parameters": {"sludge_age": {"value": "20000", "scale": 3, "unit": "d", "dimension": "time"}},
            "installation": {
                "counts": {"tank": 2},
                "dimensions": {"depth": _quantity().model_dump(mode="json")},
            },
        }
    )


def _boundary() -> BoundaryDefinition:
    return _load(BoundaryDefinition,
        {
            "boundary_id": _id(),
            "boundary_key": "plant_influent",
            "direction": "influent",
            "required_metrics": [
                {"metric_key": "q_avg_daily", "unit": "m3/d", "label_zh": "平均日流量"}
            ],
            "ports": [
                {"port_key": "in", "stream_type": "WATER", "role": "entry"}
            ],
        }
    )


def _revision_payload() -> dict[str, object]:
    instance_a, instance_b = _instance(), _instance()
    return {
        "schema_version": "1.0.0",
        "design_revision_id": _id(),
        "design_id": _id(),
        "project_id": _id(),
        "revision": 3,
        "created_at": TS,
        "process_hash": _digest(),
        "registry_version": "municipal-structure-1.0",
        "instances": [json.loads(i.model_dump_json()) for i in (instance_a, instance_b)],
        "edges": [
            {
                "edge_id": _id(),
                "source_instance_id": instance_a.instance_id,
                "source_port": "out",
                "target_instance_id": instance_b.instance_id,
                "target_port": "in",
                "stream_type": "WATER",
            }
        ],
        "boundaries": [json.loads(_boundary().model_dump_json())],
        "boundary_signature": _digest(),
        "process_assumptions": {},
        "method_selections": [
            {"method_key": "aao.base", "method_version": "1.2.0", "method_hash": _digest()}
        ],
    }


# ── 基座与深不可变容器（C-05 公开命名面；本文件为首个深容器消费方）─────
def test_public_base_classes_behavior() -> None:
    assert issubclass(DesignRevision, StrictFrozenModel)
    assert issubclass(Project, StrictMutableModel)
    revision = DesignRevision.model_validate_json(json.dumps(_revision_payload(), ensure_ascii=False))
    with pytest.raises(Exception):
        revision.revision = 4  # type: ignore[misc]  # frozen
    with pytest.raises(Exception):
        revision.instances[0].label_zh = "改名"  # type: ignore[misc]  # 深层 frozen
    placements = FrozenMapping[str, int]({"a": 1})
    with pytest.raises(TypeError):
        placements["b"] = 2  # type: ignore[index]
    with pytest.raises(TypeError):
        placements.update({"c": 3})  # type: ignore[union-attr]
    with pytest.raises(TypeError):
        placements.clear()  # type: ignore[union-attr]


def test_deep_containers_roundtrip_and_immutable() -> None:
    revision = DesignRevision.model_validate_json(json.dumps(_revision_payload(), ensure_ascii=False))
    assert isinstance(revision.instances, tuple)
    assert isinstance(revision.instances[0].parameters, FrozenMapping)
    assert isinstance(revision.process_assumptions, FrozenMapping)
    with pytest.raises(TypeError):
        revision.instances[0].parameters["new"] = "x"  # type: ignore[index]
    again = DesignRevision.model_validate_json(revision.model_dump_json())
    assert again == revision
    assert json.loads(revision.model_dump_json())["instances"][0]["parameters"] == (
        _revision_payload()["instances"][0]["parameters"]
    )


# ── §3.1/§3.2 Project 与 ProcessDesign ───────────────────────────────────
def test_project_roundtrip_and_mutable() -> None:
    project = Project(
        schema_version="1.0.0",
        project_id=_id(),
        label_zh="某市政污水处理厂",
        created_at=TS,
        updated_at=TS,
        design_ids=[],
        case_ids=[_id()],
        layout_ids=[],
        run_ids=[],
        ai_session_ids=[],
        artifact_ids=[],
    )
    dumped = json.loads(project.model_dump_json())
    assert _load(Project, dumped) == project
    project.label_zh = "改名不产生工程 stale"
    assert project.label_zh == "改名不产生工程 stale"
    with pytest.raises(Exception):  # validate_assignment：未知字段拒绝
        project.extra_field = 1  # type: ignore[attr-defined]
    with pytest.raises(Exception):  # extra=forbid
        _load(Project, {**dumped, "ghost": True})


def test_process_design_head_revision_null_ok() -> None:
    design = ProcessDesign(
        schema_version="1.0.0",
        design_id=_id(),
        project_id=_id(),
        label_zh="主线工艺",
        design_revision_ids=[],
        head_revision=None,
        created_at=TS,
        updated_at=TS,
    )
    assert design.head_revision is None
    with pytest.raises(Exception):
        _load(ProcessDesign,
            {**json.loads(design.model_dump_json()), "head_revision": 0}
        )


# ── §4.1 ParameterValue 与 UnitInstanceRef ───────────────────────────────
def test_parameter_value_four_branches() -> None:
    instance = _load(UnitInstance,
        {
            **json.loads(_instance().model_dump_json()),
            "parameters": {
                "depth": {"value": "1500", "scale": 3, "unit": "m", "dimension": "length"},
                "mode": "自动",
                "count": 3,
                "enabled": True,
            },
        }
    )
    assert instance.parameters["depth"].value == "1500"
    assert instance.parameters["mode"] == "自动"
    assert instance.parameters["count"] == 3
    assert instance.parameters["enabled"] is True
    with pytest.raises(Exception):  # 裸 float 连续工程数值拒绝（a6 四分支外）
        _load(UnitInstance,
            {
                **json.loads(_instance().model_dump_json()),
                "parameters": {"depth": 1.5},
            }
        )


def test_unit_instance_ref_composite_identity() -> None:
    ref = UnitInstanceRef(unit_type="fine_bar_screen", instance_id="screen-1")
    assert ref.model_dump(mode="json") == {
        "unit_type": "fine_bar_screen",
        "instance_id": "screen-1",
    }


# ── §4 DesignRevision 交叉校验 ───────────────────────────────────────────
def test_design_revision_roundtrip_and_strictness() -> None:
    revision = DesignRevision.model_validate_json(json.dumps(_revision_payload(), ensure_ascii=False))
    assert revision.registry_version == "municipal-structure-1.0"
    with pytest.raises(Exception):  # extra=forbid
        DesignRevision.model_validate_json(
            json.dumps({**_revision_payload(), "ghost": 1}, ensure_ascii=False)
        )
    with pytest.raises(Exception):  # 可空不等于可省略
        payload = _revision_payload()
        payload.pop("process_assumptions")
        _load(DesignRevision, payload)


def test_design_revision_rejects_duplicate_instance_id() -> None:
    payload = _revision_payload()
    first = payload["instances"][0]  # type: ignore[index]
    payload["instances"][1] = {**first}  # type: ignore[index]
    with pytest.raises(Exception):
        _load(DesignRevision, payload)


def test_design_revision_rejects_dangling_edge_endpoint() -> None:
    payload = _revision_payload()
    payload["edges"][0]["target_instance_id"] = _id()  # type: ignore[index]
    with pytest.raises(Exception):
        _load(DesignRevision, payload)


def test_design_revision_rejects_registry_version_mismatch() -> None:
    payload = _revision_payload()
    payload["instances"][0]["registry_version"] = "municipal-structure-2.0"  # type: ignore[index]
    with pytest.raises(Exception):
        _load(DesignRevision, payload)


def test_design_revision_rejects_duplicate_boundary_key() -> None:
    payload = _revision_payload()
    base = payload["boundaries"][0]  # type: ignore[index]
    twin = {**base, "boundary_id": _id()}
    payload["boundaries"] = [base, twin]  # type: ignore[assignment]
    with pytest.raises(Exception):
        _load(DesignRevision, payload)


def test_design_revision_rejects_duplicate_method_key() -> None:
    payload = _revision_payload()
    payload["method_selections"] = payload["method_selections"] * 2  # type: ignore[operator]
    with pytest.raises(Exception):
        _load(DesignRevision, payload)


def test_boundary_definition_direction_and_ports_strictness() -> None:
    payload = json.loads(_boundary().model_dump_json())
    with pytest.raises(Exception):
        _load(BoundaryDefinition, {**payload, "direction": "sidestream"})
    with pytest.raises(Exception):
        _load(BoundaryDefinition, {**payload, "ports": []})
    with pytest.raises(Exception):  # metric_key 唯一
        _load(BoundaryDefinition,
            {**payload, "required_metrics": payload["required_metrics"] * 2}
        )


def test_installation_scale_counts_positive() -> None:
    assert _load(InstallationScale,
        {"counts": {"tank": 1}, "dimensions": {}}
    ).counts["tank"] == 1
    with pytest.raises(Exception):
        _load(InstallationScale, {"counts": {"tank": 0}, "dimensions": {}})


def test_method_selection_three_fields() -> None:
    method = MethodSelection(
        method_key="sludge.blending", method_version="1.0.0", method_hash=_digest()
    )
    assert set(method.model_dump(mode="json")) == {
        "method_key", "method_version", "method_hash",
    }
