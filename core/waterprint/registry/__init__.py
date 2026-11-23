"""L1 注册表包根：元数据唯一真源（公式/维度/假设/系数四类注册表的聚合正门）。

输入:  各注册表声明的登记项、data/ 数据包
输出:  四注册表（formulas/dimensions/assumptions/coefficients）公开面的
       惰性聚合正门（__all__ 显式枚举）
"""

# ══════════════════════════════════════════════════════════════════
# 规格说明（骨架冻结；ARCH1 D3 聚合落笔 2026-08-24，消"空正门+白名单漂移"；
# T5 D7 扩展聚合 assumptions/coefficients 2026-08-24——四注册表全部激活；
# WP1-b1 S0 改惰性聚合 2026-11-23——旧 __all__ 全集与公开对象恒等不变）
#
# 【铁律】L1 只依赖 L0 contracts；四类注册表彼此独立、互不 import
#   （一个文件一个注册表，AGENTS §2）。
#
# 【导出白名单】包根聚合已实现四注册表的全部公开面（符号=各文件规格头
#   【公开接口】；__all__ 显式枚举——contracts/__init__.py 同款先例，
#   mypy no-implicit-reexport 与 ruff F401 经 __all__ 认可）：
#   formulas:     FormulaSpec, InvalidFormulaError, ValidationReport,
#                 register, by_id, validate_all, apply
#   dimensions:   FieldSpec, InvalidDimensionError, register_dimension,
#                 dimension_of, dtype_of
#   assumptions:  Assumption, AssumptionSet, DEFAULT_ASSUMPTIONS,
#                 assumption, InvalidAssumptionError, TuningImpact
#                 （TuningImpact 为构造面公开——Assumption 六字段之一）
#   coefficients: Coefficients, CoefficientValue, load_coefficients,
#                 InvalidCoefficientError（data_version 经 Coefficients
#                 属性透出不单列；get/keys/require_keys 为 Coefficients
#                 方法同不单列）
#   白名单外新导出必须先更新 docs/file-contracts.md。
#
# 【惰性聚合】（PEP 562 module __getattr__；WP1 implementation-plan §1.2/§4、
#   IP-S02）包根 import 不再急切装载四注册表子模块：__all__ 各名首次经
#   包根取用时才 import 其定义子模块；子模块名按需 import。动机=新主干
#   子模块（waterprint.registry.municipal / quantity_policies）经
#   `from waterprint.registry.<sub> import X` 导入时不再连带执行旧聚合
#   全集（assumptions/coefficients/dimensions/formulas 四件）。恒等口径同
#   contracts 包根：__all__ 字面量逐名逐序不变；每名解析到定义子模块的
#   同一对象且不缓存；TYPE_CHECKING 块保留静态面（mypy/IDE 类型精确度
#   不变）；_AGGREGATE_MODULES 与 __all__ 逐名一致由 import 期守卫断言。
#
# 【装配副作用迁出注记】（主控裁定 C-02，2026-11-23）
#   改造前包根经急切 import dimensions.py 间接执行 bind_dimension_lookup
#   （manifest R1a 维度查询钩子的依赖倒置装配，bind-once，见 dimensions.py
#   规格头【T3 冻结注记】）——即"任何触及 registry 包的 import 都隐式绑定
#   钩子"。惰性后该隐式链断：各单元包 manifest.py 在模块级调用
#   load_manifest(...)，经 `from waterprint.registry.formulas import ...`
#   不再连带绑定，隔离进程内即 RuntimeError（S0 实测：262 个 core 测试
#   文件中 104 个隔离态变红；全套因收集顺序掩盖）。C-02 裁定：装配改由
#   单元发现根 waterprint/units_lib/__init__.py 的一行显式副作用 import
#   `waterprint.registry.dimensions` 恢复（任何单元包子模块装载前必先经
#   该包根，等价于旧急切包根的全局效果）；waterprint.app 入口链则经
#   waterprint.app → waterprint.solution.grid → dimensions 绑定。钩子
#   未绑定 = 装配缺陷的口径不变（manifest_validation 规格头）。
# ══════════════════════════════════════════════════════════════════

import importlib as _importlib
import pkgutil as _pkgutil
import sys as _sys
from typing import TYPE_CHECKING
from typing import Any as _Any

if TYPE_CHECKING:
    from waterprint.registry.assumptions import (
        DEFAULT_ASSUMPTIONS,
        Assumption,
        AssumptionSet,
        InvalidAssumptionError,
        TuningImpact,
        assumption,
    )
    from waterprint.registry.coefficients import (
        Coefficients,
        CoefficientValue,
        InvalidCoefficientError,
        load_coefficients,
    )
    from waterprint.registry.dimensions import (
        FieldSpec,
        InvalidDimensionError,
        dimension_of,
        dtype_of,
        register_dimension,
    )
    from waterprint.registry.formulas import (
        FormulaSpec,
        InvalidFormulaError,
        ValidationReport,
        by_id,
        register,
        validate_all,
    )

    # apply 的静态导入直取其定义子模块：formulas 正门以函数 apply 再导出并遮蔽
    # 同名子模块（formulas/__init__ 规格头注记），条件导入下经正门取该名
    # 会触发 mypy no-redef 报错；类型面与运行期均为同一函数对象。
    from waterprint.registry.formulas.apply import apply

__all__ = [
    "DEFAULT_ASSUMPTIONS",
    "Assumption",
    "AssumptionSet",
    "CoefficientValue",
    "Coefficients",
    "FieldSpec",
    "FormulaSpec",
    "InvalidAssumptionError",
    "InvalidCoefficientError",
    "InvalidDimensionError",
    "InvalidFormulaError",
    "TuningImpact",
    "ValidationReport",
    "apply",
    "assumption",
    "by_id",
    "dimension_of",
    "dtype_of",
    "load_coefficients",
    "register",
    "register_dimension",
    "validate_all",
]

# __all__ 各名的定义子模块（运行期惰性解析单源；子模块序=字母序）
_AGGREGATE_MODULES: tuple[tuple[str, tuple[str, ...]], ...] = (
    (
        "assumptions",
        (
            "DEFAULT_ASSUMPTIONS",
            "Assumption",
            "AssumptionSet",
            "InvalidAssumptionError",
            "TuningImpact",
            "assumption",
        ),
    ),
    (
        "coefficients",
        (
            "Coefficients",
            "CoefficientValue",
            "InvalidCoefficientError",
            "load_coefficients",
        ),
    ),
    (
        "dimensions",
        (
            "FieldSpec",
            "InvalidDimensionError",
            "dimension_of",
            "dtype_of",
            "register_dimension",
        ),
    ),
    (
        "formulas",
        (
            "FormulaSpec",
            "InvalidFormulaError",
            "ValidationReport",
            "apply",
            "by_id",
            "register",
            "validate_all",
        ),
    ),
)
_EXPORT_SOURCE: dict[str, str] = {
    name: f"{__package__}.{module}"
    for module, names in _AGGREGATE_MODULES
    for name in names
}
if set(_EXPORT_SOURCE) != set(__all__) or len(_EXPORT_SOURCE) != len(__all__):
    raise RuntimeError(
        "registry 包根聚合清单漂移：_AGGREGATE_MODULES 须与 __all__ 逐名一致"
        "（两份清单同批修改——消白名单漂移宗旨）"
    )


def _submodules() -> frozenset[str]:
    """包内可导入子模块名（不含 _ 前缀件；每次调用重扫——新增子模块免登记）。"""
    return frozenset(
        info.name for info in _pkgutil.iter_modules(__path__) if not info.name.startswith("_")
    )


def __getattr__(name: str) -> _Any:
    """包根惰性解析：__all__ 名→定义子模块同名对象；子模块名→按需 import。"""
    source = _EXPORT_SOURCE.get(name)
    if source is not None:
        module = _sys.modules.get(source)
        if module is None:
            module = _importlib.import_module(source)
        return getattr(module, name)
    if name in _submodules():
        return _importlib.import_module(f"{__package__}.{name}")
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def __dir__() -> list[str]:
    return sorted(set(globals()) | set(__all__) | _submodules())
