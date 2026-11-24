"""OpenAPI 比较归一（K1～K4）：WP2 全等比较器两侧同做的差异剥除（WP1-b1 S4b）。

输入:  单个 operation 对象或 components 对象（反射面、声明清单任一侧）
输出:  normalize_operation（K1／K2／K4）、normalize_components（K3＋K1 尾段）、
       referenced_schema_names（文档片段内 $ref 所指的组件名）
"""

# ══════════════════════════════════════════════════════════════════
# 规格说明（WP1-b1 S4b，2026-11-24；api-contract §3「与路由反射的已知
# 差异集」；implementation-plan §5.1 第 4 条；C-14）
#
# 【公开接口】
#   normalize_operation(operation) -> dict             K1／K2／K4（operation 级）
#   normalize_components(components, referenced=None)  K3＋K1 尾段（组件级）
#   referenced_schema_names(node) -> frozenset[str]    文档片段内 $ref 所指组件名
#
# 【行为规格】
#   R1 K1 默认 422：responses["422"] 等于框架默认形状（描述 Validation Error＋
#      schema $ref HTTPValidationError）即删去；随后无引用的 HTTPValidationError／
#      ValidationError 组件删去——referenced＝operation 归一后仍被引用的组件名
#      （referenced_schema_names 取自归一后的 paths），不含这两个组件时才删；
#      referenced=None 表示引用面未知，不删。
#   R2 K2：删 parameters[*].schema 的 default 键（路由函数签名的查询默认值）。
#   R3 K3：组件内递归删值为 null 的 default 键（model_json_schema 直出保留）。
#   R4 K4：删响应 description、参数对象的 title／description、参数 schema 的
#      title／description、requestBody.title（非规范性文字）。
#   R5 只作用于比较：入库文档与运行期文档保持完整形状（K1～K4 不在生成侧
#      剥除）；两侧同做；归一函数返回新字典，不改输入。
#   R6 未覆盖的差异（WP2 实现 L2 前须补规则，或让路由声明同样的形状）：binary
#      的 format binary 对反射面 {type: string}；SSE contentSchema 在反射面可能
#      被提升为 $ref 而非内联（方案 §6.4 末段与风险项 R3）。
#   R7 本件纯标准库：不 import fastapi，不依赖清单与模型。
#
# 【测试要求】core/tests/server_contracts/test_openapi_schema.py（server uv
#   显式执行）。
# 【参照】api-contract §2/§3；implementation-plan §5.1；C-14
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

import copy
from collections.abc import Collection, Iterator, Mapping
from http import HTTPStatus
from typing import Any, Final

__all__ = [
    "normalize_components",
    "normalize_operation",
    "referenced_schema_names",
]

_JSON_MEDIA_TYPE: Final[str] = "application/json"
#: 框架自动注入 422 的响应键
_VALIDATION_KEY: Final[str] = str(HTTPStatus.UNPROCESSABLE_ENTITY.value)
_FRAMEWORK_VALIDATION_COMPONENTS: Final[frozenset[str]] = frozenset(
    {"HTTPValidationError", "ValidationError"}
)
#: 框架默认 422 响应（FastAPI 自动注入形状——K1 识别点）
_FRAMEWORK_VALIDATION_RESPONSE: Final[dict[str, Any]] = {
    "description": "Validation Error",
    "content": {_JSON_MEDIA_TYPE: {"schema": {"$ref": "#/components/schemas/HTTPValidationError"}}},
}


def _schema_refs(node: Any) -> Iterator[str]:
    """深度遍历，产出全部 $ref 字符串值。"""
    if isinstance(node, dict):
        for key, value in node.items():
            if key == "$ref" and isinstance(value, str):
                yield value
            else:
                yield from _schema_refs(value)
    elif isinstance(node, list):
        for item in node:
            yield from _schema_refs(item)


def referenced_schema_names(node: Any) -> frozenset[str]:
    """文档片段内 $ref 所指的组件名（取引用路径末段——组件名不含斜杠）。"""
    return frozenset(ref.rpartition("/")[2] for ref in _schema_refs(node))


def normalize_operation(operation: Mapping[str, Any]) -> dict[str, Any]:
    """K1／K2／K4：返回归一后的新字典（不改输入）。"""
    normalized = copy.deepcopy(dict(operation))
    responses = normalized.get("responses")
    if isinstance(responses, dict):
        if responses.get(_VALIDATION_KEY) == _FRAMEWORK_VALIDATION_RESPONSE:
            del responses[_VALIDATION_KEY]
        for response in responses.values():
            if isinstance(response, dict):
                response.pop("description", None)
    request_body = normalized.get("requestBody")
    if isinstance(request_body, dict):
        request_body.pop("title", None)
    for parameter in normalized.get("parameters", []):
        if not isinstance(parameter, dict):
            continue
        parameter.pop("description", None)
        parameter.pop("title", None)
        schema = parameter.get("schema")
        if isinstance(schema, dict):
            for key in ("default", "title", "description"):
                schema.pop(key, None)
    return normalized


def normalize_components(
    components: Mapping[str, Any], referenced: Collection[str] | None = None
) -> dict[str, Any]:
    """K3＋K1 尾段：返回归一后的新字典（不改输入；referenced 语义见规格 R1）。"""
    normalized = copy.deepcopy(dict(components))
    schemas = normalized.get("schemas")
    if isinstance(schemas, dict):
        for name, definition in schemas.items():
            schemas[name] = _without_null_defaults(definition)
        if referenced is not None and not set(referenced) & _FRAMEWORK_VALIDATION_COMPONENTS:
            for name in _FRAMEWORK_VALIDATION_COMPONENTS:
                schemas.pop(name, None)
    return normalized


def _without_null_defaults(node: Any) -> Any:
    """K3：递归删值为 null 的 default 键（新建容器，不改输入）。"""
    if isinstance(node, dict):
        return {
            key: _without_null_defaults(value)
            for key, value in node.items()
            if not (key == "default" and value is None)
        }
    if isinstance(node, list):
        return [_without_null_defaults(item) for item in node]
    return node
