"""WP1 server_contracts 比较器测试：K1～K4 归一（两侧同做）与引用组件名收集（S4b，C-14）。

覆盖:  api-contract §3「与路由反射的已知差异集」K1～K4 与三层断言的归一口径；
       implementation-plan §5.1 第 4 条；方案 §6.4。WP2 起对每个已实现路由执行 L2/L3；
       WP1 只在合成样例与退化形态上验证归一（如实记录——不冒充 L2/L3 已对已实现路由跑过）。
期望来源: api-contract §3 差异表与 FastAPI 0.141.1 反射面实读形态（旧面自带默认 422、
       schema.default、参数 title／description）。期望不取自声明清单代码。
授权注记链: U-2 2026-11-23 → api-contract AC-3/AC-5 → 主控裁定 C-14。
执行:  cd server && uv run pytest -c pyproject.toml --noconftest ../core/tests/server_contracts
       （同步用例、不用 conftest fixture；TestClient 不进 with——不触发 lifespan）。
"""

from __future__ import annotations

import copy
import importlib
from collections.abc import Callable
from typing import Any

import pytest
from waterprint_server.services.openapi_normalize import (
    normalize_components,
    normalize_operation,
    referenced_schema_names,
)
from waterprint_server.services.openapi_schema import build_declared_section

_main = importlib.import_module("waterprint_server.main")
HTTP_METHODS = frozenset({"get", "post", "put", "delete", "patch", "head", "options", "trace"})
JSON = "application/json"
FRAMEWORK_422 = {
    "description": "Validation Error",
    "content": {JSON: {"schema": {"$ref": "#/components/schemas/HTTPValidationError"}}},
}
ENVELOPE_422 = {
    "description": "统一错误信封",
    "content": {JSON: {"schema": {"$ref": "#/components/schemas/ErrorEnvelope"}}},
}
FRAMEWORK_VALIDATION_COMPONENTS = frozenset({"HTTPValidationError", "ValidationError"})
Schema = dict[str, Any]


def _normalized_paths(paths: dict[str, Any]) -> dict[str, Any]:
    return {
        path: {
            method: normalize_operation(operation)
            for method, operation in item.items()
            if method in HTTP_METHODS
        }
        for path, item in paths.items()
    }


# ── K1：框架默认 422 ────────────────────────────────────────────────


def test_t_k1_strips_only_the_framework_default_422() -> None:
    with_default = {"responses": {"200": {"description": "s"}, "422": FRAMEWORK_422}}
    without = {"responses": {"200": {"description": "s"}}}
    custom = {"responses": {"200": {"description": "s"}, "422": ENVELOPE_422}}
    assert normalize_operation(with_default) == normalize_operation(without)
    assert "422" not in normalize_operation(with_default)["responses"]
    assert normalize_operation(custom)["responses"]["422"] == {  # K4 另剥 description
        "content": ENVELOPE_422["content"],
    }


def test_t_k1_drops_unreferenced_framework_components_only_when_reference_face_is_known() -> None:
    components: Schema = {
        "schemas": {"ErrorEnvelope": {"type": "object"}, "HTTPValidationError": {"type": "object"},
                    "ValidationError": {"type": "object"}},
        "securitySchemes": {"httpBearer": {"type": "http"}},
    }
    def names(normalized: dict[str, Any]) -> set[str]:
        return set(normalized["schemas"])

    assert names(normalize_components(components)) == {  # referenced=None：引用面未知，不删
        "ErrorEnvelope", "HTTPValidationError", "ValidationError",
    }
    assert names(normalize_components(components, referenced=frozenset())) == {"ErrorEnvelope"}
    assert names(normalize_components(  # 仍被引用：保留
        components, referenced=frozenset({"HTTPValidationError"})
    )) == {"ErrorEnvelope", "HTTPValidationError", "ValidationError"}
    assert normalize_components(components, referenced=frozenset())["securitySchemes"] == (
        components["securitySchemes"]
    )


# ── K2／K4：参数 default 与描述/title ────────────────────────────────


def test_t_k2_k4_parameters_descriptions_and_titles() -> None:
    reflected = {
        "summary": "s",
        "parameters": [{
            "name": "page", "in": "query", "required": False, "description": "页码",
            "schema": {"type": "integer", "default": 1, "minimum": 1, "title": "Page",
                       "description": "页码"},
        }],
        "requestBody": {"title": "Body", "required": True, "content": {}},
        "responses": {"200": {"description": "Successful Response"}},
    }
    declared = {
        "summary": "s",
        "parameters": [{
            "name": "page", "in": "query", "required": False,
            "schema": {"type": "integer", "minimum": 1, "title": "Page"},
        }],
        "requestBody": {"required": True, "content": {}},
        "responses": {"200": {"description": "另一种写法"}},
    }
    expected = {
        "summary": "s",
        "parameters": [{
            "name": "page", "in": "query", "required": False,
            "schema": {"type": "integer", "minimum": 1},
        }],
        "requestBody": {"required": True, "content": {}},
        "responses": {"200": {}},
    }
    assert normalize_operation(reflected) == expected
    assert normalize_operation(declared) == expected


# ── K3：值为 null 的 default ────────────────────────────────────────

_K3_LEAF = {"type": "object", "properties": {"n": {"type": "null"}}}


def test_t_k3_strips_null_defaults_recursively_and_keeps_real_defaults() -> None:
    declared = {"schemas": {"M": {
        "type": "object",
        "properties": {
            "a": {"anyOf": [{"type": "string"}, {"type": "null"}], "default": None},
            "b": {"type": "string", "default": "x"},
            "c": {"type": "array", "items": {
                "type": "object",
                "properties": {"n": {"type": "null", "default": None}},
            }},
        },
    }}}
    reflected = {"schemas": {"M": {
        "type": "object",
        "properties": {
            "a": {"anyOf": [{"type": "string"}, {"type": "null"}]},
            "b": {"type": "string", "default": "x"},
            "c": {"type": "array", "items": _K3_LEAF},
        },
    }}}
    assert normalize_components(declared) == normalize_components(reflected) == reflected


def test_t_non_mapping_parameter_entries_are_skipped() -> None:
    operation: Schema = {"parameters": [
        "$ref-式参数引用",
        {"name": "page", "in": "query", "required": True, "schema": {"type": "integer", "default": 1}},
    ]}
    assert normalize_operation(operation) == {"parameters": [
        "$ref-式参数引用",
        {"name": "page", "in": "query", "required": True, "schema": {"type": "integer"}},
    ]}


# ── 实质差异不被归一吞掉 ─────────────────────────────────────────────

Difference = Callable[[Schema], Schema]


def _other_ref(base: Schema) -> Schema:
    responses = {"200": {"content": {JSON: {"schema": {"$ref": "#/components/schemas/B"}}}}}
    return {**base, "responses": responses}


def _other_required(base: Schema) -> Schema:
    return {**base, "parameters": [{**base["parameters"][0], "required": False}]}


def _other_type(base: Schema) -> Schema:
    schema = {**base["parameters"][0]["schema"], "type": "integer"}
    return {**base, "parameters": [{**base["parameters"][0], "schema": schema}]}


@pytest.mark.parametrize(
    ("difference", "case"),
    [(_other_ref, "$ref"), (_other_required, "required"), (_other_type, "type")],
)
def test_t_substantive_differences_survive_normalization(
    difference: Difference, case: str
) -> None:
    content = {JSON: {"schema": {"$ref": "#/components/schemas/A"}}}
    base: Schema = {
        "parameters": [
            {"name": "q", "in": "query", "required": True, "schema": {"type": "string"}},
        ],
        "responses": {"200": {"content": content}},
    }
    assert normalize_operation(base) != normalize_operation(difference(base)), case


def test_t_component_required_list_is_not_normalized() -> None:
    left = {"schemas": {"M": {"type": "object", "required": ["a", "b"]}}}
    right = {"schemas": {"M": {"type": "object", "required": ["a"]}}}
    assert normalize_components(left) != normalize_components(right)


def test_t_normalizers_do_not_modify_their_inputs() -> None:
    operation: Schema = {
        "parameters": [{"name": "page", "in": "query", "required": False,
                        "schema": {"type": "integer", "default": 1, "title": "Page"}}],
        "requestBody": {"title": "Body", "required": True, "content": {}},
        "responses": {"200": {"description": "s"}, "422": FRAMEWORK_422},
    }
    components: Schema = {"schemas": {"M": {"type": "object", "properties": {
        "a": {"type": "null", "default": None}}}}}
    before_operation, before_components = copy.deepcopy(operation), copy.deepcopy(components)
    normalize_operation(operation)
    normalize_components(components, referenced=frozenset())
    assert operation == before_operation
    assert components == before_components


# ── referenced_schema_names 与真实文档的退化形态 ──────────────────────


def test_referenced_schema_names_collects_refs_recursively() -> None:
    node = {
        "paths": {"/a": {"get": {"responses": {"200": {"content": {JSON: {"schema": {
            "$ref": "#/components/schemas/A"}}}}}}},
                  "parameters": [{"schema": {"anyOf": [
                      {"$ref": "#/components/schemas/B"}, {"$ref": "#/components/schemas/C"}]}}]},
        "static": {"$ref": 42},
    }
    assert referenced_schema_names(node) == frozenset({"A", "B", "C"})
    assert referenced_schema_names({"no": "refs"}) == frozenset()


def test_t_real_reflection_loses_its_framework_422_and_components() -> None:
    """旧面：凡带输入面的操作都有框架默认 422——归一后全部消失，校验错误组件不再被引用。"""
    reflected = _main.app.openapi()
    before_422 = sum(
        "422" in operation["responses"]
        for item in reflected["paths"].values()
        for method, operation in item.items()
        if method in HTTP_METHODS
    )
    assert before_422 > 0
    normalized = _normalized_paths(reflected["paths"])
    assert not any("422" in operation for item in normalized.values() for operation in item.values())
    referenced = referenced_schema_names(normalized)
    assert not referenced & FRAMEWORK_VALIDATION_COMPONENTS
    components = normalize_components(reflected["components"], referenced=referenced)
    assert not set(components["schemas"]) & FRAMEWORK_VALIDATION_COMPONENTS
    assert set(components["schemas"]) == set(reflected["components"]["schemas"]) - {
        "HTTPValidationError", "ValidationError",
    }


def test_t_declared_section_422_is_the_error_envelope_and_k3_is_a_no_op() -> None:
    """新段：422 是 ErrorEnvelope（C-14 Q10），K1 不剥；L0 无 default: null，K3 零差异。"""
    section = build_declared_section()
    normalized = _normalized_paths(section["paths"])
    for item in normalized.values():
        for operation in item.values():
            if "422" in operation["responses"]:
                assert operation["responses"]["422"]["content"] == ENVELOPE_422["content"]
    referenced = referenced_schema_names(normalized)
    assert not referenced & FRAMEWORK_VALIDATION_COMPONENTS
    assert normalize_components(section["components"], referenced=referenced) == (
        section["components"]
    )
