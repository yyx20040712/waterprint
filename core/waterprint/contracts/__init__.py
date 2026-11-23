"""L0 契约层包根：全系统共同语言，零内部依赖（只允许标准库与 pint）。

输入:  无
输出:  契约子模块公开面的惰性聚合正门（__all__ 显式枚举，跨包只走正门，AGENTS §1）
"""

# ══════════════════════════════════════════════════════════════════
# 规格说明（ARCH1 D3 聚合落笔，2026-08-24，消"空正门+白名单漂移"；
# WP1-b1 S0 改惰性聚合 2026-11-23——旧 __all__ 全集与公开对象恒等不变）
#
# 【零依赖铁律】本包内文件禁止 import 任何其他内部层；quantity.py 是全库
#   唯一允许 import pint 的文件（import-linter 强制）。
#
# 【聚合口径】包根聚合 25 个子模块中 14 个的公开面（符号=各子模块
#   规格头【公开接口】/file-contracts 输出列；__all__ 显式枚举——
#   manifest.py 再导出先例，mypy no-implicit-reexport 与 ruff F401 经
#   __all__ 认可）：
#   quantity:      Quantity, DimKey, InvalidUnitError, InvalidQuantityError
#   flow:          WaterFlow, make_flow, InvalidFlowError
#   quality:       WaterQuality, EffluentStandard, margin, INDICATORS,
#                  InvalidQualityError
#   sludge:        SludgeFlow, make_sludge, mix, InvalidSludgeError
#   ports:         Port, PortRef, Edge, FluidKind, Direction, validate_edge,
#                  InvalidConnection
#   unit_api:      UnitContext, UnitResult, Unit, Severity, Warning
#   manifest:      ParamSpec, ConditionMapping, UnitManifest, load_manifest,
#                  bind_dimension_lookup, InvalidUnitConfig
#   condition:     FlowCase, OperatingCondition, ConditionSet,
#                  build_condition_set（InvalidUnitConfig 同层引用 manifest）
#   project_schema: ProjectFile, DesignState, ViewState, Metadata,
#                  parse_project
#   result_schema: PlantResult, UnitResultSnapshot, TraceNode, ReproTriple,
#                  serialize, deserialize, InvalidResultError
#   expr:          ExprSyntaxError, ALLOWED_FUNCS, parse_checked, eval_checked
#   trace_api:     TraceNodeSpec, TraceSink（协议面）
#   edge_parsing:  endpoint_from, edges_from（B3-c 批 2c 收敛件——design.edges
#                  解析内核，拒绝异常类注入）
#   domain_exceptions: DOMAIN_EXCEPTIONS_CORE（B3-c 批 2c 收敛件——领域
#                  异常族公共核心单源）
#   不直接聚合：manifest_validation（内部文件，其公开符号
#   InvalidUnitConfig/bind_dimension_lookup 经 manifest 再导出已可达）；
#   run_env（T7a 已实现冻结——RunEnv/EngineParam 经模块路径与 app
#   装配层再导出消费，未入包根正门）；validation/trust/trust_serde
#   （校验警告/信任诊断域契约，经各自模块路径消费）；drawing_projection
#   六件（UF-32 出图取数对照，分线表聚合正门在 drawing_projection.py）。
#   白名单外的新导出名必须先更新 docs/file-contracts.md。
#
# 【惰性聚合】（PEP 562 module __getattr__；ARCH1 二审 I-1 当年记档的
#   "再议惰性聚合"自本批落地）
#   包根 import 不再急切装载聚合子模块：`import waterprint.contracts` 零
#   子模块装载；__all__ 各名首次经包根取用时才 import 其定义子模块。
#   动机（WP1 implementation-plan §1.2/§4、IP-S02）：新主干子模块（如
#   waterprint.contracts.canonical_json）经 `from waterprint.contracts.<sub>
#   import X` 导入时，不再连带执行旧聚合全集（原副作用=任意子模块 import
#   先行执行包 __init__ 的 14 件急切装载，含 pydantic 全量建型）。
#   恒等口径：
#   - __all__ 字面量逐名逐序不变（ruff RUF022 isort 风格序：常量→类→函数）；
#   - 每名解析到定义子模块的同一对象，且不缓存——包根属性恒等于定义
#     子模块当前绑定（monkeypatch 定义子模块后经包根取用同步可见）；
#   - from-import、`import *`、hasattr/getattr、pickle 按名还原均经
#     __getattr__ 等价解析；
#   - 子模块属性（如 waterprint.contracts.quantity）按需 import 并返回
#     模块对象。原口径=仅聚合面 14 件及其传递依赖在包 import 后即为包根
#     属性，其余子模块须先显式 import；现统一为"任意可导入子模块按需
#     装载"（对不可导入名仍抛 AttributeError）；
#   - __dir__ = 模块级名 ∪ __all__ ∪ 子模块名。
#   静态面（mypy/IDE）：TYPE_CHECKING 块内保留同名 import——类型精确度
#   与改造前一致（ruff F822 保证 __all__ ⊆ 静态可见名）；运行期该块不执行。
#   _AGGREGATE_MODULES 与 __all__ 的逐名一致性由 import 期守卫断言（两份
#   清单防漂移——"消白名单漂移"宗旨延续）。
# ══════════════════════════════════════════════════════════════════

import importlib as _importlib
import pkgutil as _pkgutil
import sys as _sys
from typing import TYPE_CHECKING
from typing import Any as _Any

if TYPE_CHECKING:
    from waterprint.contracts.condition import (
        ConditionSet,
        FlowCase,
        OperatingCondition,
        build_condition_set,
    )
    from waterprint.contracts.domain_exceptions import DOMAIN_EXCEPTIONS_CORE
    from waterprint.contracts.edge_parsing import edges_from, endpoint_from
    from waterprint.contracts.expr import (
        ALLOWED_FUNCS,
        ExprSyntaxError,
        eval_checked,
        parse_checked,
    )
    from waterprint.contracts.flow import InvalidFlowError, WaterFlow, make_flow
    from waterprint.contracts.manifest import (
        ConditionMapping,
        InvalidUnitConfig,
        ParamSpec,
        UnitManifest,
        bind_dimension_lookup,
        load_manifest,
    )
    from waterprint.contracts.ports import (
        Direction,
        Edge,
        FluidKind,
        InvalidConnection,
        Port,
        PortRef,
        validate_edge,
    )
    from waterprint.contracts.project_schema import (
        DesignState,
        Metadata,
        ProjectFile,
        ViewState,
        parse_project,
    )
    from waterprint.contracts.quality import (
        INDICATORS,
        EffluentStandard,
        InvalidQualityError,
        WaterQuality,
        margin,
    )
    from waterprint.contracts.quantity import (
        DimKey,
        InvalidQuantityError,
        InvalidUnitError,
        Quantity,
    )
    from waterprint.contracts.result_schema import (
        InvalidResultError,
        PlantResult,
        ReproTriple,
        TraceNode,
        UnitResultSnapshot,
        deserialize,
        serialize,
    )
    from waterprint.contracts.sludge import (
        InvalidSludgeError,
        SludgeFlow,
        make_sludge,
        mix,
    )
    from waterprint.contracts.trace_api import TraceNodeSpec, TraceSink
    from waterprint.contracts.unit_api import (
        Severity,
        Unit,
        UnitContext,
        UnitResult,
        Warning,
    )

__all__ = [
    "ALLOWED_FUNCS",
    "DOMAIN_EXCEPTIONS_CORE",
    "INDICATORS",
    "ConditionMapping",
    "ConditionSet",
    "DesignState",
    "DimKey",
    "Direction",
    "Edge",
    "EffluentStandard",
    "ExprSyntaxError",
    "FlowCase",
    "FluidKind",
    "InvalidConnection",
    "InvalidFlowError",
    "InvalidQualityError",
    "InvalidQuantityError",
    "InvalidResultError",
    "InvalidSludgeError",
    "InvalidUnitConfig",
    "InvalidUnitError",
    "Metadata",
    "OperatingCondition",
    "ParamSpec",
    "PlantResult",
    "Port",
    "PortRef",
    "ProjectFile",
    "Quantity",
    "ReproTriple",
    "Severity",
    "SludgeFlow",
    "TraceNode",
    "TraceNodeSpec",
    "TraceSink",
    "Unit",
    "UnitContext",
    "UnitManifest",
    "UnitResult",
    "UnitResultSnapshot",
    "ViewState",
    "Warning",
    "WaterFlow",
    "WaterQuality",
    "bind_dimension_lookup",
    "build_condition_set",
    "deserialize",
    "edges_from",
    "endpoint_from",
    "eval_checked",
    "load_manifest",
    "make_flow",
    "make_sludge",
    "margin",
    "mix",
    "parse_checked",
    "parse_project",
    "serialize",
    "validate_edge",
]

# __all__ 各名的定义子模块（运行期惰性解析单源；子模块序=字母序）
_AGGREGATE_MODULES: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("condition", ("ConditionSet", "FlowCase", "OperatingCondition", "build_condition_set")),
    ("domain_exceptions", ("DOMAIN_EXCEPTIONS_CORE",)),
    ("edge_parsing", ("edges_from", "endpoint_from")),
    ("expr", ("ALLOWED_FUNCS", "ExprSyntaxError", "eval_checked", "parse_checked")),
    ("flow", ("InvalidFlowError", "WaterFlow", "make_flow")),
    (
        "manifest",
        (
            "ConditionMapping",
            "InvalidUnitConfig",
            "ParamSpec",
            "UnitManifest",
            "bind_dimension_lookup",
            "load_manifest",
        ),
    ),
    (
        "ports",
        (
            "Direction",
            "Edge",
            "FluidKind",
            "InvalidConnection",
            "Port",
            "PortRef",
            "validate_edge",
        ),
    ),
    (
        "project_schema",
        ("DesignState", "Metadata", "ProjectFile", "ViewState", "parse_project"),
    ),
    (
        "quality",
        ("INDICATORS", "EffluentStandard", "InvalidQualityError", "WaterQuality", "margin"),
    ),
    ("quantity", ("DimKey", "InvalidQuantityError", "InvalidUnitError", "Quantity")),
    (
        "result_schema",
        (
            "InvalidResultError",
            "PlantResult",
            "ReproTriple",
            "TraceNode",
            "UnitResultSnapshot",
            "deserialize",
            "serialize",
        ),
    ),
    ("sludge", ("InvalidSludgeError", "SludgeFlow", "make_sludge", "mix")),
    ("trace_api", ("TraceNodeSpec", "TraceSink")),
    ("unit_api", ("Severity", "Unit", "UnitContext", "UnitResult", "Warning")),
)
_EXPORT_SOURCE: dict[str, str] = {
    name: f"{__package__}.{module}"
    for module, names in _AGGREGATE_MODULES
    for name in names
}
if set(_EXPORT_SOURCE) != set(__all__) or len(_EXPORT_SOURCE) != len(__all__):
    raise RuntimeError(
        "contracts 包根聚合清单漂移：_AGGREGATE_MODULES 须与 __all__ 逐名一致"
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
