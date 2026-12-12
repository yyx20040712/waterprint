"""municipal 真实入口路由 parity 比较基座（L1/L2/L3 与非空证人；W0 活态语义）。

输入:  server/waterprint_server/municipal.create_app 真实工厂、入库
       api-contracts/openapi.json 与运行清单 municipal-implemented.toml（期望
       端独立读取，不以工厂自检结果/候选字典代证）、fastapi.routing
       iter_route_contexts/get_openapi、K1～K4 归一函数与内存变异样本（缺/
       多/隐藏/重复路由、非 API 面、字段/组件漂移；变异只施加于内存样本）
输出:  断言结果——生产挂载恰等于清单投影（I⊆D、A=D[I] 整套 L2/L3；B2 显式
       空集基准移至仅测试侧受控实例）、getApiMeta 非空证人三层全等（期望=
       D[I]∪{getApiMeta}）、L1/L2/L3 比较器对各类漂移的逐字段精确定位
"""

# ══════════════════════════════════════════════════════════════════
# 规格：docs/norms/municipal-assembly.md PAR 摘录（期望唯一登记处）＋ B2
# 设计 §4.3（三层比较与非空证人规格）、§6.2（本件六 nodeid 红绿判据）、
# WP2-B3 设计 §6.1（W0 活态语义迁移与拆件）。执行：server venv ＋
# --noconftest（L 通道）；结构测试不做网络 I/O——真实 HTTP 归 S 通道（W4）。
# 通用比较函数在 wp2_parity_support.py（W0 拆件：同函数同诊断文案）。
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

import sys
from copy import deepcopy
from pathlib import Path
from typing import Any

import pytest
from fastapi import APIRouter, Depends, FastAPI
from fastapi.routing import APIRoute, iter_route_contexts
from fastapi.security import HTTPBearer
from starlette.routing import Mount, Route, WebSocketRoute
from starlette.websockets import WebSocket
from waterprint_server.municipal import MunicipalAssemblyError, create_app
from waterprint_server.services.openapi_models import ApiMeta
from waterprint_server.services.openapi_normalize import (
    normalize_operation,
    referenced_schema_names,
)
from waterprint_server.settings import Settings

from waterprint.contracts.error_catalog import ErrorEnvelope

REPO_ROOT = Path(__file__).resolve().parents[3]
# 工具件与本件同目录支撑件路径（L 通道 --noconftest＋importlib 模式自挂；
# 同 core/tests/conftest 先例）。
sys.path.insert(0, str(REPO_ROOT / "scripts"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from wp2_openapi_compare import (  # noqa: E402
    fallback_provider_fixture,
    l3_operation_findings,
    security_scheme_names,
)
from wp2_parity_support import (  # noqa: E402
    EXPECTED_MOUNT,
    EXPECTED_REACHABLE_SCHEMAS,
    EXPECTED_REACHABLE_SCHEMES,
    WITNESS_ID,
    WITNESS_METHOD,
    WITNESS_PATH,
    _expected_mounts,
    _inventory,
    _l1_findings,
    _l2_findings,
    _l3_findings,
    _low_priority_routes,
    _operation_index,
    _production_app,
    _reflected_document,
    _stored,
)

# B2 工厂探针证据定位（运行清单值形态=仓根相对 nodeid 字符串，只作数据）。
_FACTORY_PROBE_ANCHOR = (
    "core/tests/server_contracts/test_wp2_route_parity.py"
    "::test_l1_rejects_non_api_and_fallback_surfaces")
_UNSET: Any = object()

# 空清单受控实例的显式 TOML（B2 空表基准字面——仅测试侧文件，不入库）。
_EMPTY_INVENTORY_TOML = "schema_version = 1\n\n[implemented]\n"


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


def _witness_expected(stored: dict[str, Any]) -> set[tuple[str, str, str]]:
    """活态期望＝D[I]∪{getApiMeta}（I 独立读运行清单，不硬编码空集）。"""
    return _expected_mounts(stored, tuple(_inventory()["implemented"])) | {EXPECTED_MOUNT}


def test_production_mounts_equal_approved_slice(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """生产挂载恰等于清单投影：I⊆D、C=I、A=D[I] 整套核对；B2 空清单基准移到
    仅测试侧的空提供方/空清单受控实例（同一工厂）；追加未登路由必被独立枚举拒绝。"""
    stored = _stored()
    inventory = _inventory()
    assert inventory["schema_version"] == 1
    ids = tuple(inventory["implemented"])
    assert set(ids) <= set(_operation_index(stored))  # I⊆D（独立受审运行 ID）
    expected = _expected_mounts(stored, ids)  # A=D[I]（挂载恰等由 L1 承载）
    app = _production_app()
    assert _l1_findings(app, expected) == []
    assert _l2_findings(app, stored, ids) == []
    assert _l3_findings(app, stored, ids) == []
    # B2 显式空集基准（受控实例：明确空提供方＋显式空表清单，仍用同一工厂）。
    empty_list = tmp_path / "empty-implemented.toml"
    empty_list.write_text(_EMPTY_INVENTORY_TOML, encoding="utf-8")
    with monkeypatch.context() as scoped:
        scoped.setattr("waterprint_server.municipal._INVENTORY_PATH", empty_list)
        scoped.setattr("waterprint_server.municipal._BUSINESS_PROVIDERS", ())
        empty_app = _production_app()
        assert [context.route for context in iter_route_contexts(empty_app.routes)] == []  # A 显式空集
        assert _l1_findings(empty_app, set()) == []
    # 红证（内存样本）：工厂自检完成后追加未登路由——独立枚举报告额外挂载。
    rogue = _production_app()
    rogue.router.routes.append(APIRoute("/api/v2/rogue", _refused_rogue, methods=["GET"],
                                        operation_id="rogueProbeOp"))
    findings = _l1_findings(rogue, expected)
    assert any("额外挂载" in finding and "rogueProbeOp" in finding for finding in findings)


def test_nonempty_reference_route_matches_all_three_levels() -> None:
    """非空证人＝真实工厂实例＋测试内 getApiMeta 声明；期望=D[I]∪{getApiMeta}
    三层全等（红证＝include 前缀错误）。"""
    stored = _stored()
    app = _witness_app()
    expected = _witness_expected(stored)
    rows = sorted((method, context.path_format, context.route.operation_id)
                  for context in iter_route_contexts(app.routes)
                  for method in (context.route.methods or ()))
    assert rows == sorted(expected)  # 比较器实际进入逐路由循环（非空、恰 D[I]∪证人）
    assert _l1_findings(app, expected) == []
    base_ids = tuple(_inventory()["implemented"])
    assert _l2_findings(app, stored, (*base_ids, WITNESS_ID)) == []
    assert _l3_findings(app, stored, (*base_ids, WITNESS_ID)) == []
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
    """L1 拒绝集：缺挂/多挂/隐藏/重复 ID 与方法路径/错方法逐例精确定位（真实 I 并集执行）。"""
    stored = _stored()
    expected = _witness_expected(stored)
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
    expected = _witness_expected(_stored())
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
