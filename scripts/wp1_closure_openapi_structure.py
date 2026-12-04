"""OpenAPI 文档遍历与结构诊断：完整 v2 路径段识别、操作提取与结构异常指针。

输入:  已严格解析的 OpenAPI 文档对象（dict——判定链经 _read_json 取得）
输出:  WalkResult（paths、完整段 v2 路径、邻接前缀路径、全文档操作三元组、
       v2 操作三元组、结构异常命中）——只遍历与诊断，不判定契约通过与否
"""

# ══════════════════════════════════════════════════════════════════
# 规格（WP1 S4c-R，2026-12-04；implementation-plan §8；C-14、C-15；主控
#   再拆裁定）：自 wp1_closure_openapi.py 按职责拆出的遍历件——「行数预算
#   只以拆分文件满足」。纯标准库、系统 Python 直跑；只依赖同目录诊断基座
#   wp1_closure_common（JSON Pointer），不 import 判定入口。
#
# 【公开接口】1 名（TOML 登记；check_structure 双向校验）
#   openapi_walk(document) -> WalkResult：为逐面判定提供同一段边界的输入，
#   不自行决定契约通过与否。
#
# 【v2 段边界】唯一归属规则（独审 R1）：v2 路径键＝恰为 /api/v2 或以
#   /api/v2/ 起始（完整路径段）。以 /api/v2 起始却不属段内的键（如
#   /api/v20/x）只作为数据记入 adjacent_prefixed——既不计入 v2 段，其下
#   操作也不进 v2 视图，亦不单因存在而报错（是否错分由判定链按实际段
#   计数裁决，邻接命名空间本身不是违规）。
#
# 【遍历与结构诊断】（独审 R5）paths 只遍历一次，操作按原始位置（键序×
#   方法序）提取为 (路径, HTTP 方法, 操作对象) 三元组；遍历所及的 paths、
#   path item、操作任一处类型不符 OpenAPI 结构，即以 RFC 6901 指针登记
#   结构命中并跳过该子树——其余子树照常提取。已知边界（主控 2026-12-04：
#   R1–R7 外不扩）：嵌套深度超出解释器递归上限的入库件不属本遍历面
#   （提取沿用递归输入，本模块自身只线性遍历两层字典）。
#
# 【依赖】依赖方向单一：本模块 → wp1_closure_common；全仓无循环 import、
#   无函数内 import。以私有名 import 其 _pointer（同目录兄弟模块间的私有
#   import，主控裁定 C）；_kind/_brief/_at_path 为本模块私有诊断助手，
#   供判定入口以私有名取用（先例同 wp1_closure_common）。
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

import sys
from dataclasses import dataclass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from wp1_closure_common import _pointer  # noqa: E402

__all__ = ["openapi_walk"]

_V2_SEGMENT = "/api/v2"
_METHODS = ("get", "put", "post", "delete", "options", "head", "patch", "trace")
#: 操作三元组：(路径, HTTP 方法, 操作对象)
_Operation = tuple[str, str, dict]
#: 结构诊断里内联值的长度上限（字符）——报告不因巨型内联值膨胀
_BRIEF_LIMIT = 160


@dataclass(frozen=True)
class WalkResult:
    """遍历产物：两份操作视图共用同一段边界；邻接前缀路径只是数据不是命中。"""

    paths: dict
    #: 完整 /api/v2 段路径键（文档原始顺序）
    v2_paths: tuple[str, ...]
    #: 以 /api/v2 起始却不属完整路径段的键（排序；不计入 v2、不因在场报错）
    adjacent_prefixed: tuple[str, ...]
    #: 全文档 (路径, 方法, 操作) 三元组（文档原始顺序）
    operations: tuple[_Operation, ...]
    #: v2 段内的操作三元组（operations 按段过滤）
    v2_operations: tuple[_Operation, ...]
    #: 遍历所及的结构异常命中（带 RFC 6901 指针）
    structure_hits: tuple[str, ...]


def _is_v2_path(path: object) -> bool:
    """v2 段边界的唯一归属规则：恰为 /api/v2 或以 /api/v2/ 起始（完整路径段）。"""
    return isinstance(path, str) and (
        path == _V2_SEGMENT or path.startswith(_V2_SEGMENT + "/")
    )


def _kind(value: object) -> str:
    """JSON 类型名（结构诊断用）：对象/数组/字符串/数字/布尔/null。"""
    if isinstance(value, dict):
        return "对象"
    if isinstance(value, list):
        return "数组"
    if value is None:
        return "null"
    if isinstance(value, str):
        return "字符串"
    return "布尔" if isinstance(value, bool) else "数字"


def _brief(value: object) -> str:
    """诊断用内联值文本（repr，超长截断）。"""
    text = repr(value)
    return text if len(text) <= _BRIEF_LIMIT else f"{text[:_BRIEF_LIMIT]}…"


def _at_path(pointer: str, path: str, method: str, *segments: object) -> str:
    """操作子树指针：/paths/<路径~1转义>/<方法>/<后续段>。"""
    at = _pointer(_pointer(pointer, path), method)
    for segment in segments:
        at = _pointer(at, segment)
    return at


def _paths_of(document: dict, hits: list[str]) -> dict:
    """paths 对象；非对象记结构命中并按空对象处理（后续各面计数自然不符）。"""
    paths = document.get("paths")
    if not isinstance(paths, dict):
        hits.append(f"/paths: paths 须为对象（现为 {_kind(paths)}）")
        return {}
    return paths


def _operations(paths: dict, hits: list[str]) -> list[_Operation]:
    """全部 (路径, 方法, 操作对象)：path item 或操作非对象记结构命中并跳过。

    全文档只遍历一次；v2 操作由调用方按完整段路径集过滤——不在本函数另设
    前缀判断（计数、遍历、扫描共用同一段边界）。
    """
    operations: list[_Operation] = []
    for path, item in paths.items():
        if path.startswith("x-"):
            continue  # Paths Object 的规范扩展不是 Path Item。
        if not isinstance(item, dict):
            hits.append(f"{_pointer('/paths', path)}: path item 须为对象（现为 {_kind(item)}）")
            continue
        for method in _METHODS:
            if method not in item:
                continue
            operation = item[method]
            if isinstance(operation, dict):
                operations.append((path, method, operation))
            else:
                hits.append(
                    f"{_at_path('/paths', path, method)}: 操作须为对象（现为 {_kind(operation)}）"
                )
    return operations


def openapi_walk(document: dict) -> WalkResult:
    """按同一段边界遍历文档：识别完整 v2 段、按原始位置提取操作、保留结构指针。

    邻接前缀键只入 adjacent_prefixed 数据面——不计入 v2、不单因存在而报错。
    """
    hits: list[str] = []
    paths = _paths_of(document, hits)
    v2_paths = tuple(path for path in paths if _is_v2_path(path))
    adjacent = tuple(sorted(
        path for path in paths if path.startswith(_V2_SEGMENT) and not _is_v2_path(path)
    ))
    operations = _operations(paths, hits)
    v2_set = set(v2_paths)
    v2_operations = tuple(operation for operation in operations if operation[0] in v2_set)
    return WalkResult(
        paths=paths,
        v2_paths=v2_paths,
        adjacent_prefixed=adjacent,
        operations=tuple(operations),
        v2_operations=v2_operations,
        structure_hits=tuple(hits),
    )
