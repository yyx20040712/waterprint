"""Case、CaseVersion、边界值、排放标准快照与评价意图（WP1 S2a）。

输入:  domain-schemas §3.3（Case）、§5～§5.3（CaseVersion/BoundaryValue
       Binding/排放标准快照/项目约束与评价意图）
输出:  Case 可变聚合；CaseVersion 与 BoundaryValueBinding/
       DischargeStandardBinding/EffluentStandardSnapshot/StandardBinding
       Entry/AmendmentBinding/SourceReference/StandardLimit/ReceivingWater
       Binding/AdjudicationRecord/ProjectConstraint/EvaluationMetric/
       OptimizationObjective 严格模型
"""

# ══════════════════════════════════════════════════════════════════
# 规格说明（WP1-b1 S2a，2026-11-23；domain §3.3/§5.1～§5.3/§12.4）
#
# 【公开接口】14 名（TOML 登记；check_structure 双向校验）
#   Case：可变聚合（§12.4.3 例外，StrictMutableModel）；CaseVersion：
#     不可变版本记录（§12.4.1 frozen），事件载荷版本字段名=revision
#     （§5 a6 注记）。
#   排放快照族（§5.2）：DischargeStandardBinding{status,snapshot}——
#     status=bound ⇒ snapshot 非 null，not_applicable/unknown ⇒ null
#     （null 不单独承担 unknown 语义，DS-P02）；EffluentStandardSnapshot
#     十字段；StandardBindingEntry/AmendmentBinding/SourceReference/
#     StandardLimit/ReceivingWaterBinding/AdjudicationRecord 逐字段表。
#   评价意图（§5.3）：ProjectConstraint/EvaluationMetric/
#     OptimizationObjective（definition=VersionedSpecRef）。
#
# 【行为规格】
#   R1 全模型 extra=forbid＋strict；CaseVersion 及嵌套值对象 frozen；
#      判别/枚举字段（status/source_level/sense 等）必填禁 default。
#   R2 唯一性（§5 字段表注）：influent/effluent_bindings 各自
#      boundary_key 唯一；evaluation_metrics 与 optimization_objectives
#      各自 metric_key 唯一；optimization_objectives.metric_key 必须
#      存在于 evaluation_metrics（§5.3）。
#   R3 AdjudicationRecord.selected_candidate_indices 为 candidates 的
#      合法下标且至少一项（§5.2）；无同下标重复。
#   R4 标准文本 verification 状态不在快照（§5 开篇，归 VerificationRecord
#      域）；created_at/created_by/standard_set_id 不入 case_hash 语义
#      （hashing §5.1，由前像构造器执行）。
#   R5 深不可变容器：list/dict 字段一律 tuple/FrozenMapping。
#
# 【测试要求】tests/contracts/test_case_schema.py（镜像件）。
# 【参照】domain-schemas §3.3/§5/§6；hashing §5.1；wp0/discharge-binding
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import Field, StringConstraints, model_validator

from waterprint.contracts.design_schema import ParameterValue
from waterprint.contracts.engineering_quantity import EngineeringQuantity
from waterprint.contracts.schema_common import (
    Date,
    FrozenMapping,
    HashHex,
    Id,
    SchemaVersion,
    StrictFrozenModel,
    StrictMutableModel,
    Timestamp,
    Version,
    VersionedSpecRef,
)

__all__ = [
    "AdjudicationRecord",
    "AmendmentBinding",
    "BoundaryValueBinding",
    "Case",
    "CaseVersion",
    "DischargeStandardBinding",
    "EffluentStandardSnapshot",
    "EvaluationMetric",
    "OptimizationObjective",
    "ProjectConstraint",
    "ReceivingWaterBinding",
    "SourceReference",
    "StandardBindingEntry",
    "StandardLimit",
]

_NonEmpty = Annotated[str, StringConstraints(min_length=1)]


class Case(StrictMutableModel):
    """稳定案例身份与版本头（§3.3）。"""

    schema_version: SchemaVersion
    case_id: Id
    project_id: Id
    label_zh: _NonEmpty
    case_version_ids: list[Id]
    head_revision: int | None
    created_at: Timestamp
    updated_at: Timestamp

    @model_validator(mode="after")
    def _check_head(self) -> Case:
        if self.head_revision is not None and self.head_revision < 1:
            raise ValueError("head_revision 为正整数或 null")
        return self


class BoundaryValueBinding(StrictFrozenModel):
    """边界值绑定（§5.1）：经签名匹配解析到唯一 BoundaryDefinition。"""

    boundary_key: str
    values: FrozenMapping[str, EngineeringQuantity]


class SourceReference(StrictFrozenModel):
    """标准来源定位（§5.2）：只携带定位，不携带验证状态。"""

    registry_key: str
    notice_number: str | None
    clause: str | None
    table: str | None
    page: str | None


class AmendmentBinding(StrictFrozenModel):
    """修改单绑定（§5.2）：显式选择组合，适用性不自动判定。"""

    notice_number: str
    version: Version
    effective_date: Date
    source_refs: tuple[SourceReference, ...]

    @model_validator(mode="after")
    def _check_refs(self) -> AmendmentBinding:
        if not self.source_refs:
            raise ValueError("source_refs 为非空数组（§5.2）")
        return self


class StandardBindingEntry(StrictFrozenModel):
    """标准绑定条目（§5.2）：层级不表示优先级。"""

    source_level: Literal[
        "project_approval", "local_standard", "national_standard", "receiving_water"
    ]
    standard_number: str
    standard_version: Version
    amendments: tuple[AmendmentBinding, ...]
    effective_date: Date
    source_refs: tuple[SourceReference, ...]

    @model_validator(mode="after")
    def _check_refs(self) -> StandardBindingEntry:
        if not self.source_refs:
            raise ValueError("source_refs 为非空数组（§5.2）")
        return self


class StandardLimit(StrictFrozenModel):
    """标准限值（§5.2）：缺值保持 unknown（value=null），不补零。"""

    metric_key: str
    value: EngineeringQuantity
    source: SourceReference


class ReceivingWaterBinding(StrictFrozenModel):
    """受纳水体绑定（§5.2）：不从项目名称推断类别。"""

    category: str
    source: SourceReference


class AdjudicationRecord(StrictFrozenModel):
    """冲突裁定记录（§5.2）：以快照内位置表达选中项，不以 ID 入语义哈希。"""

    candidates: tuple[StandardBindingEntry, ...]
    selected_candidate_indices: tuple[Annotated[int, Field(ge=0)], ...]
    adjudicated_by: _NonEmpty
    adjudicated_at: Timestamp
    reason: _NonEmpty

    @model_validator(mode="after")
    def _check_selection(self) -> AdjudicationRecord:
        if not self.candidates:
            raise ValueError("candidates 为非空数组（§5.2）")
        if not self.selected_candidate_indices:
            raise ValueError("selected_candidate_indices 至少一项（§5.2）")
        if len(set(self.selected_candidate_indices)) != len(self.selected_candidate_indices):
            raise ValueError("selected_candidate_indices 不得重复")
        for index in self.selected_candidate_indices:
            if index >= len(self.candidates):
                raise ValueError(
                    f"selected_candidate_indices 越界：{index} ≥ {len(self.candidates)}"
                )
        return self


class EffluentStandardSnapshot(StrictFrozenModel):
    """排放标准与限值快照（§5.2）：冻结采用组合与限值，不自动取严取宽。"""

    standard_set_id: Id
    binding_entries: tuple[StandardBindingEntry, ...]
    limits: tuple[StandardLimit, ...]
    receiving_water: ReceivingWaterBinding | None
    applicability_reason: _NonEmpty
    adjudication: tuple[AdjudicationRecord, ...]
    created_at: Timestamp
    created_by: _NonEmpty

    @model_validator(mode="after")
    def _check_entries(self) -> EffluentStandardSnapshot:
        if not self.binding_entries:
            raise ValueError("binding_entries 为非空数组（§5.2）")
        return self


class DischargeStandardBinding(StrictFrozenModel):
    """排放标准绑定（§5.2）：status 判别，null 不单独承担 unknown 语义。"""

    status: Literal["bound", "not_applicable", "unknown"]
    snapshot: EffluentStandardSnapshot | None

    @model_validator(mode="after")
    def _check_status_shape(self) -> DischargeStandardBinding:
        if self.status == "bound" and self.snapshot is None:
            raise ValueError("status=bound 时 snapshot 必须非 null（§5.2）")
        if self.status != "bound" and self.snapshot is not None:
            raise ValueError("status≠bound 时 snapshot 必须为 null（§5.2）")
        return self


class ProjectConstraint(StrictFrozenModel):
    """项目级约束（§5.3）：引用规格，不复制公式。"""

    constraint_key: str
    constraint_version: Version
    arguments: FrozenMapping[str, ParameterValue]
    enabled: bool


class EvaluationMetric(StrictFrozenModel):
    """评价指标意图（§5.3）：definition 绑定共同终评语义。"""

    metric_key: str
    label_zh: _NonEmpty
    unit: str
    required: bool
    definition: VersionedSpecRef


class OptimizationObjective(StrictFrozenModel):
    """优化目标（§5.3）：不用 target 暗含权重总分。"""

    metric_key: str
    sense: Literal["minimize", "maximize"]
    target: EngineeringQuantity | None


class CaseVersion(StrictFrozenModel):
    """不可变案例版本（§5）：冻结边界值/排放绑定/约束与评价意图。"""

    schema_version: SchemaVersion
    case_version_id: Id
    case_id: Id
    project_id: Id
    revision: Annotated[int, Field(ge=1)]
    created_at: Timestamp
    case_hash: HashHex
    boundary_signature: HashHex
    influent_bindings: tuple[BoundaryValueBinding, ...]
    effluent_bindings: tuple[BoundaryValueBinding, ...]
    discharge_standard: DischargeStandardBinding
    project_constraints: tuple[ProjectConstraint, ...]
    evaluation_metrics: tuple[EvaluationMetric, ...]
    optimization_objectives: tuple[OptimizationObjective, ...]

    @model_validator(mode="after")
    def _check_uniqueness(self) -> CaseVersion:
        for name, bindings in (
            ("influent_bindings", self.influent_bindings),
            ("effluent_bindings", self.effluent_bindings),
        ):
            keys = [binding.boundary_key for binding in bindings]
            if len(keys) != len(set(keys)):
                raise ValueError(f"{name}.boundary_key 必须唯一（§5 字段表）")
        metric_keys = [metric.metric_key for metric in self.evaluation_metrics]
        if len(metric_keys) != len(set(metric_keys)):
            raise ValueError("evaluation_metrics.metric_key 必须唯一（§5 字段表）")
        objective_keys = [objective.metric_key for objective in self.optimization_objectives]
        if len(objective_keys) != len(set(objective_keys)):
            raise ValueError("optimization_objectives.metric_key 必须唯一（§5 字段表）")
        for key in objective_keys:
            if key not in metric_keys:
                raise ValueError(
                    f"optimization_objectives.metric_key 必须存在于 evaluation_metrics：{key}"
                )
        return self
