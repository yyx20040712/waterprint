"""量纲/单位 registry ID 表与 pint Decimal 受控十进制换算边界（WP1 S1）。

输入:  hashing §3.2.2（量纲/单位 registry ID 表）＋§3.3（十进制精确换算）
输出:  UNIT_DIMENSIONS/CANONICAL_UNITS/ACCEPTED_INPUT_UNITS 表；
       conversion_factor（pint Decimal 路径→精确有理因子）
"""

# ══════════════════════════════════════════════════════════════════
# 规格说明（WP1-b1 S1，2026-11-23；hashing §3.2.2/§3.3）
#   R1 unit ID 沿主仓 quantity.py 规范串（不改显示符号）；dimension ID
#      非空小写（dimensionless 显式 ID，单位 ID=空串）。
#   R2 换算因子只经 pint Decimal 路径提取（non_int_type=Decimal——类型
#      纯净无 binary64 泄漏；实验记录见 s1/evidence.md）；"m3"/"m2" 为
#      单位定义字符串（quantity.py 同款，非手写换算系数）。
#   R3 循环小数因子（m3/d→m3/s=1/86400）以连分数恢复精确有理值并经
#      反向因子复核——pint 28 位舍入会污染 half-even 决胜位（129600
#      m3/d@scale0 必须量化为 2 而非 1，缺陷探针在案）。
#   R4 零内部依赖（L0 基座，仅标准库＋pint）；表为声明面真源。
#
# 【测试要求】tests/contracts/test_engineering_quantity.py（换算精确性
#   canary 经 quantize_user_quantity 间接覆盖本表与因子）。
# 【参照】hashing §3.2.2/§3.3；ADR-002；C-01（integration-notes §7）
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

from decimal import Decimal
from fractions import Fraction
from functools import cache

import pint

__all__ = [
    "ACCEPTED_INPUT_UNITS",
    "CANONICAL_UNITS",
    "UNIT_DIMENSIONS",
    "EngineeringValueError",
    "conversion_factor",
]


class EngineeringValueError(Exception):
    """工程量化拒绝（hashing §12.1）：code/message/path（path=JSON Pointer）。

    定义于下层单位边界（换算拒绝即工程域错误），engineering_quantity
    再导出保持 TOML 登记公开面不变。
    """

    def __init__(self, code: str, message: str, path: str = "") -> None:
        super().__init__(f"[{code}] path={path!r} {message}")
        self.code = code
        self.message = message
        self.path = path

_FACTOR_RECOVER_BOUND = 10**10  # 连分数恢复分母上界（白名单因子分母 ≤86400；字面量属门禁允许集）

# 量纲/单位 registry ID 表（hashing §3.2.2；unit ID 沿 quantity.py 规范串）
UNIT_DIMENSIONS: dict[str, str] = {
    "m3/s": "flow", "m3/h": "flow", "m3/d": "flow",
    "mg/L": "concentration", "g/m3": "concentration",
    "m": "length", "mm": "length",
    "m2": "area", "m3": "volume", "kg": "mass",
    "s": "time", "h": "time", "min": "time", "d": "time",
    "m/s": "velocity", "W": "power", "degC": "temperature",
    "": "dimensionless", "deg": "plane_angle",
}
CANONICAL_UNITS: frozenset[str] = frozenset({
    "m3/s", "m3/h", "mg/L", "m", "m2", "m3", "kg", "s", "h", "min", "d",
    "m/s", "W", "degC", "", "deg",
})
#: 按规范单位键的接受输入白名单（§3.2.2"该 DimKey 的既有接受输入"）
ACCEPTED_INPUT_UNITS: dict[str, frozenset[str]] = {
    "m3/s": frozenset({"m3/s", "m3/d"}),
    "m3/h": frozenset({"m3/h"}),
    "mg/L": frozenset({"mg/L", "g/m3"}),
    "m": frozenset({"m", "mm"}),
    **{unit: frozenset({unit}) for unit in (
        "m2", "m3", "kg", "s", "h", "min", "d", "m/s", "W", "degC", "", "deg",
    )},
}


_UREG: pint.UnitRegistry[Decimal] = pint.UnitRegistry(non_int_type=Decimal)
_UREG.define("m3 = m**3")
_UREG.define("m2 = m**2")


def _pint_factor(source: str, target: str) -> Fraction:
    """经 pint Decimal 路径取 1 source→target 的因子（精确有限小数时即精确）。"""
    try:
        magnitude = (Decimal(1) * _UREG.parse_units(source)).to(target).magnitude
    except pint.PintError as exc:
        raise EngineeringValueError(
            "engineering_policy_mismatch",
            f"单位 {source!r}→{target!r} 经 pint 解析失败：{exc}",
        ) from exc
    if not isinstance(magnitude, Decimal):
        raise EngineeringValueError(
            "engineering_policy_mismatch",
            f"pint Decimal 路径泄漏非 Decimal 类型：{type(magnitude).__name__}",
        )
    return Fraction(magnitude)


@cache
def conversion_factor(source_unit: str, canonical_unit: str) -> Fraction:
    """精确有理换算因子：双向自洽即精确；循环小数以连分数恢复并经反向因子复核。"""
    if UNIT_DIMENSIONS[source_unit] != UNIT_DIMENSIONS[canonical_unit]:
        raise EngineeringValueError(
            "engineering_policy_mismatch",
            f"单位 {source_unit!r} 与 {canonical_unit!r} 量纲不符",
        )
    forward = _pint_factor(source_unit, canonical_unit)
    inverse = _pint_factor(canonical_unit, source_unit)
    if forward * inverse == 1:
        return forward
    # 双向至少一侧为 28 位舍入近似（循环小数因子）：两侧各自连分数恢复
    # 后乘积归一即认定精确（pint 定义常数为小整数/十进制幂，真分母远
    # 小于恢复界，舍入误差 << 1/(2·界²)，恢复唯一性成立）。
    recovered_forward = forward.limit_denominator(_FACTOR_RECOVER_BOUND)
    recovered_inverse = inverse.limit_denominator(_FACTOR_RECOVER_BOUND)
    if recovered_forward * recovered_inverse == 1:
        return recovered_forward
    raise EngineeringValueError(
        "engineering_policy_mismatch",
        f"换算因子不可精确恢复：{source_unit!r}→{canonical_unit!r}",
    )
