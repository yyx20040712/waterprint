"""WP1 unit_registry 契约测试：身份注解、PendingSpecRef 与六组正典定义。

覆盖:  registry-boundary §5.1（类型形状）、§1.1.1（结构目录口径）、
       §5.2（行为不变量）；integration-notes §7.9（C-06 六组正典）。
"""

from __future__ import annotations

import json

import pytest
from pydantic import TypeAdapter

from waterprint.contracts.schema_common import InstanceId, RegistryVersion, UnitType
from waterprint.contracts.unit_registry import (
    PendingSpecRef,
    UnitPort,
    UnitRegistry,
    UnitSourceRef,
    UnitTypeDefinition,
    UnitTypeDescriptor,
)


def _load(model: object, payload: object) -> object:
    """外部 JSON 装载路径（domain §12.2）：经 JSON 文本装载（数组→tuple 语义）。"""
    return model.model_validate_json(json.dumps(payload, ensure_ascii=False))  # type: ignore[attr-defined]



def _digest() -> str:
    return "ab" * 32


def _pending(kind: str = "parameter", key: str | None = "gap_width") -> dict[str, object]:
    return {
        "ref_kind": "PendingSpecRef",
        "expected_spec_kind": kind,
        "expected_spec_key": key,
        "status": "pending_formal_text",
        "since": "2026-11-23",
    }


def _definition_payload(status: str = "pending") -> dict[str, object]:
    def _ref(kind: str) -> dict[str, object]:
        if status == "pending":
            return _pending(kind)
        return {
            "spec_key": f"{kind}.aao",
            "version": "1.0.0",
            "spec_hash": _digest(),
        }

    return {
        "unit_type": "coarse_bar_screen",
        "registry_version": "municipal-structure-1.0",
        "business_line": "municipal",
        "definition_status": status,
        "label_zh": "粗格栅",
        "unit_definition_hash": _digest(),
        "parameter_spec_refs": [_ref("parameter")],
        "formula_spec_refs": [_ref("formula")],
        "constraint_spec_refs": [_ref("constraint")],
        "condition_mapping_spec_refs": [_ref("condition_mapping")],
        "ports": [
            {"port_id": "in", "fluid": "WATER", "direction": "IN"},
            {"port_id": "out", "fluid": "WATER", "direction": "OUT"},
        ],
        "source_refs": [{"source_id": "standards-register/gb50014", "clause": "6.2.1"}],
    }


# ── 身份注解（schema_common 定义、本模块再导出）─────────────────────────
def test_identity_annotations_bounds() -> None:
    adapter = TypeAdapter(UnitType)
    assert adapter.validate_python("aao_bioreactor") == "aao_bioreactor"
    with pytest.raises(Exception):
        adapter.validate_python("")
    with pytest.raises(Exception):
        adapter.validate_python("x" * 129)
    assert TypeAdapter(InstanceId).validate_python("inst-1") == "inst-1"
    assert (
        TypeAdapter(RegistryVersion).validate_python("municipal-structure-1.0")
        == "municipal-structure-1.0"
    )


# ── PendingSpecRef 恰五键 ───────────────────────────────────────────────
def test_pending_spec_ref_exactly_five_keys() -> None:
    ref = _load(PendingSpecRef, _pending())
    dumped = ref.model_dump(mode="json")
    assert set(dumped) == {
        "ref_kind", "expected_spec_kind", "expected_spec_key", "status", "since",
    }
    assert PendingSpecRef.model_validate_json(ref.model_dump_json()) == ref
    with pytest.raises(Exception):  # 无 version/spec_hash 冒充面
        _load(PendingSpecRef, {**_pending(), "version": "1.0.0"})
    with pytest.raises(Exception):  # 空串规格键拒绝
        _load(PendingSpecRef, _pending(key=""))
    _load(PendingSpecRef, _pending(key=None))  # null=尚未分配预期规格键


def test_pending_spec_ref_kind_closed() -> None:
    with pytest.raises(Exception):
        _load(PendingSpecRef, {**_pending(), "expected_spec_kind": "port"})
    with pytest.raises(Exception):
        _load(PendingSpecRef, {**_pending(), "status": "resolved"})


# ── UnitTypeDescriptor ──────────────────────────────────────────────────
def test_descriptor_literal_fields() -> None:
    descriptor = _load(UnitTypeDescriptor,
        {
            "unit_type": "parshall_flume",
            "registry_version": "municipal-structure-1.0",
            "business_line": "municipal",
            "definition_status": "pending",
            "label_zh": "巴歇尔计量槽",
            "unit_definition_hash": _digest(),
        }
    )
    assert set(descriptor.model_dump(mode="json")) == {
        "unit_type", "registry_version", "business_line",
        "definition_status", "label_zh", "unit_definition_hash",
    }
    with pytest.raises(Exception):  # business_line 单一口径
        _load(UnitTypeDescriptor,
            {
                "unit_type": "x",
                "registry_version": "r",
                "business_line": "mine_water",
                "definition_status": "pending",
                "label_zh": "x",
                "unit_definition_hash": _digest(),
            }
        )
    with pytest.raises(Exception):  # definition_status 封闭
        _load(UnitTypeDescriptor,
            {
                "unit_type": "x",
                "registry_version": "r",
                "business_line": "municipal",
                "definition_status": "draft",
                "label_zh": "x",
                "unit_definition_hash": _digest(),
            }
        )


# ── UnitPort/UnitSourceRef（C-06 旧 manifest 逐字推导）──────────────────
def test_unit_port_vocabulary_and_uniqueness() -> None:
    assert UnitPort(port_id="in", fluid="SLUDGE", direction="IN").fluid == "SLUDGE"
    with pytest.raises(Exception):
        _load(UnitPort, {"port_id": "in", "fluid": "CHEMICAL", "direction": "IN"})
    with pytest.raises(Exception):
        _load(UnitPort, {"port_id": "in", "fluid": "WATER", "direction": "BOTH"})
    source = UnitSourceRef(source_id="standards-register/gb50014", clause=None)
    assert source.clause is None


# ── UnitTypeDefinition 六组正典 ─────────────────────────────────────────
def test_definition_pending_shape_roundtrip() -> None:
    definition = UnitTypeDefinition.model_validate_json(
        json.dumps(_definition_payload("pending"), ensure_ascii=False)
    )
    assert UnitTypeDefinition.model_validate_json(definition.model_dump_json()) == definition
    assert definition.ports[0].port_id == "in"
    with pytest.raises(Exception):
        definition.ports = ()  # type: ignore[misc]


def test_definition_rejects_mixed_reference_shapes() -> None:
    payload = _definition_payload("pending")
    payload["formula_spec_refs"] = [
        {"spec_key": "formula.rake", "version": "1.0.0", "spec_hash": _digest()}
    ]
    with pytest.raises(Exception):  # pending 版本混入 VersionedSpecRef
        _load(UnitTypeDefinition, payload)
    payload = _definition_payload("resolved")
    payload["parameter_spec_refs"] = [_pending()]
    with pytest.raises(Exception):  # resolved 版本混入 PendingSpecRef
        _load(UnitTypeDefinition, payload)


def test_definition_expected_kind_matches_slot() -> None:
    payload = _definition_payload("pending")
    payload["parameter_spec_refs"] = [_pending("formula")]  # 槽位与 kind 不符
    with pytest.raises(Exception):
        _load(UnitTypeDefinition, payload)


def test_definition_duplicate_port_id_rejected() -> None:
    payload = _definition_payload("pending")
    payload["ports"] = [
        {"port_id": "in", "fluid": "WATER", "direction": "IN"},
        {"port_id": "in", "fluid": "WATER", "direction": "OUT"},
    ]
    with pytest.raises(Exception):
        _load(UnitTypeDefinition, payload)


def test_definition_extra_forbidden() -> None:
    with pytest.raises(Exception):
        _load(UnitTypeDefinition,
            {**_definition_payload("pending"), "factory": "callable"}
        )


# ── §5.2 行为不变量：Protocol 面经内存 fake 验证 ────────────────────────
class _FakeRegistry:
    def __init__(self) -> None:
        self._definition = UnitTypeDefinition.model_validate_json(
            json.dumps(_definition_payload("pending"), ensure_ascii=False)
        )

    def get(
        self, unit_type: str, *, registry_version: str
    ) -> UnitTypeDefinition:
        if registry_version != self._definition.registry_version:
            raise LookupError("unknown_registry_version")
        if unit_type != self._definition.unit_type:
            raise LookupError("unknown_unit_type")
        return self._definition

    def list(self, *, registry_version: str) -> tuple[UnitTypeDescriptor, ...]:
        definition = self.get("coarse_bar_screen", registry_version=registry_version)
        return (
            UnitTypeDescriptor(
                unit_type=definition.unit_type,
                registry_version=definition.registry_version,
                business_line=definition.business_line,
                definition_status=definition.definition_status,
                label_zh=definition.label_zh,
                unit_definition_hash=definition.unit_definition_hash,
            ),
        )


def test_registry_protocol_fake_no_implicit_latest() -> None:
    registry: UnitRegistry = _FakeRegistry()
    definition = registry.get(
        "coarse_bar_screen", registry_version="municipal-structure-1.0"
    )
    assert definition.business_line == "municipal"
    with pytest.raises(LookupError):  # 无默认版本：未知版本拒绝
        registry.get("coarse_bar_screen", registry_version="nonexistent-9.9")
    with pytest.raises(LookupError):
        registry.get("mine_dissolved_air_flotation", registry_version="municipal-structure-1.0")
    listing = registry.list(registry_version="municipal-structure-1.0")
    assert listing[0].unit_type == "coarse_bar_screen"
