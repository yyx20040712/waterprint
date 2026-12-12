"""municipal 路由 parity 通用支撑件（不收集 nodeid 的测试支撑件）。

输入:  server/waterprint_server/municipal.create_app 真实工厂、入库
       api-contracts/openapi.json、fastapi.routing 路由上下文与内存变异样本
       （复用 scripts/wp2_openapi_compare.l3_operation_findings；变异只施加
       于内存样本，真实仓只读）
输出:  路由枚举（D 索引/挂载多重集/反射交叉/低优先级面）、原字段比对、
       L1/L2/L3 诊断清单与常驻证人期望常量；供
       core/tests/server_contracts/test_wp2_route_parity.py 消费
"""

# ══════════════════════════════════════════════════════════════════
# 规格：docs/norms/municipal-assembly.md PAR 摘录＋ WP2-B3 设计 §6（拆件）。
# 本件自 test_wp2_route_parity.py 同义搬移（W0）：函数体与诊断文案零变化。
# 执行环境：server venv ＋ --noconftest（L 通道）；结构测试不做网络 I/O。
# scripts 工具件路径由消费方测试模块先行 sys.path 注入（同 B2 先例）。
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

import json
import tomllib
from collections.abc import Iterable
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.openapi.utils import get_openapi
from fastapi.routing import APIRoute, iter_route_contexts
from waterprint_server.municipal import create_app
from waterprint_server.services.openapi_normalize import (
    normalize_components,
    normalize_operation,
)
from waterprint_server.settings import Settings
from wp2_openapi_compare import l3_operation_findings

REPO_ROOT = Path(__file__).resolve().parents[3]
_CONTRACT_PATH = REPO_ROOT / "api-contracts" / "openapi.json"
_INVENTORY_PATH = REPO_ROOT / "api-contracts" / "municipal-implemented.toml"

_HTTP_METHOD_KEYS = frozenset({"delete", "get", "head", "options", "patch", "post", "put", "trace"})
# 手排期望（norms PAR）：运行清单恰版本 1；证人指针/方式/可达面。清单投影
# 自 W0 起活态读取（B2 显式空表的历史基准由消费方受控实例承载）。
WITNESS_ID = "getApiMeta"
WITNESS_PATH = "/api/v2/meta"
WITNESS_METHOD = "GET"
EXPECTED_MOUNT = (WITNESS_METHOD, WITNESS_PATH, WITNESS_ID)
EXPECTED_REACHABLE_SCHEMAS = frozenset({"ApiMeta", "ErrorEnvelope"})
EXPECTED_REACHABLE_SCHEMES = frozenset({"httpBearer"})


def _production_app() -> FastAPI:
    return create_app(Settings(host="127.0.0.1", api_token=""))


def _stored() -> dict[str, Any]:
    return json.loads(_CONTRACT_PATH.read_text(encoding="utf-8"))


def _inventory() -> dict[str, Any]:
    return tomllib.loads(_INVENTORY_PATH.read_text(encoding="utf-8"))


def _operation_index(stored: dict[str, Any]) -> dict[str, tuple[str, str]]:
    """测试侧独立 D：入库 /api/v2 段 ID→(METHOD, path)（不调工厂候选字典）。"""
    index: dict[str, tuple[str, str]] = {}
    for path, item in stored["paths"].items():
        if not path.startswith("/api/v2/"):
            continue
        for method, operation in item.items():
            if method in _HTTP_METHOD_KEYS and isinstance(operation, dict):
                index[operation["operationId"]] = (method.upper(), path)
    return index


def _expected_mounts(stored: dict[str, Any], ids: Iterable[str]) -> set[tuple[str, str, str]]:
    index = _operation_index(stored)
    return {(index[i][0], index[i][1], i) for i in ids}


def _contexts_by_tuple(app: FastAPI) -> dict[tuple[str, str, str], Any]:
    contexts: dict[tuple[str, str, str], Any] = {}
    for context in iter_route_contexts(app.routes):
        route = context.route
        if isinstance(route, APIRoute) and route.operation_id and route.methods:
            for method in route.methods:
                contexts[(method, context.path_format, route.operation_id)] = context
    return contexts


def _reflected_document(app: FastAPI, operation_id: str, stored: dict[str, Any]) -> dict[str, Any]:
    method, path = _operation_index(stored)[operation_id]
    context = _contexts_by_tuple(app)[(method, path, operation_id)]
    return get_openapi(title=app.title, version=app.version, openapi_version=app.openapi_version,
                       routes=[context], separate_input_output_schemas=app.separate_input_output_schemas)


def _low_priority_routes(app: FastAPI) -> list[Any]:
    """锁版低优先级 fallback 面枚举（含嵌套 include）；接口缺席=显式失败复核。"""
    iterator = getattr(app.router, "_iter_low_priority_routes", None)
    if iterator is None:
        pytest.fail("fastapi 低优先级路由接口缺失（框架升级——须复核本件封装）")
    return list(iterator())


def _route_walk(app: FastAPI) -> tuple[list[tuple[str, str, str]], list[tuple[str, str, str]], list[str]]:
    """有效路由多重集收集：原始对象类型/隐藏/缺 ID/空方法集逐项诊断。"""
    findings: list[str] = []
    rows: list[tuple[str, str, str]] = []
    visible: list[tuple[str, str, str]] = []
    for context in iter_route_contexts(app.routes):
        route = context.route
        if not isinstance(route, APIRoute):
            findings.append(f"非业务面（非 APIRoute）：{type(route).__name__} @ {context.path_format}")
            continue
        if not route.include_in_schema:
            findings.append(f"隐藏路由：{context.path_format} @ {route.operation_id}")
        if not route.operation_id:
            findings.append(f"缺显式 operationId：{context.path_format}")
            continue
        if not route.methods:
            findings.append(f"无有效方法集：{context.path_format}")
            continue
        for method in route.methods:
            rows.append((method, context.path_format, route.operation_id))
            if route.include_in_schema:
                visible.append((method, context.path_format, route.operation_id))
    return rows, visible, findings


def _reflection_cross_findings(app: FastAPI, visible: list[tuple[str, str, str]]) -> list[str]:
    """整 app openapi().paths 与实际可见路由表交叉核对。"""
    reflected_rows = [(method.upper(), path, operation["operationId"])
                      for path, item in app.openapi().get("paths", {}).items()
                      for method, operation in item.items()
                      if method in _HTTP_METHOD_KEYS and isinstance(operation, dict)
                      and "operationId" in operation]
    if sorted(reflected_rows) == sorted(set(visible)):
        return []
    return [f"openapi().paths 与实际路由表不一致：反射 {sorted(reflected_rows)} ≠ 实际 {sorted(set(visible))}"]


def _l1_findings(app: FastAPI, expected: set[tuple[str, str, str]]) -> list[str]:
    """L1：有效路由多重集→查重→集合恰等；含隐藏/非 API 面/反射交叉/低优先级面。"""
    findings: list[str] = []
    rows, visible, walk = _route_walk(app)
    findings.extend(walk)
    duplicates = sorted({row for row in rows if rows.count(row) > 1})
    if duplicates:
        findings.append(f"重复挂载（同 method/path/ID 多现）：{duplicates}")
    mounted = set(rows)
    extra, absent = sorted(mounted - expected), sorted(expected - mounted)
    if extra:
        findings.append(f"额外挂载：{extra}")
    if absent:
        findings.append(f"缺挂：{absent}")
    findings.extend(_reflection_cross_findings(app, visible))
    surfaces = _low_priority_routes(app)
    if surfaces:
        findings.append(f"低优先级 fallback 面非空：{len(surfaces)} 项（含嵌套 include）")
    return findings


def _raw_field_findings(operation_id: str, actual: dict[str, Any], want: dict[str, Any]) -> list[str]:
    """原始协议字段先行（防 K1/K2/K4 遮蔽）：状态码全集/security/参数/媒体/响应头。"""
    findings: list[str] = []
    actual_statuses, want_statuses = set(actual.get("responses", {})), set(want.get("responses", {}))
    if actual_statuses != want_statuses:
        findings.append(f"{operation_id} 状态码全集漂移（responses.*）：实际 {sorted(actual_statuses)}"
                        f" ≠ 声明 {sorted(want_statuses)}")
    if actual.get("security") != want.get("security"):
        findings.append(f"{operation_id} security 漂移：实际 {actual.get('security')}"
                        f" ≠ 声明 {want.get('security')}")
    if actual.get("parameters", []) != want.get("parameters", []):
        findings.append(f"{operation_id} parameters 漂移：实际 {actual.get('parameters', [])}"
                        f" ≠ 声明 {want.get('parameters', [])}")
    for status in sorted(actual_statuses & want_statuses):
        real, declared = actual["responses"][status], want["responses"][status]
        if real.get("content") != declared.get("content"):
            findings.append(f"{operation_id} responses.{status}.content 媒体对象漂移："
                            f"实际 {real.get('content')} ≠ 声明 {declared.get('content')}")
        if real.get("headers") != declared.get("headers"):
            findings.append(f"{operation_id} responses.{status}.headers 漂移："
                            f"实际 {real.get('headers')} ≠ 声明 {declared.get('headers')}")
    return findings


def _l2_findings(app: FastAPI, stored: dict[str, Any], ids: Iterable[str]) -> list[str]:
    """L2：逐已挂操作——原始字段先行，再归一全等（K1～K4 两侧同做）。"""
    findings: list[str] = []
    contexts = _contexts_by_tuple(app)
    index = _operation_index(stored)
    for operation_id in ids:
        method, path = index[operation_id]
        context = contexts.get((method, path, operation_id))
        if context is None:
            findings.append(f"L2 无有效路由上下文：{operation_id}")
            continue
        actual = _reflected_document(app, operation_id, stored)["paths"][path][method.lower()]
        want = stored["paths"][path][method.lower()]
        findings.extend(_raw_field_findings(operation_id, actual, want))
        if normalize_operation(actual) != normalize_operation(want):
            findings.append(f"{operation_id} 归一后仍不等（K1～K4 之外存在漂移）")
    return findings


# 单操作 L3 段（断链/递归闭包恰等/同名同形）＝scripts/wp2_openapi_compare
# .l3_operation_findings（审核 B1 拆件：递归闭包助手迁出，本件消费）。

def _l3_findings(app: FastAPI, stored: dict[str, Any], ids: Iterable[str],
                 reflected_document: dict[str, Any] | None = None) -> list[str]:
    """L3：可达闭包（$ref＋security）双向恰等、断链检查、同名组件/安全方案同形。"""
    findings: list[str] = []
    contexts = _contexts_by_tuple(app)
    index = _operation_index(stored)
    used: set[str] = set()
    used_schemes: set[str] = set()
    for operation_id in ids:
        method, path = index[operation_id]
        context = contexts.get((method, path, operation_id))
        document = reflected_document
        if document is None and context is not None:
            document = _reflected_document(app, operation_id, stored)
        if document is None:
            findings.append(f"L3 无有效路由上下文：{operation_id}")
            continue
        segment, names, schemes = l3_operation_findings(operation_id, document, stored, method, path)
        findings.extend(segment)
        used |= names
        used_schemes |= schemes
    # 整 app 已用交集同名异形复核（不取空交集判绿；不与全部 schema 比数量）。
    if used:
        whole = normalize_components(app.openapi().get("components", {}))
        declared = normalize_components(stored.get("components", {}))
        for name in sorted(used & set(declared.get("schemas", {}))):
            if whole.get("schemas", {}).get(name) != declared["schemas"][name]:
                findings.append(f"L3 整 app 已用交集同名异形：{name}")
        for name in sorted(used_schemes & set(declared.get("securitySchemes", {}))):
            if whole.get("securitySchemes", {}).get(name) != declared["securitySchemes"][name]:
                findings.append(f"L3 整 app 已用交集安全方案异形：{name}")
    return findings
