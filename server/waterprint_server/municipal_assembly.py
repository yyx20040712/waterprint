"""municipal 装配核对拆件：D/I/C/A 的解析、双向校验与装配阻断领域异常。

输入:  显式入库契约 openapi.json 路径、显式运行清单 municipal-implemented.toml
       路径、静态业务 APIRouter 提供方序列、成品 FastAPI 实例——全部由工厂
       实参传入，本件不自定位仓库路径、不读 Settings、不触磁盘写入
输出:  MunicipalAssemblyError（装配阻断领域异常）；contract_index(path)（D
       只读索引）；inventory_ids(path)（I 键元组）；provider_index(providers)
       （C 显式 ID 索引）；verify_mounts(app, …)（A 成品挂载核对）
"""

# ══════════════════════════════════════════════════════════════════
# 规格说明（WP2-B3 W0 自 municipal.py 同义搬移，nodeid 与错误文案零变化；
# 设计＝WP2-B3 设计 §2.2，B2 设计 §4.1 沿承）
#
# 【行为规格】（B2 设计 §4.1 表：D/I/C/A 是一份规范、一份实现状态、一套
#   真实对象——不是两份 API）
#   R2 运行清单解析：顶层键集恰 {schema_version, implemented}、版本恰为 1、
#      [implemented] 须显式存在（文件缺省的空表不成立）；值=至少一个仓根
#      相对 S nodeid 字符串（只作数据，不导入或运行测试）。缺文件/坏 TOML
#      （含重复键）/未知版本/未知字段/无效证据定位均以领域异常阻断。
#   R3-D 契约目录：/api/v2 段 ID→(method,path) 只读索引（拒重复/歧义/空段）。
#   R3-C 提供方：显式 operationId 索引（提供方不写第二张 ID 表；无显式 ID=
#      未登、跨提供方重复=拒）。
#   R3-A 成品核对：有效路由（iter_route_contexts 展开 include 有效前缀）先
#      查重再成集合，恰等于 D[I] 投影——多/少/换方法/换路径/隐藏
#      (include_in_schema=False)/缺显式 operationId/非 APIRoute 面均拒；
#      空集也执行全部核对（空集不跳过）。锁版框架低优先级 fallback 面
#      （_iter_low_priority_routes，含嵌套 include）接口缺失或非空均拒——
#      框架升级接口变更即失败复核（B2 设计 §4.3）。
#   边界：双向核对（I⊆D、IDs(C)==I）属工厂编排职责，留在 municipal.py 的
#      create_app——本件只提供 D/I/C 三向解析与本向核对原语。
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

import json
import tomllib
from collections.abc import Sequence
from pathlib import Path
from typing import Final

from fastapi import APIRouter, FastAPI
from fastapi.routing import APIRoute, iter_route_contexts

from waterprint_server.services.openapi_catalog_common import V2_PATH_PREFIX

__all__ = [
    "MunicipalAssemblyError",
    "contract_index",
    "inventory_ids",
    "provider_index",
    "verify_mounts",
]

_INVENTORY_SCHEMA_VERSION: Final[int] = 1
_INVENTORY_TOP_KEYS: Final[frozenset[str]] = frozenset({"schema_version", "implemented"})
# OpenAPI Path Item 的 HTTP 方法键全集（非方法键 summary/parameters/$ref 等跳过）。
_HTTP_METHOD_KEYS: Final[frozenset[str]] = frozenset(
    {"delete", "get", "head", "options", "patch", "post", "put", "trace"}
)


class MunicipalAssemblyError(RuntimeError):
    """municipal 装配阻断（清单/契约目录/提供方/挂载核对/配置重验任一不过）。"""


def contract_index(path: Path) -> dict[str, tuple[str, str]]:
    """R3-D：入库契约 /api/v2 段 ID→(method,path) 只读索引（重复/歧义/空段拒）。"""
    try:
        document: dict[str, object] = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise MunicipalAssemblyError(
            f"契约目录不可读或不可解析：{path.name}（装配阻断，不静默）"
        ) from exc
    paths = document.get("paths")
    if not isinstance(paths, dict):
        raise MunicipalAssemblyError("契约目录缺 paths 表（装配阻断）")
    index: dict[str, tuple[str, str]] = {}
    for item_path, item in paths.items():
        if not isinstance(item_path, str) or not item_path.startswith(V2_PATH_PREFIX):
            continue
        if not isinstance(item, dict):
            raise MunicipalAssemblyError(f"契约目录 path item 非法：{item_path}")
        for method, operation in item.items():
            if method not in _HTTP_METHOD_KEYS:
                continue
            operation_id = operation.get("operationId") if isinstance(operation, dict) else None
            if not isinstance(operation_id, str) or not operation_id:
                raise MunicipalAssemblyError(
                    f"契约目录 {method.upper()} {item_path} 缺显式 operationId（装配阻断）"
                )
            if operation_id in index:
                raise MunicipalAssemblyError(
                    f"契约目录 operationId 重复/歧义：{operation_id}"
                    f"（{index[operation_id]} 与 {(method.upper(), item_path)}）"
                )
            index[operation_id] = (method.upper(), item_path)
    if not index:
        raise MunicipalAssemblyError("契约目录 /api/v2 段为空——无有效契约证据（装配阻断）")
    return index


def inventory_ids(path: Path) -> tuple[str, ...]:
    """R2：装配前读一次运行清单（显式 [implemented] 表；坏形态阻断装配）。"""
    try:
        data: dict[str, object] = tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError) as exc:
        raise MunicipalAssemblyError(
            f"运行清单不可读或不可解析（TOML 重复键亦拒）：{path.name}（装配阻断）"
        ) from exc
    if set(data) != set(_INVENTORY_TOP_KEYS):
        raise MunicipalAssemblyError(
            f"运行清单顶层键集须恰 {sorted(_INVENTORY_TOP_KEYS)}"
            f"（未知字段/缺表即拒）：{sorted(data)}"
        )
    if data["schema_version"] != _INVENTORY_SCHEMA_VERSION:
        raise MunicipalAssemblyError(
            f"运行清单 schema_version 未知（须恰 {_INVENTORY_SCHEMA_VERSION}，装配阻断）"
        )
    implemented = data["implemented"]
    if not isinstance(implemented, dict):
        raise MunicipalAssemblyError("运行清单 [implemented] 须为显式存在的表（装配阻断）")
    for operation_id, evidence in implemented.items():
        _require_evidence_anchor(str(operation_id), evidence)
    return tuple(str(key) for key in implemented)


def _require_evidence_anchor(operation_id: str, evidence: object) -> None:
    """清单值形态守卫：至少一个仓根相对 S nodeid 字符串（只作数据不执行）。"""
    anchors = [evidence] if isinstance(evidence, str) else evidence
    if not isinstance(anchors, list) or not anchors:
        raise MunicipalAssemblyError(
            f"运行清单 {operation_id} 缺有效证据定位（值=至少一个仓根相对 S nodeid 字符串）"
        )
    invalid = [
        anchor
        for anchor in anchors
        if not isinstance(anchor, str)
        or not anchor
        or anchor.strip() != anchor
        or "::" not in anchor
        or anchor.startswith("/")
    ]
    if invalid:
        raise MunicipalAssemblyError(
            f"运行清单 {operation_id} 证据定位无效（须仓根相对、含 :: 的非空 nodeid 字符串）"
        )


def provider_index(providers: Sequence[APIRouter]) -> dict[str, APIRouter]:
    """R3-C：静态业务提供方的显式 operationId 索引（无 ID=未登；重复=拒）。"""
    index: dict[str, APIRouter] = {}
    for router in providers:
        for route in router.routes:
            if not isinstance(route, APIRoute):
                raise MunicipalAssemblyError(
                    f"业务提供方含非 APIRoute 路由对象：{type(route).__name__}"
                )
            if not route.operation_id:
                raise MunicipalAssemblyError(
                    f"业务提供方路由缺显式 operationId（未登）：{route.path}"
                )
            if route.operation_id in index:
                raise MunicipalAssemblyError(f"业务提供方 operationId 重复：{route.operation_id}")
            index[route.operation_id] = router
    return index


def verify_mounts(
    app: FastAPI, contract_index: dict[str, tuple[str, str]], inventory_ids: tuple[str, ...]
) -> None:
    """R3-A：成品 app 有效路由先查重再成集合，恰等于 D[I] 投影（空集也核对）。"""
    expected = {
        (contract_index[operation_id][0], contract_index[operation_id][1], operation_id)
        for operation_id in inventory_ids
    }
    mounted: list[tuple[str, str, str]] = []
    for context in iter_route_contexts(app.routes):
        route = context.route
        if not isinstance(route, APIRoute):
            raise MunicipalAssemblyError(
                f"成品路由含非业务面（非 APIRoute）：{type(route).__name__}"
            )
        # include 后有效前缀只在路由上下文上（route 自身仍是无前缀声明路径）。
        path_format = context.path_format
        if not isinstance(path_format, str) or not path_format:
            raise MunicipalAssemblyError("成品路由缺有效路径形态（装配阻断）")
        if not route.include_in_schema:
            raise MunicipalAssemblyError(f"成品路由含隐藏路由：{path_format}（装配阻断）")
        if not route.operation_id:
            raise MunicipalAssemblyError(
                f"成品业务路由缺显式 operationId（未登）：{path_format}"
            )
        if not route.methods:
            raise MunicipalAssemblyError(f"成品业务路由无有效方法集：{path_format}")
        for method in route.methods:
            mounted.append((method, path_format, route.operation_id))
    if len(set(mounted)) != len(mounted):
        raise MunicipalAssemblyError("成品路由重复挂载（同 method/path/ID 多次出现，装配阻断）")
    extra = sorted(set(mounted) - expected)
    absent = sorted(expected - set(mounted))
    if extra or absent:
        raise MunicipalAssemblyError(
            f"成品挂载与契约目录投影不等（多挂 {extra or '无'}；缺挂 {absent or '无'}）"
        )
    # 低优先级 fallback 面（含嵌套 include）fail-closed：接口缺失或面非空均拒
    # （B2 设计 §4.3「框架升级接口变更即失败复核」——业务提供方携带 fallback 时
    # 不得返回带额外 HTTP 面的 app；审核 B2 探针形态）。
    enumerator = getattr(app.router, "_iter_low_priority_routes", None)
    if enumerator is None:
        raise MunicipalAssemblyError(
            "锁版框架低优先级路由接口缺失（_iter_low_priority_routes）——须复核装配门封装"
        )
    surfaces = list(enumerator())
    if surfaces:
        raise MunicipalAssemblyError(
            f"成品 app 低优先级 fallback 面非空（{len(surfaces)} 项，含嵌套 include）——装配阻断"
        )
