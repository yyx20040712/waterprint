"""WP1 server_contracts 段生成测试：声明清单新段的组件闭包、引用闭合与确定性（S4b，C-14）。

覆盖:  api-contract §3（组件由模型派生——只递归引入操作可达组件）、AC-5；
       implementation-plan §5.1 第 2 条；方案 §6.1 第 1～3 步与 §6.3。操作对象与错误
       信封另见 test_openapi_operations.py；响应形态另见 test_openapi_responses.py；
       合并与三断言另见 test_openapi_merge.py。
期望来源: 方案 §8.3 M 组与 V 组的字面量（组件总数 185＋WP2-b2 十名＝195、禁入组件名集、SSE 原生路由的
       组件数）；同名异构注入用例以 L0 闭包里跨多个根出现的 EngineeringQuantity 为参照。
       期望不取自产品代码。
授权注记链: U-2 2026-11-23 → api-contract AC-4/AC-5 → 主控裁定 C-14。
执行:  cd server && uv run pytest -c pyproject.toml --noconftest ../core/tests/server_contracts
       （同步用例、不用 conftest fixture；TestClient 不进 with——不触发 lifespan）。
"""

from __future__ import annotations

import importlib
import re
from typing import Any

import pytest
from pydantic import TypeAdapter
from waterprint_server.services import openapi_schema as schema_module
from waterprint_server.services.openapi_catalog_common import OpenapiContractError
from waterprint_server.services.openapi_schema import (
    build_declared_section,
    count_operations,
    merge_openapi,
)

_main = importlib.import_module("waterprint_server.main")  # 仅取反射文档（合并拒绝路径）
HTTP_METHODS = frozenset({"get", "post", "put", "delete", "patch", "head", "options", "trace"})
REF_PREFIX = "#/components/schemas/"
EXPECTED_COMPONENTS = 195  # 方案 §8.1 基础 185＋WP2-b2 十名（呈现层 5＋L0 闭包净增 5）
# 方案 §8.3 M 组：本地 Draft／ViewState 与框架校验错误组件不得进闭包
BANNED_COMPONENTS = frozenset({
    "Draft", "DraftRecoveryPoint", "EditCommand", "ViewState", "DesignDraftContent",
    "CaseDraftContent", "HTTPValidationError", "ValidationError",
})


def _section() -> dict[str, Any]:
    return build_declared_section()


def _refs(node: Any) -> set[str]:
    """测试侧独立的 $ref 遍历。"""
    found: set[str] = set()
    stack = [node]
    while stack:
        current = stack.pop()
        if isinstance(current, dict):
            if isinstance(current.get("$ref"), str):
                found.add(current["$ref"])
            stack.extend(current.values())
        elif isinstance(current, list):
            stack.extend(current)
    return found


# ── M：引用闭合与组件卫生 ───────────────────────────────────────────


def test_m_every_ref_resolves_and_every_component_is_reachable() -> None:
    section = _section()
    schemas = section["components"]["schemas"]
    reachable: set[str] = set()
    pending = [ref.removeprefix(REF_PREFIX) for ref in _refs(section["paths"])]
    while pending:
        name = pending.pop()
        assert name in schemas, f"$ref 无法解析：{name}"
        if name not in reachable:
            reachable.add(name)
            pending.extend(ref.removeprefix(REF_PREFIX) for ref in _refs(schemas[name]))
    assert reachable == set(schemas)  # 无未用组件
    assert len(schemas) == EXPECTED_COMPONENTS
    assert set(section) == {"paths", "components"}
    assert set(section["components"]) == {"schemas"}


def test_m_component_names_are_clean_and_exclude_local_only_models() -> None:
    """M：组件名合规（无 -Input/-Output 分裂、无改名后缀）；禁入组件不在闭包。"""
    schemas = _section()["components"]["schemas"]
    assert not set(schemas) & BANNED_COMPONENTS
    assert not [name for name in schemas if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", name) is None]
    for name in schemas:
        assert schemas[name].get("title", name) == name


def test_m_heterogeneous_or_malformed_component_definitions_are_rejected() -> None:
    """M：同名异构即失败、组件名不合规即失败（提升规则；测试面私有访问先例）。"""
    schemas: dict[str, dict[str, Any]] = {}
    schema_module._promote("Shared", {"type": "object"}, schemas)  # noqa: SLF001
    schema_module._promote("Shared", {"type": "object"}, schemas)  # noqa: SLF001  # 同构：一份
    assert list(schemas) == ["Shared"]
    with pytest.raises(OpenapiContractError, match="同名异构组件：Shared"):
        schema_module._promote("Shared", {"type": "string"}, schemas)  # noqa: SLF001
    with pytest.raises(OpenapiContractError, match="组件名不合规：9Bad"):
        schema_module._promote("9Bad", {"type": "object"}, schemas)  # noqa: SLF001


def test_m_heterogeneous_root_rejects_the_whole_merge(monkeypatch: pytest.MonkeyPatch) -> None:
    """M：某根模型的 $defs 与既有组件同名异构时，合并整体拒绝（不静默覆盖、不改名）。"""
    reflected = _main.app.openapi()
    real_adapter = TypeAdapter

    class TamperingAdapter:
        """对 DesignRevisionCreateRequest 根注入同名异构的 EngineeringQuantity。"""

        def __init__(self, model: type) -> None:
            self._model = model

        def json_schema(self, **kwargs: Any) -> dict[str, Any]:
            document = real_adapter(self._model).json_schema(**kwargs)
            if self._model.__name__ == "DesignRevisionCreateRequest":
                document["$defs"]["EngineeringQuantity"] = {"type": "string"}
            return document

    schema_module._section_template.cache_clear()  # noqa: SLF001
    monkeypatch.setattr(schema_module, "TypeAdapter", TamperingAdapter)
    try:
        with pytest.raises(OpenapiContractError, match="同名异构组件：EngineeringQuantity"):
            merge_openapi(reflected)
    finally:
        monkeypatch.undo()
        schema_module._section_template.cache_clear()  # noqa: SLF001
    assert count_operations(merge_openapi(reflected)) == 87  # WP2-b2；还原后模板重建正常


def test_m_unreferenced_component_is_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    """M：进了闭包却不被任何操作引用的组件即拒绝（只引入操作可达组件）。"""
    real_build = schema_module._build_components  # noqa: SLF001

    def with_orphan() -> dict[str, Any]:
        schemas = real_build()
        schemas["Orphan"] = {"type": "object"}
        return schemas

    monkeypatch.setattr(schema_module, "_build_components", with_orphan)
    schema_module._section_template.cache_clear()  # noqa: SLF001
    try:
        with pytest.raises(OpenapiContractError, match=r"不应进闭包）：\['Orphan'\]"):
            build_declared_section()
    finally:
        monkeypatch.undo()
        schema_module._section_template.cache_clear()  # noqa: SLF001


def test_m_unresolvable_ref_is_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    """M：paths 出发的 $ref 无法在本段组件解析即拒绝。"""
    real_build = schema_module._build_paths  # noqa: SLF001

    def with_dangling_ref() -> dict[str, Any]:
        paths = real_build()
        schema = paths["/api/v2/meta"]["get"]["responses"]["200"]["content"]
        schema["application/json"]["schema"] = {"$ref": REF_PREFIX + "Nope"}
        return paths

    monkeypatch.setattr(schema_module, "_build_paths", with_dangling_ref)
    schema_module._section_template.cache_clear()  # noqa: SLF001
    try:
        with pytest.raises(OpenapiContractError, match=r"\$ref 无法在本段组件解析：\['Nope'\]"):
            build_declared_section()
    finally:
        monkeypatch.undo()
        schema_module._section_template.cache_clear()  # noqa: SLF001


# ── V：确定性与计数 ─────────────────────────────────────────────────


def test_v_section_is_deterministic_and_returned_copies_are_independent() -> None:
    first = build_declared_section()
    second = build_declared_section()
    assert first == second
    assert first is not second
    assert first["paths"] is not second["paths"]
    first["paths"].clear()
    first["components"]["schemas"].clear()
    assert build_declared_section() == second


def test_v_count_operations_counts_only_method_keys() -> None:
    assert count_operations({"paths": {"/y": {"parameters": [], "summary": "s"}}}) == 0
    assert count_operations({"paths": {"/x": {
        "get": {"responses": {}}, "head": {}, "parameters": [], "summary": "s", "post": {},
    }}}) == 3
