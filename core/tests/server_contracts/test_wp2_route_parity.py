"""municipal 真实入口路由 parity 比较基座（L1/L2/L3 与非空证人，municipal B2 W3）。

输入:  server/waterprint_server/municipal.create_app 真实工厂、入库
       api-contracts/openapi.json 与运行清单 municipal-implemented.toml（期望
       端独立读取，不以工厂自检结果/候选字典代证）、fastapi.routing
       iter_route_contexts/get_openapi、K1～K4 归一函数与内存变异样本（缺/
       多/隐藏/重复路由、非 API 面、字段/组件漂移；变异只施加于内存样本）
输出:  断言结果——生产挂载恰等于清单投影（B2 显式空集）、getApiMeta 非空
       证人三层全等、L1/L2/L3 比较器对各类漂移的逐字段精确定位
"""

# ══════════════════════════════════════════════════════════════════
# 规格：docs/norms/municipal-assembly.md PAR 摘录（期望唯一登记处）＋ B2
# 设计 §4.3（三层比较与非空证人规格）、§6.2（本件六 nodeid 红绿判据）、
# 设计附录 A（证人路由声明原生形态）。执行：server venv ＋ --noconftest
# （L 通道）；结构测试不做网络 I/O——真实 HTTP 归 S 通道（W4）。
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

import json
import sys
import tomllib
from collections.abc import Iterable
from copy import deepcopy
from pathlib import Path
from typing import Any

import pytest
from fastapi import APIRouter, Depends, FastAPI
from fastapi.openapi.utils import get_openapi
from fastapi.routing import APIRoute, iter_route_contexts
from fastapi.security import HTTPBearer
from starlette.routing import Mount, Route, WebSocketRoute
from starlette.websockets import WebSocket
from waterprint_server.municipal import MunicipalAssemblyError, create_app
from waterprint_server.services.openapi_models import ApiMeta
from waterprint_server.services.openapi_normalize import (
    normalize_components,
    normalize_operation,
    referenced_schema_names,
)
from waterprint_server.settings import Settings

from waterprint.contracts.error_catalog import ErrorEnvelope

REPO_ROOT = Path(__file__).resolve().parents[3]
_CONTRACT_PATH = REPO_ROOT / "api-contracts" / "openapi.json"
_INVENTORY_PATH = REPO_ROOT / "api-contracts" / "municipal-implemented.toml"
sys.path.insert(0, str(REPO_ROOT / "scripts"))  # 工具件路径（L 通道 --noconftest 自挂；同 core/tests/conftest 先例）
from wp2_openapi_compare import (  # noqa: E402
    fallback_provider_fixture,
    l3_operation_findings,
    security_scheme_names,
)

_HTTP_METHOD_KEYS = frozenset({"delete", "get", "head", "options", "patch", "post", "put", "trace"})
# 手排期望（norms PAR）：B2 运行清单恰版本 1＋显式空表；证人指针/方式/可达面。
EXPECTED_INVENTORY: dict[str, Any] = {"schema_version": 1, "implemented": {}}
WITNESS_ID = "getApiMeta"
WITNESS_PATH = "/api/v2/meta"
WITNESS_METHOD = "GET"
EXPECTED_MOUNT = (WITNESS_METHOD, WITNESS_PATH, WITNESS_ID)
EXPECTED_REACHABLE_SCHEMAS = frozenset({"ApiMeta", "ErrorEnvelope"})
EXPECTED_REACHABLE_SCHEMES = frozenset({"httpBearer"})
# B2 工厂探针证据定位（运行清单值形态=仓根相对 nodeid 字符串，只作数据）。
_FACTORY_PROBE_ANCHOR = (
    "core/tests/server_contracts/test_wp2_route_parity.py"
    "::test_l1_rejects_non_api_and_fallback_surfaces")
_UNSET: Any = object()


def _witness_errors() -> dict[str, dict[str, Any]]:
    """证人错误声明（附录 A 原生形态：401/500 引 ErrorEnvelope）。"""
    return {
        "401": {"model": ErrorEnvelope,
                "description": "统一错误信封；该状态码下的错误码：authentication_required"},
        "500": {"model": ErrorEnvelope,
                "description": "统一错误信封；该状态码下的错误码：internal_error、run_execution_error、"
                               "transaction_failed、run_fingerprint_mismatch、engineering_result_contract_violation"},
    }


def _refused() -> ApiMeta:
    raise AssertionError("schema witness must not execute")


def _refused_required_query(q: str) -> ApiMeta:
    raise AssertionError("schema witness must not execute")


def _refused_default_query(q: bool = False) -> ApiMeta:
    raise AssertionError("schema witness must not execute")


def _refused_string() -> str:
    raise AssertionError("schema witness must not execute")


def _refused_rogue() -> str:
    raise AssertionError("defect probe must not execute")


async def _refused_ws(websocket: WebSocket) -> None:
    raise AssertionError("defect probe must not execute")


def _production_app() -> FastAPI:
    return create_app(Settings(host="127.0.0.1", api_token=""))


def _mount_witness(app: FastAPI, declaration: dict[str, Any] | None = None) -> None:
    """把附录 A 原生 getApiMeta 声明挂到真实工厂实例（仅测试实例，不入生产）。

    declaration 键＝endpoint/errors/bearer/prefix/methods（None 项取附录 A 原生值）。
    """
    spec: dict[str, Any] = {"endpoint": _refused, "errors": None, "bearer": _UNSET,
                            "prefix": "/api/v2", "methods": (WITNESS_METHOD,)}
    spec.update(declaration or {})
    responses: dict[str, dict[str, Any]] = _witness_errors() if spec["errors"] is None else spec["errors"]
    dependencies = [] if spec["bearer"] is None else [Depends(HTTPBearer(
        scheme_name="httpBearer", description="受保端点静态 token（Authorization: Bearer <token>）"))]
    router = APIRouter()
    router.add_api_route("/meta", spec["endpoint"], operation_id=WITNESS_ID, summary="API/data 版本握手",
                         methods=list(spec["methods"]), tags=["v2-meta"], dependencies=dependencies,
                         responses=responses)
    app.include_router(router, prefix=spec["prefix"])


def _witness_app(**declaration: Any) -> FastAPI:
    app = _production_app()
    _mount_witness(app, declaration)
    return app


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


def test_production_mounts_equal_approved_slice() -> None:
    """生产挂载恰等于清单投影；B2 显式空集单列；自检后追加未登路由必被独立枚举拒绝。"""
    stored = _stored()
    inventory = _inventory()
    assert inventory == EXPECTED_INVENTORY  # PAR：显式空表＋版本 1（不以文件缺省代证）
    ids = tuple(inventory["implemented"])
    expected = _expected_mounts(stored, ids)
    app = _production_app()
    assert [context.route for context in iter_route_contexts(app.routes)] == []  # A 显式空集
    assert _l1_findings(app, expected) == []
    assert _l2_findings(app, stored, ids) == []
    assert _l3_findings(app, stored, ids) == []
    # 红证（内存样本）：工厂自检完成后追加未登路由——独立枚举报告额外挂载。
    rogue = _production_app()
    rogue.router.routes.append(APIRoute("/api/v2/rogue", _refused_rogue, methods=["GET"],
                                        operation_id="rogueProbeOp"))
    findings = _l1_findings(rogue, expected)
    assert any("额外挂载" in finding and "rogueProbeOp" in finding for finding in findings)


def test_nonempty_reference_route_matches_all_three_levels() -> None:
    """非空证人＝真实工厂实例＋测试内 getApiMeta 声明；三层全等（红证＝include 前缀错误）。"""
    stored = _stored()
    app = _witness_app()
    expected = {EXPECTED_MOUNT}
    rows = sorted((method, context.path_format, context.route.operation_id)
                  for context in iter_route_contexts(app.routes)
                  for method in (context.route.methods or ()))
    assert rows == [EXPECTED_MOUNT]  # 比较器实际进入逐路由循环（非空、恰一行）
    assert _l1_findings(app, expected) == []
    assert _l2_findings(app, stored, (WITNESS_ID,)) == []
    assert _l3_findings(app, stored, (WITNESS_ID,)) == []
    actual = _reflected_document(app, WITNESS_ID, stored)["paths"][WITNESS_PATH]["get"]
    want = stored["paths"][WITNESS_PATH]["get"]
    assert actual == want  # 附录 A：该 operation 原始全等
    assert normalize_operation(actual) == normalize_operation(want)
    assert referenced_schema_names(actual) == EXPECTED_REACHABLE_SCHEMAS
    assert security_scheme_names(actual) == EXPECTED_REACHABLE_SCHEMES
    # 整改复验 minor 反例：同一 Security Requirement Object 多方案（AND）全部计入，不取首键。
    assert security_scheme_names({"security": [{"httpBearer": [], "sseTokenQuery": []}]}) == {
        "httpBearer", "sseTokenQuery"}
    # 红证（内存样本）：include 前缀错误 → 缺挂/多挂同时精确定位。
    findings = _l1_findings(_witness_app(prefix="/api/v3"), expected)
    assert any("缺挂" in finding and "('GET', '/api/v2/meta', 'getApiMeta')" in finding for finding in findings)
    assert any("额外挂载" in finding and "/api/v3/meta" in finding for finding in findings)


def test_l1_rejects_missing_extra_hidden_and_duplicate_routes() -> None:
    """L1 拒绝集：缺挂/多挂/隐藏/重复 ID 与方法路径/错方法逐例精确定位。"""
    expected = {EXPECTED_MOUNT}
    findings = _l1_findings(_production_app(), expected)
    assert any("缺挂" in finding and "('GET', '/api/v2/meta', 'getApiMeta')" in finding for finding in findings)
    extra = _witness_app()
    extra.router.routes.append(APIRoute("/api/v2/rogue", _refused_rogue, methods=["GET"],
                                        operation_id="rogueProbeOp"))
    assert any("额外挂载" in finding and "rogueProbeOp" in finding
               for finding in _l1_findings(extra, expected))
    hidden = _witness_app()
    hidden.router.routes.append(APIRoute("/api/v2/hidden", _refused_rogue, methods=["GET"],
                                         operation_id="hiddenProbeOp", include_in_schema=False))
    assert any("隐藏路由" in finding and "hiddenProbeOp" in finding
               for finding in _l1_findings(hidden, expected))
    duplicate = _production_app()
    _mount_witness(duplicate)
    _mount_witness(duplicate)
    findings = _l1_findings(duplicate, expected)
    assert any("重复挂载" in finding and "('GET', '/api/v2/meta', 'getApiMeta')" in finding
               for finding in findings)
    findings = _l1_findings(_witness_app(methods=("POST",)), expected)
    assert any("缺挂" in finding and "'GET'" in finding for finding in findings)
    assert any("额外挂载" in finding and "'POST'" in finding for finding in findings)


def test_l1_rejects_non_api_and_fallback_surfaces(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """非 APIRoute/低优先级 fallback 面逐类被拒，不以路径名冒充框架基础路由。"""
    expected = {EXPECTED_MOUNT}
    starlette_probe = _witness_app()
    starlette_probe.router.routes.append(Route("/api/v2/legacy-x", _refused_rogue))
    findings = _l1_findings(starlette_probe, expected)
    assert any("非业务面" in finding and "Route" in finding and "/api/v2/legacy-x" in finding
               for finding in findings)
    mount_probe = _witness_app()
    mount_probe.router.routes.append(Mount("/static", app=FastAPI()))
    assert any("非业务面" in finding and "Mount" in finding
               for finding in _l1_findings(mount_probe, expected))
    websocket_probe = _witness_app()
    websocket_probe.router.routes.append(WebSocketRoute("/api/v2/ws", _refused_ws))
    assert any("非业务面" in finding and "WebSocketRoute" in finding
               for finding in _l1_findings(websocket_probe, expected))
    static_dir = tmp_path / "ui"
    static_dir.mkdir()
    (static_dir / "index.html").write_text("<html></html>", encoding="utf-8")
    direct = _witness_app()
    direct.router.frontend("/ui", directory=str(static_dir))
    assert any("低优先级 fallback 面非空" in finding for finding in _l1_findings(direct, expected))
    nested = _witness_app()
    frontend_router = APIRouter()
    frontend_router.frontend("/ui", directory=str(static_dir))
    nested.include_router(frontend_router)
    assert any("低优先级 fallback 面非空" in finding for finding in _l1_findings(nested, expected))
    # 真实工厂拒绝（审核 B2 探针形态）：合法提供方＋frontend fallback → 抛错不返回 app。
    provider, probe_inventory = fallback_provider_fixture(tmp_path, _FACTORY_PROBE_ANCHOR)
    with monkeypatch.context() as scoped:
        scoped.setattr("waterprint_server.municipal._BUSINESS_PROVIDERS", (provider,))
        scoped.setattr("waterprint_server.municipal._INVENTORY_PATH", probe_inventory)
        with pytest.raises(MunicipalAssemblyError) as excinfo:
            create_app(Settings(host="127.0.0.1", api_token=""))
    assert "低优先级 fallback 面非空" in str(excinfo.value)
    # 绿证：生产实例与证人实例均无低优先级面（锁版接口在场的正向核对）。
    assert _low_priority_routes(_production_app()) == []
    assert _low_priority_routes(_witness_app()) == []


def test_l2_rejects_status_security_parameter_and_media_drift() -> None:
    """L2 拒绝集：删 401/security、默认 422 顶替、参数默认漂移、响应头/媒体漂移逐字段定位。"""
    stored = _stored()
    assert _l2_findings(_witness_app(), stored, (WITNESS_ID,)) == []
    errors = _witness_errors()
    errors.pop("401")
    findings = _l2_findings(_witness_app(errors=errors), stored, (WITNESS_ID,))
    assert any("状态码全集漂移" in finding and "'401'" in finding for finding in findings)
    findings = _l2_findings(_witness_app(bearer=None), stored, (WITNESS_ID,))
    assert any("security 漂移" in finding for finding in findings)
    # 默认 422 顶替：必填查询参数触发框架 422——原始状态码集先行拒绝（K1 不得相容）。
    findings = _l2_findings(_witness_app(endpoint=_refused_required_query), stored, (WITNESS_ID,))
    assert any("状态码全集漂移" in finding and "'422'" in finding for finding in findings)
    assert any("parameters 漂移" in finding for finding in findings)
    # 已声明默认值漂移（K2 剥 default 也不得相容）：带默认参数变体被原始 parameters 比对拒绝。
    assert any("parameters 漂移" in finding
               for finding in _l2_findings(_witness_app(endpoint=_refused_default_query), stored, (WITNESS_ID,)))
    headers = _witness_errors()
    headers["200"] = {"headers": {"Cache-Control": {"required": False, "schema": {"type": "string"}}}}
    findings = _l2_findings(_witness_app(errors=headers), stored, (WITNESS_ID,))
    assert any("responses.200.headers 漂移" in finding for finding in findings)
    # 媒体漂移：200 内容由 $ref ApiMeta 变为纯字符串。
    findings = _l2_findings(_witness_app(endpoint=_refused_string), stored, (WITNESS_ID,))
    assert any("responses.200.content" in finding for finding in findings)


def test_l3_rejects_missing_or_changed_reachable_component() -> None:
    """L3 拒绝集：删被引用组件/改同名组件/改安全方案各有可辨诊断；正确递归闭包通过。"""
    stored = _stored()
    app = _witness_app()
    assert _l3_findings(app, stored, (WITNESS_ID,)) == []
    assert referenced_schema_names(stored["paths"][WITNESS_PATH]["get"]) == EXPECTED_REACHABLE_SCHEMAS
    document = _reflected_document(app, WITNESS_ID, stored)
    broken = deepcopy(document)
    broken["components"]["schemas"].pop("ErrorEnvelope")
    findings = _l3_findings(app, stored, (WITNESS_ID,), reflected_document=broken)
    assert any("断链" in finding and "ErrorEnvelope" in finding for finding in findings)
    changed = deepcopy(document)
    changed["components"]["schemas"]["ApiMeta"].setdefault("properties", {})["rogue"] = {"type": "string"}
    findings = _l3_findings(app, stored, (WITNESS_ID,), reflected_document=changed)
    assert any("同名组件不同形" in finding and "ApiMeta" in finding for finding in findings)
    scheme_drift = deepcopy(document)
    scheme_drift["components"]["securitySchemes"]["httpBearer"]["scheme"] = "basic"
    findings = _l3_findings(app, stored, (WITNESS_ID,), reflected_document=scheme_drift)
    assert any("同名安全方案不同形" in finding and "httpBearer" in finding for finding in findings)
    # 嵌套反例（审核 B1 探针形态）：两侧经 ApiMeta 引用 NestedProbe、NestedProbe 类型不同。
    nested_doc, nested_stored = deepcopy(document), deepcopy(stored)
    ref = {"nested": {"$ref": "#/components/schemas/NestedProbe"}}
    for side in (nested_doc, nested_stored):
        side["components"]["schemas"]["ApiMeta"].setdefault("properties", {}).update(dict(ref))
    nested_doc["components"]["schemas"]["NestedProbe"] = {"type": "string"}
    nested_stored["components"]["schemas"]["NestedProbe"] = {"type": "integer"}
    segment, closure, _ = l3_operation_findings(
        WITNESS_ID, nested_doc, nested_stored, WITNESS_METHOD, WITNESS_PATH)
    assert closure == {"ApiMeta", "ErrorEnvelope", "NestedProbe",
                       "ErrorCode", "JsonObject", "JsonValue"}  # 闭包经嵌套 $ref 深入（修复前必红）
    assert any("同名组件不同形" in finding and "NestedProbe" in finding for finding in segment)
    nested_doc["components"]["schemas"]["NestedProbe"] = {"type": "integer"}
    assert l3_operation_findings(
        WITNESS_ID, nested_doc, nested_stored, WITNESS_METHOD, WITNESS_PATH)[0] == []  # 同形闭包绿
    assert _l3_findings(app, stored, (WITNESS_ID,)) == []  # 还原后同命令绿
