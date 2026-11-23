"""Result 公共信封与三类 Result 的严格判别联合（WP1 S2a）。

输入:  domain-schemas §9（公共信封）、§9.1～§9.3（Calculate/Explore/
       Spatial 最小严格模型）；spatial §2（GeometryProjection 单源）
输出:  Result 公共信封；CalculateResult/ExploreResult/SpatialResult；
       InstanceObservationSummary/ResultWarning/SpatialCheckConclusion/
       CandidateSummaryPageRef
"""

# ══════════════════════════════════════════════════════════════════
# 规格说明（WP1-b1 S2a，2026-11-23；domain §9；X-06；C-04 已闭合）
#
# 【公开接口】8 名（TOML 登记；check_structure 双向校验）
#   Result{result_id,run_id,result_type,schema_version,content_digest,
#     created_at,content}：§9 七字段公共信封——result_type 判别
#     content 分支（calculate→CalculateResult/explore→ExploreResult/
#     spatial→SpatialResult），无当前/最新/latest 槽。
#   CalculateResult（§9.1）：工程四态/逐实例观测摘要（BlobRef 后置）/
#     稳定警告/actual_dependency_index 引用。
#   ExploreResult（§9.2）：候选摘要页（page_index 严格递增、空页不得
#     登记）/comparison_semantics_hash/evaluation_stage。
#   SpatialResult（§9.3）：校核结论逐项覆盖（check 唯一）＋
#     GeometryProjection（spatial §2 单源）＋产物 BlobRef 数组。
#
# 【行为规格】
#   R1 全模型 extra=forbid＋frozen＋strict；result_type/kind/
#      engineering_status/evaluation_stage/check/conclusion 判别字段
#      必填禁 default（IP-D07）；跨 kind 选项拒绝（§13.3 第 8 条）。
#   R2 Result 交叉校验：content 分支与 result_type 一致；content.
#      schema_version 与信封 schema_version 一致（§9.1～§9.3 首行）。
#   R3 无任意 JSON 透传：观测/候选页/依赖索引/明细全部 BlobRef 后置
#      （C-04 口径）；波次扩展仅经新 schema_version 严格子模型。
#   R4 InstanceObservationSummary.observation_count 非负；
#      ExploreResult.candidate_count 正整数；页索引从 0 严格递增。
#   R5 依赖仅 L0 下游：schema_common/engineering_quantity/unit_registry/
#      run_options/spatial_schema。
#
# 【测试要求】tests/contracts/test_result.py（镜像件；判别/往返/
#   跨 kind 拒绝/页序与校核唯一性）。
# 【参照】domain-schemas §9/§13.3；spatial §2；hashing §8.2
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import Field, StringConstraints, model_validator

from waterprint.contracts.run_options import BlobRef
from waterprint.contracts.schema_common import (
    HashHex,
    Id,
    SchemaVersion,
    StrictFrozenModel,
    Timestamp,
)
from waterprint.contracts.spatial_schema import GeometryProjection
from waterprint.contracts.unit_registry import UnitType

__all__ = [
    "CalculateResult",
    "CandidateSummaryPageRef",
    "ExploreResult",
    "InstanceObservationSummary",
    "Result",
    "ResultWarning",
    "SpatialCheckConclusion",
    "SpatialResult",
]


class InstanceObservationSummary(StrictFrozenModel):
    """逐实例观测摘要（§9.1）：按 instance_id 定位，不按 unit_type 合并。"""

    instance_id: Id
    unit_type: UnitType
    observations: BlobRef
    observation_count: Annotated[int, Field(ge=0)]


class ResultWarning(StrictFrozenModel):
    """稳定警告（§9.1）：代码入内容摘要，显示文案不入工程语义。"""

    code: Annotated[str, StringConstraints(min_length=1)]
    instance_id: Id | None
    condition_key: str | None
    details_ref: BlobRef | None


class CalculateResult(StrictFrozenModel):
    """calculate 最小严格模型（§9.1）：四态只能按 evaluation §2 判定函数产生。"""

    schema_version: SchemaVersion
    engineering_status: Literal["feasible", "infeasible", "unknown", "invalid"]
    instance_observations: tuple[InstanceObservationSummary, ...]
    warnings: tuple[ResultWarning, ...]
    actual_dependency_index: BlobRef

    @model_validator(mode="after")
    def _check_observations(self) -> CalculateResult:
        instance_ids = [summary.instance_id for summary in self.instance_observations]
        if len(instance_ids) != len(set(instance_ids)):
            raise ValueError("instance_observations.instance_id 必须唯一（§9.1）")
        return self


class CandidateSummaryPageRef(StrictFrozenModel):
    """候选摘要页引用（§9.2）：空页不得登记。"""

    page_index: Annotated[int, Field(ge=0)]
    page: BlobRef
    candidate_count: Annotated[int, Field(ge=1)]


class ExploreResult(StrictFrozenModel):
    """explore 最小严格模型（§9.2）：候选真值由 CandidateEvaluation 承载（S2b）。"""

    schema_version: SchemaVersion
    candidate_summary_pages: tuple[CandidateSummaryPageRef, ...]
    comparison_semantics_hash: HashHex
    evaluation_stage: Literal["screening", "partial_final", "complete_final"]

    @model_validator(mode="after")
    def _check_pages(self) -> ExploreResult:
        indices = [page.page_index for page in self.candidate_summary_pages]
        if indices != sorted(set(indices)):
            raise ValueError("candidate_summary_pages 按 page_index 严格递增（§9.2）")
        return self


class SpatialCheckConclusion(StrictFrozenModel):
    """空间校核结论（§9.3）：check 使用 SpatialOptions.checks 同一枚举。"""

    check: Literal[
        "geometry_projection", "instance_identity", "unit_consistency", "source_consistency"
    ]
    conclusion: Literal["passed", "failed", "unknown"]
    details_ref: BlobRef | None


class SpatialResult(StrictFrozenModel):
    """spatial 最小严格模型（§9.3）：校核结论逐项覆盖，不漏 failed/unknown。"""

    schema_version: SchemaVersion
    spatial_check_conclusions: tuple[SpatialCheckConclusion, ...]
    geometry_projection: GeometryProjection
    artifact_refs: tuple[BlobRef, ...]

    @model_validator(mode="after")
    def _check_conclusions(self) -> SpatialResult:
        checks = [conclusion.check for conclusion in self.spatial_check_conclusions]
        if len(checks) != len(set(checks)):
            raise ValueError("spatial_check_conclusions.check 必须唯一且逐项覆盖（§9.3）")
        return self


_Content = CalculateResult | ExploreResult | SpatialResult


class Result(StrictFrozenModel):
    """Result 公共信封（§9）：从属一个 Run，创建后不可变，无 latest 槽。"""

    result_id: Id
    run_id: Id
    result_type: Literal["calculate", "explore", "spatial"]
    schema_version: SchemaVersion
    content_digest: HashHex
    content: _Content
    created_at: Timestamp

    @model_validator(mode="after")
    def _check_branch(self) -> Result:
        branch_by_type = {
            "calculate": CalculateResult,
            "explore": ExploreResult,
            "spatial": SpatialResult,
        }
        expected = branch_by_type[self.result_type]
        if not isinstance(self.content, expected):
            raise ValueError(
                f"result_type={self.result_type} 必须搭配 {expected.__name__}（§9）"
            )
        if self.content.schema_version != self.schema_version:
            raise ValueError("content.schema_version 必须与信封 schema_version 一致（§9.1）")
        return self
