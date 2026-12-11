"""OpenAPI 新段生成与合并：清单→paths/components、三断言合并、计数（WP1-b1 S4b）。

输入:  DECLARED_OPERATIONS（openapi_catalog）与其引用的 pydantic 模型；生产 app 的
       反射文档（调用方传入 app.openapi() 的返回值——本件不 import fastapi）
输出:  build_declared_section（/api/v2 新段）、merge_openapi（反射面 ∪ 声明清单的
       单一文档）、count_operations
"""

# ══════════════════════════════════════════════════════════════════
# 规格说明（WP1-b1 S4b，2026-11-24；api-contract §2/§3/§6；AC-3/AC-5/AC-8；
# 主控裁定 C-14；WP2-b2 D2/D3=B 扩展 2026-12-10——ADR-041）
#
# 【公开接口】
#   build_declared_section() -> dict     /api/v2 新段：{"paths", "components":
#                                        {"schemas"}}；每次返回新字典
#   merge_openapi(reflected) -> dict     反射面 ∪ 声明清单；返回新字典，不改输入
#   count_operations(schema) -> int      paths 下 HTTP 方法键的计数
#
# 【行为规格】
#   R1 组件闭包：根＝各操作的请求模型（判别联合根 RequestUnionSpec 以
#      oneOf＋discriminator 形态按名提升，其成员模型逐个进闭包）、JSON 响应
#      模型、ErrorEnvelope（全部操作有 401）与 SSE 的 EventEnvelope；逐根
#      TypeAdapter(M).json_schema 后把 $defs 与根自身按类名提升进
#      components.schemas；同名出现两次且内容不同即失败；组件名须匹配
#      ^[A-Za-z_][A-Za-z0-9._-]*$。
#   R2 引用闭合（双向）：自 paths 出发的每个 $ref 必须能在本段组件解析；每个
#      组件必须自 paths 经 $ref 链可达（未被操作寻址的模型不进闭包）。
#   R3 操作对象：operationId／summary／description（登记时非空才输出）／
#      tags（一个）／parameters（path→query→header，同组按名；参数 title 与
#      2xx 描述复刻 FastAPI 规则；有默认值的参数在 schema 写 default）／
#      requestBody（required，application/json；登记 request_max_bytes 时带
#      x-wp-max-body-bytes 扩展）／responses／security。只生成新段，不读取、
#      不修改反射面。
#   R4 错误响应：每状态码一条，schema＝$ref ErrorEnvelope（C-14 Q10——422 亦
#      然，不引入 HTTPValidationError）；基础档 description＝该状态码下的错误
#      码（自 L0 ERROR_HTTP_STATUS 反查，枚举定义序）；extra_errors（WP2-b2
#      §2 新增状态）description＝逐操作登记的允许码（403 不列 cloud_blocked、
#      普通 503 不列 worker_unavailable），并输出登记的响应头（如 Retry-After）。
#   R5 SSE（#27/#32）：text/event-stream 的 itemSchema＝FastAPI 0.141.1 原生
#      形态（fastapi/sse.py 的事件壳＋data.contentSchema＝$ref EventEnvelope；
#      C-14 R2）。本件不 import fastapi，形态以字面复刻，由测试对照反射面同构。
#   R6 binary（#25/#26）：application/octet-stream 通用声明，schema＝string＋
#      format binary；description 注明实际媒体类型按产物声明（C-14 Q9）。
#  R6a D3 编辑表示（WP2-b2 §3）：登记 edit_representation 的操作在 200.content
#      增设 text/plain 媒体对象，媒体对象只输出 schema（struct-clean——媒体级
#      description 不 emission，OAS 3.2／Redocly 2.82.0 struct 拒绝媒体级
#      description，返工注释见 _success_response）；默认 JSON 变体声明不变；
#      条件 ETag/Vary 头经 response_headers 输出，ETag 的条件语义由
#      headers.ETag.description 承载。
#   R7 合并前检查（非零即抛 OpenapiContractError，消息列出相撞项）：形状五键
#      齐备且 openapi＝OPENAPI_VERSION（3.2.0，WP2-b1 C-15/D1 迁移）；三断言
#      ——a 路径零交集；b operationId 全局唯一
#      （两侧操作都必须带 operationId）；c components 各子节名字零交集；另，
#      新段引用的安全方案名必须在反射面 securitySchemes 中。
#   R8 合并：paths 与 components.schemas 两侧并集；info＝反射面 info 覆写
#      version＝API_VERSION；openapi、其余顶层键与 components 其余子节原样
#      带过。不剥除 K1～K4 形状（入库件保持完整形状——归一只在比较器
#      openapi_normalize）、不覆盖同名键、不加前缀；反射侧深拷贝，输入与
#      FastAPI 缓存文档不被改动。
#   R9 后置核对：新段 40 操作／34 路径（白名单常量）；合并总数由调用方断言
#      ——合并函数不持有旧面数字。新段构建与输入无关，模板按进程缓存。
#  R10 确定性：列表序只来自确定来源（pydantic 字段序与枚举定义序、清单元组
#      序、按名排序的参数、升序的状态码、联合成员登记序）；不迭代 set 产出
#      列表。
#  R11 本件不 import fastapi、不 import waterprint.registry。
#
# 【测试要求】core/tests/server_contracts/test_openapi_schema.py、
#   test_api_contract.py 与 test_wp2_b2_contract.py（server uv 显式执行）。
# 【参照】api-contract §2/§3/§6；implementation-plan §5.1；C-14；ADR-041
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

import copy
import re
from collections.abc import Iterable, Iterator, Mapping
from functools import lru_cache
from http import HTTPStatus
from typing import Any, Final

from pydantic import BaseModel, TypeAdapter
from waterprint.contracts.error_catalog import ERROR_HTTP_STATUS, ErrorEnvelope
from waterprint.contracts.event_envelope import EventEnvelope

from waterprint_server.services.openapi_catalog import DECLARED_OPERATIONS, validate_catalog
from waterprint_server.services.openapi_catalog_common import (
    API_VERSION,
    EXPECTED_DECLARED_OPERATIONS,
    EXPECTED_DECLARED_PATHS,
    ID_SCHEMA,
    OPENAPI_VERSION,
    REQUIRED_SECURITY_SCHEMES,
    DeclaredOperation,
    ErrorStatusSpec,
    HeaderParamSpec,
    OpenapiContractError,
    QueryParamSpec,
    RequestUnionSpec,
    ResponseHeaderSpec,
    ResponseKind,
    SecurityMode,
)
from waterprint_server.services.openapi_models_requests import (
    request_union_schema,
    request_unions,
)
from waterprint_server.services.openapi_normalize import referenced_schema_names

__all__ = [
    "build_declared_section",
    "count_operations",
    "merge_openapi",
]

_REF_PREFIX: Final[str] = "#/components/schemas/"
_HTTP_METHODS: Final[frozenset[str]] = frozenset(
    {"get", "post", "put", "delete", "patch", "head", "options", "trace"}
)
_COMPONENT_NAME: Final[re.Pattern[str]] = re.compile(r"^[A-Za-z_][A-Za-z0-9._-]*$")
_PATH_PARAMETER: Final[re.Pattern[str]] = re.compile(r"\{([A-Za-z_][A-Za-z0-9_]*)\}")
_JSON_MEDIA_TYPE: Final[str] = "application/json"
_SSE_MEDIA_TYPE: Final[str] = "text/event-stream"
_BINARY_MEDIA_TYPE: Final[str] = "application/octet-stream"
#: FastAPI 2xx 描述（K4 复刻点）
_SUCCESS_DESCRIPTION: Final[str] = "Successful Response"
_BINARY_DESCRIPTION: Final[str] = (
    f"产物下载（binary）：{_BINARY_MEDIA_TYPE} 为通用声明，实际媒体类型按产物声明"
)
_BEARER_SCHEME, _TOKEN_SCHEME = REQUIRED_SECURITY_SCHEMES
#: 安全档 → OpenAPI security 数组（第二项＝查询通道方案的 OR 分支）
_SECURITY: Final[dict[SecurityMode, list[dict[str, list[str]]]]] = {
    SecurityMode.BEARER: [{_BEARER_SCHEME: []}],
    SecurityMode.BEARER_OR_SSE_TOKEN_QUERY: [{_BEARER_SCHEME: []}, {_TOKEN_SCHEME: []}],
}
#: SSE 事件壳（FastAPI 0.141.1 fastapi/sse.py `_SSE_EVENT_SCHEMA` 原形复刻）
_SSE_EVENT_SCHEMA: Final[dict[str, Any]] = {
    "type": "object",
    "properties": {
        "data": {"type": "string"},
        "event": {"type": "string"},
        "id": {"type": "string"},
        "retry": {"type": "integer", "minimum": 0},
    },
}
_REQUIRED_TOP_KEYS: Final[tuple[str, ...]] = ("openapi", "info", "paths", "components")
_REQUIRED_COMPONENT_KEYS: Final[frozenset[str]] = frozenset({"schemas", "securitySchemes"})


def count_operations(schema: Mapping[str, Any]) -> int:
    """paths 下 HTTP 方法键的计数（路径级 parameters 等非方法键不计）。"""
    return sum(1 for item in schema["paths"].values() for key in item if key in _HTTP_METHODS)


def build_declared_section() -> dict[str, Any]:
    """新段（/api/v2）：{"paths", "components": {"schemas"}}；每次返回新字典。"""
    return copy.deepcopy(_section_template())


@lru_cache(maxsize=1)
def _section_template() -> dict[str, Any]:
    """新段模板（只与清单和模型源码有关——按进程缓存一次；调用方不得改动）。"""
    validate_catalog(DECLARED_OPERATIONS)
    paths = _build_paths()
    schemas = _build_components()
    _assert_closed(paths, schemas)
    if count_operations({"paths": paths}) != EXPECTED_DECLARED_OPERATIONS:
        raise OpenapiContractError(f"新段操作数 != {EXPECTED_DECLARED_OPERATIONS}")
    if len(paths) != EXPECTED_DECLARED_PATHS:
        raise OpenapiContractError(f"新段路径数 != {EXPECTED_DECLARED_PATHS}")
    return {"paths": paths, "components": {"schemas": schemas}}


def merge_openapi(reflected: Mapping[str, Any]) -> dict[str, Any]:
    """反射面 ∪ 声明清单（规格 R7～R9）；返回新字典，不修改 reflected。"""
    _check_shape(reflected)
    section = build_declared_section()
    _assert_disjoint(reflected, section)
    reflected_components = reflected["components"]
    rest = copy.deepcopy(
        {key: value for key, value in reflected.items() if key not in ("paths", "components")}
    )
    return {
        **rest,
        "info": {**reflected["info"], "version": API_VERSION},
        "paths": {**copy.deepcopy(dict(reflected["paths"])), **section["paths"]},
        "components": {
            **copy.deepcopy(dict(reflected_components)),
            "schemas": {
                **copy.deepcopy(dict(reflected_components["schemas"])),
                **section["components"]["schemas"],
            },
        },
    }


# ── 新段生成 ────────────────────────────────────────────────────────


def _title(name: str) -> str:
    """参数 title（FastAPI／pydantic 规则：下划线转空格、逐词首字母大写）。"""
    return name.replace("_", " ").title()


def _ref(model: type[BaseModel]) -> dict[str, str]:
    return {"$ref": f"{_REF_PREFIX}{model.__name__}"}


def _request_ref(model: type[BaseModel] | RequestUnionSpec) -> dict[str, str]:
    """请求体引用（WP2-b2：判别联合根按登记名引用）。"""
    name = model.name if isinstance(model, RequestUnionSpec) else model.__name__
    return {"$ref": f"{_REF_PREFIX}{name}"}


def _path_parameters(path: str) -> list[dict[str, Any]]:
    return [
        {
            "in": "path",
            "name": name,
            "required": True,
            "schema": {**ID_SCHEMA, "title": _title(name)},
        }
        for name in sorted(_PATH_PARAMETER.findall(path))
    ]


def _parameters(
    specs: Iterable[QueryParamSpec | HeaderParamSpec], location: str
) -> Iterator[dict[str, Any]]:
    for spec in sorted(specs, key=lambda item: item.name):
        parameter: dict[str, Any] = {
            "in": location,
            "name": spec.name,
            "required": spec.required,
            "schema": {**spec.schema, "title": _title(spec.name)},
        }
        if spec.description:
            parameter["description"] = spec.description
        yield parameter


def _success_response(operation: DeclaredOperation) -> dict[str, Any]:
    kind = operation.response_kind
    model = operation.response_model
    if kind is ResponseKind.JSON:
        if model is None:
            raise OpenapiContractError(f"{operation.operation_id}：JSON 响应缺 response_model")
        content = {_JSON_MEDIA_TYPE: {"schema": _ref(model)}}
        description = _SUCCESS_DESCRIPTION
    elif kind is ResponseKind.SSE:
        if model is not None:
            raise OpenapiContractError(f"{operation.operation_id}：SSE 响应不带 response_model")
        content = {_SSE_MEDIA_TYPE: {"itemSchema": _sse_item_schema()}}
        description = _SUCCESS_DESCRIPTION
    else:
        if model is not None:
            raise OpenapiContractError(f"{operation.operation_id}：binary 响应不带 response_model")
        content = {_BINARY_MEDIA_TYPE: {"schema": {"type": "string", "format": "binary"}}}
        description = _BINARY_DESCRIPTION
    if operation.edit_representation is not None:  # R6a：D3 编辑基线表示（声明数据）
        edit = operation.edit_representation
        # WP2-b2 返工（主控裁决 2026-12-11）：媒体对象 struct-clean——OAS 3.2
        # 媒体对象无 description 键（Redocly 2.82.0 struct 拒绝，lint 红 3 处
        # 实证）；EditRepresentationSpec.description 声明数据保留不 emission，
        # 「仅 text/plain 变体必有 ETag」语义由 headers.ETag.description 承担。
        content[edit.media_type] = {"schema": dict(edit.body_schema)}
    response: dict[str, Any] = {"description": description, "content": content}
    if operation.response_headers:
        response["headers"] = {
            header.name: _header_object(header)
            for header in sorted(operation.response_headers, key=lambda item: item.name)
        }
    return response


def _sse_item_schema() -> dict[str, Any]:
    item_schema = copy.deepcopy(_SSE_EVENT_SCHEMA)
    item_schema["required"] = ["data"]
    item_schema["properties"]["data"] = {
        "type": "string",
        "contentMediaType": _JSON_MEDIA_TYPE,
        "contentSchema": _ref(EventEnvelope),
    }
    return item_schema


def _header_object(header: ResponseHeaderSpec) -> dict[str, Any]:
    header_object: dict[str, Any] = {"required": header.required, "schema": dict(header.schema)}
    if header.description:
        header_object["description"] = header.description
    return header_object


def _error_description(status: HTTPStatus) -> str:
    codes = [code.value for code, mapped in ERROR_HTTP_STATUS.items() if mapped is status]
    return f"统一错误信封；该状态码下的错误码：{'、'.join(codes)}"


def _extra_error_description(spec: ErrorStatusSpec) -> str:
    """WP2-b2 §2：新增状态按逐操作登记的允许码描述（不由全目录反查派生）。"""
    codes = "、".join(code.value for code in spec.codes)
    return f"统一错误信封；该状态码下本操作声明的错误码：{codes}"


def _error_response(
    description: str, headers: tuple[ResponseHeaderSpec, ...] = ()
) -> dict[str, Any]:
    response: dict[str, Any] = {
        "description": description,
        "content": {_JSON_MEDIA_TYPE: {"schema": _ref(ErrorEnvelope)}},
    }
    if headers:
        response["headers"] = {
            header.name: _header_object(header)
            for header in sorted(headers, key=lambda item: item.name)
        }
    return response


def _responses(operation: DeclaredOperation) -> dict[str, Any]:
    responses: dict[str, Any] = {
        str(operation.success_status.value): _success_response(operation)
    }
    for status in sorted(set(operation.error_statuses)):
        responses[str(status.value)] = _error_response(_error_description(status))
    for spec in operation.extra_errors:
        key = str(spec.status.value)
        if key in responses:
            raise OpenapiContractError(f"{operation.operation_id}：错误状态 {key} 重复登记")
        responses[key] = _error_response(_extra_error_description(spec), spec.headers)
    for example in operation.error_examples:  # WP2-b2 §3：示例不抵扣 $ref，仅并置
        media = responses[str(example.status.value)]["content"][_JSON_MEDIA_TYPE]
        media.setdefault("examples", {})[example.name] = {"value": copy.deepcopy(example.value)}
    return responses


def _build_operation(operation: DeclaredOperation) -> dict[str, Any]:
    parameters = [
        *_path_parameters(operation.path),
        *_parameters(operation.query_params, "query"),
        *_parameters(operation.header_params, "header"),
    ]
    built: dict[str, Any] = {
        "operationId": operation.operation_id,
        "summary": operation.summary,
        "tags": [operation.tag],
    }
    if operation.description:
        built["description"] = operation.description
    if parameters:
        built["parameters"] = parameters
    if operation.request_model is not None:
        request_body: dict[str, Any] = {
            "required": True,
            "content": {_JSON_MEDIA_TYPE: {"schema": _request_ref(operation.request_model)}},
        }
        if operation.request_max_bytes is not None:  # WP2-b2 §1：原始字节上限登记
            request_body["x-wp-max-body-bytes"] = operation.request_max_bytes
        built["requestBody"] = request_body
    built["responses"] = _responses(operation)
    built["security"] = copy.deepcopy(_SECURITY[operation.security])
    return built


def _build_paths() -> dict[str, dict[str, Any]]:
    paths: dict[str, dict[str, Any]] = {}
    for operation in DECLARED_OPERATIONS:
        item = paths.setdefault(operation.path, {})
        item[operation.method.lower()] = _build_operation(operation)
    return paths


# ── 组件闭包 ────────────────────────────────────────────────────────


def _root_models() -> tuple[type[BaseModel], ...]:
    roots: list[type[BaseModel]] = [ErrorEnvelope]
    for operation in DECLARED_OPERATIONS:
        request = operation.request_model
        if isinstance(request, RequestUnionSpec):
            roots.extend(request.members)
        elif request is not None:
            roots.append(request)
        if operation.response_kind is ResponseKind.SSE:
            roots.append(EventEnvelope)
        elif operation.response_model is not None:
            roots.append(operation.response_model)
    return tuple(dict.fromkeys(roots))


def _promote(
    name: str, definition: Mapping[str, Any], schemas: dict[str, dict[str, Any]]
) -> None:
    if not _COMPONENT_NAME.fullmatch(name):
        raise OpenapiContractError(f"组件名不合规：{name}")
    prior = schemas.get(name)
    if prior is not None and prior != definition:
        raise OpenapiContractError(f"同名异构组件：{name}")
    schemas[name] = dict(definition)


def _build_components() -> dict[str, dict[str, Any]]:
    schemas: dict[str, dict[str, Any]] = {}
    for root in _root_models():
        document = TypeAdapter(root).json_schema(ref_template=_REF_PREFIX + "{model}")
        _promote(
            root.__name__,
            {key: value for key, value in document.items() if key != "$defs"},
            schemas,
        )
        for name, definition in document.get("$defs", {}).items():
            _promote(name, definition, schemas)
    for union in request_unions(DECLARED_OPERATIONS):
        _promote(union.name, request_union_schema(union, _REF_PREFIX), schemas)
    return schemas


def _assert_closed(paths: Mapping[str, Any], schemas: Mapping[str, Any]) -> None:
    referenced = referenced_schema_names(paths)
    unresolved = sorted(name for name in referenced if name not in schemas)
    if unresolved:
        raise OpenapiContractError(f"$ref 无法在本段组件解析：{unresolved}")
    reachable: set[str] = set()
    pending = sorted(referenced)
    while pending:
        name = pending.pop()
        if name in reachable:
            continue
        reachable.add(name)
        pending.extend(referenced_schema_names(schemas[name]))
    unused = sorted(set(schemas) - reachable)
    if unused:
        raise OpenapiContractError(f"组件未被操作引用（不应进闭包）：{unused}")


# ── 合并前检查 ──────────────────────────────────────────────────────


def _check_shape(reflected: Mapping[str, Any]) -> None:
    missing = [key for key in _REQUIRED_TOP_KEYS if key not in reflected]
    components = reflected.get("components")
    if not isinstance(components, Mapping) or not set(components) >= _REQUIRED_COMPONENT_KEYS:
        missing.append("components.schemas／components.securitySchemes")
    if missing:
        raise OpenapiContractError(f"反射文档形状缺键：{missing}")
    if reflected["openapi"] != OPENAPI_VERSION:
        raise OpenapiContractError(
            f"反射文档 openapi={reflected['openapi']!r} != {OPENAPI_VERSION!r}"
        )


def _operation_ids(paths: Mapping[str, Any], side: str) -> list[str]:
    identifiers = []
    for path, item in paths.items():
        for key, operation in item.items():
            if key not in _HTTP_METHODS:
                continue
            identifier = operation.get("operationId") if isinstance(operation, Mapping) else None
            if not identifier:
                raise OpenapiContractError(f"{side}操作缺 operationId：{key.upper()} {path}")
            identifiers.append(identifier)
    return identifiers


def _assert_disjoint(reflected: Mapping[str, Any], section: Mapping[str, Any]) -> None:
    reflected_components = reflected["components"]
    section_components = section["components"]
    problems: list[str] = []
    clash_paths = sorted(set(reflected["paths"]) & set(section["paths"]))
    if clash_paths:
        problems.append(f"路径相撞：{clash_paths}")
    identifiers = [
        *_operation_ids(reflected["paths"], "反射面"),
        *_operation_ids(section["paths"], "新段"),
    ]
    if len(set(identifiers)) != len(identifiers):
        duplicates = sorted({name for name in identifiers if identifiers.count(name) > 1})
        problems.append(f"operationId 相撞：{duplicates}")
    for name in sorted(set(reflected_components) & set(section_components)):
        clash = sorted(set(reflected_components[name]) & set(section_components[name]))
        if clash:
            problems.append(f"组件相撞（{name}）：{clash}")
    missing_schemes = sorted(
        set(REQUIRED_SECURITY_SCHEMES) - set(reflected_components["securitySchemes"])
    )
    if missing_schemes:
        problems.append(f"反射面缺安全方案：{missing_schemes}")
    if problems:
        raise OpenapiContractError("；".join(problems))
