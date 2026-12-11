"""municipal H5 媒体反射常驻对照（municipal B2 W5）：四 ID 入库 200.content 正反样本。

输入:  入库 api-contracts/openapi.json（唯一期望源）、内存 FastAPI 单路由
       声明（设计附录 A 原生形态参数化夹具：SSE＝AsyncIterator[EventEnvelope]
       ＋EventSourceResponse；binary＝显式 application/octet-stream＋
       format: binary 响应声明）、fastapi get_openapi/iter_route_contexts
输出:  断言结果——getEventStream/streamAiTurn 完整媒体对象与入库深度相等
       （data contentSchema=EventEnvelope 引用，可达组件逐项同形且非空），
       AsyncIterator[str] 变体不等；downloadArtifactContent/
       downloadArtifactAuditView 仅显式 octet-stream＋format: binary 相等，
       FileResponse 原生（content 缺席）/普通 Octets（仅 string）/去 format
       变体均不等
"""

# ══════════════════════════════════════════════════════════════════
# 规格：docs/norms/municipal-assembly.md MEDIA 摘录（期望唯一登记处）＋ B2
# 设计 §6.2（本件四 nodeid 红绿判据）、附录 A（路由声明原生形态——参数化
# 夹具蓝本，实施时不读过程目录脚本）。逐 ID 独立对拍（不以一处通过代证另
# 一处）；变异只施加于内存样本与测试内夹具，不依赖运行应用/CI/OCI。
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import pytest
from fastapi import APIRouter, FastAPI
from fastapi.openapi.utils import get_openapi
from fastapi.responses import EventSourceResponse, FileResponse, Response
from fastapi.routing import iter_route_contexts
from waterprint_server.services.openapi_catalog_common import OPENAPI_VERSION

from waterprint.contracts.event_envelope import EventEnvelope

REPO_ROOT = Path(__file__).resolve().parents[3]
_CONTRACT_PATH = REPO_ROOT / "api-contracts" / "openapi.json"
_SSE_MEDIA = "text/event-stream"
_SSE_IDS = ("getEventStream", "streamAiTurn")
_BINARY_IDS = ("downloadArtifactContent", "downloadArtifactAuditView")
_OCTET_STREAM = "application/octet-stream"
# 附录 A 原生显式声明（norms MEDIA：仅此形态与入库相等）。
_EXPLICIT_BINARY_200: dict[str, Any] = {
    "content": {_OCTET_STREAM: {"schema": {"type": "string", "format": "binary"}}}
}
# 去 format 反例（norms MEDIA：逐操作独立去 format 变体均判不等）。
_UNFORMATTED_200: dict[str, Any] = {
    "content": {_OCTET_STREAM: {"schema": {"type": "string"}}}
}
# 手排期望（norms MEDIA）：SSE data 内容模式必为 EventEnvelope 引用。
_EXPECTED_DATA_CONTENT_SCHEMA = {"$ref": "#/components/schemas/EventEnvelope"}


class _Octets(Response):
    """反例载体：普通响应类（media_type 仅为媒体名——无 format 声明面）。"""

    media_type = _OCTET_STREAM


async def _envelope_stream() -> AsyncIterator[EventEnvelope]:
    for value in ():
        yield value


async def _string_stream() -> AsyncIterator[str]:
    yield "different type"


def _binary_body() -> Response:
    return _Octets(b"fixture")


def _stored() -> dict[str, Any]:
    return json.loads(_CONTRACT_PATH.read_text(encoding="utf-8"))


def _stored_operation(operation_id: str) -> tuple[str, dict[str, Any]]:
    """入库契约指针（唯一期望源）：operationId → (path, operation 全对象)。"""
    document = _stored()
    for path, item in document["paths"].items():
        for operation in item.values():
            if isinstance(operation, dict) and operation.get("operationId") == operation_id:
                return path, operation
    raise AssertionError(f"入库契约缺 operationId：{operation_id}")


def _reflected_media(
    operation_id: str,
    path: str,
    endpoint: Any,
    response_class: type[Response],
    responses: dict[str, Any] | None = None,
) -> tuple[dict[str, Any] | None, dict[str, Any]]:
    """附录 A 原生反射形态：单路由内存 app → get_openapi → (200.content, schemas)。"""
    app = FastAPI(openapi_url=None, docs_url=None, redoc_url=None)
    app.openapi_version = OPENAPI_VERSION
    router = APIRouter()
    router.add_api_route(
        path.removeprefix("/api/v2"),
        endpoint,
        methods=["GET"],
        operation_id=operation_id,
        response_class=response_class,
        responses=responses or {},
    )
    app.include_router(router, prefix="/api/v2")
    contexts = list(iter_route_contexts(app.routes))
    assert len(contexts) == 1 and contexts[0].path_format == path
    document = get_openapi(
        title=app.title,
        version=app.version,
        openapi_version=app.openapi_version,
        routes=[contexts[0]],
        separate_input_output_schemas=app.separate_input_output_schemas,
    )
    assert document["paths"] == app.openapi()["paths"]  # 反射面自洽（W4 工厂同语义）
    content = document["paths"][path]["get"]["responses"]["200"].get("content")
    return content, document.get("components", {}).get("schemas", {})


@pytest.mark.parametrize("operation_id", _SSE_IDS)
def test_sse_media(operation_id: str) -> None:
    """SSE 两条各自独立对拍：data contentSchema=EventEnvelope 与入库全等；
    AsyncIterator[str] 变体不等；可达组件逐项同形且非空（不以一处代证另一处）。"""
    path, operation = _stored_operation(operation_id)
    want = operation["responses"]["200"]["content"]
    actual, schemas = _reflected_media(operation_id, path, _envelope_stream, EventSourceResponse)
    other, _ = _reflected_media(operation_id, path, _string_stream, EventSourceResponse)
    item_schema = actual[_SSE_MEDIA]["itemSchema"]
    pointer = item_schema["properties"]["data"]["contentSchema"]
    assert pointer == _EXPECTED_DATA_CONTENT_SCHEMA  # norms MEDIA：data 必为 EventEnvelope 引用
    assert actual == want, (operation_id, actual, want)  # 完整媒体对象深度相等
    assert other != want, (operation_id, other)  # 字符串流反例不等
    stored_schemas = _stored()["components"]["schemas"]
    assert schemas and all(schemas[name] == stored_schemas[name] for name in schemas)


@pytest.mark.parametrize("operation_id", _BINARY_IDS)
def test_binary_media(operation_id: str) -> None:
    """binary 两条各自独立对拍：仅显式 octet-stream＋format: binary 与入库相等；
    FileResponse 原生（content 缺席）与普通 Octets（仅 string）与去 format 变体均不等。"""
    path, operation = _stored_operation(operation_id)
    want = operation["responses"]["200"]["content"]
    native, _ = _reflected_media(operation_id, path, _binary_body, FileResponse)
    generic, _ = _reflected_media(operation_id, path, _binary_body, _Octets)
    unformatted, _ = _reflected_media(
        operation_id, path, _binary_body, FileResponse, {"200": _UNFORMATTED_200}
    )
    explicit, _ = _reflected_media(
        operation_id, path, _binary_body, FileResponse, {"200": _EXPLICIT_BINARY_200}
    )
    assert not native, (operation_id, native)  # 原生 FileResponse 的 content 缺席
    assert generic[_OCTET_STREAM]["schema"] == {"type": "string"}, (operation_id, generic)
    assert unformatted[_OCTET_STREAM]["schema"] == {"type": "string"}  # 去 format 变体
    assert want not in (generic, unformatted)  # 类型/媒体名正确仍不等
    assert explicit == want, (operation_id, explicit, want)  # 精确声明通过
