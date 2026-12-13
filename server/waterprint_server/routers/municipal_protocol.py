"""municipal 协议出口：路由声明元数据、D3 响应协商与统一异常→HTTP 翻译。

输入:  DeclaredOperation（既有声明元数据——媒体/参数/错误描述/示例经
       openapi_schema 同一渲染原语生成，openapi_extra 单报参数不双报）；
       Accept 头原文；服务端异常族（MunicipalHttpError/L0 canonical/L0 带码
       拒绝/Pydantic 请求校验/存储与事务域异常）
输出:  route_metadata（FastAPI 路由声明 kwargs——反射面与入库契约全等的
       单一来源）；edit_representation（D3 文本协商机制，#7/12/16 才消费）；
       install_error_handlers（ErrorEnvelope 信封翻译——canonical 422 与
       framing 400 区分；401/403/404/409/422/500/503 按各操作已声明子集）
"""

# ══════════════════════════════════════════════════════════════════
# 规格说明（WP2-B3 设计 §4.1 末段/§5——镜像测试 L 通道 parity 与 W2 实发）
# 【元数据】responses/parameters 由 openapi_schema 的同一渲染函数产出（错误
#   描述逐 L0 ERROR_HTTP_STATUS 反查、503 Retry-After 头、成功头 Replayed），
#   错误条目附 model=ErrorEnvelope 使反射组件闭包含 ErrorEnvelope——探针
#   实测与入库操作逐字段全等（原始字段先行，归一只在比较器）。
# 【协商】edit_representation：仅 Accept: text/plain 明确优先（q 权重更高，
#   q=0 排除）时返回 "text"；没有明确优先/通配/同优先/缺省用 "json"——
#   Accept 按原顺序/引号/q 权重合并，不用 dict(headers) 逐值 split。
# 【翻译】canonical 错误按 L0 码映射（malformed_request=400，canonical_*=
#   422）；Pydantic 错误只投影 loc/type 安全字段，不回显 input/原请求；
#   不设 StarletteHTTPException 处理器——未挂路由的 404/405 保持框架默认
#   detail 形态（D−I 不全局改判；鉴权 401 在 wire 包装层先于依赖解析）。
#   W4 起含事件域拒绝映射（CursorExpired→409 details 恰三键＋retryable
#   false／CursorInvalid→422 静态文案不回显值／ProjectInvisible→404——
#   设计 §5.1；域异常真源=municipal_subscription_slot 单源）。
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

import sqlite3
import uuid
from http import HTTPStatus
from typing import Final, cast

from fastapi import FastAPI, Request, Response
from fastapi.exceptions import RequestValidationError
from waterprint.contracts.canonical_json import (
    CanonicalizationError,
    canonicalize_json,
)
from waterprint.contracts.error_catalog import ERROR_HTTP_STATUS, ErrorCode, ErrorEnvelope
from waterprint.contracts.idempotency_conditional_save import ConditionalSaveRejected
from waterprint.contracts.schema_common import JsonValue

from waterprint_server.services import openapi_schema as _render
from waterprint_server.services.municipal_runtime import (
    StorageUnavailable,
    StoreIntegrityError,
)
from waterprint_server.services.municipal_subscription_slot import (
    CursorExpired,
    CursorInvalid,
    ProjectInvisible,
    StreamSlotsUnavailable,
)
from waterprint_server.services.openapi_catalog_common import DeclaredOperation

__all__ = [
    "MunicipalHttpError",
    "edit_representation",
    "install_error_handlers",
    "new_request_id",
    "reject",
    "route_metadata",
]

_ERROR_MODEL_KEY: Final[str] = "model"  # FastAPI responses 条目的组件生成键（反射后剥除）


class MunicipalHttpError(Exception):
    """municipal 已裁定 HTTP 拒绝（携带 ErrorEnvelope——routers 内部胶水面）。"""

    def __init__(self, status: HTTPStatus, envelope: ErrorEnvelope) -> None:
        super().__init__(f"[{status.value}] {envelope.code}")
        self.status = status
        self.envelope = envelope


def new_request_id() -> str:
    """服务端请求追踪标识（uuid4 hex；不消费客户端追踪头）。"""
    return uuid.uuid4().hex


def envelope(
    code: ErrorCode, message: str, request_id: str, *, details: dict[str, JsonValue] | None = None
) -> ErrorEnvelope:
    """统一错误信封（判定类拒绝 retryable=False——§4.1/§5.2 口径）。"""
    return ErrorEnvelope(
        code=code, message=message, details=details or {}, request_id=request_id, retryable=False
    )


def reject(
    status: HTTPStatus,
    code: ErrorCode,
    message: str,
    request_id: str,
    *,
    details: dict[str, JsonValue] | None = None,
) -> MunicipalHttpError:
    """构造已裁定拒绝（raise reject(...) 用法）。"""
    return MunicipalHttpError(status, envelope(code, message, request_id, details=details))


def route_metadata(op: DeclaredOperation) -> dict[str, object]:
    """声明元数据→FastAPI 路由 kwargs（responses＋openapi_extra.parameters）。

    与入库操作同一渲染原语（openapi_schema 私有渲染函数——W3 起含
    error_examples 示例并置：发布 409 firstPublishRace 与入库逐字段全等）；
    错误条目附 model=ErrorEnvelope（反射组件闭包含信封；合并后原始字段仍
    逐字节全等——W2 探针实录）。parameters 单报：path/query/header 全量由
    本函数产出，端点签名不再声明同名参数（不双报）。
    """
    responses = _render._responses(op)  # noqa: SLF001  # 同包渲染原语单源（示例不抵扣 $ref）
    for status, entry in responses.items():
        if int(status) != op.success_status.value:
            entry[_ERROR_MODEL_KEY] = ErrorEnvelope
    parameters = [
        *_render._path_parameters(op.path),  # noqa: SLF001
        *_render._parameters(op.query_params, "query"),  # noqa: SLF001
        *_render._parameters(op.header_params, "header"),  # noqa: SLF001
    ]
    return {"responses": responses, "parameters": parameters}


def edit_representation(accept_value: str | None) -> str:
    """D3 响应协商机制（#7/12/16 才消费）：text/plain 明确优先→"text"。"""
    text_best = 0.0
    json_best = 0.0
    for entry in (accept_value or "").split(","):
        pieces = entry.split(";")
        media = pieces[0].strip().lower()
        weight = 1.0
        for parameter in pieces[1:]:
            name, separator, raw = parameter.partition("=")
            if name.strip().lower() == "q" and separator:
                try:
                    weight = float(raw.strip())
                except ValueError:
                    weight = 0.0
        if weight <= 0.0:
            continue
        if media == "text/plain":
            text_best = max(text_best, weight)
        elif (
            media in ("application/json", "*/*", "application/*")
            or media.partition("/")[2].endswith("+json")
        ):
            json_best = max(json_best, weight)
    return "text" if text_best > json_best else "json"


def install_error_handlers(app: FastAPI) -> None:
    """统一异常→ErrorEnvelope HTTP 翻译（canonical 422 与 framing 400 区分）。"""

    def _wire(status: HTTPStatus, cause: ErrorEnvelope) -> Response:
        return Response(
            content=canonicalize_json(cause.model_dump(mode="json")),
            status_code=status.value,
            media_type="application/json",
        )

    @app.exception_handler(MunicipalHttpError)
    async def _municipal_error(request: Request, exc: MunicipalHttpError) -> Response:
        _ = request
        return _wire(exc.status, exc.envelope)

    @app.exception_handler(CanonicalizationError)
    async def _canonical_error(request: Request, exc: CanonicalizationError) -> Response:
        _ = request
        status = ERROR_HTTP_STATUS[ErrorCode(exc.code)]
        return _wire(
            status,
            envelope(ErrorCode(exc.code), exc.message, new_request_id()),
        )

    @app.exception_handler(ConditionalSaveRejected)
    async def _save_rejected(request: Request, exc: ConditionalSaveRejected) -> Response:
        _ = request
        return _wire(
            ERROR_HTTP_STATUS[exc.code], envelope(exc.code, exc.message, new_request_id())
        )

    @app.exception_handler(RequestValidationError)
    async def _validation_error(request: Request, exc: RequestValidationError) -> Response:
        _ = request
        projection: list[dict[str, JsonValue]] = [
            {"loc": [str(item) for item in error["loc"]], "type": str(error["type"])}
            for error in exc.errors()
        ]
        payload: dict[str, JsonValue] = {"errors": cast(JsonValue, projection)}
        return _wire(
            HTTPStatus.UNPROCESSABLE_ENTITY,
            envelope(
                ErrorCode.VALIDATION_FAILED,
                "请求输入未通过声明校验",
                new_request_id(),
                details=payload,
            ),
        )

    @app.exception_handler(StorageUnavailable)
    async def _storage_unavailable(request: Request, exc: StorageUnavailable) -> Response:
        _ = request
        return _wire(
            HTTPStatus.SERVICE_UNAVAILABLE,
            envelope(ErrorCode.STORAGE_UNAVAILABLE, str(exc), new_request_id()),
        )

    @app.exception_handler(StoreIntegrityError)
    async def _integrity_error(request: Request, exc: StoreIntegrityError) -> Response:
        _ = request
        return _wire(
            HTTPStatus.INTERNAL_SERVER_ERROR,
            envelope(ErrorCode.INTERNAL_ERROR, str(exc), new_request_id()),
        )

    @app.exception_handler(CursorExpired)
    async def _event_cursor_expired(request: Request, exc: CursorExpired) -> Response:
        """事件游标过期（409——details 恰三键、retryable=false；§5.2.3）。"""
        _ = request
        return _wire(
            ERROR_HTTP_STATUS[ErrorCode.EVENT_CURSOR_EXPIRED],
            envelope(
                ErrorCode.EVENT_CURSOR_EXPIRED,
                "事件游标早于最早保留事件（须重新同步业务快照后按位点续）",
                new_request_id(),
                details={
                    "oldest_available_seq": exc.oldest_available_seq,
                    "watermark": exc.watermark,
                    "resync_required": True,
                },
            ),
        )

    @app.exception_handler(CursorInvalid)
    async def _event_cursor_invalid(request: Request, exc: CursorInvalid) -> Response:
        """事件游标非法/越界（422——静态安全文案，不回显游标值）。"""
        _ = request, exc
        return _wire(
            ERROR_HTTP_STATUS[ErrorCode.EVENT_CURSOR_INVALID],
            envelope(
                ErrorCode.EVENT_CURSOR_INVALID,
                "事件游标非法（越界或越本次读取水位）",
                new_request_id(),
            ),
        )

    @app.exception_handler(ProjectInvisible)
    async def _event_project_invisible(request: Request, exc: ProjectInvisible) -> Response:
        """项目不可见（404——未知与不可见同面，不泄露存在性与边界）。"""
        _ = request, exc
        return _wire(
            ERROR_HTTP_STATUS[ErrorCode.RESOURCE_NOT_FOUND],
            envelope(
                ErrorCode.RESOURCE_NOT_FOUND,
                "资源不存在或不可见",
                new_request_id(),
                details={"field": "project_id"},
            ),
        )

    @app.exception_handler(StreamSlotsUnavailable)
    async def _stream_slots_unavailable(
        request: Request, exc: StreamSlotsUnavailable
    ) -> Response:
        """流读取名额不可用（503 storage_unavailable——200 前拒绝；§5.2.3）。"""
        _ = request, exc
        return _wire(
            HTTPStatus.SERVICE_UNAVAILABLE,
            envelope(
                ErrorCode.STORAGE_UNAVAILABLE,
                "流读取名额不可用（暂时存储资源限制）",
                new_request_id(),
            ),
        )

    @app.exception_handler(sqlite3.Error)
    async def _transaction_failed(request: Request, exc: sqlite3.Error) -> Response:
        _ = request
        return _wire(
            HTTPStatus.INTERNAL_SERVER_ERROR,
            envelope(ErrorCode.TRANSACTION_FAILED, "事务失败（未预期存储错误）", new_request_id()),
        )

    @app.exception_handler(Exception)
    async def _internal_error(request: Request, exc: Exception) -> Response:
        _ = request, exc
        return _wire(
            HTTPStatus.INTERNAL_SERVER_ERROR,
            envelope(ErrorCode.INTERNAL_ERROR, "内部错误（脱敏）", new_request_id()),
        )
