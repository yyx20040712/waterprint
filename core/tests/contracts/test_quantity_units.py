"""quantity_units 单位边界测试：registry ID 表与 pint Decimal 精确换算（WP1 S1）。

覆盖:  hashing §3.2.2（表一致性）＋§3.3（十进制精确换算——因子精确性、
       循环小数恢复、类型纯净与量纲拒绝）。
"""

from __future__ import annotations

from decimal import Decimal
from fractions import Fraction

import pytest

from waterprint.contracts.quantity_units import (
    ACCEPTED_INPUT_UNITS,
    CANONICAL_UNITS,
    UNIT_DIMENSIONS,
    conversion_factor,
)


def test_registry_tables_internal_consistency() -> None:
    assert set(UNIT_DIMENSIONS) >= CANONICAL_UNITS
    for unit in CANONICAL_UNITS:
        assert unit in ACCEPTED_INPUT_UNITS
        assert ACCEPTED_INPUT_UNITS[unit] >= {unit}
        for accepted in ACCEPTED_INPUT_UNITS[unit]:
            assert UNIT_DIMENSIONS[accepted] == UNIT_DIMENSIONS[unit]


def test_finite_decimal_factors_exact() -> None:
    assert conversion_factor("mm", "m") == Fraction(1, 1000)
    assert conversion_factor("g/m3", "mg/L") == 1
    assert conversion_factor("m", "m") == 1


def test_repeating_factor_recovered_exactly() -> None:
    # 1 m3/d = 1/86400 m3/s：pint Decimal 前向因子为 28 位舍入近似，
    # 连分数恢复必须得到精确有理值（129600 m3/d=1.5 决胜位 canary 的根）。
    assert conversion_factor("m3/d", "m3/s") == Fraction(1, 86400)
    assert conversion_factor("m3/s", "m3/d") == 86400


def test_dimension_mismatch_rejected() -> None:
    with pytest.raises(Exception):
        conversion_factor("mm", "kg")


def test_factor_is_not_float_contaminated() -> None:
    # 类型纯净探针：pint Decimal 路径的产物是有理/Decimal 族，绝无 float 因子
    factor = conversion_factor("mm", "m")
    assert isinstance(factor, Fraction)
    assert factor == Fraction(Decimal("0.001"))
