"""build_process_preimage 与 build_case_preimage（WP1 S2b）。

输入:  hashing §5.1（process_hash/case_hash 前像字段组与排除列）、
       §4.2（前像共同约束）、§5 开头（稳定语义标识入前像规则）；
       domain-schemas §4/§5（S2a 模型为叶路径真源）
输出:  build_process_preimage(DesignRevision)/build_case_preimage(CaseVersion)
       -> JsonObject（canonical 化与摘要归 hash_semantic 调用方）
"""

# ══════════════════════════════════════════════════════════════════
# 规格说明（WP1-b1 S2b，2026-11-23；hashing §5.1/§4.2；H-R07/R08）
#
# 【公开接口】2 名（TOML 登记；check_structure 双向校验）
#   build_process_preimage(value: DesignRevision) -> JsonObject：
#     schema_version="process_hash_preimage/v1"；纳入 instances（按
#     instance_id 排序：unit_type、参数规范形、installation）、edges
#     （按 edge_id 稳定语义键排序）、boundaries（按 boundary_id）、
#     method_selections（按 method_key）、process_assumptions。
#     排除 design/revision 数据库 ID、项目名、显示 label、Draft/
#     ViewState、创建时间、进水/出水 Case 值、boundary_id/label_zh
#     （§5.1/§5.4 边界键规则——boundary 前像走 boundary_signature 摘要）。
#   build_case_preimage(value: CaseVersion) -> JsonObject：
#     schema_version="case_hash_preimage/v1"；纳入 boundary_signature
#     （摘要值本身）、influent/effluent_bindings（按 boundary_key）、
#     discharge_standard.snapshot 语义内容（含 limits，排除快照内
#     standard_set_id 与 created_at/created_by）、project_constraints
#     （按 constraint_key/version）、evaluation_metrics（按 metric_key）、
#     optimization_objectives（按 metric_key）。
#     排除 Case/Project 数据库 ID 与名称、验证状态/人员/日期、单元公式
#     副本、ViewState。
#
# 【行为规格】
#   R1 前像是明确枚举的规范化语义字段对象，不哈希整条记录（H-R07）；
#      投影经 model_dump(mode="json")（EngineeringQuantity 单形状随模型）。
#   R2 无序集合按稳定业务键排序；有序数组（bindings/limits）保持
#      Schema 声明顺序（hashing §2.3 规则 2/3）。
#   R3 稳定语义标识（instance_id/edge_id/boundary_id/registry_version/
#      spec_key）入前像；数据库代主键/请求/幂等 ID/时间/路径不入。
#
# 【测试要求】tests/contracts/test_preimages_design.py（镜像件；键序/
#   排除项/同对象幂等）。
# 【参照】hashing §4.2/§5.1；domain §4/§5
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

from typing import Any, cast

from waterprint.contracts.case_schema import CaseVersion
from waterprint.contracts.design_schema import DesignRevision
from waterprint.contracts.schema_common import JsonObject

__all__ = ["build_case_preimage", "build_process_preimage"]


def _dump(value: Any) -> Any:
    """JSON 投影：模型走 model_dump；裸容器（FrozenMapping/tuple）递归展开。"""
    if hasattr(value, "model_dump"):
        return value.model_dump(mode="json")
    if isinstance(value, dict):
        return {key: _dump(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_dump(item) for item in value]
    return value


def _boundaries_projection(value: DesignRevision) -> list[dict[str, Any]]:
    """boundaries 按 boundary_id 排序投影（接口结构归 boundary_signature 域）。"""
    return [
        {
            "boundary_id": boundary.boundary_id,
            "boundary_key": boundary.boundary_key,
            "direction": boundary.direction,
            "required_metrics": [
                {"metric_key": metric.metric_key, "unit": metric.unit}
                for metric in sorted(boundary.required_metrics, key=lambda m: m.metric_key)
            ],
        }
        for boundary in sorted(value.boundaries, key=lambda b: b.boundary_id)
    ]


def build_process_preimage(value: DesignRevision) -> JsonObject:
    """process_hash 前像（hashing §5.1 第一行）。"""
    return {
        "schema_version": "process_hash_preimage/v1",
        "instances": [
            {
                "instance_id": unit.instance_id,
                "unit_type": unit.unit_type,
                "registry_version": unit.registry_version,
                "parameters": _dump(unit.parameters),
                "installation": _dump(unit.installation),
            }
            for unit in sorted(value.instances, key=lambda u: u.instance_id)
        ],
        "edges": [
            _dump(edge)
            for edge in sorted(value.edges, key=lambda e: e.edge_id)
        ],
        "boundaries": _boundaries_projection(value),
        "method_selections": [
            _dump(method)
            for method in sorted(value.method_selections, key=lambda m: m.method_key)
        ],
        "process_assumptions": _dump(value.process_assumptions),
    }


def _snapshot_projection(value: CaseVersion) -> dict[str, Any] | None:
    """排放快照语义内容：排除 standard_set_id 与 created_at/created_by（§5.1）。"""
    snapshot = value.discharge_standard.snapshot
    if snapshot is None:
        return None
    return {
        "binding_entries": [_dump(entry) for entry in snapshot.binding_entries],
        "limits": [_dump(limit) for limit in snapshot.limits],
        "receiving_water": (
            _dump(snapshot.receiving_water) if snapshot.receiving_water is not None else None
        ),
        "applicability_reason": snapshot.applicability_reason,
        "adjudication": [_dump(record) for record in snapshot.adjudication],
    }


def _bindings_projection(
    bindings: tuple[Any, ...],
) -> list[dict[str, Any]]:
    """边界值绑定按 boundary_key 排序（§5.1 排序键列）。"""
    return [
        {"boundary_key": binding.boundary_key, "values": _dump(binding.values)}
        for binding in sorted(bindings, key=lambda b: b.boundary_key)
    ]


def build_case_preimage(value: CaseVersion) -> JsonObject:
    """case_hash 前像（hashing §5.1 第二行）。"""
    return cast(JsonObject, {
        "schema_version": "case_hash_preimage/v1",
        "boundary_signature": value.boundary_signature,
        "influent_bindings": _bindings_projection(value.influent_bindings),
        "effluent_bindings": _bindings_projection(value.effluent_bindings),
        "discharge_standard": _snapshot_projection(value),
        "project_constraints": [
            _dump(constraint)
            for constraint in sorted(
                value.project_constraints,
                key=lambda c: (c.constraint_key, c.constraint_version),
            )
        ],
        "evaluation_metrics": [
            _dump(metric)
            for metric in sorted(value.evaluation_metrics, key=lambda m: m.metric_key)
        ],
        "optimization_objectives": [
            _dump(objective)
            for objective in sorted(value.optimization_objectives, key=lambda o: o.metric_key)
        ],
    })
