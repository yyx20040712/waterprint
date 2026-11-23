"""boundary/geometry/unit_definition/ai_context/ai_params 等派生前像（WP1 S2b）。

输入:  hashing §5.4（boundary_signature）、§5.5（geometry_fingerprint）、
       §5.6（unit_definition_hash，C-06 六槽位投影）、§5.7（ai_context/
       ai_params）、§5.8（design_space）、§5.9（versioned_spec/method）、
       §4.1（approval_context 域）；ai-contracts §1.5（审批基线前像）、§2.1
输出:  八个派生前像构造器（boundary/geometry/unit_definition/ai_context/
       ai_params/design_space/versioned_spec/method）＋审批基线前像
"""

# ══════════════════════════════════════════════════════════════════
# 规格说明（WP1-b1 S2b，2026-11-23；hashing §5.4～§5.9；C-06 六槽位）
#
# 【公开接口】9 名（TOML 登记；check_structure 双向校验）
#   build_boundary_signature_preimage(list[BoundaryDefinition])：
#     单一数组包裹前像（§5.4）——boundaries[] 按 boundary_key 排序，
#     required_metrics 按 metric_key、ports 按 port_key/stream_type/role；
#     排除 boundary_id/label_zh/数值绑定/验证状态/时间路径。
#   build_geometry_fingerprint_preimage(GeometryFingerprintContext)：
#     instances（instance_id 排序：unit_type/placement/参与投影的
#     CalculateResult 字段引用及内容摘要）＋projection_rule_set＋
#     units/coordinate_basis；排除 ViewState/相机/主题等（§5.5）。
#   build_unit_definition_preimage(UnitTypeDefinition)：六槽位投影
#     （C-06）：descriptor 冻结字段（含 definition_status）＋四类规格
#     引用槽判别（resolved=VersionedSpecRef 三键；pending=PendingSpecRef
#     逐字五键，expected_spec_key=null 原样）＋端口结构＋来源引用；
#     排除 unit_definition_hash 自身（防自引用）与实例级数据（§5.6）。
#   build_ai_context_preimage(ProviderStreamRequest)：model/messages/
#     tools/max_output_tokens；排除 request_id/context_hash/timeout/
#     attempt_index/Provider/凭据/时间（§5.7 第 1 条）。
#   build_ai_params_preimage(ValidatedToolCall)：tool_name/tool_schema_
#     version/规范化参数；排除 tool_call_id 与分片 index（§5.7 第 2 条）。
#   build_design_space_preimage(DesignSpace)：§5.8 固定键序与排除项
#     （base_design_revision 只投影 process_hash；引用数组按三键排序；
#     axes 按 axis_key、fixed_context 按 context_key；每轴 discrete_
#     values 按 canonical(EngineeringQuantity) 字节序排序去重投影）。
#   build_versioned_spec_preimage(FormulaSpec|ParameterSpec|ConstraintSpec|
#     ConditionMappingSpec)：{schema_version,kind,spec}——投影排除
#     spec_hash/content_hash 自身（§5.9）。
#   build_method_preimage(MethodSelection)：{schema_version,method_key,
#     method_version}；排除 method_hash 自身（§5.9）。
#   build_approval_context_preimage(ApprovalContextVersion)：refs 各条
#     三键投影按 (object_kind,object_id) 排序＋operation_context 三键
#     （ai §1.5；approval_context 域）；approval_context_hash 自身不入前像。
#
# 【行为规格】
#   R1 摘要归 hash_semantic 调用方；本层只产出规范化 JsonObject。
#   R2 无 float：模型面排除＋摘要侧兜底。
#   R3 PendingSpecRef 不进 versioned_spec/evaluation 闭包（引用式 pending
#      仅存在于 unit_definition 六槽位投影，§5.6）。
#
# 【测试要求】tests/contracts/test_derived_preimages.py（镜像件；六槽位
#   投影/前像排除/离散档字节序）。
# 【参照】hashing §5.4～§5.9/§4.1；ai §1.5/§2.1；integration-notes §7.9
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

from typing import Any

from waterprint.contracts.ai_approval import ApprovalContextVersion
from waterprint.contracts.ai_schema import ValidatedToolCall
from waterprint.contracts.canonical_json import canonicalize_json
from waterprint.contracts.condition_plan import DesignSpace
from waterprint.contracts.design_schema import BoundaryDefinition, MethodSelection
from waterprint.contracts.engineering_quantity import EngineeringQuantity
from waterprint.contracts.evaluation_specs import (
    ConditionMappingSpec,
    ConstraintSpec,
    FormulaSpec,
    ParameterSpec,
)
from waterprint.contracts.provider_adapter import ProviderStreamRequest
from waterprint.contracts.schema_common import JsonObject, VersionedSpecRef
from waterprint.contracts.spatial_schema import GeometryFingerprintContext
from waterprint.contracts.unit_registry import PendingSpecRef, UnitTypeDefinition

__all__ = [
    "build_ai_context_preimage",
    "build_ai_params_preimage",
    "build_approval_context_preimage",
    "build_boundary_signature_preimage",
    "build_design_space_preimage",
    "build_geometry_fingerprint_preimage",
    "build_method_preimage",
    "build_unit_definition_preimage",
    "build_versioned_spec_preimage",
]


def _dump(value: Any) -> Any:
    return value.model_dump(mode="json")


def _spec_ref(ref: VersionedSpecRef) -> dict[str, Any]:
    return {"spec_key": ref.spec_key, "version": ref.version, "spec_hash": ref.spec_hash}


def build_boundary_signature_preimage(
    value: list[BoundaryDefinition] | tuple[BoundaryDefinition, ...],
) -> JsonObject:
    """boundary_signature 前像（hashing §5.4）：多边界单一数组包裹。"""
    return {
        "schema_version": "boundary_signature_preimage/v1",
        "boundaries": [
            {
                "boundary_key": boundary.boundary_key,
                "direction": boundary.direction,
                "required_metrics": [
                    {"metric_key": metric.metric_key, "unit": metric.unit}
                    for metric in sorted(boundary.required_metrics, key=lambda m: m.metric_key)
                ],
                "ports": [
                    {
                        "port_key": port.port_key,
                        "stream_type": port.stream_type,
                        "role": port.role,
                    }
                    for port in sorted(
                        boundary.ports,
                        key=lambda p: (p.port_key, p.stream_type, p.role),
                    )
                ],
            }
            for boundary in sorted(value, key=lambda b: b.boundary_key)
        ],
    }


def build_geometry_fingerprint_preimage(value: GeometryFingerprintContext) -> JsonObject:
    """geometry_fingerprint 前像（hashing §5.5）：冻结几何来源绑定。"""
    return {
        "schema_version": "geometry_fingerprint_preimage/v1",
        "instances": [
            {
                "instance_id": instance.instance_id,
                "unit_type": instance.unit_type,
                "placement": _dump(instance.placement),
                "result_content_digest": value.result_content_digests.get(instance.instance_id),
            }
            for instance in sorted(value.projection.instances, key=lambda i: i.instance_id)
        ],
        "projection_rule_set": _spec_ref(value.projection.projection_rule_set),
        "units": _dump(value.projection.units),
        "coordinate_basis": _dump(value.projection.coordinate_basis),
    }


def _pending_ref(ref: PendingSpecRef) -> dict[str, Any]:
    """PendingSpecRef 逐字五键投影（hashing §5.6 第 3 项；null 原样保留）。"""
    pending: dict[str, Any] = _dump(ref)
    return pending


def build_unit_definition_preimage(value: UnitTypeDefinition) -> JsonObject:
    """unit_definition_hash 前像（hashing §5.6；C-06 六槽位投影）。

    descriptor 冻结字段排除 unit_definition_hash 自身（防自引用）；
    四类规格引用槽按判别投影；端口结构与来源引用按自身字段投影。
    """
    return {
        "schema_version": "unit_definition_preimage/v1",
        "unit_type": value.unit_type,
        "registry_version": value.registry_version,
        "business_line": value.business_line,
        "definition_status": value.definition_status,
        "label_zh": value.label_zh,
        "parameter_spec_refs": [
            _spec_ref(ref) if isinstance(ref, VersionedSpecRef) else _pending_ref(ref)
            for ref in value.parameter_spec_refs
        ],
        "formula_spec_refs": [
            _spec_ref(ref) if isinstance(ref, VersionedSpecRef) else _pending_ref(ref)
            for ref in value.formula_spec_refs
        ],
        "constraint_spec_refs": [
            _spec_ref(ref) if isinstance(ref, VersionedSpecRef) else _pending_ref(ref)
            for ref in value.constraint_spec_refs
        ],
        "condition_mapping_spec_refs": [
            _spec_ref(ref) if isinstance(ref, VersionedSpecRef) else _pending_ref(ref)
            for ref in value.condition_mapping_spec_refs
        ],
        "ports": [_dump(port) for port in value.ports],
        "source_refs": [_dump(source) for source in value.source_refs],
    }


def build_ai_context_preimage(value: ProviderStreamRequest) -> JsonObject:
    """ai_context 前像（hashing §5.7 第 1 条）：Provider 请求上下文。"""
    return {
        "schema_version": "ai_context_preimage/v1",
        "model": value.model,
        "messages": [_dump(message) for message in value.messages],
        "tools": [_dump(tool) for tool in value.tools],
        "max_output_tokens": value.max_output_tokens,
    }


def build_ai_params_preimage(value: ValidatedToolCall) -> JsonObject:
    """ai_params 前像（hashing §5.7 第 2 条）：规范化工具参数。"""
    return {
        "schema_version": "ai_params_preimage/v1",
        "tool_name": value.tool_name,
        "tool_schema_version": value.tool_schema_version,
        "parameters": dict(value.parameters),
    }


def _quantity_sort_key(quantity: EngineeringQuantity) -> bytes:
    """离散档排序键：canonical(EngineeringQuantity) UTF-8 字节序（§5.8 第 3 项）。"""
    return canonicalize_json(quantity.model_dump(mode="json"))


def build_design_space_preimage(value: DesignSpace) -> JsonObject:
    """design_space 前像（hashing §5.8 固定键序与排除项）。"""
    return {
        "schema_version": "design_space_preimage/v1",
        "base_design_revision": {"process_hash": value.base_design_revision.process_hash},
        "allowed_template_refs": [
            _spec_ref(ref)
            for ref in sorted(
                value.allowed_template_refs,
                key=lambda r: (r.spec_key, r.version, r.spec_hash),
            )
        ],
        "allowed_topology_operation_refs": [
            _spec_ref(ref)
            for ref in sorted(
                value.allowed_topology_operation_refs,
                key=lambda r: (r.spec_key, r.version, r.spec_hash),
            )
        ],
        "axes": [
            {
                "axis_key": axis.axis_key,
                "parameter_spec": _spec_ref(axis.parameter_spec),
                "target_kind": axis.target_kind,
                "instance_id": axis.instance_id,
                "parameter_key": axis.parameter_key,
                "discrete_values": [
                    quantity.model_dump(mode="json")
                    for quantity in sorted(axis.discrete_values, key=_quantity_sort_key)
                ],
            }
            for axis in sorted(value.axes, key=lambda a: a.axis_key)
        ],
        "fixed_context": [
            {"context_key": binding.context_key, "value": _dump(binding.value)}
            for binding in sorted(value.fixed_context, key=lambda b: b.context_key)
        ],
        "boundary_signature": value.boundary_signature,
        "boundary_spec_refs": [
            _spec_ref(ref)
            for ref in sorted(
                value.boundary_spec_refs,
                key=lambda r: (r.spec_key, r.version, r.spec_hash),
            )
        ],
        "specification_refs": [
            _spec_ref(ref)
            for ref in sorted(
                value.specification_refs,
                key=lambda r: (r.spec_key, r.version, r.spec_hash),
            )
        ],
    }


def build_versioned_spec_preimage(
    value: FormulaSpec | ParameterSpec | ConstraintSpec | ConditionMappingSpec,
) -> JsonObject:
    """versioned_spec 前像（hashing §5.9）：投影排除自身摘要字段。"""
    if isinstance(value, FormulaSpec):
        kind = "formula"
        spec: dict[str, Any] = {
            "spec_key": value.spec_key,
            "version": value.version,
            "controlled_entrypoint": value.controlled_entrypoint,
            "inputs": [_dump(io) for io in value.inputs],
            "outputs": [_dump(io) for io in value.outputs],
            "dependencies": [
                _spec_ref(ref)
                for ref in sorted(
                    value.dependencies,
                    key=lambda r: (r.spec_key, r.version, r.spec_hash),
                )
            ],
            "sources": [_dump(source) for source in value.sources],
            "applicability": _dump(value.applicability),
            "verification_requirements": [
                _dump(requirement) for requirement in value.verification_requirements
            ],
        }
    elif isinstance(value, ParameterSpec):
        kind = "parameter"

        def _leaf(item: Any) -> Any:
            if hasattr(item, "model_dump"):
                dumped: Any = _dump(item)
                return dumped
            return item

        if value.discrete_values is None:
            discrete: Any = None
        elif value.data_type == "quantity":
            quantities = [q for q in value.discrete_values
                          if isinstance(q, EngineeringQuantity)]
            discrete = [
                item.model_dump(mode="json")
                for item in sorted(quantities, key=_quantity_sort_key)
            ]
        else:
            discrete = list(value.discrete_values)
        spec = {
            "spec_key": value.spec_key,
            "version": value.version,
            "data_type": value.data_type,
            "unit": value.unit,
            "value_range": _dump(value.value_range) if value.value_range is not None else None,
            "default": (
                {"value": _leaf(value.default.value), "source": _dump(value.default.source)}
                if value.default is not None
                else None
            ),
            "role": value.role,
            "explorable": value.explorable,
            "discrete_values": discrete,
            "sources": [_dump(source) for source in value.sources],
            "missing_policy": value.missing_policy,
        }
    elif isinstance(value, ConstraintSpec):
        kind = "constraint"
        spec = {
            "spec_key": value.spec_key,
            "version": value.version,
            "observed_field_id": value.observed_field_id,
            "threshold": _dump(value.threshold),
            "unit": value.unit,
            "direction": value.direction,
            "tolerance": _dump(value.tolerance),
            "applicability": _dump(value.applicability),
            "strength": value.strength,
            "missing_value_policy": value.missing_value_policy,
            "sources": [_dump(source) for source in value.sources],
        }
    else:
        kind = "condition_mapping"
        spec = {
            "schema_version": value.schema_version,
            "spec_key": value.spec_key,
            "version": value.version,
            "selector": _dump(value.selector),
            "target_parameter": _spec_ref(value.target_parameter),
            "expression": _dump(value.expression),
            "unit": value.unit,
            "quantity_policy_ref": _dump(value.quantity_policy_ref)
            if value.quantity_policy_ref is not None
            else None,
            "source_ref": _dump(value.source_ref),
            "applicability": _dump(value.applicability),
        }
    return {"schema_version": "versioned_spec_preimage/v1", "kind": kind, "spec": spec}


def build_method_preimage(value: MethodSelection) -> JsonObject:
    """method 前像（hashing §5.9 末段）：绑定方法选择键与版本。"""
    return {
        "schema_version": "method_preimage/v1",
        "method_key": value.method_key,
        "method_version": value.method_version,
    }


def build_approval_context_preimage(value: ApprovalContextVersion) -> JsonObject:
    """审批基线前像（hashing §4.1 approval_context 域；ai §1.5）。

    refs 每条只投影 {object_kind,object_id,content_hash}（ApprovalContext-
    Version 已保证 content_hash 非 null），按 (object_kind,object_id)
    排序、重复拒绝（模型层已执法）；operation_context 只投影三键；
    approval_context_hash 自身不入前像。
    """
    return {
        "schema_version": "approval_context_preimage/v1",
        "refs": [
            {
                "object_kind": ref.object_kind,
                "object_id": ref.object_id,
                "content_hash": ref.content_hash,
            }
            for ref in sorted(value.refs, key=lambda r: (r.object_kind, r.object_id))
        ],
        "operation_context": {
            "project_id": value.operation_context.project_id,
            "tool_name": value.operation_context.tool_name,
            "tool_schema_version": value.operation_context.tool_schema_version,
        },
    }
