"""municipal 版本域处理器：#6/7/8 真处理器（W3 范围；#11–13/15–16 归 W4）。

输入:  request.state.wire（原始输入/L0 指纹/幂等作用域）、request.state.principal、
       app.state.municipal_runtime（连接/回执/授权/CAS/data_dir）、app.state
       缓存的注册端口（首用装载——data_dir/municipal/manifest.json 显式路径）
输出:  version_router（静态真实 APIRouter——三操作，反射面与入库契约全等）；
       #6 发布 200 DesignRevisionDetail＋必有 ETag（重放原样回＋Replayed）；
       #7 两表示（JSON 无编辑 ETag／text/plain 明确首选＝identity ID＋强 tag
       原样送 #6）；#8 授权后 CAS 核验读取（无编辑 ETag）；错误按声明子集
"""

# ══════════════════════════════════════════════════════════════════
# 规格说明（WP2-B3 设计 §5 表 #6/7/8——镜像测试 test_versions.py 实发）
# 【判定次序】鉴权（wire）→版本→父→项目→权（每事务重查；拒绝不打开不泄露
#   字节）→#6 走 publish_version 全序；#7/#8 同一读快照取版本行+水位。
# 【两表示】明确首选 text/plain（媒体权重 q=0 排除；无明确优先/通配/同权/
#   缺省用 JSON——edit_representation）；text 体=ASCII UUIDv4 identity
#   （无引号/换行/BOM、identity 不压缩）＋该版持久化强 tag（原样送 #6）；
#   JSON 水位随事件前进（不挂永久版 tag、无编辑 ETag）；历史 text 字节/tag
#   不变。两表示 Cache-Control: private, no-store, no-transform；Vary 大小
#   写不敏感并 Accept+Origin（不覆盖原值）；Accept 多行按原序合并。
# 【端口】MunicipalRegistryPort 首用构造并缓存 app.state（数据包只读快照）；
#   RegistryError（manifest/登记文件摘要不符等）→目录态信封拒绝（发布前置
#   条件 fail closed）。If-Match 原值取自 ASGI 原始行（wire 已验单值）。
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

from collections.abc import Callable
from http import HTTPStatus
from typing import Final

from fastapi import APIRouter, Depends, Request, Response
from waterprint.contracts.canonical_json import canonicalize_json, parse_json_strict
from waterprint.contracts.error_catalog import ERROR_HTTP_STATUS, ErrorCode
from waterprint.contracts.schema_common import DesignRevisionRef, JsonValue

from waterprint_server.routers.municipal_protocol import (
    MunicipalHttpError,
    edit_representation,
    reject,
    route_metadata,
)
from waterprint_server.routers.municipal_wire import MunicipalRoute, WireInputs, municipal_bearer
from waterprint_server.services.municipal_access import ProjectAccess
from waterprint_server.services.municipal_events import committed_watermark
from waterprint_server.services.municipal_publish import (
    _PublishCommand,
    _PublishContext,
    publish_version,
)
from waterprint_server.services.municipal_receipts import ReceiptRepository
from waterprint_server.services.municipal_registry_port import (  # type: ignore[attr-defined]  # 孔位再导出面（__all__ 冻结为登记值）
    MunicipalRegistryPort,
    RegistryError,
)
from waterprint_server.services.municipal_runtime import MunicipalRuntime
from waterprint_server.services.municipal_uow import StoreConnections, UnitOfWork
from waterprint_server.services.municipal_versions import VersionRepository, _VersionRow
from waterprint_server.services.openapi_catalog_common import V2_PATH_PREFIX, DeclaredOperation
from waterprint_server.services.openapi_catalog_revisions import DESIGN_REVISION_OPERATIONS
from waterprint_server.services.openapi_models import DesignRevisionDetail
from waterprint_server.services.openapi_models_requests import DesignRevisionCreateRequest

__all__ = ["version_router"]

_KIND_DESIGN: Final[str] = "ProcessDesign"
_REPLAYED_HEADER: Final[str] = "Idempotency-Replayed"
_CACHE_CONTROL: Final[str] = "private, no-store, no-transform"
_VARY_BASE: Final[tuple[str, ...]] = ("Accept", "Origin")
_TEXT_MEDIA: Final[str] = "text/plain"
_JSON_MEDIA: Final[str] = "application/json"
_MANIFEST_SUBPATH: Final[tuple[str, ...]] = ("municipal", "manifest.json")

_DECLARED: Final[tuple[DeclaredOperation, ...]] = DESIGN_REVISION_OPERATIONS
_OPS: Final[dict[str, DeclaredOperation]] = {op.operation_id: op for op in _DECLARED}

version_router = APIRouter()


class _Components:
    """运行时组件装配束（lifespan 已开的 fail-closed 断言窄化面）。"""

    def __init__(self, runtime: MunicipalRuntime) -> None:
        assert runtime.connections is not None and runtime.receipts is not None
        assert runtime.access is not None and runtime.root_id is not None
        assert runtime.blobs is not None
        self.connections: StoreConnections = runtime.connections
        self.receipts: ReceiptRepository = runtime.receipts
        self.access: ProjectAccess = runtime.access
        self.blobs = runtime.blobs
        self.runtime = runtime


def _components(runtime: MunicipalRuntime) -> _Components:
    """断言窄化（未开根即 500 内部错误面——不静默）。"""
    return _Components(runtime)


def _route(op: DeclaredOperation, endpoint: Callable[..., object]) -> MunicipalRoute:
    """按声明元数据构造包装路由（参数单报；反射与入库契约全等——W2 同源）。"""
    _ = V2_PATH_PREFIX
    metadata = route_metadata(op)
    return MunicipalRoute(
        op.path,
        endpoint,
        methods=[op.method],
        operation_id=op.operation_id,
        summary=op.summary,
        tags=[op.tag],
        response_model=op.response_model,
        dependencies=[Depends(municipal_bearer)],
        responses=metadata["responses"],
        openapi_extra={"parameters": metadata["parameters"]},
        declared=op,
    )


def _port(request: Request, runtime: MunicipalRuntime) -> MunicipalRegistryPort:
    """注册端口首用构造并缓存（数据包只读快照；RegistryError 上抛翻译）。"""
    cached = getattr(request.app.state, "municipal_registry_port", None)
    if isinstance(cached, MunicipalRegistryPort):
        return cached
    port = MunicipalRegistryPort(runtime.data_dir.joinpath(*_MANIFEST_SUBPATH))
    request.app.state.municipal_registry_port = port
    return port


def _registry_reject(error: RegistryError, wire: WireInputs) -> MunicipalHttpError:
    """RegistryError→目录态信封拒绝（L0 单源状态映射；details.field=pointer）。"""
    details: dict[str, JsonValue] = {"field": error.path} if error.path else {}
    return reject(
        ERROR_HTTP_STATUS[error.code], error.code, error.message, wire.request_id,
        details=details,
    )


def _if_match(request: Request) -> str | None:
    """If-Match 原始行值（wire 已验单值；缺头=None——L0 判定输入原样）。"""
    raw_headers: list[tuple[bytes, bytes]] = request.scope.get("headers") or []
    for name, value in raw_headers:
        if name.decode("latin-1").lower() == "if-match":
            return value.decode("latin-1")
    return None


def _authorized_row(
    versions: VersionRepository, access: ProjectAccess, tx: UnitOfWork, wire: WireInputs,
) -> _VersionRow:
    """授权链：版本→父→项目→权（设计族；拒绝不出字节——404 不泄露存在性）。"""
    revision_id = wire.path_params["revision_id"]
    row = versions.version_row(tx, revision_id)
    if row is None or row.kind != _KIND_DESIGN:
        raise reject(
            HTTPStatus.NOT_FOUND, ErrorCode.RESOURCE_NOT_FOUND,
            "资源不存在或不可见", wire.request_id, details={"field": "revision_id"},
        )
    level = access.level(tx, wire.principal.actor_id, row.project_id)
    if level == "invisible":
        raise reject(
            HTTPStatus.NOT_FOUND, ErrorCode.RESOURCE_NOT_FOUND,
            "资源不存在或不可见", wire.request_id, details={"field": "revision_id"},
        )
    return row


def _vary_header(existing: str | None) -> str:
    """Vary 合并（大小写不敏感并集；不覆盖原值——§5 两表示头契约）。"""
    tokens = [item.strip() for item in (existing or "").split(",") if item.strip()]
    lowered = {token.lower() for token in tokens}
    for required in _VARY_BASE:
        if required.lower() not in lowered:
            tokens.append(required)
    return ", ".join(tokens)


def _representation_headers(request_headers: object) -> dict[str, str]:
    """两表示公共头（Cache-Control＋Vary 并 Accept/Origin；不覆盖原 Vary）。"""
    existing = None
    getter = getattr(request_headers, "get", None)
    if callable(getter):
        existing = getter("vary")
    return {"Cache-Control": _CACHE_CONTROL, "Vary": _vary_header(existing)}


# ── 处理器（#6/7/8）──────────────────────────────────────────────────


async def publish_design_revision(
    request: Request, payload: DesignRevisionCreateRequest
) -> Response:
    # #6 发布（DTO 无版本 ID/摘要；必有 ETag；发布全序归 municipal_publish）。
    wire: WireInputs = request.state.wire
    parts = _components(request.app.state.municipal_runtime)
    try:
        port = _port(request, parts.runtime)
    except RegistryError as error:
        raise _registry_reject(error, wire) from error
    assert wire.scope is not None and wire.fingerprint is not None  # 键命令 wire 已构造
    command = _PublishCommand(
        principal_id=wire.principal.actor_id, design_id=wire.path_params["design_id"],
        payload=payload, if_match=_if_match(request), scope=wire.scope,
        fingerprint=wire.fingerprint, request_id=wire.request_id,
    )
    assert parts.runtime.root_id is not None  # lifespan 已开（fail-closed 面）
    context = _PublishContext(
        connections=parts.connections, receipts=parts.receipts, access=parts.access,
        blobs=parts.blobs, root_id=parts.runtime.root_id, port=port,
    )
    outcome = publish_version(context, command)
    headers = dict(outcome.headers)
    if outcome.replayed:
        headers[_REPLAYED_HEADER] = "true"
    return Response(
        content=outcome.body, status_code=outcome.status.value,
        media_type=_JSON_MEDIA, headers=headers,
    )


async def get_design_revision(request: Request) -> Response:
    # #7 两表示（JSON=Detail 无编辑 ETag；text 明确首选＝identity ID＋强 tag）。
    wire: WireInputs = request.state.wire
    parts = _components(request.app.state.municipal_runtime)
    versions = VersionRepository()
    accept = ",".join(request.headers.getlist("accept"))  # 多行 Accept 按原序合并
    representation = edit_representation(accept)
    with parts.connections.read_uow() as tx:
        row = _authorized_row(versions, parts.access, tx, wire)
        watermark = committed_watermark(tx)  # 内外同一读快照
        headers = _representation_headers(request.headers)
        if representation == "text":
            return Response(
                content=wire.path_params["revision_id"].encode("ascii"),
                media_type=_TEXT_MEDIA, headers={**headers, "ETag": row.token},
            )
        detail = DesignRevisionDetail(
            snapshot_seq=watermark,
            design_revision=DesignRevisionRef(
                design_revision_id=row.version_id, design_id=row.aggregate_id,
                revision=row.revision, process_hash=row.domain_hash,
            ),
        )
        return Response(
            content=canonicalize_json(detail.model_dump(mode="json")),
            media_type=_JSON_MEDIA, headers=headers,
        )


async def get_design_content(request: Request) -> Response:
    # #8 授权后打开验 CAS（DesignRevisionContent{snapshot_seq,content}；无编辑 ETag）。
    wire: WireInputs = request.state.wire
    parts = _components(request.app.state.municipal_runtime)
    versions = VersionRepository()
    with parts.connections.read_uow() as tx:
        row = _authorized_row(versions, parts.access, tx, wire)
        watermark = committed_watermark(tx)
        cas_bytes = versions.committed_bytes(tx, parts.blobs, row)
    payload = {"snapshot_seq": watermark, "content": parse_json_strict(cas_bytes)}
    return Response(content=canonicalize_json(payload), media_type=_JSON_MEDIA)


for _operation_id, _bound_endpoint in (
    ("publishDesignRevision", publish_design_revision),
    ("getDesignRevision", get_design_revision),
    ("getDesignRevisionContent", get_design_content),
):
    version_router.routes.append(_route(_OPS[_operation_id], _bound_endpoint))
