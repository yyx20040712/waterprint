"""layout/condition/evaluation/view 四类前像构造器（WP1 S2b）。

输入:  hashing §5.1（layout_hash/condition_hash 行）、§5.2（evaluation_hash
       按 kind）、§5.3（view_hash）、§4.2（前像共同约束）；
       domain-schemas §7.3（conditions 原序）、§8.2.1（options）、§11（ViewState）
输出:  build_layout_preimage/build_condition_preimage/build_evaluation_
       preimage/build_view_preimage；EvaluationSemanticContext 四 kind
       判别上下文与 TerminalEvaluationSemantics/SearchExecutionSemantics/
       VisualizationProjectionInput
"""

# ══════════════════════════════════════════════════════════════════
# 规格说明（WP1-b1 S2b，2026-11-23；hashing §5.1～§5.3；H-R08）
#
# 【公开接口】7 名（TOML 登记；check_structure 双向校验）
#   build_layout_preimage(SiteLayout)：schema_version="layout_hash_
#     preimage/v1"；纳入 based_process_hash（based_on_design_revision
#     .process_hash）、geometry_fingerprint、coordinate_reference、
#     placements（按 instance_id）。elevations/station_distances/redlines/
#     roads/corridors/site_pipe_runs/profile_definitions/manual_overrides
#     属 WP5 扩展（最小 SiteLayout 尚无这些槽，前像随之不含——新增槽
#     须经 schema_version 升级登记）。
#   build_condition_preimage(ConditionPlan)：schema_version="condition_
#     hash_preimage/v1"；完整 conditions 按 ConditionPlan 原始语义顺序
#     （数组顺序）进入前像，不按 condition_key 重排（a6 R6-02；H24/H25）。
#   build_evaluation_preimage(EvaluationSemanticContext)：共同包络
#     {schema_version:"evaluation_hash_preimage/v1", kind, semantics}——
#     calculate=终评语义＋calculation_algorithm＋种子策略；explore=
#     terminal_evaluation＋search_execution（mode/search_algorithm/
#     budget/种子策略，自 ExploreOptions 投影）；spatial=spatial_
#     algorithms/geometry_projection_definitions/data_packages＋
#     projection_rule_set/checks；export=exporter/option_set/
#     verification_policy_ref/renderer/export_policy。
#   build_view_preimage(VisualizationProjectionInput)：{schema_version:
#     "view_hash_preimage/v1", run_fingerprint, result_content_digest,
#     projection_version, axes, filters, fixed_context, pagination,
#     sampling}——本地投影缓存键，不入任何 Run 工程指纹（§5.3）。
#
# 【行为规格】
#   R1 VersionedSpecRef 统一三键投影 {spec_key,version,spec_hash} 并按
#      spec_key/version/spec_hash 排序（hashing §5.2 共同包络规则）。
#   R2 前像无 float：模型面已排裸 float（EngineeringQuantity 单形状）；
#      摘要侧 hash_semantic 递归拒绝兜底。
#   R3 evaluation 各 kind 的 *_ref 交叉校验（condition_plan_ref/design_
#      space_ref/layout_ref 与对应槽）归 Run 装配面，本层只做投影。
#
# 【测试要求】tests/contracts/test_preimages_context.py（镜像件；四 kind
#   投影键集/条件原序/视图排除）。
# 【参照】hashing §5.1～§5.3；domain §7/§8.2.1/§11
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

from typing import Annotated, Any, Literal

from pydantic import Field, model_validator

from waterprint.contracts.condition_plan import ConditionPlan
from waterprint.contracts.run_options import (
    CalculateOptions,
    DependencyVersionRef,
    DeterministicSeedPolicy,
    ExploreBudget,
    ExploreOptions,
    ExportOptions,
    SpatialOptions,
)
from waterprint.contracts.schema_common import (
    Cursor,
    FrozenMapping,
    HashHex,
    StrictFrozenModel,
    Version,
    VersionedSpecRef,
)
from waterprint.contracts.site_layout import SiteLayout
from waterprint.contracts.view_state import FilterState

__all__ = [
    "EvaluationSemanticContext",
    "SearchExecutionSemantics",
    "TerminalEvaluationSemantics",
    "VisualizationProjectionInput",
    "build_condition_preimage",
    "build_evaluation_preimage",
    "build_layout_preimage",
    "build_view_preimage",
]


def _dump(value: Any) -> Any:
    return value.model_dump(mode="json")


def _spec_refs(refs: tuple[VersionedSpecRef, ...]) -> list[dict[str, Any]]:
    """VersionedSpecRef 三键投影＋稳定排序（spec_key/version/spec_hash）。"""
    return [
        {"spec_key": ref.spec_key, "version": ref.version, "spec_hash": ref.spec_hash}
        for ref in sorted(refs, key=lambda r: (r.spec_key, r.version, r.spec_hash))
    ]


def _dep_refs(refs: tuple[DependencyVersionRef, ...]) -> list[dict[str, Any]]:
    return [_dump(ref) for ref in sorted(refs, key=lambda r: (r.key, r.version, r.content_digest))]


class TerminalEvaluationSemantics(StrictFrozenModel):
    """共同终评语义组（hashing §5.2/§7；实现定稿名报批）。"""

    engine: DependencyVersionRef
    formula_specs: tuple[VersionedSpecRef, ...]
    parameter_specs: tuple[VersionedSpecRef, ...]
    constraint_specs: tuple[VersionedSpecRef, ...]
    condition_mapping_specs: tuple[VersionedSpecRef, ...]
    data_packages: tuple[DependencyVersionRef, ...]
    metric_evaluation_definitions: tuple[VersionedSpecRef, ...]


class SearchExecutionSemantics(StrictFrozenModel):
    """explore 搜索执行段（hashing §5.2 explore 行；实现定稿名报批）。"""

    mode: Literal["search", "scan"]
    search_algorithm: DependencyVersionRef
    budget: ExploreBudget
    deterministic_seed_policy: DeterministicSeedPolicy

    @model_validator(mode="after")
    def _check_algorithm_type(self) -> SearchExecutionSemantics:
        if self.search_algorithm.dependency_type != "algorithm":
            raise ValueError("search_algorithm.dependency_type 固定为 algorithm（§8.2.1）")
        return self


class CalculateEvaluationContext(StrictFrozenModel):
    """calculate 评价语义上下文（hashing §5.2 calculate 行）。"""

    schema_version: Literal["evaluation_hash_preimage/v1"]
    kind: Literal["calculate"]
    options: CalculateOptions
    semantics: TerminalEvaluationSemantics
    calculation_algorithm: DependencyVersionRef


class ExploreEvaluationContext(StrictFrozenModel):
    """explore 评价语义上下文（hashing §5.2 explore 行）。"""

    schema_version: Literal["evaluation_hash_preimage/v1"]
    kind: Literal["explore"]
    options: ExploreOptions
    terminal_evaluation: TerminalEvaluationSemantics


class SpatialEvaluationContext(StrictFrozenModel):
    """spatial 评价语义上下文（hashing §5.2 spatial 行）。"""

    schema_version: Literal["evaluation_hash_preimage/v1"]
    kind: Literal["spatial"]
    options: SpatialOptions
    spatial_algorithms: tuple[DependencyVersionRef, ...]
    geometry_projection_definitions: tuple[VersionedSpecRef, ...]
    data_packages: tuple[DependencyVersionRef, ...]


class ExportEvaluationContext(StrictFrozenModel):
    """export 评价语义上下文（hashing §5.2 export 行）。"""

    schema_version: Literal["evaluation_hash_preimage/v1"]
    kind: Literal["export"]
    options: ExportOptions
    renderer: DependencyVersionRef | None
    export_policy: DependencyVersionRef | None

    @model_validator(mode="after")
    def _check_dep_types(self) -> ExportEvaluationContext:
        if self.renderer is not None and self.renderer.dependency_type != "exporter":
            raise ValueError("renderer.dependency_type 固定为 exporter（§5.2 export 行）")
        if self.export_policy is not None and self.export_policy.dependency_type != "export_policy":
            raise ValueError("export_policy.dependency_type 固定为 export_policy（§5.2 export 行）")
        return self


EvaluationSemanticContext = Annotated[
    CalculateEvaluationContext
    | ExploreEvaluationContext
    | SpatialEvaluationContext
    | ExportEvaluationContext,
    Field(discriminator="kind"),
]


class ViewPagination(StrictFrozenModel):
    """投影分页（hashing §5.3）：游标 null 或稳定 keyset 值。"""

    cursor: Cursor | None
    limit: Annotated[int, Field(ge=1)]


class ViewSampling(StrictFrozenModel):
    """投影抽样（hashing §5.3）：确定性抽样不抽掉 fixed_context 固定项。"""

    strategy: Literal["none", "deterministic", "stratified"]
    seed: Annotated[int, Field(ge=0)] | None

    @model_validator(mode="after")
    def _check_seed(self) -> ViewSampling:
        if self.strategy == "deterministic" and self.seed is None:
            raise ValueError("strategy=deterministic 时 seed 必填（§5.3）")
        if self.strategy != "deterministic" and self.seed is not None:
            raise ValueError("非确定性抽样 seed 必须为 null（§5.3）")
        return self


class VisualizationProjectionInput(StrictFrozenModel):
    """view_hash 聚合输入（hashing §12.1 签名正典名）。"""

    schema_version: Literal["view_hash_preimage/v1"]
    run_fingerprint: HashHex
    result_content_digest: HashHex
    projection_version: Version
    axes: tuple[str, ...]
    filters: tuple[FilterState, ...]
    fixed_context: FrozenMapping[str, str]
    pagination: ViewPagination
    sampling: ViewSampling

    @model_validator(mode="after")
    def _check_unique(self) -> VisualizationProjectionInput:
        if len(set(self.axes)) != len(self.axes):
            raise ValueError("axes 必须唯一（§5.3）")
        keys = [state.filter_key for state in self.filters]
        if len(keys) != len(set(keys)):
            raise ValueError("filters.filter_key 必须唯一（§5.3）")
        return self


def build_layout_preimage(value: SiteLayout) -> dict[str, Any]:
    """layout_hash 前像（hashing §5.1 第三行）。"""
    return {
        "schema_version": "layout_hash_preimage/v1",
        "based_process_hash": value.based_on_design_revision.process_hash,
        "geometry_fingerprint": value.geometry_fingerprint,
        "coordinate_reference": _dump(value.coordinate_basis),
        "placements": [
            {"instance_id": instance_id, **_dump(placement)}
            for instance_id, placement in sorted(value.placements.items())
        ],
    }


def build_condition_preimage(value: ConditionPlan) -> dict[str, Any]:
    """condition_hash 前像（hashing §5.1 第四行）：conditions 保持原始语义顺序。"""
    return {
        "schema_version": "condition_hash_preimage/v1",
        "conditions": [_dump(condition) for condition in value.conditions],
    }


def _terminal_evaluation_projection(
    semantics: TerminalEvaluationSemantics,
) -> dict[str, Any]:
    return {
        "engine": _dump(semantics.engine),
        "formula_specs": _spec_refs(semantics.formula_specs),
        "parameter_specs": _spec_refs(semantics.parameter_specs),
        "constraint_specs": _spec_refs(semantics.constraint_specs),
        "condition_mapping_specs": _spec_refs(semantics.condition_mapping_specs),
        "data_packages": _dep_refs(semantics.data_packages),
        "metric_evaluation_definitions": _spec_refs(semantics.metric_evaluation_definitions),
    }


def build_evaluation_preimage(value: EvaluationSemanticContext) -> dict[str, Any]:
    """evaluation_hash 前像（hashing §5.2 按 kind）。"""
    envelope: dict[str, Any] = {
        "schema_version": "evaluation_hash_preimage/v1",
        "kind": value.kind,
    }
    if isinstance(value, CalculateEvaluationContext):
        envelope["semantics"] = {
            **_terminal_evaluation_projection(value.semantics),
            "calculation_algorithm": _dump(value.calculation_algorithm),
            "deterministic_seed_policy": _dump(value.options.deterministic_seed_policy),
        }
    elif isinstance(value, ExploreEvaluationContext):
        search = SearchExecutionSemantics(
            mode=value.options.mode,
            search_algorithm=value.options.search_algorithm,
            budget=value.options.budget,
            deterministic_seed_policy=value.options.deterministic_seed_policy,
        )
        envelope["semantics"] = {
            "terminal_evaluation": _terminal_evaluation_projection(value.terminal_evaluation),
            "search_execution": _dump(search),
        }
    elif isinstance(value, SpatialEvaluationContext):
        envelope["semantics"] = {
            "spatial_algorithms": _dep_refs(value.spatial_algorithms),
            "geometry_projection_definitions": _spec_refs(value.geometry_projection_definitions),
            "data_packages": _dep_refs(value.data_packages),
            "projection_rule_set": _dump(value.options.projection_rule_set),
            "checks": list(value.options.checks),
        }
    else:
        envelope["semantics"] = {
            "exporter": _dump(value.options.exporter),
            "option_set": _dump(value.options.option_set),
            "verification_policy_ref": _dump(value.options.verification_policy_ref),
            "renderer": _dump(value.renderer) if value.renderer is not None else None,
            "export_policy": (
                _dump(value.export_policy) if value.export_policy is not None else None),
        }
    return envelope


def build_view_preimage(value: VisualizationProjectionInput) -> dict[str, Any]:
    """view_hash 前像（hashing §5.3）：本地投影缓存键，不入工程指纹。"""
    return {
        "schema_version": "view_hash_preimage/v1",
        "run_fingerprint": value.run_fingerprint,
        "result_content_digest": value.result_content_digest,
        "projection_version": value.projection_version,
        "axes": list(value.axes),
        "filters": [
            _dump(state)
            for state in sorted(value.filters, key=lambda state: state.filter_key)
        ],
        "fixed_context": dict(sorted(value.fixed_context.items())),
        "pagination": _dump(value.pagination),
        "sampling": _dump(value.sampling),
    }
