"""WP1 derived_preimages 契约测试：八类派生前像构造器。

覆盖:  hashing §5.4（boundary）、§5.5（geometry）、§5.6（unit_definition
       六槽位投影/C-06）、§5.7（ai_context/ai_params）、§5.8（design_space）、
       §5.9（versioned_spec/method）、§4.1（approval_context）；HASH 域
       H14～H19/H21～H29 向量对拍。
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from waterprint.contracts.ai_approval import ApprovalContextVersion
from waterprint.contracts.ai_schema import AiObjectRef, ValidatedToolCall
from waterprint.contracts.condition_plan import DesignSpace
from waterprint.contracts.derived_preimages import (
    build_ai_context_preimage,
    build_ai_params_preimage,
    build_approval_context_preimage,
    build_boundary_signature_preimage,
    build_design_space_preimage,
    build_geometry_fingerprint_preimage,
    build_method_preimage,
    build_unit_definition_preimage,
    build_versioned_spec_preimage,
)
from waterprint.contracts.design_schema import (
    BoundaryDefinition,
    BoundaryMetric,
    BoundaryPort,
    MethodSelection,
)
from waterprint.contracts.engineering_quantity import EngineeringQuantity
from waterprint.contracts.evaluation_specs import (
    ApplicabilitySpec,
    BaseConditionSelector,
    ConditionMappingSpec,
    ConstraintSpec,
    FormulaSpec,
    InstanceSetExpression,
    MappingExpression,
    NMinusOneConditionSelector,
    ParameterDefault,
    ParameterSpec,
    QuantityIO,
    SourceRef,
    ThresholdSpec,
    ToleranceSpec,
    ValueRange,
)
from waterprint.contracts.provider_adapter import (
    ProviderMessage,
    ProviderStreamRequest,
    ProviderToolDecl,
    TimeoutPolicy,
)
from waterprint.contracts.schema_common import DesignRevisionRef
from waterprint.contracts.unit_registry import (
    PendingSpecRef,
    UnitPort,
    UnitSourceRef,
    UnitTypeDefinition,
)

VECTOR_FILE = Path(__file__).parent / "vectors" / "hashing_v1.json"
def digest(n):
    return f"{n:064x}"


def _load(model, payload):
    return model.model_validate_json(json.dumps(payload, ensure_ascii=False))


def _vectors():
    return json.loads(VECTOR_FILE.read_text(encoding="utf-8"))


def _vector(vid):
    return next(v for v in _vectors()["semantic_hash_vectors"] if v["id"] == vid)


def _spec_ref(key, n):
    return {"spec_key": key, "version": "1.0.0", "spec_hash": digest(n)}


def _dep_ref(dtype, key, n=2):
    return {"dependency_type": dtype, "key": key, "version": "1.0.0", "content_digest": digest(n)}


def _source():
    return {"source_type": "independent_calc", "source_id": "hand-calc-001",
            "document_version": None, "locator": "sheet-2", "page": None,
            "evidence_ref": None}


def _applic():
    return {"condition_keys": [], "unit_types": ["a2o_tank"], "process_scope": [],
            "scale_range": None}


def _boundaries():
    return (_load(BoundaryDefinition, {
        "boundary_id": "55555555-5555-4555-8555-555555555555",
        "boundary_key": "plant_influent", "direction": "influent",
        "required_metrics": [{"metric_key": "q_avg", "unit": "m3/d", "label_zh": "q"}],
        "ports": [{"port_key": "inlet", "stream_type": "water", "role": "main"}]}),)


def _formula():
    return _load(FormulaSpec, {
        "spec_key": "formula.a2o.volume", "version": "1.0.0", "spec_hash": digest(0xa1),
        "controlled_entrypoint": "waterprint.flows.a2o:compute_volume",
        "inputs": [{"field_id": "q_avg", "symbol": "Q", "quantity_kind": "flow", "unit": "m3/d"}],
        "outputs": [{"field_id": "v_tank", "symbol": "V", "quantity_kind": "volume", "unit": "m3"}],
        "dependencies": [_spec_ref("parameter.a2o.mlss", 0x42)],
        "sources": [_source()], "applicability": _applic(),
        "verification_requirements": [{
            "method": "analysis",
            "tolerance": {"kind": "none", "absolute_value": None, "relative_value": None, "unit": "m"},
            "required_evidence": [_source()]}]})


def _param():
    return _load(ParameterSpec, {
        "spec_key": "parameter.a2o.mlss", "version": "1.0.0", "spec_hash": digest(0xa2),
        "data_type": "quantity", "unit": "mg/L",
        "value_range": {
            "min": {"value": "1500", "scale": 1, "unit": "mg/L", "dimension": "concentration"},
            "max": {"value": "4500", "scale": 1, "unit": "mg/L", "dimension": "concentration"},
            "min_inclusive": True, "max_inclusive": True},
        "default": {"value": {"value": "3000", "scale": 1, "unit": "mg/L", "dimension": "concentration"},
                    "source": _source()},
        "role": "coefficient", "explorable": True,
        "discrete_values": [
            {"value": "2000", "scale": 1, "unit": "mg/L", "dimension": "concentration"},
            {"value": "3000", "scale": 1, "unit": "mg/L", "dimension": "concentration"},
            {"value": "4000", "scale": 1, "unit": "mg/L", "dimension": "concentration"}],
        "sources": [_source()], "missing_policy": "error"})


def _constraint():
    return _load(ConstraintSpec, {
        "spec_key": "constraint.effluent.bod", "version": "1.0.0", "spec_hash": digest(0xa3),
        "observed_field_id": "effluent.bod",
        "threshold": {"lower": None,
                      "upper": {"value": "20", "scale": 1, "unit": "mg/L", "dimension": "concentration"},
                      "lower_inclusive": False, "upper_inclusive": True},
        "unit": "mg/L", "direction": "le",
        "tolerance": {"kind": "none", "absolute_value": None, "relative_value": None, "unit": "mg/L"},
        "applicability": _applic(), "strength": "hard",
        "missing_value_policy": "unknown", "sources": [_source()]})


def _cond_map():
    return _load(ConditionMappingSpec, {
        "schema_version": "1.0.0", "spec_key": "condition_mapping.a2o.nminus1",
        "version": "1.0.0",
        "selector": {"kind": "n_minus_1", "instance_set": {
            "kind": "unit_type", "instance_ids": None, "unit_type": "a2o_tank"}},
        "target_parameter": _spec_ref("parameter.a2o.n_active", 0xa4),
        "expression": {"kind": "operator", "parameter": None, "value": None,
                       "operator": "subtract", "operands": [
                           {"kind": "parameter", "parameter": _spec_ref("parameter.a2o.n_total", 0xa5),
                            "value": None, "operator": None, "operands": None},
                           {"kind": "constant", "parameter": None, "value": 1,
                            "operator": None, "operands": None}]},
        "unit": None, "quantity_policy_ref": None, "source_ref": _source(),
        "applicability": _applic(), "content_hash": digest(0xa6)})


def _unit_definition(resolved: bool):
    if resolved:
        return _load(UnitTypeDefinition, {
            "unit_type": "a2o_tank", "registry_version": "municipal-numeric-1.0",
            "business_line": "municipal", "definition_status": "resolved", "label_zh": "a2o",
            "unit_definition_hash": digest(0xb2),
            "parameter_spec_refs": [_spec_ref("parameter.a2o.mlss", 0x42)],
            "formula_spec_refs": [_spec_ref("formula.a2o.volume", 0xa1)],
            "constraint_spec_refs": [_spec_ref("constraint.effluent.bod", 0xa3)],
            "condition_mapping_spec_refs": [_spec_ref("condition_mapping.a2o.nminus1", 0x44)],
            "ports": [{"port_id": "inlet", "fluid": "WATER", "direction": "IN"}],
            "source_refs": [{"source_id": "GB50014-2021", "clause": "6.6.11"}]})
    return _load(UnitTypeDefinition, {
        "unit_type": "a2o_tank", "registry_version": "municipal-structure-1.0",
        "business_line": "municipal", "definition_status": "pending", "label_zh": "a2o",
        "unit_definition_hash": digest(0xb1),
        "parameter_spec_refs": [{
            "ref_kind": "PendingSpecRef", "expected_spec_kind": "parameter",
            "expected_spec_key": "parameter.a2o.mlss", "status": "pending_formal_text",
            "since": "2026-11-23"}],
        "formula_spec_refs": [{
            "ref_kind": "PendingSpecRef", "expected_spec_kind": "formula",
            "expected_spec_key": None, "status": "pending_formal_text",
            "since": "2026-11-23"}],
        "constraint_spec_refs": [], "condition_mapping_spec_refs": [],
        "ports": [{"port_id": "inlet", "fluid": "WATER", "direction": "IN"}],
        "source_refs": [{"source_id": "GB50014-2021", "clause": "6.6.11"}]})


def _design_space():
    return _load(DesignSpace, {
        "schema_version": "1.0.0",
        "design_space_id": "aaaaaaa1-aaaa-4aaa-8aaa-aaaaaaaaaaa1",
        "revision": 1, "design_space_hash": digest(0x61),
        "base_design_revision": {
            "design_revision_id": "11111111-1111-4111-8111-111111111111",
            "design_id": "22222222-2222-4222-8222-222222222222",
            "revision": 1, "process_hash": digest(0x11)},
        "allowed_template_refs": [_spec_ref("template.a2o.std", 0xd1)],
        "allowed_topology_operation_refs": [_spec_ref("topology.op.add_parallel", 0xd2)],
        "axes": [{
            "axis_key": "mlss", "parameter_spec": _spec_ref("parameter.a2o.mlss", 0x42),
            "target_kind": "process_assumption", "instance_id": None, "parameter_key": "mlss",
            "discrete_values": [
                {"value": "2000", "scale": 1, "unit": "mg/L", "dimension": "concentration"},
                {"value": "4000", "scale": 1, "unit": "mg/L", "dimension": "concentration"}]}],
        "fixed_context": [{"context_key": "sf_ratio",
                           "value": {"value": "70", "scale": 3, "unit": "m", "dimension": "length"}}],
        "boundary_signature": digest(0x22),
        "boundary_spec_refs": [_spec_ref("boundary.std.influent", 0xd3)],
        "specification_refs": [_spec_ref("spec.discharge.gb18918", 0xd4)]})


def _stream_request():
    return _load(ProviderStreamRequest, {
        "request_id": "12345678-1234-4123-8123-123456789012",
        "context_hash": digest(0xc1), "model": "fixture-model",
        "messages": [{"role": "user", "content": "评估该设计", "name": None, "tool_call_id": None}],
        "tools": [{"name": "create_calculate_run", "description": None,
                   "input_schema": {"kind": "object"}}],
        "max_output_tokens": 1024,
        "timeout": {"connect_ms": 3000, "read_ms": 60000, "write_ms": 3000,
                    "pool_ms": 3000, "total_budget_ms": 120000},
        "attempt_index": 0})


def _tool_call():
    return _load(ValidatedToolCall, {
        "tool_call_id": "call-1", "tool_name": "create_calculate_run",
        "tool_schema_version": "1.0.0",
        "parameters": {"kind": "calculate", "max_conditions": 2, "label": "trial-1"}})


def _approval_context():
    return _load(ApprovalContextVersion, {
        "refs": [{"object_kind": "design_revision",
                  "object_id": "11111111-1111-4111-8111-111111111111",
                  "content_hash": digest(0x11)}],
        "operation_context": {"project_id": "33333333-3333-4333-8333-333333333333",
                              "tool_name": "create_calculate_run",
                              "tool_schema_version": "1.0.0"},
        "approval_context_hash": digest(0xe1)})


def _geometry_context():
    from waterprint.contracts.site_layout import Placement
    from waterprint.contracts.spatial_schema import (
        GeometryFingerprintContext,
        GeometryInstance,
        GeometryProjection,
        GeometryUnitSpec,
    )
    projection = _load(GeometryProjection, {
        "schema_version": "1.0.0",
        "projection_rule_set": _spec_ref("projection.municipal", 0x51),
        "source_set": {
            "schema_version": "result_source_set_preimage/v1", "kind": "spatial",
            "project_id": "33333333-3333-4333-8333-333333333333",
            "sources": [{"role": "calculate",
                         "run_id": "bbbbbbb1-bbbb-4bbb-8bbb-bbbbbbbbbbb1",
                         "result_id": "bbbbbbb2-bbbb-4bbb-8bbb-bbbbbbbbbbb2",
                         "run_fingerprint": digest(0xf1), "result_content_digest": digest(0xf2)}],
            "layout_ref": {"layout_id": "88888888-8888-4888-8888-888888888888",
                           "revision": 1, "layout_hash": digest(0x55)},
            "layout_hash": digest(0x55),
            "condition_plan_ref": {"owner_run_id": "bbbbbbb3-bbbb-4bbb-8bbb-bbbbbbbbbbb3",
                                   "condition_hash": digest(0x72)},
            "spatial_options": {
                "schema_version": "1.0.0", "kind": "spatial",
                "layout_ref": {"layout_id": "88888888-8888-4888-8888-888888888888",
                               "revision": 1, "layout_hash": digest(0x55)},
                "projection_rule_set": _spec_ref("projection.municipal", 0x51),
                "checks": ["geometry_projection"]},
            "export_options": None,
            "verification_policy": {"content_digest": digest(0x53), "schema_version": "1.0.0"},
            "verification_snapshot_hash": None},
        "units": {"length_unit": "m", "angle_unit": "deg"},
        "coordinate_basis": {
            "kind": "local_engineering", "length_unit": "m",
            "origin": {"x": {"value": "1000", "scale": 3, "unit": "m", "dimension": "length"},
                       "y": {"value": "2000", "scale": 3, "unit": "m", "dimension": "length"}},
            "crs": None, "axis_convention": "east-north-up", "georeferencing_ref": None},
        "instances": [{
            "instance_id": "44444444-4444-4444-8444-444444444444",
            "unit_type": "a2o_tank",
            "placement": {
                "position": {"x": {"value": "1000", "scale": 3, "unit": "m", "dimension": "length"},
                             "y": {"value": "2000", "scale": 3, "unit": "m", "dimension": "length"}},
                "rotation": {"value": "0", "scale": 3, "unit": "deg", "dimension": "plane_angle"},
                "ground_elevation": {"value": "0", "scale": 3, "unit": "m", "dimension": "length"}},
            "slots": []}],
        "geometry_fingerprint": digest(0x66)})
    return _load(GeometryFingerprintContext, {
        "site_layout": {"layout_id": "88888888-8888-4888-8888-888888888888",
                        "revision": 1, "layout_hash": digest(0x55)},
        "projection": json.loads(projection.model_dump_json()),
        "result_content_digests": {"44444444-4444-4444-8444-444444444444": digest(0xf6)}})


# ── 向量对拍 ──────────────────────────────────────────────────────
def test_boundary_preimage_matches_h19_and_excludes_boundary_id() -> None:
    preimage = build_boundary_signature_preimage(_boundaries())
    assert preimage == _vector("H19")["input"]
    dumped = json.dumps(preimage)
    assert "55555555" not in dumped and "label_zh" not in dumped


def test_geometry_preimage_matches_h14_and_excludes_viewstate() -> None:
    preimage = build_geometry_fingerprint_preimage(_geometry_context())
    assert preimage == _vector("H14")["input"]
    assert "geometry_fingerprint" not in preimage  # 不含自身指纹（无自引用）
    for key in ("camera", "theme", "zoom"):
        assert key not in json.dumps(preimage)


@pytest.mark.parametrize("vid,builder,fixture", [
    ("H15", build_versioned_spec_preimage, _formula),
    ("H16", build_versioned_spec_preimage, _param),
    ("H17", build_versioned_spec_preimage, _constraint),
    ("H23", build_versioned_spec_preimage, _cond_map),
])
def test_versioned_spec_preimages_match_vectors(vid, builder, fixture) -> None:
    preimage = builder(fixture())
    assert preimage == _vector(vid)["input"]
    dumped = json.dumps(preimage)
    assert digest(0xa1)[32:] not in dumped or vid != "H15"  # spec_hash 自身不入前像（H15 无 a1 摘要）
    if vid == "H15":
        assert preimage["spec"]["spec_key"] == "formula.a2o.volume"
        assert "spec_hash" not in preimage["spec"]


def test_versioned_spec_preimage_excludes_own_digest() -> None:
    preimage = build_versioned_spec_preimage(_constraint())
    assert "spec_hash" not in preimage["spec"]
    assert digest(0xa3) not in json.dumps(preimage)
    cm = build_versioned_spec_preimage(_cond_map())
    assert "content_hash" not in cm["spec"]


def test_method_preimage_matches_h18() -> None:
    method = _load(MethodSelection, {"method_key": "aeration", "method_version": "1.0.0",
                                     "method_hash": digest(0x33)})
    preimage = build_method_preimage(method)
    assert preimage == _vector("H18")["input"]
    assert "method_hash" not in preimage


def test_unit_definition_six_slot_projection_and_h26_pair() -> None:
    pending = build_unit_definition_preimage(_unit_definition(resolved=False))
    assert pending == _vector("H26")["input"]
    resolved = build_unit_definition_preimage(_unit_definition(resolved=True))
    assert resolved == _vector("H26-RESOLVED")["input"]
    # C-06：PendingSpecRef 逐字五键投影（expected_spec_key=null 原样保留）
    pending_formula = pending["formula_spec_refs"][0]
    assert set(pending_formula) == {"ref_kind", "expected_spec_kind", "expected_spec_key",
                                    "status", "since"}
    assert pending_formula["expected_spec_key"] is None
    assert resolved["formula_spec_refs"][0] == {
        "spec_key": "formula.a2o.volume", "version": "1.0.0", "spec_hash": digest(0xa1)}
    # pending 与 resolved 摘要不得复用（H26 向量对）
    assert _vector("H26")["expected_sha256"] != _vector("H26-RESOLVED")["expected_sha256"]
    # 自身摘要字段排除（防自引用）；实例级数据不入
    assert "unit_definition_hash" not in pending


def test_ai_context_preimage_matches_h27_and_excludes_execution_metadata() -> None:
    preimage = build_ai_context_preimage(_stream_request())
    assert preimage == _vector("H27")["input"]
    for key in ("request_id", "context_hash", "attempt_index", "connect_ms", "total_budget_ms"):
        assert key not in json.dumps(preimage)


def test_ai_params_preimage_matches_h28_and_excludes_call_identity() -> None:
    preimage = build_ai_params_preimage(_tool_call())
    assert preimage == _vector("H28")["input"]
    assert "tool_call_id" not in preimage


def test_design_space_preimage_matches_h22() -> None:
    preimage = build_design_space_preimage(_design_space())
    assert preimage == _vector("H22")["input"]
    # §5.8 排除项：自身身份/基准版本 ID/revision/显示名不入前像
    assert "design_space_id" not in preimage and "revision" not in preimage  # 顶层键排除
    assert set(preimage["base_design_revision"]) == {"process_hash"}
    # 离散档按 canonical 字节序（4000 在 2000 之前：字典序 "4"<"2"? 否——按字节序断言）
    values = preimage["axes"][0]["discrete_values"]
    assert [v["value"] for v in values] == ["2000", "4000"]


def test_design_space_discrete_values_sorted_by_canonical_bytes() -> None:
    space = _design_space().model_copy(update={"axes": (
        _design_space().axes[0].model_copy(update={"discrete_values": (
            EngineeringQuantity(value="9", scale=1, unit="mg/L", dimension="concentration"),
            EngineeringQuantity(value="10", scale=1, unit="mg/L", dimension="concentration"),
        )}),)})
    values = build_design_space_preimage(space)["axes"][0]["discrete_values"]
    assert [v["value"] for v in values] == ["10", "9"]  # "10" < "9" 字节序（数值序陷阱）


def test_approval_context_preimage_matches_h29() -> None:
    preimage = build_approval_context_preimage(_approval_context())
    assert preimage == _vector("H29")["input"]
    assert "approval_context_hash" not in preimage
    assert set(preimage["operation_context"]) == {"project_id", "tool_name", "tool_schema_version"}
