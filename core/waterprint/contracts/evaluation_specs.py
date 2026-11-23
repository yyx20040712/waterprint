"""FormulaSpec、ParameterSpec、ConstraintSpec 及共用评价规格值对象（WP1 S2b）。

输入:  evaluation-verification-artifact-schemas §4.1（共用值对象）、§4.2
       （FormulaSpec）、§4.3/§4.3.1（ParameterSpec 严格联合）、§4.3.2
       （ConditionMappingSpec 与封闭选择器/表达式树）、§4.4（ConstraintSpec）
输出:  五件评价规格严格模型与共用值对象；ParameterDefault 判别联合；
       BaseConditionSelector/NMinusOneConditionSelector/InstanceSetExpression/
       MappingExpression/MappingOperator 封闭表达式树
"""

# ══════════════════════════════════════════════════════════════════
# 规格说明（WP1-b1 S2b，2026-11-23；evaluation §4.1～§4.4；EV-R05/R19/R20）
#
# 【公开接口】20 名（TOML 登记；check_structure 双向校验）
#   共用值对象（§4.1）：SourceRef{source_type,source_id,document_version,
#     locator,page,evidence_ref}（normative_text 必须有正式文本版本＋条文
#     或页码定位）；QuantityIO{field_id,symbol,quantity_kind,unit}；
#     ValueRange{min,max,min_inclusive,max_inclusive}；ThresholdSpec{lower,
#     upper,lower_inclusive,upper_inclusive}；ToleranceSpec{kind,absolute_
#     value,relative_value,unit}（kind 判别空值耦合）；ApplicabilitySpec；
#     VerificationRequirement{method,tolerance,required_evidence}；
#     DeviationRecord{expected_ref,actual_ref,difference,explanation}。
#   FormulaSpec（§4.2）：规格身份三元组＋controlled_entrypoint＋inputs/
#     outputs＋dependencies（VersionedSpecRef 精确版本）＋sources＋
#     applicability＋verification_requirements。
#   ParameterSpec（§4.3/§4.3.1）：data_type 判别（quantity|string|boolean|
#     int）；default=ParameterDefault 封闭联合（每分支恰含 value/source）；
#     discrete_values 按 data_type 同构数组（quantity 档 value 非 null 且
#     无重复）；use_default 仅在 default 存在时合法。
#   ConditionMappingSpec（§4.3.2）：selector 二分支判别（base/n_minus_1）＋
#     InstanceSetExpression（explicit_instances/unit_type）＋MappingExpression
#     封闭表达式树（parameter/constant/quantity/operator；arity：add/multiply
#     /min/max≥2、subtract/divide=2、negate=1、if=3）＋content_hash。
#   ConstraintSpec（§4.4）：direction×ThresholdSpec 耦合（le/lt 只 upper、
#     ge/gt 只 lower、band 两者均填并显式含含性）；missing_value_policy
#     v1 唯一值 unknown。
#
# 【行为规格】
#   R1 全模型 extra=forbid＋frozen＋strict；判别/枚举字段必填禁 default
#      （IP-D07）；不适用值显式 null；连续工程数值一律 EngineeringQuantity
#      （EV-R19 单形状）。
#   R2 spec_key/version/spec_hash 身份三元组；spec_hash 不在模型内自算
#      （前像与摘要归 derived_preimages.build_versioned_spec_preimage）。
#   R3 无序引用集合按 spec_key/version/spec_hash 唯一（§4.2 dependencies）；
#      inputs/outputs 保持 Schema 声明顺序、field_id 各自唯一。
#   R4 表达式树不执行任何代码（不 eval、不 import）；未知算子/非法 arity/
#      混型数组拒绝。
#
# 【测试要求】tests/contracts/test_evaluation_specs.py（镜像件；判别联合/
#   严格方向耦合/离散档同构/表达式树 arity）。
# 【参照】evaluation §4；hashing §5.9（前像投影排除 spec_hash/content_hash 自身）
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import Field, StringConstraints, model_validator

from waterprint.contracts.engineering_quantity import (
    EngineeringQuantity,
    QuantityPolicyRef,
)
from waterprint.contracts.schema_common import (
    HashHex,
    SchemaVersion,
    StrictFrozenModel,
    Version,
    VersionedSpecRef,
)

__all__ = [
    "ApplicabilitySpec",
    "BaseConditionSelector",
    "ConditionMappingSpec",
    "ConstraintSpec",
    "DeviationRecord",
    "FormulaSpec",
    "InstanceSetExpression",
    "MappingExpression",
    "MappingOperator",
    "NMinusOneConditionSelector",
    "ParameterDefault",
    "ParameterSpec",
    "QuantityIO",
    "SourceRef",
    "ThresholdSpec",
    "ToleranceSpec",
    "ValueRange",
    "VerificationRequirement",
]

_NonEmpty = Annotated[str, StringConstraints(min_length=1)]


class SourceRef(StrictFrozenModel):
    """结构化来源引用（§4.1）：只携带定位与证据指针，不携带验证状态。"""

    source_type: Literal["normative_text", "independent_calc", "public_example"]
    source_id: _NonEmpty
    document_version: Version | None
    locator: str | None
    page: str | None
    evidence_ref: str | None

    @model_validator(mode="after")
    def _check_normative_locator(self) -> SourceRef:
        if (self.source_type == "normative_text"
                and (self.document_version is None or not (self.locator or self.page))):
            raise ValueError("normative_text 必须有正式文本版本与条文或页码定位（§4.1）")
        return self


class QuantityIO(StrictFrozenModel):
    """公式输入/输出量声明（§4.1）：物理量、符号与单位显式。"""

    field_id: _NonEmpty
    symbol: _NonEmpty
    quantity_kind: _NonEmpty
    unit: _NonEmpty


class ValueRange(StrictFrozenModel):
    """取值范围（§4.1）：边界与闭开区间显式；不适用边界为 null。"""

    min: EngineeringQuantity | None
    max: EngineeringQuantity | None
    min_inclusive: bool
    max_inclusive: bool


class ThresholdSpec(StrictFrozenModel):
    """阈值（§4.1）：方向耦合归 ConstraintSpec；两侧含含性显式。"""

    lower: EngineeringQuantity | None
    upper: EngineeringQuantity | None
    lower_inclusive: bool
    upper_inclusive: bool

    @model_validator(mode="after")
    def _check_at_least_one_bound(self) -> ThresholdSpec:
        if self.lower is None and self.upper is None:
            raise ValueError("ThresholdSpec 至少一侧边界非 null（§4.1）")
        return self


class ToleranceSpec(StrictFrozenModel):
    """容差（§4.1）：kind 判别空值耦合；绝对容差带单位且一致。"""

    kind: Literal["none", "absolute", "relative", "combined"]
    absolute_value: EngineeringQuantity | None
    relative_value: EngineeringQuantity | None
    unit: _NonEmpty

    @model_validator(mode="after")
    def _check_kind_coupling(self) -> ToleranceSpec:
        has_abs = self.absolute_value is not None
        has_rel = self.relative_value is not None
        pairs = {
            "none": (False, False),
            "absolute": (True, False),
            "relative": (False, True),
            "combined": (True, True),
        }
        if (has_abs, has_rel) != pairs[self.kind]:
            raise ValueError(f"kind={self.kind} 的容差分量空值形状不符（§4.1）")
        if has_abs:
            assert self.absolute_value is not None
            if self.absolute_value.unit != self.unit:
                raise ValueError("绝对容差 unit 必须与 absolute_value.unit 一致（§4.1）")
        if has_rel:
            assert self.relative_value is not None
            if self.relative_value.unit != "" or self.relative_value.value is None:
                raise ValueError("相对容差为正则无量纲规范值（§4.1/§3.2.2）")
        return self


class ApplicabilitySpec(StrictFrozenModel):
    """适用范围（§4.1）：空数组表示未声明，不解释为已证明全域适用。"""

    condition_keys: tuple[str, ...]
    unit_types: tuple[str, ...]
    process_scope: tuple[str, ...]
    scale_range: ValueRange | None


class VerificationRequirement(StrictFrozenModel):
    """验证要求（§4.1）：方法组合与容差；不得只写『测试通过』。"""

    method: Literal["test", "analysis", "inspection", "demonstration"]
    tolerance: ToleranceSpec
    required_evidence: tuple[SourceRef, ...]

    @model_validator(mode="after")
    def _check_evidence(self) -> VerificationRequirement:
        if not self.required_evidence:
            raise ValueError("required_evidence 为非空数组（§4.1）")
        return self


class DeviationRecord(StrictFrozenModel):
    """偏差记录（§4.1）：实测−期望与解释；失败不得静默改期望。"""

    expected_ref: _NonEmpty
    actual_ref: _NonEmpty
    difference: EngineeringQuantity
    explanation: _NonEmpty


class FormulaSpec(StrictFrozenModel):
    """公式规格（§4.2）：不可变身份＋受控入口＋单位化 IO 与精确依赖闭包。"""

    spec_key: _NonEmpty
    version: Version
    spec_hash: HashHex
    controlled_entrypoint: _NonEmpty
    inputs: tuple[QuantityIO, ...]
    outputs: tuple[QuantityIO, ...]
    dependencies: tuple[VersionedSpecRef, ...]
    sources: tuple[SourceRef, ...]
    applicability: ApplicabilitySpec
    verification_requirements: tuple[VerificationRequirement, ...]

    @model_validator(mode="after")
    def _check_shape(self) -> FormulaSpec:
        for name, ios in (("inputs", self.inputs), ("outputs", self.outputs)):
            if not ios:
                raise ValueError(f"{name} 为非空数组（§4.2）")
            field_ids = [io.field_id for io in ios]
            if len(field_ids) != len(set(field_ids)):
                raise ValueError(f"{name}.field_id 必须唯一（§4.2）")
        keys = [(ref.spec_key, ref.version, ref.spec_hash) for ref in self.dependencies]
        if len(keys) != len(set(keys)):
            raise ValueError("dependencies 按 spec_key/version/spec_hash 必须唯一（§4.2）")
        if not self.sources:
            raise ValueError("sources 为非空数组（§4.2）")
        if not self.verification_requirements:
            raise ValueError("verification_requirements 为非空数组（§4.2）")
        return self


class ParameterDefault(StrictFrozenModel):
    """参数默认值（§4.3.1）：按 data_type 判别的封闭联合，恰含 value/source。"""

    value: EngineeringQuantity | str | bool | int
    source: SourceRef


class ParameterSpec(StrictFrozenModel):
    """参数规格（§4.3）：data_type 判别；连续数值必须 EngineeringQuantity。"""

    spec_key: _NonEmpty
    version: Version
    spec_hash: HashHex
    data_type: Literal["quantity", "string", "boolean", "int"]
    unit: str | None
    value_range: ValueRange | None
    default: ParameterDefault | None
    role: Literal["input", "coefficient", "state"]
    explorable: bool
    discrete_values: (
        tuple[EngineeringQuantity, ...]
        | tuple[str, ...]
        | tuple[bool, ...]
        | tuple[int, ...]
        | None
    )
    sources: tuple[SourceRef, ...]
    missing_policy: Literal["error", "unknown", "use_default"]

    @model_validator(mode="after")
    def _check_discriminated_shape(self) -> ParameterSpec:
        if self.data_type == "quantity":
            if self.unit is None:
                raise ValueError("data_type=quantity 时 unit 必填（§4.3）")
            if self.value_range is None:
                raise ValueError("data_type=quantity 时 value_range 必填（§4.3）")
        elif self.unit is not None:
            raise ValueError("非物理量参数 unit 必须为 null（§4.3）")
        if self.default is not None:
            expected: tuple[type, ...] = {
                "quantity": (EngineeringQuantity,),
                "string": (str,),
                "boolean": (bool,),
                "int": (int,),
            }[self.data_type]
            if not isinstance(self.default.value, expected):
                raise ValueError(
                    f"default.value 必须匹配 data_type={self.data_type} 分支（§4.3.1）"
                )
            if self.data_type == "int" and isinstance(self.default.value, bool):
                raise ValueError("boolean 不得按 int 接受（§4.3.1）")
        if self.missing_policy == "use_default" and self.default is None:
            raise ValueError("missing_policy=use_default 仅在 default 存在时合法（§4.3）")
        if not self.sources:
            raise ValueError("sources 为非空数组（§4.3）")
        self._check_discrete_values()
        return self

    def _check_discrete_values(self) -> None:
        values = self.discrete_values
        if values is None:
            return
        element_type = {
            "quantity": EngineeringQuantity,
            "string": str,
            "boolean": bool,
            "int": int,
        }[self.data_type]
        for item in values:
            if self.data_type == "int" and isinstance(item, bool):
                raise ValueError("离散档 boolean 不得按 int 接受（§4.3.1）")
            if not isinstance(item, element_type):
                raise ValueError(f"discrete_values 必须为 {self.data_type} 同构数组（§4.3.1）")
        if self.data_type == "quantity":
            seen: set[tuple[str | None, int, str, str]] = set()
            for item in values:
                if not isinstance(item, EngineeringQuantity):
                    raise ValueError("quantity 离散档必须为 EngineeringQuantity（§4.3.1）")
                if item.value is None:
                    raise ValueError("quantity 离散档 value 必须非 null（§4.3.1）")
                key = (item.value, item.scale, item.unit, item.dimension)
                if key in seen:
                    raise ValueError("discrete_values 不得重复（§4.3.1）")
                seen.add(key)
        elif len(set(values)) != len(values):
            raise ValueError("discrete_values 不得重复（§4.3.1）")


class BaseConditionSelector(StrictFrozenModel):
    """基线条件选择器（§4.3.2.1）：design/avg 二档。"""

    kind: Literal["base"]
    flow_case: Literal["design", "avg"]


class InstanceSetExpression(StrictFrozenModel):
    """实例集合表达式（§4.3.2.1）：严格判别，不是代码或条件文本。"""

    kind: Literal["explicit_instances", "unit_type"]
    instance_ids: tuple[str, ...] | None
    unit_type: str | None

    @model_validator(mode="after")
    def _check_branch(self) -> InstanceSetExpression:
        if self.kind == "explicit_instances":
            if not self.instance_ids or self.unit_type is not None:
                raise ValueError(
                    "explicit_instances 分支 instance_ids 非空且 unit_type=null（§4.3.2.1）")
            if len(set(self.instance_ids)) != len(self.instance_ids):
                raise ValueError("instance_ids 非空、去重（§4.3.2.1）")
        elif self.unit_type is None or self.instance_ids is not None:
            raise ValueError("unit_type 分支 unit_type 必填且 instance_ids=null（§4.3.2.1）")
        return self


class NMinusOneConditionSelector(StrictFrozenModel):
    """n−1 条件选择器（§4.3.2.1）：逐实例，禁多实例同时停运组合。"""

    kind: Literal["n_minus_1"]
    instance_set: InstanceSetExpression


MappingOperator = Literal[
    "add", "subtract", "multiply", "divide", "negate", "min", "max", "if"
]

_OPERATOR_ARITY: dict[str, tuple[int, int]] = {
    "add": (2, -1),
    "multiply": (2, -1),
    "subtract": (2, 2),
    "divide": (2, 2),
    "negate": (1, 1),
    "min": (2, -1),
    "max": (2, -1),
    "if": (3, 3),
}


class MappingExpression(StrictFrozenModel):
    """结构化映射表达式树（§4.3.2.1）：封闭联合，不执行任意代码。"""

    kind: Literal["parameter", "constant", "quantity", "operator"]
    parameter: VersionedSpecRef | None
    value: EngineeringQuantity | str | bool | int | None
    operator: MappingOperator | None
    operands: tuple[MappingExpression, ...] | None

    def _check_constant_branch(self) -> None:
        if self.value is None or self.parameter is not None or self.operands is not None:
            raise ValueError("constant 节点恰含 value（§4.3.2.1）")
        if not isinstance(self.value, (str, bool, int)):
            raise ValueError("constant 只允许 string/boolean/严格 int（§4.3.2.1）")

    @model_validator(mode="after")
    def _check_branch(self) -> MappingExpression:
        if self.kind == "parameter":
            self._check_parameter_branch()
        elif self.kind == "constant":
            self._check_constant_branch()
        elif self.kind == "quantity":
            self._check_quantity_branch()
        else:
            self._check_operator_branch()
        return self

    def _check_parameter_branch(self) -> None:
        if self.parameter is None or self.value is not None or self.operands is not None:
            raise ValueError("parameter 节点恰含 parameter 引用（§4.3.2.1）")

    def _check_quantity_branch(self) -> None:
        if not isinstance(self.value, EngineeringQuantity):
            raise ValueError("quantity 节点恰含 EngineeringQuantity value（§4.3.2.1）")
        if self.parameter is not None or self.operands is not None:
            raise ValueError("quantity 节点不携带 parameter/operands（§4.3.2.1）")

    def _check_operator_branch(self) -> None:
        if self.operator is None or self.operands is None:
            raise ValueError("operator 节点恰含 operator 与 operands（§4.3.2.1）")
        if self.parameter is not None or self.value is not None:
            raise ValueError("operator 节点不携带 parameter/value（§4.3.2.1）")
        low, high = _OPERATOR_ARITY[self.operator]
        if not (low <= len(self.operands) and (high == -1 or len(self.operands) <= high)):
            raise ValueError(f"算子 {self.operator} 的操作数数量不符（§4.3.2.1）")


MappingExpression.model_rebuild()


#: 方向 × 阈值耦合（§4.1/§4.4）：le/lt 只 upper、ge/gt 只 lower、band 两侧
_DIRECTION_THRESHOLD: dict[str, tuple[bool, bool]] = {
    "le": (False, True),
    "lt": (False, True),
    "ge": (True, False),
    "gt": (True, False),
    "band": (True, True),
}


class ConstraintSpec(StrictFrozenModel):
    """约束规格（§4.4）：严格方向＋阈值/容差快照＋适用范围与强度。"""

    spec_key: _NonEmpty
    version: Version
    spec_hash: HashHex
    observed_field_id: _NonEmpty
    threshold: ThresholdSpec
    unit: _NonEmpty
    direction: Literal["le", "lt", "ge", "gt", "band"]
    tolerance: ToleranceSpec
    applicability: ApplicabilitySpec
    strength: Literal["hard", "advisory"]
    missing_value_policy: Literal["unknown"]
    sources: tuple[SourceRef, ...]

    @model_validator(mode="after")
    def _check_direction_threshold(self) -> ConstraintSpec:
        needs_lower, needs_upper = _DIRECTION_THRESHOLD[self.direction]
        if needs_lower != (self.threshold.lower is not None):
            raise ValueError(f"direction={self.direction} 的 threshold.lower 耦合不符（§4.4）")
        if needs_upper != (self.threshold.upper is not None):
            raise ValueError(f"direction={self.direction} 的 threshold.upper 耦合不符（§4.4）")
        if not self.sources:
            raise ValueError("sources 为非空数组（§4.4）")
        return self


_ConditionSelector = BaseConditionSelector | NMinusOneConditionSelector


class ConditionMappingSpec(StrictFrozenModel):
    """条件映射规格（§4.3.2）：版本化、封闭选择器与表达式树；不执行代码。"""

    schema_version: SchemaVersion
    spec_key: _NonEmpty
    version: Version
    selector: Annotated[_ConditionSelector, Field(discriminator="kind")]
    target_parameter: VersionedSpecRef
    expression: MappingExpression
    unit: str | None
    quantity_policy_ref: QuantityPolicyRef | None
    source_ref: SourceRef
    applicability: ApplicabilitySpec
    content_hash: HashHex

    @model_validator(mode="after")
    def _check_policy_coupling(self) -> ConditionMappingSpec:
        # §4.3.2：目标为 quantity 时 quantity_policy_ref 必填；其余为 null。
        # 目标参数 data_type 在引用解析侧核对（WP3 数值闭包），本层只做空调耦合。
        if self.unit is None and self.quantity_policy_ref is not None:
            raise ValueError("非 quantity 目标的 quantity_policy_ref 必须为 null（§4.3.2）")
        return self
