"""按显式版本装载并校验 EngineeringQuantityPolicy 集（WP1 S1）。

输入:  data/municipal/quantity-policies-1.0.0.json（hashing §3.2.3 蓝本
       定稿落仓：34 行＝6 resolved 固定槽＋28 pending 引用式）
输出:  QuantityPolicyDocument/QuantityPolicyRow（不可变装载形）；
       load_quantity_policies（严格解析＋结构/pending/版本校验）；
       resolve_policy（生产数值闭包入口：pending/缺规格/版本不符拒绝）
"""

# ══════════════════════════════════════════════════════════════════
# 规格说明（WP1-b1 S1，2026-11-23；hashing §3.2/§3.2.3；C-01 口径）
#
# 【公开接口】4 名（TOML 登记；装载/校验函数名契约未给，为实现定稿
#   建议名，报主控追认〔C-03 §7.6.3〕）
#   QuantityPolicyRow：蓝本行模型（§3.2.3 行对象十八字段，extra=forbid）。
#   QuantityPolicyDocument：顶层五键（schema_version/registry_version/
#      policy_version_rule/draft_note/rows）。
#   load_quantity_policies(path)：读字节→parse_json_strict（重复键拒绝）
#      →模型化→结构校验。
#   resolve_policy(document, ref)：ref→生产用 EngineeringQuantityPolicy；
#      无该 policy_id → engineering_policy_missing；版本不符 →
#      engineering_policy_mismatch；pending 行不得进生产数值闭包 →
#      engineering_policy_missing（§3.2.3 第 3 条）。
#
# 【行为规格】
#   R1 矩阵一致性（§3.2.1/C-01）：34 行 row_id/policy_id/definition_status
#      身份列与登记基线集合相等（缺行/孤行/重复行拒绝）。
#   R2 resolved 行：经 EngineeringQuantityPolicy 构造复核（scale 0..24、
#      allowed_scales=[scale]、规范单位、量纲一致、边界规范形）；
#      共享 policy_id 的行定义必须逐字段一致（§3.2.3 第 2 条）。
#   R3 pending 行：definition_ref 必填（kind/key/version/slot/fields，
#      fields 非空）；policy_id 允许注册模板（含 <> 占位）；
#      pending=null 槽=待引用解析，不是未声明工程边界。
#   R4 policy_version 全行 SemVer；rounding_mode 恒 half_even（模型层）。
#   R5 L1 只向下依赖 L0（engineering_quantity/canonical_json/schema_common）。
#
# 【测试要求】tests/registry/test_quantity_policies.py（34 行身份、固定槽
#   值、pending 容忍、负夹具）。
# 【参照】hashing §3.2/§3.2.3；integration-notes §7（C-01/§7.5 核验）
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, BeforeValidator, ConfigDict

from waterprint.contracts.canonical_json import parse_json_strict
from waterprint.contracts.engineering_quantity import (
    EngineeringQuantityPolicy,
    EngineeringValueError,
    QuantityPolicyRef,
)
from waterprint.contracts.schema_common import (
    _freeze_sequence,
    _FrozenIntSeq,
    _FrozenScalarMap,
    _FrozenStrSeq,
)

__all__ = [
    "QuantityPolicyDocument",
    "QuantityPolicyRow",
    "load_quantity_policies",
    "resolve_policy",
]

_DEFINITION_REF_KEYS = frozenset({"kind", "key", "version", "slot", "fields"})
# §3.2.1 矩阵 34 行身份基线：(row_id, policy_id, definition_status)
_EXPECTED_ROWS: tuple[tuple[str, str, str], ...] = (
    ("domain.point2.x", "layout.point2.x", "resolved"),
    ("domain.point2.y", "layout.point2.y", "resolved"),
    ("domain.placement.rotation", "layout.placement.rotation", "resolved"),
    ("domain.placement.ground_elevation",
     "layout.placement.ground_elevation", "resolved"),
    ("domain.unit_instance.parameters", "parameter.<spec_key>.input", "pending"),
    ("domain.process_assumptions", "parameter.<spec_key>.input", "pending"),
    ("domain.installation.dimensions", "parameter.<spec_key>.input", "pending"),
    ("domain.project_constraint.arguments", "parameter.<spec_key>.input", "pending"),
    ("domain.boundary.values", "boundary_metric.<metric_key>.input", "pending"),
    ("domain.standard_limit.value", "standard_limit.<metric_key>.registry", "pending"),
    ("domain.optimization.target", "evaluation_metric.<metric_key>.input", "pending"),
    ("domain.design_space.axis_values", "parameter.<spec_key>.input", "pending"),
    ("domain.fixed_context.value", "fixed_context.<context_key>.input", "pending"),
    ("domain.filter.value", "view_filter.<filter_key>", "pending"),
    ("evaluation.objective.value",
     "evaluation_metric.<metric_key>.result", "pending"),
    ("evaluation.constraint.raw_value",
    "constraint_observation.<observed_field_id>.result",
    "pending"),
    ("evaluation.condition.raw_value",
    "constraint_observation.<observed_field_id>.result",
    "pending"),
    ("evaluation.margin.value",
    "constraint_margin.<observed_field_id>.result",
    "pending"),
    ("evaluation.threshold.lower",
    "constraint_threshold.<observed_field_id>.registry",
    "pending"),
    ("evaluation.threshold.upper",
    "constraint_threshold.<observed_field_id>.registry",
    "pending"),
    ("evaluation.tolerance.absolute",
    "constraint_tolerance.<observed_field_id>.absolute",
    "pending"),
    ("evaluation.tolerance.relative",
    "constraint_tolerance.<observed_field_id>.relative",
    "pending"),
    ("evaluation.parameter.default", "parameter.<spec_key>.registry", "pending"),
    ("evaluation.parameter.discrete_values", "parameter.<spec_key>.registry", "pending"),
    ("evaluation.mapping.quantity",
     "parameter.<target_spec_key>.registry", "pending"),
    ("evaluation.value_range.min", "<owning_registry_policy_id>", "pending"),
    ("evaluation.value_range.max", "<owning_registry_policy_id>", "pending"),
    ("evaluation.deviation.difference",
     "verification_deviation.<observed_field_id>", "pending"),
    ("spatial.water_depth", "spatial.<unit_type>.water_depth", "pending"),
    ("spatial.elevation.lower", "spatial.<unit_type>.elevation", "pending"),
    ("spatial.elevation.upper", "spatial.<unit_type>.elevation", "pending"),
    ("spatial.circle.radius", "spatial.<unit_type>.radius", "pending"),
    ("spatial.point2.x", "layout.point2.x", "resolved"),
    ("spatial.point2.y", "layout.point2.y", "resolved"),
)


class _StrictModel(BaseModel):
    """严格不可变基座（schema_common R1 同款私有基座）。"""

    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)


class QuantityPolicyRow(_StrictModel):
    """蓝本行（§3.2.3 行对象十八字段）。"""

    row_id: str
    owning_schema: str
    json_path: str
    # S6-R B1（§12.4.2）：容器字段深不可变（配方①）；definition_ref（配方②变体）
    input_dto: _FrozenStrSeq
    policy_id: str
    policy_version: str
    definition_status: Literal["pending", "resolved"]
    scale: int | None
    allowed_scales: _FrozenIntSeq | None
    unit: str | None
    dimension: str | None
    rounding_mode: Literal["half_even"]
    minimum_value: str | None
    maximum_value: str | None
    excess_precision: Literal["quantize_and_echo", "reject"]
    preimage_paths: _FrozenStrSeq
    ordering: str
    definition_ref: _FrozenScalarMap | None


# S6-R B1（§12.4.2）配方①：顶层行集不可变序列（pydantic 注解读模块命名空间）
_PolicyRows = Annotated[tuple[QuantityPolicyRow, ...], BeforeValidator(_freeze_sequence)]


class QuantityPolicyDocument(_StrictModel):
    """蓝本顶层（§3.2.3：五键结构）。"""

    schema_version: str
    registry_version: str
    policy_version_rule: str
    draft_note: str
    rows: _PolicyRows


def _reject(row_id: str, reason: str) -> None:
    raise EngineeringValueError(
        "engineering_policy_mismatch", f"行 {row_id}：{reason}"
    )


def _check_row_structure(row: QuantityPolicyRow) -> None:
    """R2/R3：单行结构校验（resolved 经生产 policy 构造复核；pending 带引用）。"""
    if row.definition_status == "resolved":
        if "<" in row.policy_id or ">" in row.policy_id:
            _reject(row.row_id, "resolved 行 policy_id 不得含模板占位符")
        EngineeringQuantityPolicy(
            policy_id=row.policy_id,
            policy_version=row.policy_version,
            definition_status="resolved",
            scale=row.scale if row.scale is not None else -1,  # None 即非法，交由校验拒绝
            allowed_scales=row.allowed_scales or (),
            unit=row.unit if row.unit is not None else "<null>",
            dimension=row.dimension if row.dimension is not None else "<null>",
            rounding_mode="half_even",
            minimum_value=row.minimum_value,
            maximum_value=row.maximum_value,
            excess_precision=row.excess_precision,
        )
        if row.definition_ref is not None:
            _reject(row.row_id, "resolved 行 definition_ref 必须为 null")
        return
    reference = row.definition_ref
    if not isinstance(reference, dict) or set(reference) != _DEFINITION_REF_KEYS:
        _reject(row.row_id, "pending 行 definition_ref 须含五键 kind/key/version/slot/fields")
    fields = reference.get("fields") if isinstance(reference, dict) else None
    if not isinstance(fields, (list, tuple)) or not fields:
        _reject(row.row_id, "definition_ref.fields 须为非空列表")


def _check_shared_policy_consistency(document: QuantityPolicyDocument) -> None:
    """R2 尾款：共享 policy_id 的 resolved 行定义必须一致（§3.2.3 第 2 条）。"""
    seen: dict[str, QuantityPolicyRow] = {}
    for row in document.rows:
        if row.definition_status != "resolved":
            continue
        first = seen.get(row.policy_id)
        if first is not None and (
            row.scale, row.allowed_scales, row.unit, row.dimension,
            row.minimum_value, row.maximum_value, row.excess_precision,
        ) != (
            first.scale, first.allowed_scales, first.unit, first.dimension,
            first.minimum_value, first.maximum_value, first.excess_precision,
        ):
            _reject(row.row_id, f"共享 policy_id {row.policy_id} 的定义不一致")


def _check_identity_baseline(document: QuantityPolicyDocument) -> None:
    """R1：34 行身份列与矩阵基线集合相等（缺行/孤行/重复行拒绝）。"""
    actual = {
        (row.row_id, row.policy_id, row.definition_status) for row in document.rows
    }
    expected = set(_EXPECTED_ROWS)
    if len(actual) != len(document.rows):
        _reject("<document>", "row_id 或身份三元组重复")
    if actual != expected:
        missing = sorted(expected - actual)
        extra = sorted(actual - expected)
        _reject("<document>", f"矩阵身份不符：缺 {missing}；多 {extra}")


def load_quantity_policies(path: Path) -> QuantityPolicyDocument:
    """严格装载并校验 policy 集（R1～R4）；任何不符在返回前拒绝。"""
    try:
        data = Path(path).read_bytes()
    except OSError as exc:
        raise EngineeringValueError(
            "engineering_policy_missing", f"policy 文件不可读：{path}（{exc}）"
        ) from exc
    parsed = parse_json_strict(data)
    if not isinstance(parsed, dict):
        raise EngineeringValueError(
            "engineering_policy_mismatch", "policy 文档顶层必须是对象"
        )
    document = QuantityPolicyDocument.model_validate(parsed)
    _check_identity_baseline(document)
    for row in document.rows:
        _check_row_structure(row)
    _check_shared_policy_consistency(document)
    return document


def resolve_policy(
    document: QuantityPolicyDocument, ref: QuantityPolicyRef
) -> EngineeringQuantityPolicy:
    """生产数值闭包入口（§3.2.3 第 3 条）：pending/缺行/版本不符拒绝。"""
    candidates = [row for row in document.rows if row.policy_id == ref.policy_id]
    if not candidates:
        raise EngineeringValueError(
            "engineering_policy_missing",
            f"policy {ref.policy_id!r} 不在本 registry_version（或模板未实例化）",
        )
    if candidates[0].policy_version != ref.policy_version:
        raise EngineeringValueError(
            "engineering_policy_mismatch",
            f"policy {ref.policy_id!r} 版本不符："
            f"登记 {candidates[0].policy_version}，请求 {ref.policy_version}",
        )
    row = candidates[0]
    if row.definition_status != "resolved":
        raise EngineeringValueError(
            "engineering_policy_missing",
            f"policy {ref.policy_id!r} 仍为 pending（被引规格未定义，不进生产数值闭包）",
        )
    return EngineeringQuantityPolicy(
        policy_id=row.policy_id,
        policy_version=row.policy_version,
        definition_status="resolved",
        scale=row.scale if row.scale is not None else -1,
        allowed_scales=row.allowed_scales or (),
        unit=row.unit if row.unit is not None else "<null>",
        dimension=row.dimension if row.dimension is not None else "<null>",
        rounding_mode="half_even",
        minimum_value=row.minimum_value,
        maximum_value=row.maximum_value,
        excess_precision=row.excess_precision,
    )
