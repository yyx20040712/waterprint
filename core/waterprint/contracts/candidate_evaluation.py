"""CandidateEvaluation 与纯函数 determine_engineering_status（WP1 S2b）。

输入:  evaluation-verification-artifact-schemas §2（engineering_status 判定
       函数）、§2.3（初筛/终评阶段）、§3（CandidateEvaluation/CandidateSourceRef/
       ObjectiveValue/UnknownDetail/ConstraintObservation）
输出:  CandidateEvaluation 及值对象；determine_engineering_status 四态
       优先级纯函数（invalid→infeasible→unknown→feasible）
"""

# ══════════════════════════════════════════════════════════════════
# 规格说明（WP1-b1 S2b，2026-11-23；evaluation §2～§3；EV-R01/R02）
#
# 【公开接口】12 名（TOML 登记；check_structure 双向校验）
#   determine_engineering_status(input) -> 四态字面量：纯函数，只接受
#     EvaluationDeterminationInput（design_snapshot_validity/hard_constraint_
#     observations/unknowns/final_evaluation_completed）；不接收异常对象、
#     错误码、Run 状态或验证状态（§2.1/§2.4）。
#   优先级固定 invalid→infeasible→unknown→feasible（§2.2 真值表）：
#     ①invalid 输入；②任一适用 hard 观测 violated（即使同时 unknown）；
#     ③未完整终评/存在 unknown/必需 hard 观测非 passed；④其余 feasible。
#     空约束集不自动 feasible。
#   CandidateEvaluation（§3.1 十四字段）：complete_final ⇒ comparison_
#     semantics_hash 与 final_evaluation_result 必填；invalid ⇔ invalid_
#     reasons 非空；feasible ⇒ unknowns 为空。
#   值对象：CandidateSourceRef（§3.2 三引用）；ObjectiveValue（§3.3，
#     value.value=null ⇒ unknown_ref 必填）；UnknownDetail（UnknownReason
#     三枚举）；ConstraintObservation/ConditionConstraintObservation/Margin
#     （§3.4；not_applicable ⇒ result/raw_value/margin 为 null）。
#
# 【行为规格】
#   R1 全模型 extra=forbid＋frozen＋strict；枚举字段必填禁 default；
#      连续数值一律 EngineeringQuantity 单形状（EV-R19）。
#   R2 判定函数无副作用、不写库；程序错误不能构造本函数输入（§2.4
#      类型隔离：失败分支无评价参数）。
#   R3 unknown_ref 定位：ObjectiveValue/ConditionConstraintObservation 的
#      unknown_ref 指向所属 CandidateEvaluation.unknowns 条目 ID。
#
# 【测试要求】tests/contracts/test_candidate_evaluation.py（镜像件；四行
#   真值表＋优先级补集＋条件必填）。
# 【参照】evaluation §2～§3；state-machines §4.1（三轴隔离）
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import StringConstraints, model_validator

from waterprint.contracts.engineering_quantity import EngineeringQuantity
from waterprint.contracts.evaluation_specs import ThresholdSpec, ToleranceSpec
from waterprint.contracts.schema_common import (
    CaseVersionRef,
    ConditionPlanRef,
    DesignRevisionRef,
    HashHex,
    Id,
    SchemaVersion,
    StrictFrozenModel,
    VersionedSpecRef,
)
from waterprint.contracts.source_set import ResultRef

__all__ = [
    "CandidateEvaluation",
    "CandidateSourceRef",
    "ConditionConstraintObservation",
    "ConstraintObservation",
    "EvaluationDeterminationInput",
    "EvaluationStage",
    "InvalidReason",
    "Margin",
    "ObjectiveValue",
    "UnknownDetail",
    "UnknownReason",
    "determine_engineering_status",
]

_NonEmpty = Annotated[str, StringConstraints(min_length=1)]
EngineeringStatus = Literal["feasible", "infeasible", "unknown", "invalid"]


UnknownReason = Literal[
    "engineering_data_insufficient",
    "required_evaluation_not_executed",
    "required_condition_incomplete",
]

InvalidReason = Literal[
    "design_snapshot_invalid", "instance_type_mismatch", "result_uninterpretable"
]

EvaluationStage = Literal["screening", "partial_final", "complete_final"]


class ObjectiveValue(StrictFrozenModel):
    """目标值（§3.3）：单形状值对象；unknown 经 value.value=null 表达。"""

    metric_key: str
    value: EngineeringQuantity
    unit: str
    sense: Literal["minimize", "maximize"]
    unknown_ref: str | None

    @model_validator(mode="after")
    def _check_unknown_ref(self) -> ObjectiveValue:
        if self.value.value is None and self.unknown_ref is None:
            raise ValueError("value.value=null 时 unknown_ref 必填指向 unknowns 条目（§3.3）")
        if self.value.value is not None and self.unknown_ref is not None:
            raise ValueError("已知值时 unknown_ref 必须为 null（§3.3）")
        return self


class UnknownDetail(StrictFrozenModel):
    """unknown 条目（§3.3）：来源分类与定位；不承载程序异常。"""

    unknown_id: str
    reason: UnknownReason
    subject_kind: Literal["constraint", "objective", "condition", "result_field"]
    subject_id: str
    condition_key: str | None
    detail: str


class Margin(StrictFrozenModel):
    """裕度（§3.4 a6）：{value: EngineeringQuantity}；unknown 由 value.value=null。"""

    value: EngineeringQuantity


class ConditionConstraintObservation(StrictFrozenModel):
    """逐工况约束观测（§3.4）：未完成必需工况以 result=unknown＋raw_value.value=null。"""

    condition_key: str
    raw_value: EngineeringQuantity | None
    result: Literal["passed", "violated", "unknown"] | None
    margin: Margin | None
    unknown_ref: str | None

    @model_validator(mode="after")
    def _check_shape(self) -> ConditionConstraintObservation:
        if self.result is None:
            raise ValueError("逐工况观测 result 必填（仅主记录 not_applicable 允许 null，§3.4）")
        if (self.result == "unknown" and self.raw_value is not None
                and self.raw_value.value is not None):
            raise ValueError("unknown 工况的 raw_value.value 必须为 null（§3.4）")
        return self


class ConstraintObservation(StrictFrozenModel):
    """约束观测主记录（§3.4）：定义快照＋最不利工况摘要＋逐工况明细。"""

    constraint: VersionedSpecRef
    instance_id: str | None
    applicability: Literal["applicable", "not_applicable"]
    strength: Literal["hard", "advisory"]
    result: Literal["passed", "violated", "unknown"] | None
    raw_value: EngineeringQuantity | None
    threshold: ThresholdSpec
    unit: str
    direction: Literal["le", "lt", "ge", "gt", "band"]
    tolerance: ToleranceSpec
    worst_condition_key: str | None
    margin: Margin | None
    condition_results: tuple[ConditionConstraintObservation, ...]

    @model_validator(mode="after")
    def _check_shape(self) -> ConstraintObservation:
        if self.applicability == "not_applicable":
            if self.result is not None or self.raw_value is not None or self.margin is not None:
                raise ValueError("not_applicable 时 result/raw_value/margin 必须为 null（§3.4）")
        elif self.result is None:
            raise ValueError("applicable 时 result 必填（§3.4）")
        band_missing = self.threshold.lower is None or self.threshold.upper is None
        if self.direction == "band" and band_missing:
            raise ValueError("band 方向阈值两侧必填（§4.1/§3.4）")
        return self


class CandidateSourceRef(StrictFrozenModel):
    """候选冻结来源（§3.2）：三显式引用，不按当前/最近结果重解析。"""

    design_revision: DesignRevisionRef
    case_version: CaseVersionRef
    condition_plan_ref: ConditionPlanRef


class CandidateEvaluation(StrictFrozenModel):
    """候选评价（§3.1）：四态只能由 §2 判定函数得出。"""

    schema_version: SchemaVersion
    candidate_id: str
    owner_explore_run_id: Id
    source: CandidateSourceRef
    engineering_status: EngineeringStatus
    invalid_reasons: tuple[InvalidReason, ...]
    screening_pass: bool | None
    evaluation_stage: EvaluationStage
    objective_values: tuple[ObjectiveValue, ...]
    constraint_observations: tuple[ConstraintObservation, ...]
    unknowns: tuple[UnknownDetail, ...]
    comparison_semantics_hash: HashHex | None
    final_evaluation_result: ResultRef | None

    @model_validator(mode="after")
    def _check_conditional_fields(self) -> CandidateEvaluation:
        if self.engineering_status == "invalid":
            if not self.invalid_reasons:
                raise ValueError("invalid 时 invalid_reasons 非空（§3.1）")
        elif self.invalid_reasons:
            raise ValueError("非 invalid 时 invalid_reasons 为空数组（§3.1）")
        if self.engineering_status == "feasible" and self.unknowns:
            raise ValueError("feasible 时 unknowns 为空（§3.1）")
        if (self.evaluation_stage == "complete_final"
                and (self.comparison_semantics_hash is None
                     or self.final_evaluation_result is None)):
            raise ValueError("complete_final 时比较哈希与终评 Result 必填（§3.1）")
        unknown_ids = {detail.unknown_id for detail in self.unknowns}
        for objective in self.objective_values:
            if objective.unknown_ref is not None and objective.unknown_ref not in unknown_ids:
                raise ValueError("objective_values.unknown_ref 必须命中 unknowns 条目（§3.3）")
        for observation in self.constraint_observations:
            for condition_result in observation.condition_results:
                if (
                    condition_result.unknown_ref is not None
                    and condition_result.unknown_ref not in unknown_ids
                ):
                    raise ValueError("condition_results.unknown_ref 必须命中 unknowns 条目（§3.4）")
        metric_keys = [objective.metric_key for objective in self.objective_values]
        if len(metric_keys) != len(set(metric_keys)):
            raise ValueError("objective_values.metric_key 必须唯一（§3.1）")
        return self


class EvaluationDeterminationInput(StrictFrozenModel):
    """判定函数输入（§2.1）：只收已过 Schema/装配校验的评价事实。"""

    design_snapshot_validity: Literal["valid", "invalid"]
    hard_constraint_observations: tuple[ConstraintObservation, ...]
    unknowns: tuple[UnknownDetail, ...]
    final_evaluation_completed: bool


def determine_engineering_status(
    value: EvaluationDeterminationInput,
) -> EngineeringStatus:
    """四态判定纯函数（§2.2 真值表）：优先级 invalid→infeasible→unknown→feasible。"""
    if value.design_snapshot_validity == "invalid":
        return "invalid"
    applicable_hard = [
        observation
        for observation in value.hard_constraint_observations
        if observation.applicability == "applicable" and observation.strength == "hard"
    ]
    if any(observation.result == "violated" for observation in applicable_hard):
        return "infeasible"
    if (
        not value.final_evaluation_completed
        or value.unknowns
        or any(observation.result != "passed" for observation in applicable_hard)
    ):
        return "unknown"
    return "feasible"
