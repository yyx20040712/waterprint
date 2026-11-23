"""judge_staleness、显式上下文类型与 FreshnessVerdict（WP1 S2b）。

输入:  hashing §9.1（输入/输出/原因枚举）、§9.2（判定步骤伪代码）、
       §9.3（最小矩阵逐格与补充不变量）；error_catalog（stale_* 码）
输出:  judge_staleness 纯函数（30 格矩阵）；FrozenHashContext/
       ExplicitCurrentContext/ExplicitReferenceGraph/StaleTarget/
       StaleReason/FreshnessVerdict/StaleContextError；
       validate_frozen_hashes_and_explicit_context 上下文校验
"""

# ══════════════════════════════════════════════════════════════════
# 规格说明（WP1-b1 S2b，2026-11-23；hashing §9；H-R13）
#
# 【公开接口】9 名（TOML 登记；check_structure 双向校验）
#   StaleTarget=calculate/explore/spatial/export/projection；explore
#     另带 evaluation_stage（FrozenHashContext.evaluation_stage）。
#   FrozenHashContext：结果创建时冻结摘要（process/design_space/case/
#     layout/condition/evaluation/comparison/verification_snapshot/
#     view_hash、source_result_content_digest、evaluation_stage）——
#     不适用槽显式 null。
#   ExplicitCurrentContext：调用方显式选择的当前摘要（同键集）；禁止
#     传『项目当前状态』后由函数猜 latest（无 latest 字段可传）。
#   ExplicitReferenceGraph=ExplicitReference{ref,kind,frozen,references}
#     ——显式边递归输入（无显式边不传播；防环归 validate_result_
#     source_set 调用方前置）。
#   judge_staleness(frozen,current,references,target) -> FreshnessVerdict
#     {status:"fresh"|"stale",reasons,export_snapshot_changed}：
#     reasons 去重并按枚举名字典序；export 的 verification 快照差异
#     只作 export_snapshot_changed 诊断，不进 reasons、不改 status。
#   StaleContextError（code=stale_context_unavailable/stale_context_
#     mismatch）：缺必需上下文或摘要不匹配不得伪报 fresh。
#   原因枚举（§9.1）：process_changed/design_space_changed/case_changed/
#     condition_changed/comparison_semantics_changed/calculate_evaluation_
#     changed/explore_search_context_changed/layout_changed/spatial_
#     evaluation_changed/export_evaluation_changed/source_result_changed/
#     view_source_changed/view_changed。
#
# 【行为规格】
#   R1 §9.2 逐分支：explore complete_final 不比较 design_space/search
#      执行段（搜索空间或搜索变化只给新 Run 新指纹）；spatial/export
#      沿显式边递归 source_result_changed；projection 只比 view_hash/
#      绑定来源。
#   R2 fresh/stale 不修改 Result、不推导工程四态、不直接设置
#      formal_allowed（§9.3 不变量 3）。
#   R3 纯函数无存储；项目改名/主题/窗口无任何槽位（SM-X01）。
#
# 【测试要求】tests/contracts/test_staleness.py（30 格矩阵＋SM-X01/X02＋
#   上下文缺失拒绝）。
# 【参照】hashing §9；test-plan §2.2
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

from typing import Literal

from waterprint.contracts.schema_common import HashHex, StrictFrozenModel

__all__ = [
    "ExplicitCurrentContext",
    "ExplicitReferenceGraph",
    "FreshnessVerdict",
    "FrozenHashContext",
    "StaleContextError",
    "StaleReason",
    "StaleTarget",
    "judge_staleness",
    "validate_frozen_hashes_and_explicit_context",
]

StaleReason = Literal[
    "process_changed",
    "design_space_changed",
    "case_changed",
    "condition_changed",
    "comparison_semantics_changed",
    "calculate_evaluation_changed",
    "explore_search_context_changed",
    "layout_changed",
    "spatial_evaluation_changed",
    "export_evaluation_changed",
    "source_result_changed",
    "view_source_changed",
    "view_changed",
]

StaleTarget = Literal["calculate", "explore", "spatial", "export", "projection"]

#: 各 target 必需的冻结/当前上下文槽（§9.1『按 target 适用』；其余槽可为 null）
_REQUIRED_SLOTS: dict[str, tuple[str, ...]] = {
    "calculate": ("process_hash", "case_hash", "condition_hash", "evaluation_hash"),
    "explore": (
        "process_hash",
        "case_hash",
        "condition_hash",
        "comparison_semantics_hash",
        "evaluation_hash",
    ),
    "spatial": ("layout_hash", "evaluation_hash"),
    "export": ("evaluation_hash",),
    "projection": ("view_hash",),
}


class StaleContextError(Exception):
    """stale 判定上下文缺失/不匹配（hashing §9.1）：不得伪报 fresh。"""

    def __init__(self, code: str, message: str, path: str = "") -> None:
        super().__init__(f"[{code}] path={path!r} {message}")
        self.code = code
        self.message = message
        self.path = path


class FrozenHashContext(StrictFrozenModel):
    """创建时冻结摘要（hashing §9.1）：不适用槽显式 null。"""

    process_hash: HashHex | None
    design_space_hash: HashHex | None
    case_hash: HashHex | None
    layout_hash: HashHex | None
    condition_hash: HashHex | None
    evaluation_hash: HashHex | None
    comparison_semantics_hash: HashHex | None
    verification_snapshot_hash: HashHex | None
    view_hash: HashHex | None
    source_result_content_digest: HashHex | None
    evaluation_stage: Literal["screening", "partial_final", "complete_final"] | None


class ExplicitCurrentContext(StrictFrozenModel):
    """显式当前上下文（hashing §9.1）：调用方显式选择，无 latest 字段。"""

    process_hash: HashHex | None
    design_space_hash: HashHex | None
    case_hash: HashHex | None
    layout_hash: HashHex | None
    condition_hash: HashHex | None
    evaluation_hash: HashHex | None
    comparison_semantics_hash: HashHex | None
    verification_snapshot_hash: HashHex | None
    view_hash: HashHex | None
    source_result_content_digest: HashHex | None
    evaluation_stage: Literal["screening", "partial_final", "complete_final"] | None


class ExplicitReference(StrictFrozenModel):
    """显式来源边（hashing §9.1/§9.2）：ResultRef/ResultSourceSet 边＋当前对应上下文。"""

    ref: str
    kind: Literal["calculate", "explore", "spatial", "export"]
    frozen: FrozenHashContext
    current_context: ExplicitCurrentContext
    references: tuple[ExplicitReference, ...] = ()


ExplicitReference.model_rebuild()

ExplicitReferenceGraph = tuple[ExplicitReference, ...]


class FreshnessVerdict(StrictFrozenModel):
    """判定输出（hashing §9.1）：reasons 去重且按枚举名字典序。"""

    status: Literal["fresh", "stale"]
    reasons: tuple[StaleReason, ...]
    export_snapshot_changed: bool | None = None


def validate_frozen_hashes_and_explicit_context(
    frozen: FrozenHashContext,
    current: ExplicitCurrentContext,
    references: ExplicitReferenceGraph,
    target: StaleTarget,
) -> None:
    """上下文完备性校验（hashing §9.2 首行）：缺必需槽即错误，不伪报 fresh。"""

    def require_non_null(
        value: FrozenHashContext | ExplicitCurrentContext, label: str
    ) -> None:
        for slot in _REQUIRED_SLOTS[target]:
            if getattr(value, slot) is None:
                raise StaleContextError(
                    "stale_context_unavailable",
                    f"{label} 缺 {target} 必需槽 {slot}",
                    f"/{slot}",
                )

    require_non_null(frozen, "frozen_at_creation")
    require_non_null(current, "current_context")


def _sorted_reasons(reasons: set[StaleReason]) -> tuple[StaleReason, ...]:
    """reasons 去重＋枚举名字典序（hashing §9.1）。"""
    return tuple(sorted(reasons))


def _compare(
    reasons: set[StaleReason], slot: str, reason: StaleReason,
    frozen: FrozenHashContext, current: ExplicitCurrentContext,
) -> None:
    frozen_value = getattr(frozen, slot)
    current_value = getattr(current, slot)
    if frozen_value is not None and current_value is not None and frozen_value != current_value:
        reasons.add(reason)


def _hash_sources(
    references: ExplicitReferenceGraph,
    reasons: set[StaleReason],
) -> None:
    """沿显式边递归（§9.2）：来源 stale ⇒ source_result_changed（传播摘要）。"""
    for reference in references:
        verdict = judge_staleness(
            reference.frozen, reference.current_context,
            reference.references, reference.kind,
        )
        if verdict.status == "stale":
            reasons.add("source_result_changed")


def _reasons_calculate(
    frozen: FrozenHashContext, current: ExplicitCurrentContext
) -> set[StaleReason]:
    reasons: set[StaleReason] = set()
    _compare(reasons, "process_hash", "process_changed", frozen, current)
    _compare(reasons, "case_hash", "case_changed", frozen, current)
    _compare(reasons, "condition_hash", "condition_changed", frozen, current)
    _compare(reasons, "evaluation_hash", "calculate_evaluation_changed", frozen, current)
    _compare(reasons, "comparison_semantics_hash", "comparison_semantics_changed", frozen, current)
    return reasons


def _reasons_explore(
    frozen: FrozenHashContext, current: ExplicitCurrentContext
) -> set[StaleReason]:
    reasons = _reasons_calculate(frozen, current)
    reasons.discard("calculate_evaluation_changed")
    if frozen.evaluation_stage != "complete_final":
        # 完整真实终评不比较设计空间/搜索执行段（§9.2 注记）
        _compare(reasons, "design_space_hash", "design_space_changed", frozen, current)
        _compare(reasons, "evaluation_hash", "explore_search_context_changed", frozen, current)
    return reasons


def judge_staleness(
    frozen: FrozenHashContext,
    current: ExplicitCurrentContext,
    references: ExplicitReferenceGraph,
    target: StaleTarget,
) -> FreshnessVerdict:
    """fresh/stale 传播判定纯函数（hashing §9.2 伪代码逐分支）。"""
    validate_frozen_hashes_and_explicit_context(frozen, current, references, target)
    reasons: set[StaleReason] = set()
    export_snapshot_changed: bool | None = None

    if target == "calculate":
        reasons = _reasons_calculate(frozen, current)
        _compare(reasons, "process_hash", "process_changed", frozen, current)
        _compare(reasons, "case_hash", "case_changed", frozen, current)
        _compare(reasons, "condition_hash", "condition_changed", frozen, current)
        _compare(reasons, "evaluation_hash", "calculate_evaluation_changed", frozen, current)

    elif target == "explore":
        reasons = _reasons_explore(frozen, current)

    elif target == "spatial":
        _compare(reasons, "layout_hash", "layout_changed", frozen, current)
        _compare(reasons, "evaluation_hash", "spatial_evaluation_changed", frozen, current)
        _compare(reasons, "source_result_content_digest", "source_result_changed", frozen, current)
        _hash_sources(references, reasons)

    elif target == "export":
        _compare(reasons, "evaluation_hash", "export_evaluation_changed", frozen, current)
        if (
            frozen.verification_snapshot_hash is not None
            and current.verification_snapshot_hash is not None
            and frozen.verification_snapshot_hash != current.verification_snapshot_hash
        ):
            # §9.1：快照差异只作诊断，不加入 reasons、不改 status
            export_snapshot_changed = True
        _compare(reasons, "layout_hash", "layout_changed", frozen, current)
        _compare(reasons, "source_result_content_digest", "source_result_changed", frozen, current)
        _hash_sources(references, reasons)

    elif frozen.view_hash != current.view_hash:
        reasons.add("view_changed")
    else:
        source_changed = False
        bound_slots = (
            "process_hash",
            "case_hash",
            "condition_hash",
            "layout_hash",
            "evaluation_hash",
            "comparison_semantics_hash",
            "source_result_content_digest",
        )
        for slot in bound_slots:
            frozen_value = getattr(frozen, slot)
            current_value = getattr(current, slot)
            if (
                frozen_value is not None
                and current_value is not None
                and frozen_value != current_value
            ):
                source_changed = True
        if source_changed:
            reasons.add("view_source_changed")

    return FreshnessVerdict(
        status="stale" if reasons else "fresh",
        reasons=_sorted_reasons(reasons),
        export_snapshot_changed=export_snapshot_changed,
    )
