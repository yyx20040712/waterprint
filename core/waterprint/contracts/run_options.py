"""四 kind 严格选项模型与共用严格值对象（WP1 S2a）。

输入:  domain-schemas §8.2.1（四类 kind options 最小严格模型＋共用严格
       值对象＋DependencyVersionRef/BlobRef）；hashing §5.2（evaluation
       语义槽消费面）、§8.1（来源集内嵌选项）
输出:  RunKindOptions 判别联合；CalculateOptions/ExploreOptions/
       SpatialOptions/ExportOptions/ExportOptionSet；共用值对象
       SnapshotConditionPlanRef/DeterministicSeedPolicy/ExploreBudget/
       DependencyVersionRef/BlobRef
"""

# ══════════════════════════════════════════════════════════════════
# 规格说明（WP1-b1 S2a，2026-11-23；domain §8.2.1；C-04 已闭合）
#
# 【公开接口】11 名（TOML 登记；check_structure 双向校验）
#   四分支（kind 判别，各带独立 schema_version，全部语义槽必填）：
#     CalculateOptions{schema_version,kind,condition_plan_ref,
#       deterministic_seed_policy}；ExploreOptions{...design_space_ref,
#       budget,mode,search_algorithm,deterministic_seed_policy}；
#     SpatialOptions{...layout_ref,projection_rule_set,checks}；
#     ExportOptions{...exporter,option_set,verification_policy_ref}。
#   RunKindOptions＝四分支判别联合（kind 为判别键）。
#   共用严格值对象：SnapshotConditionPlanRef{condition_hash}（必须等于
#     同快照 condition_plan 的 condition_hash 指纹槽——跨对象校验归
#     Run/RunCreateRequest 面）；DeterministicSeedPolicy{mode,seed}；
#     ExploreBudget{max_candidates,max_final_evaluations}；
#     DependencyVersionRef{dependency_type,key,version,content_digest}；
#     BlobRef{content_digest,schema_version}。
#   ExportOptionSet{format,delivery_class_at_creation,renderer,
#     template_ref}：封闭导出选项集。
#
# 【行为规格】
#   R1 全模型 extra=forbid＋frozen＋strict；kind/format/mode/dependency_
#      type/status 等判别字段必填禁 default（IP-D07）；不适用值显式
#      null，不用省略/空模型/默认选项/开放 dict 通过生成（DS-O09）。
#   R2 DeterministicSeedPolicy：fixed ⇒ seed 为非负安全整数；
#      input_hash_derived ⇒ seed=null（派生算法版本由算法依赖固定）。
#   R3 ExploreBudget：max_final_evaluations ≤ max_candidates，均正
#      安全整数（不设隐式默认）。
#   R4 ExploreOptions.search_algorithm.dependency_type 固定 algorithm；
#      ExportOptions.exporter.dependency_type 固定 exporter（§8.2.1）。
#   R5 SpatialOptions.checks 非空、无重复、限四枚举（geometry_
#      projection/instance_identity/unit_consistency/source_consistency）。
#   R6 波次扩展仅经新 schema_version 的严格子模型（§8.2.1 扩展节）；
#      kind_options_ref 解析后与 Run.kind 一致性校验归 run_schema 面。
#
# 【测试要求】tests/contracts/test_run_options.py（镜像件；判别/跨
#   kind 拒绝/种子策略与预算不变量）。
# 【参照】domain-schemas §8.2.1；hashing §5.2/§8.1；integration-notes
#   §7.7（C-04）
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import Field, StringConstraints, model_validator

from waterprint.contracts.condition_plan import DesignSpaceRef
from waterprint.contracts.schema_common import (
    HashHex,
    SchemaVersion,
    SiteLayoutRef,
    StrictFrozenModel,
    Version,
    VersionedSpecRef,
)

__all__ = [
    "BlobRef",
    "CalculateOptions",
    "DependencyVersionRef",
    "DeterministicSeedPolicy",
    "ExploreBudget",
    "ExploreOptions",
    "ExportOptionSet",
    "ExportOptions",
    "RunKindOptions",
    "SnapshotConditionPlanRef",
    "SpatialOptions",
]

_NonEmpty = Annotated[str, StringConstraints(min_length=1)]
_CheckName = Literal[
    "geometry_projection", "instance_identity", "unit_consistency", "source_consistency"
]


class SnapshotConditionPlanRef(StrictFrozenModel):
    """快照内 ConditionPlan 内容引用（§8.2.1）：不虚构独立主对象 ID。"""

    condition_hash: HashHex


class DeterministicSeedPolicy(StrictFrozenModel):
    """确定性种子策略（§8.2.1）：判别种子来源，无默认槽。"""

    mode: Literal["fixed", "input_hash_derived"]
    seed: Annotated[int, Field(ge=0)] | None

    @model_validator(mode="after")
    def _check_seed_branch(self) -> DeterministicSeedPolicy:
        if self.mode == "fixed" and self.seed is None:
            raise ValueError("mode=fixed 时 seed 必填非负安全整数（§8.2.1）")
        if self.mode == "input_hash_derived" and self.seed is not None:
            raise ValueError("mode=input_hash_derived 时 seed 必须为 null（§8.2.1）")
        return self


class ExploreBudget(StrictFrozenModel):
    """探索预算（§8.2.1）：候选总数与完整终评数量硬预算，不设隐式默认。"""

    max_candidates: Annotated[int, Field(ge=1)]
    max_final_evaluations: Annotated[int, Field(ge=1)]

    @model_validator(mode="after")
    def _check_budget(self) -> ExploreBudget:
        if self.max_final_evaluations > self.max_candidates:
            raise ValueError(
                "max_final_evaluations 不得大于 max_candidates（§8.2.1）"
            )
        return self


class DependencyVersionRef(StrictFrozenModel):
    """依赖版本引用（§8.2.1）：内容绑定，不含验证状态。"""

    dependency_type: Literal[
        "engine",
        "formula",
        "constraint",
        "parameter",
        "data",
        "algorithm",
        "exporter",
        "export_policy",
    ]
    key: _NonEmpty
    version: Version
    content_digest: HashHex


class BlobRef(StrictFrozenModel):
    """CAS 内容引用（§8.2.1）：不包含本地路径。"""

    content_digest: HashHex
    schema_version: SchemaVersion


class CalculateOptions(StrictFrozenModel):
    """calculate 选项（§8.2.1）：完整 ConditionPlan 引用，禁止隐式裁剪工况。"""

    schema_version: SchemaVersion
    kind: Literal["calculate"]
    condition_plan_ref: SnapshotConditionPlanRef
    deterministic_seed_policy: DeterministicSeedPolicy


class ExploreOptions(StrictFrozenModel):
    """explore 选项（§8.2.1）：搜索/扫描语义冻结，禁止运行时任取种子。"""

    schema_version: SchemaVersion
    kind: Literal["explore"]
    design_space_ref: DesignSpaceRef
    budget: ExploreBudget
    mode: Literal["search", "scan"]
    search_algorithm: DependencyVersionRef
    deterministic_seed_policy: DeterministicSeedPolicy

    @model_validator(mode="after")
    def _check_algorithm_type(self) -> ExploreOptions:
        if self.search_algorithm.dependency_type != "algorithm":
            raise ValueError(
                "search_algorithm.dependency_type 必须固定为 algorithm（§8.2.1）"
            )
        return self


class SpatialOptions(StrictFrozenModel):
    """spatial 选项（§8.2.1）：校核项封闭枚举，与 GeometryProjection 同规则集。"""

    schema_version: SchemaVersion
    kind: Literal["spatial"]
    layout_ref: SiteLayoutRef
    projection_rule_set: VersionedSpecRef
    checks: tuple[_CheckName, ...]

    @model_validator(mode="after")
    def _check_checks(self) -> SpatialOptions:
        if not self.checks:
            raise ValueError("checks 为非空、无重复的校核项枚举（§8.2.1）")
        if len(set(self.checks)) != len(self.checks):
            raise ValueError("checks 不得重复（§8.2.1）")
        return self


class ExportOptionSet(StrictFrozenModel):
    """封闭导出选项集（§8.2.1）：不承载额外未知键。"""

    format: Literal["ifc4", "dxf", "pdf"]
    delivery_class_at_creation: Literal["preview", "formal"]
    renderer: DependencyVersionRef | None
    template_ref: VersionedSpecRef | None


class ExportOptions(StrictFrozenModel):
    """export 选项（§8.2.1）：exporter/选项/验证策略全部显式冻结。"""

    schema_version: SchemaVersion
    kind: Literal["export"]
    exporter: DependencyVersionRef
    option_set: ExportOptionSet
    verification_policy_ref: BlobRef

    @model_validator(mode="after")
    def _check_exporter_type(self) -> ExportOptions:
        if self.exporter.dependency_type != "exporter":
            raise ValueError("exporter.dependency_type 必须固定为 exporter（§8.2.1）")
        return self


RunKindOptions = Annotated[
    CalculateOptions | ExploreOptions | SpatialOptions | ExportOptions,
    Field(discriminator="kind"),
]
