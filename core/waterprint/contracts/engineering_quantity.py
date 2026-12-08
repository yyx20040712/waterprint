"""EngineeringQuantity、字段 policy、输入/结果量化与 QuantizationReport（WP1 S1）。

输入:  hashing §3 工程数值预处理契约（规范形/§3.2 policy/§3.3 输入侧换算/
       §3.4 结果侧）＋§12.1.1 八输入 DTO
输出:  EngineeringQuantity/EngineeringQuantityPolicy/QuantizationReport 等值对象；
       quantize_user_quantity/quantize_result_quantity；pint Decimal 换算边界
"""

# ══════════════════════════════════════════════════════════════════
# 规格说明（WP1-b1 S1，2026-11-23；hashing §3/§12.1；H-R03）
#
# 【公开接口】15 名（TOML 登记；§12.1.1 八 DTO 全部落本文件）
#   EngineeringQuantity{value:str|None, scale:int, unit, dimension}
#       ——唯一规范形（a6 R5-02）：value=null 即 unknown，判别键即 value
#       是否为 null；value 非空时=未缩放整数十进制文本
#       ^[0-9]$|^-?[1-9][0-9]*$（禁 +/前导零/-0/小数点/指数/空白）。
#   EngineeringQuantityPolicy：§3.2 十一字段（definition_status/
#       allowed_scales v1 恰 [scale]/rounding_mode=half_even/
#       excess_precision=quantize_and_echo|reject）。
#   八输入 DTO＋QuantityPolicyRef＋QuantizationReport（§12.1.1 字段表逐字段）。
#   quantize_user_quantity(raw, policy) -> (EngineeringQuantity,
#       QuantizationReport)；quantize_result_quantity(input, policy)
#       -> EngineeringQuantity（结果侧无用户报告）。
#
# 【行为规格】
#   R1 scale 硬上限 24（a6 R5-15）：任何幂构造/量化前先校验——非严格 int
#      → engineering_policy_mismatch；int 越界 [0,24] 超上界 →
#      canonical_resource_limit（H-O04 防资源放大）、负值 → mismatch。
#      value 文本长度 ≤256（H-O04 主控批准）→ 超限 canonical_resource_limit。
#   R2 量化=十进制 half-even（ROUND_HALF_EVEN）；采用精确有理/整数算法
#      （§3.4 第 4 条"等价的十进制字符串/整数算法"）——单位换算因子经
#      pint Decimal 路径提取（§3.3），非有限小数因子以连分数恢复精确
#      有理值（实验在案：pint non_int_type=Decimal 类型纯净；m3/d→m3/s
#      因子 1/86428…为循环小数，pint 28 位舍入会污染决胜位——
#      129600 m3/d@scale0 必须量化为 2 而非 1）。
#   R3 输入侧（§3.3）：RawQuantityInput.unit 必须在 policy 规范单位的
#      接受白名单内（§3.2.2 表）；先换算后量化再包含式范围检查；
#      changed=精确值≠量化值（等价单位/纯文本形态不置位）。
#   R4 超精度：quantize_and_echo 量化并回显；reject 且 changed →
#      engineering_registry_precision_exceeded（先于范围检查）。
#   R5 结果侧（§3.4）：value 仅 Decimal|float（bool/int 拒绝）；float 按
#      Decimal.from_float 精确二进制值；越范围 → engineering_result_
#      contract_violation（不饱和/不截断/不写 Infinity）。
#   R6 量纲/单位 registry ID 表（§3.2.2）与 pint Decimal 换算边界
#      （§3.3）承载于兄弟模块 quantity_units.py（C-03 拆件先登记：
#      564 行超预算，表+换算独立单一职责；单位语义零变化）。
#
# 【禁止】手写换算系数（因子只经 pint 提取）；round(；float 进规范值。
#
# 【测试要求】tests/contracts/test_engineering_quantity.py（Q01～Q12、
#   换算精确性 canary、DTO 边界、H-O04 长度上限）。
# 【参照】hashing §3/§11/§12.1；integration-notes §7（C-01）
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

import re
from decimal import Decimal
from fractions import Fraction
from math import isfinite
from typing import Annotated, Literal

from pydantic import BaseModel, BeforeValidator, ConfigDict, StringConstraints, model_validator

from waterprint.contracts.quantity_units import (
    ACCEPTED_INPUT_UNITS,
    CANONICAL_UNITS,
    UNIT_DIMENSIONS,
    EngineeringValueError,
    conversion_factor,
)
from waterprint.contracts.schema_common import (
    Id,
    Version,
    VersionedSpecRef,
    _FrozenIntSeq,
    _FrozenStrSeq,
)

__all__ = [
    "ConditionMappingSpecPackage",
    "DesignSpaceInput",
    "EngineeringQuantity",
    "EngineeringQuantityPolicy",
    "EngineeringValueError",
    "ParameterSpecPackage",
    "QuantityPolicyRef",
    "QuantizationReport",
    "RawQuantityInput",
    "ResultQuantizationInput",
    "SpecPackageInput",
    "VerificationRecordInput",
    "ViewStatePatch",
    "quantize_result_quantity",
    "quantize_user_quantity",
]

SCALE_MAX = 24  # scale 实现硬上限（hashing §3.1 a6；非产品精度承诺）
VALUE_TEXT_MAX_LENGTH = 256  # EngineeringQuantity.value 文本长度上限（H-O04）
_FACTOR_RECOVER_BOUND = 10**9  # 循环小数因子连分数恢复的分母上界（白名单因子均 ≤86400）
_POLICY_ID_PATTERN = re.compile(
    r"^[a-z][a-z0-9]*(?:_[a-z0-9]+)*(?:\.[a-z][a-z0-9]*(?:_[a-z0-9]+)*)*$"
)
_VALUE_PATTERN = re.compile(r"^(0|-?[1-9][0-9]*)$")
_INPUT_DECIMAL_PATTERN = re.compile(r"^-?(0|[1-9][0-9]*)(\.[0-9]+)?$")
_SEMVER_PATTERN = re.compile(r"^\d+\.\d+\.\d+$")

class _StrictModel(BaseModel):
    """严格不可变基座：extra=forbid＋frozen＋strict（schema_common R1 同款私有基座）。"""

    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)


def _validate_scale(value: object) -> int:
    """scale 先校验后计算（a6 R5-15）：非严格 int/负值=mismatch，>24=资源上限。"""
    if isinstance(value, bool) or not isinstance(value, int):
        raise EngineeringValueError(
            "engineering_policy_mismatch", f"scale 必须为严格 int：{value!r}"
        )
    if value > SCALE_MAX:
        raise EngineeringValueError(
            "canonical_resource_limit", f"scale 超实现硬上限 {SCALE_MAX}：{value}"
        )
    if value < 0:
        raise EngineeringValueError(
            "engineering_policy_mismatch", f"scale 不得为负：{value}"
        )
    return value


Scale = Annotated[int, BeforeValidator(_validate_scale)]


def _require_value_grammar(value: str | None, path: str = "/value") -> None:
    if value is None:
        return
    if len(value) > VALUE_TEXT_MAX_LENGTH:
        raise EngineeringValueError(
            "canonical_resource_limit",
            f"value 文本长度超 {VALUE_TEXT_MAX_LENGTH}",
            path,
        )
    if _VALUE_PATTERN.match(value) is None:
        raise EngineeringValueError(
            "engineering_quantity_noncanonical_integer",
            f"value 非规范未缩放整数十进制文本：{value!r}",
            path,
        )


def _require_unit_dimension(unit: str, dimension: str) -> None:
    registered = UNIT_DIMENSIONS.get(unit)
    if registered is None:
        raise EngineeringValueError(
            "engineering_policy_mismatch", f"未知单位 registry ID：{unit!r}"
        )
    if registered != dimension:
        raise EngineeringValueError(
            "engineering_policy_mismatch",
            f"单位 {unit!r} 的量纲为 {registered!r}，与 dimension={dimension!r} 不符",
        )


class EngineeringQuantity(_StrictModel):
    """工程数值唯一规范形（§3.1）：value=null 即 unknown，其余三槽仍必填。"""

    value: str | None
    scale: Scale
    unit: str
    dimension: str

    @model_validator(mode="after")
    def _check_normative_form(self) -> EngineeringQuantity:
        _require_value_grammar(self.value)
        _require_unit_dimension(self.unit, self.dimension)
        return self


class EngineeringQuantityPolicy(_StrictModel):
    """字段级 policy（§3.2）：该字段唯一落盘与哈希口径。"""

    policy_id: str
    policy_version: str
    definition_status: Literal["pending", "resolved"]
    scale: Scale
    allowed_scales: _FrozenIntSeq  # S6-R B1（§12.4.2）配方①：装载后不可变序列
    unit: str
    dimension: str
    rounding_mode: Literal["half_even"]
    minimum_value: str | None
    maximum_value: str | None
    excess_precision: Literal["quantize_and_echo", "reject"]

    @model_validator(mode="after")
    def _check_policy_shape(self) -> EngineeringQuantityPolicy:
        if _POLICY_ID_PATTERN.match(self.policy_id) is None:
            raise EngineeringValueError(
                "engineering_policy_mismatch",
                f"policy_id 不符合 §3.2.3 命名模式：{self.policy_id!r}",
            )
        if _SEMVER_PATTERN.match(self.policy_version) is None:
            raise EngineeringValueError(
                "engineering_policy_mismatch",
                f"policy_version 非 SemVer：{self.policy_version!r}",
            )
        if self.allowed_scales != (self.scale,):  # v1 唯一合法精度（§3.2）
            raise EngineeringValueError(
                "engineering_policy_mismatch",
                f"v1 allowed_scales 必须恰为 [scale]：{self.allowed_scales!r}",
            )
        for bound in (self.minimum_value, self.maximum_value):
            if bound is not None and _VALUE_PATTERN.match(bound) is None:
                raise EngineeringValueError(
                    "engineering_policy_mismatch",
                    f"范围边界非规范 scaled integer 文本：{bound!r}",
                )
        if self.unit not in CANONICAL_UNITS:
            raise EngineeringValueError(
                "engineering_policy_mismatch",
                f"policy.unit 必须为规范单位：{self.unit!r}",
            )
        _require_unit_dimension(self.unit, self.dimension)
        return self


class QuantityPolicyRef(_StrictModel):
    """共用 policy 引用（§12.1.1）：已解析 policy_id＋精确版本，不取 latest。"""

    policy_id: str
    policy_version: str

    @model_validator(mode="after")
    def _check_resolved_id(self) -> QuantityPolicyRef:
        if _POLICY_ID_PATTERN.match(self.policy_id) is None:
            raise EngineeringValueError(
                "engineering_policy_mismatch",
                f"pending 模板占位符不得进入实际 DTO：{self.policy_id!r}",
            )
        if _SEMVER_PATTERN.match(self.policy_version) is None:
            raise EngineeringValueError(
                "engineering_policy_mismatch",
                f"policy_version 非 SemVer：{self.policy_version!r}",
            )
        return self


class RawQuantityInput(_StrictModel):
    """用户十进制录入（§12.1.1）：有限十进制文本＋显式输入单位，无默认值。"""

    field_path: str
    input_decimal: Annotated[
        str, StringConstraints(pattern=r"^-?(0|[1-9][0-9]*)(\.[0-9]+)?$")
    ]
    unit: str


class ResultQuantizationInput(_StrictModel):
    """引擎结果量化输入（§12.1.1）：内部边界值，bool/int 不得隐式进入。"""

    field_path: str
    value: Decimal | float


class SpecPackageInput(_StrictModel):
    """通用规格数值叶装载（§12.1.1）：数据包携带规范形，不接收裸值。"""

    spec_key: str
    version: Version
    field_path: str
    value: EngineeringQuantity
    policy_ref: QuantityPolicyRef


class ParameterSpecPackage(_StrictModel):
    """ParameterSpec 默认值与离散档装载（§12.1.1）：data_type 判别唯一分支。"""

    spec_key: str
    version: Version
    data_type: Literal["quantity", "string", "boolean", "int"]
    field_path: str
    value: EngineeringQuantity | str | bool | int
    policy_ref: QuantityPolicyRef | None

    @model_validator(mode="after")
    def _check_branch(self) -> ParameterSpecPackage:
        if self.data_type == "quantity":
            if not isinstance(self.value, EngineeringQuantity) or self.policy_ref is None:
                raise EngineeringValueError(
                    "engineering_policy_mismatch",
                    "data_type=quantity 时 value 必须 EngineeringQuantity 且 policy_ref 必填",
                    self.field_path,
                )
        elif self.policy_ref is not None or isinstance(self.value, EngineeringQuantity):
            raise EngineeringValueError(
                "engineering_policy_mismatch",
                f"data_type={self.data_type} 分支不得携带 quantity 值或 policy_ref",
                self.field_path,
            )
        return self


class ConditionMappingSpecPackage(_StrictModel):
    """条件映射 quantity 节点装载（§12.1.1）。"""

    spec_key: str
    version: Version
    target_parameter: VersionedSpecRef
    node_path: str
    value: EngineeringQuantity
    quantity_policy_ref: QuantityPolicyRef


class VerificationRecordInput(_StrictModel):
    """验证容差与偏差数值装载（§12.1.1）：已量化规范值，不静默改写。"""

    verification_id: str
    target: VersionedSpecRef
    field_path: str
    value: EngineeringQuantity
    policy_ref: QuantityPolicyRef


class DesignSpaceInput(_StrictModel):
    """设计空间连续数值叶装配（§12.1.1）：轴值/固定上下文二选一判别。"""

    field_path: str
    value: EngineeringQuantity
    policy_ref: QuantityPolicyRef
    parameter_spec: VersionedSpecRef | None
    context_key: str | None

    @model_validator(mode="after")
    def _check_discriminator(self) -> DesignSpaceInput:
        has_spec, has_key = self.parameter_spec is not None, self.context_key is not None
        if has_spec == has_key:
            raise EngineeringValueError(
                "engineering_policy_mismatch",
                "parameter_spec 与 context_key 必须恰有一个非 null",
                self.field_path,
            )
        if has_spec and self.value.value is None:
            raise EngineeringValueError(
                "engineering_policy_mismatch", "离散档 value.value 必须非 null",
                self.field_path,
            )
        return self


class ViewStatePatch(_StrictModel):
    """连续筛选值的本地补丁输入（§12.1.1）：只改本地 view_hash，不创建 Run。"""

    view_state_id: Id
    view_key: str
    filter_key: str
    value: RawQuantityInput | str | bool | _FrozenStrSeq  # S6-R B1（§12.4.2）配方①
    enabled: bool
    policy_ref: QuantityPolicyRef | None

    @model_validator(mode="after")
    def _check_branch(self) -> ViewStatePatch:
        if isinstance(self.value, RawQuantityInput):
            if self.policy_ref is None:
                raise EngineeringValueError(
                    "engineering_policy_mismatch",
                    "连续数值分支 policy_ref 必填（view_filter.<filter_key>）",
                    f"/filters/{self.filter_key}",
                )
        elif self.policy_ref is not None:
            raise EngineeringValueError(
                "engineering_policy_mismatch", "非连续分支 policy_ref 必须为 null",
                f"/filters/{self.filter_key}",
            )
        return self


class QuantizationReport(_StrictModel):
    """量化报告（§12.1.1）：恰六键；不进入任何工程前像。"""

    field_path: str
    policy_id: str
    policy_version: str
    input_decimal: str
    quantized_value: EngineeringQuantity
    changed: bool


def _quantize_half_even(exact: Fraction, scale: int) -> tuple[int, bool]:
    """精确有理 half-even 量化到 ×10^scale 整数（§3.4 第 4 条整数算法）。

    返回 (scaled_integer, changed)；changed=量化改变数值（文本形态不置位）。
    """
    scaled = exact * (10**scale)
    numerator, denominator = scaled.numerator, scaled.denominator
    sign = -1 if numerator < 0 else 1
    quotient, remainder = divmod(sign * numerator, denominator)
    double = 2 * remainder
    rounds_up = double > denominator or (double == denominator and quotient % 2 == 1)
    scaled_integer = sign * (quotient + 1) if rounds_up else sign * quotient
    return scaled_integer, scaled != scaled_integer


def _range_check(scaled_integer: int, policy: EngineeringQuantityPolicy) -> None:
    """量化后的包含式范围检查（先量化再检查，§3.3）。"""
    minimum = int(policy.minimum_value) if policy.minimum_value is not None else None
    maximum = int(policy.maximum_value) if policy.maximum_value is not None else None
    if (minimum is not None and scaled_integer < minimum) or (
        maximum is not None and scaled_integer > maximum
    ):
        raise EngineeringValueError(
            "engineering_value_out_of_range",
            f"量化后越界：{scaled_integer}（policy 范围 [{minimum}, {maximum}]）",
        )


def quantize_user_quantity(
    raw: RawQuantityInput, policy: EngineeringQuantityPolicy
) -> tuple[EngineeringQuantity, QuantizationReport]:
    """用户录入量化（§3.3）：换算→half_even 量化→范围检查→回显报告。"""
    accepted = ACCEPTED_INPUT_UNITS.get(policy.unit, frozenset({policy.unit}))
    if raw.unit not in accepted:
        raise EngineeringValueError(
            "engineering_policy_mismatch",
            f"输入单位 {raw.unit!r} 不在 {policy.unit!r} 的接受白名单内",
            raw.field_path,
        )
    factor = (
        conversion_factor(raw.unit, policy.unit)
        if raw.unit != policy.unit
        else Fraction(1)
    )
    exact = Fraction(raw.input_decimal) * factor
    scaled_integer, changed = _quantize_half_even(exact, policy.scale)
    if policy.excess_precision == "reject" and changed:
        raise EngineeringValueError(
            "engineering_registry_precision_exceeded",
            "registry 默认值超精度：reject 模式不量化装载",
            raw.field_path,
        )
    _range_check(scaled_integer, policy)
    quantity = EngineeringQuantity(
        value=str(scaled_integer), scale=policy.scale,
        unit=policy.unit, dimension=policy.dimension,
    )
    report = QuantizationReport(
        field_path=raw.field_path, policy_id=policy.policy_id,
        policy_version=policy.policy_version, input_decimal=raw.input_decimal,
        quantized_value=quantity, changed=changed,
    )
    return quantity, report


def _result_exact(value: Decimal | float, field_path: str) -> Fraction:
    """结果值→精确有理：float 按 Decimal.from_float 精确二进制值（§3.4 第 3 条）。"""
    if isinstance(value, bool) or not isinstance(value, (float, Decimal)):
        raise EngineeringValueError(
            "engineering_result_contract_violation",
            f"结果值必须 Decimal|float：{type(value).__name__}",
            field_path,
        )
    if isinstance(value, float):
        if not isfinite(value):
            raise EngineeringValueError(
                "engineering_result_contract_violation",
                f"结果值非有限：{value!r}", field_path,
            )
        return Fraction(Decimal.from_float(value))
    if not value.is_finite():
        raise EngineeringValueError(
            "engineering_result_contract_violation",
            f"结果值非有限：{value!r}", field_path,
        )
    return Fraction(value)


def quantize_result_quantity(
    result_input: ResultQuantizationInput, policy: EngineeringQuantityPolicy
) -> EngineeringQuantity:
    """结果侧量化（§3.4）：只返回规范值；越范围为结果契约违反。"""
    exact = _result_exact(result_input.value, result_input.field_path)
    scaled_integer, _ = _quantize_half_even(exact, policy.scale)
    minimum = int(policy.minimum_value) if policy.minimum_value is not None else None
    maximum = int(policy.maximum_value) if policy.maximum_value is not None else None
    if (minimum is not None and scaled_integer < minimum) or (
        maximum is not None and scaled_integer > maximum
    ):
        raise EngineeringValueError(
            "engineering_result_contract_violation",
            f"结果越输出 policy 范围：{scaled_integer}（[{minimum}, {maximum}]）",
            result_input.field_path,
        )
    return EngineeringQuantity(
        value=str(scaled_integer), scale=policy.scale,
        unit=policy.unit, dimension=policy.dimension,
    )
