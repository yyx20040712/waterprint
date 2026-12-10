"""WP1 server_contracts 合并测试：反射面 ∪ 声明清单的三断言合并与 L1 退化管道（S4b，C-14）。

覆盖:  api-contract §2（单一文档）、§6（零漂移机制不变——合并输出即入库件）、AC-3；
       implementation-plan §5.1 第 3 条（合并前断言 fail closed，不自动加前缀或覆盖）；
       方案 §6.2 合并算法与 R9 后置核对；test-plan §2.9.1 第 6 条（L1 退化管道——WP1
       无已实现的 /api/v2 路由，L2/L3 无对象，如实记录）。两段冻结集另见
       test_api_contract.py。
期望来源: 方案 §6.2 的三断言与形状检查字面量；L1 的旧面操作集取锁定的 server/tests/
       test_api_contract.py（只取端点集）。期望不取自产品代码。
授权注记链: U-2 2026-11-23 → api-contract AC-3/AC-5 → 主控裁定 C-14。
执行:  cd server && uv run pytest -c pyproject.toml --noconftest ../core/tests/server_contracts
       （同步用例、不用 conftest fixture；TestClient 不进 with——不触发 lifespan）。
"""

from __future__ import annotations

import copy
import importlib
from collections.abc import Callable
from dataclasses import replace
from typing import Any

import pytest
from fastapi.routing import APIRoute
from waterprint_server.services import openapi_schema as schema_module
from waterprint_server.services.openapi_catalog import DECLARED_OPERATIONS
from waterprint_server.services.openapi_catalog_common import OpenapiContractError
from waterprint_server.services.openapi_models import ProjectDetail
from waterprint_server.services.openapi_schema import (
    build_declared_section,
    count_operations,
    merge_openapi,
)

_main = importlib.import_module("waterprint_server.main")
HTTP_METHODS = frozenset({"get", "post", "put", "delete", "patch", "head", "options", "trace"})

Document = dict[str, Any]
Mutator = Callable[[Document], None]

# 旧反射面 47 操作（锁定的 server/tests/test_api_contract.py 的端点集，展开为方法×路径）
LEGACY_OPERATIONS = frozenset({
    "POST /api/projects", "GET /api/projects",
    "GET /api/projects/{project_id}", "PUT /api/projects/{project_id}",
    "DELETE /api/projects/{project_id}", "POST /api/projects/{project_id}/validate",
    "POST /api/projects/{project_id}/copy", "POST /api/projects/{project_id}/rename",
    "POST /api/calc/run", "POST /api/calc/enumerate", "GET /api/calc/tasks/{task_id}",
    "POST /api/calc/tasks/{task_id}/cancel", "GET /api/calc/tasks/{task_id}/solutions",
    "POST /api/calc/solutions/apply", "POST /api/calc/design-map",
    "GET /api/calc/trust/{project_id}", "GET /api/calc/compare/{project_id}",
    "GET /api/calc/sensitivity/{project_id}", "GET /api/calc/validation/{project_id}",
    "GET /api/calc/projects/{project_id}/units/{unit_id}/results",
    "GET /api/calc/projects/{project_id}/report", "POST /api/solution/joint-enumerate",
    "GET /api/exports", "POST /api/exports/calcbook", "POST /api/exports/audit",
    "POST /api/exports/dxf", "POST /api/exports/estimate", "POST /api/exports/report_pdf",
    "POST /api/exports/ifc", "GET /api/exports/{file_name}",
    "GET /api/events/tasks/{task_id}", "GET /api/events/projects/{project_id}",
    "GET /api/scene/{project_id}", "GET /api/elevation/{project_id}",
    "GET /api/cost/{project_id}", "GET /api/units", "GET /api/assumptions",
    "GET /api/constraints", "GET /api/site/spacing", "GET /api/ai/sessions",
    "GET /api/ai/sessions/{session_id}/messages", "POST /api/ai/sessions/{session_id}/messages",
    "GET /api/debug/ops-chain/{project_id}", "GET /api/ai/config", "PUT /api/ai/config",
    "GET /api/meta", "GET /api/runtime",
})


def _api_routes(routes: list[Any]) -> list[APIRoute]:
    """生产 app.routes 内的全部 APIRoute（FastAPI 0.141 的 include 包装件经 original_router 下钻）。"""
    found: list[APIRoute] = []
    for route in routes:
        if isinstance(route, APIRoute):
            found.append(route)
            continue
        included = getattr(route, "original_router", None)
        nested = getattr(included, "routes", None)
        if isinstance(nested, list):
            found.extend(_api_routes(nested))
    return found


def _endpoints(paths: dict[str, Any]) -> set[str]:
    return {
        f"{method.upper()} {path}"
        for path, item in paths.items()
        for method in item
        if method in HTTP_METHODS
    }


# ── S：三断言与形状检查（fail closed）────────────────────────────────


def _add_v2_path(document: Document) -> None:
    document["paths"]["/api/v2/meta"] = {"get": {"operationId": "clashingMeta"}}


def _steal_operation_id(document: Document) -> None:
    document["paths"]["/api/projects"]["post"]["operationId"] = "createProject"


def _add_clashing_component(document: Document) -> None:
    document["components"]["schemas"]["ProjectDetail"] = {}


def _drop_token_scheme(document: Document) -> None:
    del document["components"]["securitySchemes"]["sseTokenQuery"]


def _wrong_openapi_version(document: Document) -> None:
    document["openapi"] = "3.1.0"


def _drop_operation_id(document: Document) -> None:
    del document["paths"]["/api/projects"]["post"]["operationId"]


def _drop_component_subsection(document: Document) -> None:
    del document["components"]["securitySchemes"]


@pytest.mark.parametrize(
    ("mutate", "message"),
    [
        (_add_v2_path, r"路径相撞：\['/api/v2/meta'\]"),
        (_steal_operation_id, r"operationId 相撞：\['createProject'\]"),
        (_add_clashing_component, r"组件相撞（schemas）：\['ProjectDetail'\]"),
        (_drop_token_scheme, r"反射面缺安全方案：\['sseTokenQuery'\]"),
        (_wrong_openapi_version, "openapi='3.1.0' != '3.2.0'"),  # WP2-b1 C-15/D1 迁移
        (_drop_operation_id, "反射面操作缺 operationId：POST /api/projects"),
        (_drop_component_subsection, "反射文档形状缺键"),
    ],
)
def test_s_merge_rejects_each_violation(mutate: Mutator, message: str) -> None:
    """S：a 路径零交集、b operationId 全局唯一、c 组件零交集、安全方案在场、版本与形状——逐个拒绝。"""
    reflected = copy.deepcopy(_main.app.openapi())
    mutate(reflected)
    before = copy.deepcopy(reflected)
    with pytest.raises(OpenapiContractError, match=message):
        merge_openapi(reflected)
    assert reflected == before  # 拒绝路径同样不改输入
    assert count_operations(_main.app.openapi()) == 47


@pytest.mark.parametrize("key", ["openapi", "info", "paths", "components"])
def test_s_merge_rejects_missing_top_level_key(key: str) -> None:
    reflected = copy.deepcopy(_main.app.openapi())
    del reflected[key]
    with pytest.raises(OpenapiContractError, match="反射文档形状缺键"):
        merge_openapi(reflected)


@pytest.mark.parametrize(
    ("constant", "value", "message"),
    [
        ("EXPECTED_DECLARED_OPERATIONS", 36, "新段操作数 != 36"),
        ("EXPECTED_DECLARED_PATHS", 31, "新段路径数 != 31"),
    ],
)
def test_s_post_check_compares_with_the_whitelisted_constants(
    monkeypatch: pytest.MonkeyPatch, constant: str, value: int, message: str
) -> None:
    """R9：新段 37／32 与白名单常量比对（独立期望）；常量不符即拒绝。"""
    reflected = _main.app.openapi()
    monkeypatch.setattr(schema_module, constant, value)
    schema_module._section_template.cache_clear()  # noqa: SLF001
    try:
        with pytest.raises(OpenapiContractError, match=message):
            merge_openapi(reflected)
    finally:
        monkeypatch.undo()
        schema_module._section_template.cache_clear()  # noqa: SLF001


@pytest.mark.parametrize(
    ("operation_id", "message"),
    [
        ("getApiMeta", "JSON 响应缺 response_model"),
        ("getEventStream", "SSE 响应不带 response_model"),
        ("downloadArtifactContent", "binary 响应不带 response_model"),
    ],
)
def test_s_response_kind_must_pair_with_response_model(
    monkeypatch: pytest.MonkeyPatch, operation_id: str, message: str
) -> None:
    """响应形态与模型引用必须配对：JSON 必带模型，SSE／binary 不带。"""
    targeted = [operation for operation in DECLARED_OPERATIONS if operation.operation_id == operation_id]
    rest = [operation for operation in DECLARED_OPERATIONS if operation.operation_id != operation_id]
    broken = replace(targeted[0], response_model=None if targeted[0].response_model else ProjectDetail)
    monkeypatch.setattr(schema_module, "DECLARED_OPERATIONS", (*rest, broken))
    schema_module._section_template.cache_clear()  # noqa: SLF001
    try:
        with pytest.raises(OpenapiContractError, match=message):
            build_declared_section()
    finally:
        monkeypatch.undo()
        schema_module._section_template.cache_clear()  # noqa: SLF001


def test_s_section_build_validates_the_catalog_first(monkeypatch: pytest.MonkeyPatch) -> None:
    """清单自检先于段生成：清单多出一条即拒绝（合并入口不绕过 validate_catalog）。"""
    extra = replace(
        DECLARED_OPERATIONS[0], number="99", operation_id="extraOperation", path="/api/v2/extra"
    )
    monkeypatch.setattr(schema_module, "DECLARED_OPERATIONS", (*DECLARED_OPERATIONS, extra))
    schema_module._section_template.cache_clear()  # noqa: SLF001
    try:
        with pytest.raises(OpenapiContractError, match="条数 41 != 40"):  # WP2-b2 37→40
            build_declared_section()
    finally:
        monkeypatch.undo()
        schema_module._section_template.cache_clear()  # noqa: SLF001


# ── S：合并结果不改输入、不改反射缓存、原样带过其余键 ─────────────────


def test_s_merge_leaves_inputs_and_cached_reflection_untouched() -> None:
    reflected = _main.app.openapi()
    before = copy.deepcopy(reflected)
    merged = merge_openapi(reflected)
    assert reflected == before
    assert merged is not reflected
    # 逐层改写合并结果（含嵌套对象）——反射面与 FastAPI 缓存文档都不受牵连
    merged["paths"]["/api/projects"]["post"]["summary"] = "改写"
    merged["components"]["schemas"]["CreateProjectRequest"]["properties"].clear()
    merged["components"]["securitySchemes"]["httpBearer"]["scheme"] = "改写"
    merged["paths"].clear()
    merged["components"]["schemas"].clear()
    merged["info"]["version"] = "9.9.9"
    assert reflected == before
    assert _main.app.openapi() == before  # FastAPI 缓存文档不被合并结果牵连


def test_s_merge_carries_other_reflected_keys_through() -> None:
    """R8：反射面其余顶层键与 components 其余子节原样带过（本仓现状无此类键——注入验证）。"""
    reflected = copy.deepcopy(_main.app.openapi())
    reflected["x-notice"] = {"lang": "zh"}
    reflected["components"]["responses"] = {"LegacyResponse": {"description": "保留"}}
    merged = merge_openapi(reflected)
    assert merged["x-notice"] == {"lang": "zh"}
    assert merged["components"]["responses"] == {"LegacyResponse": {"description": "保留"}}
    assert set(merged["components"]) == {"schemas", "securitySchemes", "responses"}
    assert merged["openapi"] == reflected["openapi"] == "3.2.0"  # WP2-b1 C-15/D1 迁移


def test_s_path_level_non_method_keys_do_not_count_as_operations() -> None:
    """路径级非方法键（summary、parameters）原样带过，不计为操作、不当作缺 operationId。"""
    reflected = copy.deepcopy(_main.app.openapi())
    reflected["paths"]["/api/projects"]["summary"] = "路径级摘要"
    reflected["paths"]["/api/projects"]["parameters"] = []
    merged = merge_openapi(reflected)
    assert count_operations(merged) == 87  # WP2-b2
    assert merged["paths"]["/api/projects"]["summary"] == "路径级摘要"
    assert merged["paths"]["/api/projects"]["parameters"] == []


def test_s_merged_document_is_the_disjoint_union() -> None:
    reflected = _main.app.openapi()
    section = build_declared_section()
    merged = merge_openapi(reflected)
    assert merged["paths"] == {**reflected["paths"], **section["paths"]}
    assert merged["components"]["schemas"] == {
        **reflected["components"]["schemas"], **section["components"]["schemas"],
    }
    assert merged["components"]["securitySchemes"] == reflected["components"]["securitySchemes"]
    assert merged["info"] == {**reflected["info"], "version": "3.0.0"}  # WP2-b2（ADR-041）
    assert count_operations(merged) == 87  # 47 旧＋40 清单（WP2-b2 37→40）
    assert len(merged["paths"]) == 76  # 42 旧＋34 清单（WP2-b2 32→34）


# ── U：L1 退化管道（WP1：无已实现的 /api/v2 路由）────────────────────


def test_u_l1_live_routes_are_subset_of_legacy_and_declared() -> None:
    """U：生产 app.routes 的 APIRoute 端点集与清单端点集交集为空，且 ⊆ 旧冻结集 ∪ 清单。"""
    live: set[str] = set()
    for route in _api_routes(_main.app.routes):
        live |= {f"{method} {route.path}" for method in route.methods - {"HEAD"}}
    declared = _endpoints(build_declared_section()["paths"])
    assert len(live) == 47
    assert len(declared) == 40  # WP2-b2
    assert not live & declared  # 无未声明先实现的路由，也无已实现的清单路由
    assert live <= LEGACY_OPERATIONS | declared
    assert live == LEGACY_OPERATIONS
