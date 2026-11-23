"""完整有序 2+k ConditionPlan、两种工况判别模型与 DesignSpace（WP1 S2a）。

输入:  domain-schemas §7～§7.4（ConditionPlan/BaseCondition/NMinusOne
       Condition/有序性与完整性不变量/DesignSpace 族）；ADR 切换 §2.3
输出:  ConditionPlan 判别联合计划；DesignSpace/DesignSpaceRef/
       DesignSpaceAxis/FixedContextBinding 不可变探索空间模型
"""

# ══════════════════════════════════════════════════════════════════
# 规格说明（WP1-b1 S2a，2026-11-23；domain §7/§7.1～§7.4）
#
# 【公开接口】7 名（TOML 登记；check_structure 双向校验）
#   BaseCondition{condition_key,entry_type,flow_case}/NMinusOneCondition
#     {condition_key,entry_type,base_flow_case,instance_id}：entry_type
#     判别联合（DS-P05），condition_key 派生键（design/avg/
#     n_minus_1:<ordinal>），不接受任意别名。
#   ConditionPlan{schema_version,conditions}：Run 内不可变值对象（§12.4.1
#     frozen）；conditions 按 §7.3 有序性/完整性校验。
#   DesignSpace 族（§7.4，落点裁定=本文件）：11 字段封闭模型＋
#     DesignSpaceRef 三字段＋DesignSpaceAxis/FixedContextBinding。
#
# 【行为规格】
#   R1 全模型 extra=forbid＋frozen＋strict；判别字段 entry_type/
#      target_kind/flow_case/base_flow_case 必填禁 default（IP-D07）。
#   R2 §7.3 有序性与完整性（DS-P05）：conditions[0]/[1] 分别为 design/
#      avg 基线且各出现一次；后续 k 条 n−1：同 instance_id 不重复、
#      condition_key 与序号一致（n_minus_1:1..k 连续）；不展开 2^n、
#      不静默删减为两基线（长度恰 2+k）。n−1 条目不含 InstallationScale
#      （R5 §7.3 第 5 条——模型无该字段即结构性保证）。
#   R3 §7.4 封闭性：DesignSpace 全字段必填、无开放 dict；模板/拓扑
#      操作/规格引用按 spec_key/version/spec_hash 唯一；axes.axis_key、
#      fixed_context.context_key 唯一；axis 的 instance_id 与 target_kind
#      恰好对应（instance_parameter ⇒ 非 null；process_assumption ⇒ null）。
#   R4 discrete_values 非空、元素 value 非 null（unknown 不是可计算离散
#      档）且无重复（重复判别按四字段规范形）。
#   R5 依赖仅 L0 下游：schema_common/engineering_quantity/design_schema
#      （ParameterValue）。
#
# 【测试要求】tests/contracts/test_condition_plan.py（镜像件；含 H24
#   有序性缺陷探针的 Schema 面——conditions 保持数组原序，不按键重排）。
# 【参照】domain-schemas §7/§7.3/§7.4；hashing §5.1/§5.8；ADR-032
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

from typing import Annotated, Final, Literal

from pydantic import Field, model_validator

from waterprint.contracts.design_schema import ParameterValue
from waterprint.contracts.engineering_quantity import EngineeringQuantity
from waterprint.contracts.schema_common import (
    DesignRevisionRef,
    HashHex,
    Id,
    SchemaVersion,
    StrictFrozenModel,
    VersionedSpecRef,
)

__all__ = [
    "BaseCondition",
    "ConditionPlan",
    "DesignSpace",
    "DesignSpaceAxis",
    "DesignSpaceRef",
    "FixedContextBinding",
    "NMinusOneCondition",
]


class BaseCondition(StrictFrozenModel):
    """全局基线工况（§7.1）：design/avg 两档。"""

    condition_key: Literal["design", "avg"]
    entry_type: Literal["base"]
    flow_case: Literal["design", "avg"]

    @model_validator(mode="after")
    def _check_key_matches_case(self) -> BaseCondition:
        if self.condition_key != self.flow_case:
            raise ValueError("BaseCondition.condition_key 必须与 flow_case 相同（§7.1）")
        return self


class NMinusOneCondition(StrictFrozenModel):
    """单实例停运工况（§7.2）：ordinal 从 1 起顺序号，不是实例 ID。"""

    condition_key: Annotated[str, Field(pattern=r"^n_minus_1:[1-9][0-9]*$")]
    entry_type: Literal["n_minus_1"]
    base_flow_case: Literal["design", "avg"]
    instance_id: Id


_ConditionEntry = BaseCondition | NMinusOneCondition
# §7.3 第 1 条：完整计划下限=design+avg 两基线（2+k 的 2；Final 常量化解比较面字面量）
_MIN_BASELINE_COUNT: Final[int] = 2


class ConditionPlan(StrictFrozenModel):
    """完整有序 2+k 工况计划（§7）：Run 内不可变值对象。"""

    schema_version: SchemaVersion
    conditions: tuple[_ConditionEntry, ...]

    @model_validator(mode="after")
    def _check_order_and_completeness(self) -> ConditionPlan:
        entries = self.conditions
        if len(entries) < _MIN_BASELINE_COUNT:
            raise ValueError("conditions 长度必须为 2+k（不得静默删减为两基线，§7.3）")
        if not isinstance(entries[0], BaseCondition) or entries[0].flow_case != "design":
            raise ValueError("conditions[0] 必须为 design 基线（§7.3 第 1 条）")
        if not isinstance(entries[1], BaseCondition) or entries[1].flow_case != "avg":
            raise ValueError("conditions[1] 必须为 avg 基线（§7.3 第 1 条）")
        design_count = sum(
            1
            for entry in entries
            if isinstance(entry, BaseCondition) and entry.flow_case == "design"
        )
        avg_count = sum(
            1
            for entry in entries
            if isinstance(entry, BaseCondition) and entry.flow_case == "avg"
        )
        if design_count != 1 or avg_count != 1:
            raise ValueError("design/avg 基线必须各出现一次（§7.3 第 1 条）")
        n_minus_one = entries[2:]
        instance_ids = [
            entry.instance_id
            for entry in n_minus_one
            if isinstance(entry, NMinusOneCondition)
        ]
        if len(instance_ids) != len(set(instance_ids)):
            raise ValueError("同一 instance_id 的 n−1 条目不得重复（§7.3 第 2 条）")
        for ordinal, entry in enumerate(n_minus_one, start=1):
            if entry.condition_key != f"n_minus_1:{ordinal}":
                raise ValueError(
                    f"n−1 条目 condition_key 必须与顺序号一致：期望 n_minus_1:{ordinal}，"
                    f"实际 {entry.condition_key}（§7.2/§7.3 第 3 条）"
                )
        return self


class DesignSpaceRef(StrictFrozenModel):
    """DesignSpace 显式引用（§7.4）：不解析浮动头。"""

    design_space_id: Id
    revision: Annotated[int, Field(ge=1)]
    design_space_hash: HashHex


class DesignSpaceAxis(StrictFrozenModel):
    """变量轴（§7.4）：目标类型判别；离散域非空且无重复。"""

    axis_key: str
    parameter_spec: VersionedSpecRef
    target_kind: Literal["instance_parameter", "process_assumption"]
    instance_id: Id | None
    parameter_key: str
    discrete_values: tuple[EngineeringQuantity, ...]

    @model_validator(mode="after")
    def _check_axis_shape(self) -> DesignSpaceAxis:
        if self.target_kind == "instance_parameter" and self.instance_id is None:
            raise ValueError("target_kind=instance_parameter 时 instance_id 必填（§7.4）")
        if self.target_kind == "process_assumption" and self.instance_id is not None:
            raise ValueError("target_kind=process_assumption 时 instance_id 必须为 null（§7.4）")
        if not self.discrete_values:
            raise ValueError("discrete_values 非空（空轴显式不入 axes，§7.4）")
        seen: set[tuple[str | None, int, str, str]] = set()
        for quantity in self.discrete_values:
            if quantity.value is None:
                raise ValueError("离散档 value 必须非 null（unknown 不是可计算离散档，§7.4）")
            key = (quantity.value, quantity.scale, quantity.unit, quantity.dimension)
            if key in seen:
                raise ValueError("discrete_values 不得重复（§7.4）")
            seen.add(key)
        return self


class FixedContextBinding(StrictFrozenModel):
    """固定上下文绑定（§7.4）：数值分支必须为 EngineeringQuantity 规范形。"""

    context_key: str
    value: ParameterValue


def _unique_spec_refs(
    refs: tuple[VersionedSpecRef, ...], field_name: str
) -> None:
    keys = [(ref.spec_key, ref.version, ref.spec_hash) for ref in refs]
    if len(keys) != len(set(keys)):
        raise ValueError(f"{field_name} 按 spec_key/version/spec_hash 必须唯一（§7.4）")


class DesignSpace(StrictFrozenModel):
    """显式冻结的探索空间（§7.4）：封闭 Schema，无开放 dict。"""

    schema_version: SchemaVersion
    design_space_id: Id
    revision: Annotated[int, Field(ge=1)]
    design_space_hash: HashHex
    base_design_revision: DesignRevisionRef
    allowed_template_refs: tuple[VersionedSpecRef, ...]
    allowed_topology_operation_refs: tuple[VersionedSpecRef, ...]
    axes: tuple[DesignSpaceAxis, ...]
    fixed_context: tuple[FixedContextBinding, ...]
    boundary_signature: HashHex
    boundary_spec_refs: tuple[VersionedSpecRef, ...]
    specification_refs: tuple[VersionedSpecRef, ...]

    @model_validator(mode="after")
    def _check_uniqueness(self) -> DesignSpace:
        _unique_spec_refs(self.allowed_template_refs, "allowed_template_refs")
        _unique_spec_refs(self.allowed_topology_operation_refs, "allowed_topology_operation_refs")
        _unique_spec_refs(self.boundary_spec_refs, "boundary_spec_refs")
        _unique_spec_refs(self.specification_refs, "specification_refs")
        axis_keys = [axis.axis_key for axis in self.axes]
        if len(axis_keys) != len(set(axis_keys)):
            raise ValueError("axes.axis_key 必须唯一（§7.4）")
        context_keys = [binding.context_key for binding in self.fixed_context]
        if len(context_keys) != len(set(context_keys)):
            raise ValueError("fixed_context.context_key 必须唯一（§7.4）")
        return self
