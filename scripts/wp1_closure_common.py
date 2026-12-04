"""closure 判定基座：Verdict 判定数据、严格 JSON 解析、JSON Pointer 与登记路径助手。

输入:  无（纯函数与常量；由各判定链以参数调用）
输出:  Verdict；严格解析值、JSON Pointer 片段、异常原因文本、键集差说明、
       数据包内规范路径
"""

# ══════════════════════════════════════════════════════════════════
# 规格（WP1-b1 S4a2 第二提交，2026-11-24；registry §4.2～§4.3；主控裁定
#   C-11、C-13 第 7 条与再拆裁定）：各判定链共用的基座，不属于注册目录——
#   Verdict 与严格 JSON 助手自 wp1_closure_registry.py 拆出落本模块；后续
#   S4c/S5 的兄弟判定模块（OpenAPI 段、发布清单、wheel/image/acceptance）均
#   从本模块取用，避免把 wp1_closure_registry.py 变成名不副实的依赖枢纽。
#   纯标准库、系统 Python 直跑；不 import pydantic 与 waterprint 包。
#
# 【公开接口】1 名（TOML 登记；check_structure 双向校验）
#   Verdict：单项判定数据——name、status∈{pass, fail}、detail、hits=命中、
#   excluded=排除项、not_run=未执行项。Check 包装与报告归 check_municipal_closure。
#
# 【基座规则】逐条：
#   1 严格 JSON 解析（_load_json）：UTF-8 解码；重复键即拒（_unique_object）；
#     NaN/Infinity/Infinity 即拒（_reject_constant）；失败抛 ValueError。
#   2 读文件并严格解析（_read_json）：返回（解析值, 失败原因），成功时原因为
#     空串——不抛异常，由各判定链决定 fail 与未执行项的登记。
#   3 JSON Pointer（_pointer）：RFC 6901 片段，~ → ~0、/ → ~1。
#   4 异常原因（_reason）：OSError 取系统文案，其余取 str；不含本地绝对路径。
#   5 键集差（_keyset_diff）：返回「多=… 缺=…」说明，相等为 None。
#   5a 清单差集原语（_inventory_delta，S5 整改批 2 增，无领域知识）：
#     分类后的期望/实见 → 各自重复（保留重数）、缺、多、可选序差；集合比较
#     只在类型/唯一性检查之后使用（先证明完整再作判定的公共底座）。
#   6 登记路径（_resolve_registered／_path_violation）：数据包内相对 posix
#     路径——非空字符串、非绝对路径、无 ..、无反斜杠、经 resolve 后不越出
#     数据包（即无符号链接逃逸）；规范路径越出数据包时 _resolve_registered
#     返回 None。
#   7 常量：_MANIFEST＝manifest.json；_ROLES 与派生的 _DEFINITION_ROLE／
#     _POLICY_ROLE（manifest 登记角色）；PASS／FAIL 判定状态。
#
# 【依赖】最低层：无同目录兄弟依赖；全仓无循环 import、无函数内 import。
#   包内私有名（下划线，不入 __all__）供同目录兄弟模块以私有名 import
#   （主控裁定 C）：wp1_closure_registry、wp1_closure_registry_structure、
#   wp1_closure_data_package 与入口 check_municipal_closure。
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

import json
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import NoReturn

__all__ = ["Verdict"]

PASS, FAIL = "pass", "fail"
_MANIFEST = "manifest.json"
_ROLES = ("unit_definitions", "quantity_policies")
_DEFINITION_ROLE, _POLICY_ROLE = _ROLES


@dataclass(frozen=True)
class Verdict:
    """单项判定数据：status∈{pass, fail}；hits=命中；excluded=排除项；not_run=未执行项。"""

    name: str
    status: str
    detail: str
    hits: tuple[str, ...] = ()
    excluded: tuple[str, ...] = ()
    not_run: tuple[str, ...] = ()


def _reject_constant(token: str) -> NoReturn:
    raise ValueError(f"非严格 JSON 常量 {token}")


def _unique_object(pairs: list[tuple[str, object]]) -> dict[str, object]:
    """object_pairs_hook：重复键即拒（严格解析）。"""
    if len({key for key, _ in pairs}) != len(pairs):
        raise ValueError(f"重复键：{[key for key, _ in pairs]}")
    return dict(pairs)


def _load_json(data: bytes) -> object:
    """严格解析：UTF-8 解码、重复键拒、NaN/Infinity 拒；失败抛 ValueError。"""
    return json.loads(
        data.decode("utf-8"),
        object_pairs_hook=_unique_object,
        parse_constant=_reject_constant,
    )


def _pointer(parent: str, token: object) -> str:
    """RFC 6901 JSON Pointer 片段（~ → ~0、/ → ~1）。"""
    return f"{parent}/{str(token).replace('~', '~0').replace('/', '~1')}"


def _reason(exc: BaseException) -> str:
    """异常的可读原因（OSError 取系统文案；不含本地绝对路径）。"""
    if isinstance(exc, OSError):
        return exc.strerror or type(exc).__name__
    return str(exc)


def _read_json(path: Path) -> tuple[object, str]:
    """读文件并严格解析；返回（解析值, 失败原因），成功时原因为空串。"""
    try:
        return _load_json(path.read_bytes()), ""
    except (OSError, ValueError) as exc:
        return None, f"不可读或不可解析（{_reason(exc)}）"


def _keyset_diff(actual: set[str], expected: frozenset[str]) -> str | None:
    """键集差异说明（相等=None）。"""
    extra, missing = sorted(actual - expected), sorted(expected - actual)
    return None if not extra and not missing else f"多={extra} 缺={missing}"


@dataclass(frozen=True)
class _InventoryDelta:
    """清单式差集（分类后的期望/实见）：各自重复、缺、多，可选序差。"""

    duplicates: tuple[str, ...]  # 实见中的重复项（逐个保留，不合并）
    missing: tuple[str, ...]     # 期望有而实见无（升序）
    extra: tuple[str, ...]       # 实见多出（升序）
    order_differs: bool = False  # 重数一致时的序差（期望序 vs 实见序）


def _inventory_delta(expected: Sequence[str], actual: Sequence[str]) -> _InventoryDelta:
    """通用清单差集原语：集合比较只在类型/唯一性检查之后使用。

    expected＝独立期望全集（有序）；actual＝实见序列（保留重数与出现序）。
    """
    seen: set[str] = set()
    duplicates: list[str] = []
    for item in actual:
        if item in seen:
            duplicates.append(item)
        seen.add(item)
    expected_counts = Counter(expected)
    actual_counts = Counter(actual)
    missing = sorted((expected_counts - actual_counts).elements())
    extra = sorted((actual_counts - expected_counts).elements())
    order_differs = (
        not duplicates and not missing and not extra and list(actual) != list(expected)
    )
    return _InventoryDelta(tuple(duplicates), tuple(missing), tuple(extra), order_differs)


def _resolve_registered(relative: object, base: Path) -> Path | None:
    """登记路径 → 数据包内规范路径（经 resolve）；非字符串或越出数据包=None。"""
    if not isinstance(relative, str) or not relative:
        return None
    target = base.joinpath(*PurePosixPath(relative).parts).resolve()
    return target if target.is_relative_to(base) else None


def _path_violation(relative: object, base: Path) -> str | None:
    """登记路径约束（同装载器 R1）：数据包内相对 posix 路径；返回违规说明，合规=None。"""
    if not isinstance(relative, str) or not relative:
        return "须为非空字符串"
    pure = PurePosixPath(relative)
    if pure.is_absolute():
        return "绝对路径"
    if not pure.parts:
        return "空路径"
    if ".." in pure.parts:
        return "含 .."
    if "\\" in relative:
        return "含反斜杠"
    if _resolve_registered(relative, base) is None:
        return "符号链接逃逸出数据包"
    return None
