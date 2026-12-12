"""municipal 项目域处理器：#1–5/9/10/14 真处理器（调用项目/分页服务）。

输入:  request.state.wire（municipal_wire 包装的原始输入/L0 指纹/幂等作用域）、
       request.state.principal、app.state.municipal_runtime（连接/回执/授权）
输出:  project_router（静态真实 APIRouter——八操作，反射面与入库契约全等）；
       七 POST 成功 200＋原回执字节（重放原样回）＋可选 Replayed 头；九 GET
       无回执；错误按各操作已声明子集翻译
"""

# ══════════════════════════════════════════════════════════════════
# 规格说明（WP2-B3 设计 §5 表/§4.2/§5.2——镜像测试 test_storage/test_pagination/
# test_idempotency 实发）
# 【判定次序】鉴权（wire）→ACL 每事务重查（不可见 404/可见无写 403）→已知
#   回执短读快查（名额前）→预留名额（快查后取得、BEGIN IMMEDIATE 成功即释放）→
#   写事务内四元组精查→先 replay/conflict 再其他；成功与回执同一写事务 commit。
# 【回执】四元组 scope（#1 global 显式非 NULL；#4/9/14=路径父 project_id）；
#   stored_result_ref=新建业务 ID；重放原状态/原体/Idempotency-Replayed:true，
#   首次不带该头；异体 409 用 L0 信封（original_request_id/stored_result_ref
#   ——不替换原行）。
# 【分页】固定序 created_at,id；首屏同快照 B=insert_clock；续页 cursor 校验
#  （绑定/常时 MAC/acl_epoch）后 seek；每页 snapshot_seq=该读事务已提交水位；
#  主体权限每页重验（撤权经 acl_epoch 推进拒旧 cursor）。
# 【路由声明】元数据=route_metadata(op)（与入库契约同一渲染原语；参数单报
#   不双报）；bearer=municipal_bearer（httpBearer）。
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from http import HTTPStatus
from typing import Final

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel
from waterprint.contracts.canonical_json import canonicalize_json
from waterprint.contracts.error_catalog import ErrorCode
from waterprint.contracts.idempotency_conditional_save import (
    IdempotencyRecord,
    decide_idempotency,
)

from waterprint_server.routers.municipal_protocol import (
    MunicipalHttpError,
    reject,
    route_metadata,
)
from waterprint_server.routers.municipal_wire import MunicipalRoute, WireInputs, municipal_bearer
from waterprint_server.services.municipal_access import ProjectAccess
from waterprint_server.services.municipal_events import committed_watermark
from waterprint_server.services.municipal_keyset import (
    CursorBinding,
    CursorContext,
    CursorRejected,
    KeysetPager,
)
from waterprint_server.services.municipal_projects import (
    AggregateRow,
    ProjectRepository,
    ProjectRow,
    _utc_now,
    create_aggregate,
)
from waterprint_server.services.municipal_receipts import ReceiptRepository, StoredResponse
from waterprint_server.services.municipal_runtime import MunicipalRuntime
from waterprint_server.services.municipal_uow import StoreConnections, UnitOfWork
from waterprint_server.services.openapi_catalog_common import V2_PATH_PREFIX, DeclaredOperation
from waterprint_server.services.openapi_catalog_projects import (
    CASE_OPERATIONS,
    PROCESS_DESIGN_OPERATIONS,
    PROJECT_OPERATIONS,
    SITE_LAYOUT_OPERATIONS,
)
from waterprint_server.services.openapi_models import (
    CaseDetail,
    CaseSummaryPage,
    ProcessDesignDetail,
    ProcessDesignSummaryPage,
    ProjectDetail,
    ProjectSummaryPage,
    SiteLayoutDetail,
)
from waterprint_server.services.openapi_models_requests import (
    CaseCreateRequest,
    ProcessDesignCreateRequest,
    ProjectCreateRequest,
    SiteLayoutCreateRequest,
)

__all__ = ["project_router"]

_KIND_DESIGN: Final[str] = "ProcessDesign"
_KIND_CASE: Final[str] = "Case"
_KIND_LAYOUT: Final[str] = "SiteLayout"
_GLOBAL_SCOPE: Final[str] = "global"
_SORT_KEY: Final[str] = "created_at,id"
_REPLAYED_HEADER: Final[str] = "Idempotency-Replayed"

_DECLARED: Final[tuple[DeclaredOperation, ...]] = (
    *PROJECT_OPERATIONS, *PROCESS_DESIGN_OPERATIONS, *CASE_OPERATIONS, *SITE_LAYOUT_OPERATIONS,
)
_OPS: Final[dict[str, DeclaredOperation]] = {op.operation_id: op for op in _DECLARED}

project_router = APIRouter()


@dataclass(frozen=True)
class _Components:
    """运行时组件装配束（lifespan 已开的 fail-closed 断言窄化面）。"""

    connections: StoreConnections
    receipts: ReceiptRepository
    access: ProjectAccess
    root_id: str
    state_dir: object


def _components(runtime: MunicipalRuntime) -> _Components:
    """断言窄化（未开根即 500 内部错误面——不静默）。"""
    assert runtime.connections is not None and runtime.receipts is not None
    assert runtime.access is not None and runtime.root_id is not None
    return _Components(runtime.connections, runtime.receipts, runtime.access,
                       runtime.root_id, runtime.state_dir)


def _route(op: DeclaredOperation, endpoint: Callable[..., object]) -> MunicipalRoute:
    """按声明元数据构造包装路由（参数单报；反射与入库契约全等——探针实录）。

    路由自带完整声明路径（/api/v2 前缀在路径内）——工厂 include 不传前缀
    （B2 既有装配面），成品有效路径与入库契约一致。
    """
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


# ── 通用胶水 ─────────────────────────────────────────────────────────


def _gate_write(access: ProjectAccess, tx: UnitOfWork, wire: WireInputs) -> None:
    """写门（#4/9/14；#1 global 无父门）：不可见 404、可见无写权 403。"""
    target = wire.path_params.get("project_id")
    if target is None:
        return
    level = access.level(tx, wire.principal.actor_id, target)
    if level == "invisible":
        raise reject(
            HTTPStatus.NOT_FOUND, ErrorCode.RESOURCE_NOT_FOUND,
            "资源不存在或不可见", wire.request_id, details={"field": "project_id"},
        )
    if level != "write":
        raise reject(
            HTTPStatus.FORBIDDEN, ErrorCode.PERMISSION_DENIED,
            "该项目对该主体只读", wire.request_id, details={"field": "project_id"},
        )


def _gate_visible(access: ProjectAccess, tx: UnitOfWork, wire: WireInputs) -> None:
    """读门（#3/#5/#10 路径父）：不可见统一 404（不泄露存在性）。"""
    target = wire.path_params.get("project_id")
    if target is None:
        return
    if access.level(tx, wire.principal.actor_id, target) == "invisible":
        raise reject(
            HTTPStatus.NOT_FOUND, ErrorCode.RESOURCE_NOT_FOUND,
            "资源不存在或不可见", wire.request_id, details={"field": "project_id"},
        )


def _decide(
    tx: UnitOfWork, receipts: ReceiptRepository, wire: WireInputs, record: IdempotencyRecord
) -> Response:
    """先 replay/conflict（L0；异体 409 不替换原行；重放原样回）。"""
    scope, fingerprint = wire.scope, wire.fingerprint
    assert scope is not None and fingerprint is not None  # 四键命令已由 wire 构造
    decision = decide_idempotency(scope, fingerprint, [record], request_id=wire.request_id)
    if decision.outcome == "conflict":
        assert decision.error is not None  # L0 conflict 必携带信封
        raise MunicipalHttpError(HTTPStatus.CONFLICT, decision.error)
    raw = receipts.raw_response(tx, scope)
    if raw is None:  # pragma: no cover  # 四元组命中行必可读（存储损坏面）
        raise reject(
            HTTPStatus.INTERNAL_SERVER_ERROR, ErrorCode.INTERNAL_ERROR,
            "回执行不可读", wire.request_id,
        )
    return Response(
        content=raw.response_bytes,
        status_code=raw.original_status.value,
        media_type=raw.media_type,
        headers={_REPLAYED_HEADER: "true"},
    )


async def _run_keyed_command(
    request: Request,
    perform: Callable[
        [UnitOfWork, WireInputs],
        tuple[object, str, Callable[[int], BaseModel]],
    ],
) -> Response:
    """七键命令公共流程：短读快查→写事务重查→原子建面+回执→commit 后交网络。"""
    wire: WireInputs = request.state.wire
    parts = _components(request.app.state.municipal_runtime)
    access, receipts = parts.access, parts.receipts
    with parts.connections.read_uow() as tx:
        _gate_write(access, tx, wire)
        record = receipts.find(tx, wire.scope)  # type: ignore[arg-type]
        if record is not None:
            return _decide(tx, receipts, wire, record)
    reserved = parts.connections.reserve_admission()  # 名额：快查后、写许可前（§3.1.4）
    with parts.connections.write_uow(reserved) as tx:
        _gate_write(access, tx, wire)
        record = receipts.find(tx, wire.scope)  # type: ignore[arg-type]
        if record is not None:
            return _decide(tx, receipts, wire, record)
        _row, business_ref, build_model = perform(tx, wire)
        watermark = committed_watermark(tx)
        detail = build_model(watermark)
        body = canonicalize_json(detail.model_dump(mode="json"))
        receipts.write(
            tx,
            wire.scope,  # type: ignore[arg-type]  # wire 已保证四键命令 scope 非空
            StoredResponse(
                request_fingerprint=wire.fingerprint,  # type: ignore[arg-type]
                original_request_id=wire.request_id,
                original_status=HTTPStatus.OK,
                stored_result_ref=business_ref,
                media_type="application/json",
                response_bytes=body,
                response_headers={},
            ),
        )
        tx.commit()  # 提交成功才把结果交网络（§3.1.4）
    return Response(content=body, status_code=HTTPStatus.OK.value, media_type="application/json")


def _pager(parts: _Components, runtime: MunicipalRuntime) -> KeysetPager:
    """游标服务（密钥只在首次签发/校验时触 state 目录——§5.2）。"""
    return KeysetPager(
        state_dir=runtime.state_dir,
        root_id=parts.root_id,
        sealed_bases=runtime.protection_bases,
    )


async def _list_page[R: (ProjectRow, AggregateRow), P](
    request: Request,
    op: DeclaredOperation,
    scope_value: str,
    listing: Callable[[UnitOfWork, int, str | None, str | None, int], tuple[list[R], bool]],
    build_page: Callable[[list[R], int, str | None], P],
) -> P:
    """三列表公共流程：绑定校验→首屏上界/续页 seek→水位→签名游标。"""
    wire: WireInputs = request.state.wire
    runtime: MunicipalRuntime = request.app.state.municipal_runtime
    parts = _components(runtime)
    repo = ProjectRepository()
    pager = _pager(parts, runtime)
    limit = int(wire.query["limit"])
    with parts.connections.read_uow() as tx:
        if scope_value != _GLOBAL_SCOPE:
            _gate_visible(parts.access, tx, wire)  # 路径父不可见→404（每页重查）
        epoch = parts.access.acl_epoch(tx, wire.principal.actor_id)  # 每页重验授权代次
        binding = CursorBinding(
            root_id=parts.root_id,
            actor=wire.principal.actor_id,
            scope=scope_value,
            operation=op.operation_id,
            filters={},
            acl_epoch=epoch,
        )
        cursor_value = str(wire.query.get("cursor") or "")
        after_at: str | None
        after_id: str | None
        if cursor_value:
            try:
                context = pager.resolve(cursor_value, binding)
            except CursorRejected as exc:
                raise reject(
                    HTTPStatus.UNPROCESSABLE_ENTITY, ErrorCode.VALIDATION_FAILED,
                    f"游标不可信或不符当前查询（{exc}）", wire.request_id,
                    details={"field": "cursor"},
                ) from exc
            upper, after_at, after_id = context.upper_ord, context.last_at, context.last_id
        else:
            upper = repo.insert_clock_value(tx)  # 首屏同快照上界 B（§5.2）
            after_at = after_id = None
        rows, has_more = listing(tx, upper, after_at, after_id, limit)
        watermark = committed_watermark(tx)
        next_cursor: str | None = None
        if has_more:
            last = rows[-1]
            last_id = last.member_id  # 行投影共通成员键（§5.2）
            next_cursor = pager.issue(
                CursorContext(
                    root_id=parts.root_id,
                    actor=wire.principal.actor_id,
                    scope=scope_value,
                    operation=op.operation_id,
                    filters={},
                    sort=_SORT_KEY,
                    upper_ord=upper,
                    last_at=last.created_at,
                    last_id=last_id,
                    acl_epoch=epoch,
                )
            )
    return build_page(rows, watermark, next_cursor)


# ── 处理器（#1–5/9/10/14）────────────────────────────────────────────


async def create_project(
    request: Request, payload: ProjectCreateRequest
) -> ProjectDetail | Response:
    # #1 原子建 Project+所有者授权+回执（global 四元组；零版本事件）。
    repo = ProjectRepository()

    def perform(
        tx: UnitOfWork, wire: WireInputs
    ) -> tuple[object, str, Callable[[int], BaseModel]]:
        row = repo.create_project(
            tx, actor_id=wire.principal.actor_id, label_zh=payload.label_zh,
            occurred_at=_utc_now(),
        )
        return row, row.project_id, lambda watermark: repo.project_detail(
            row, tx, watermark
        )

    return await _run_keyed_command(request, perform)


async def list_projects(request: Request) -> ProjectSummaryPage:
    # #2 仅可见项目（每页重验；不可见过滤不泄露）。
    repo = ProjectRepository()
    wire: WireInputs = request.state.wire

    def listing(
        tx: UnitOfWork, upper: int, after_at: str | None, after_id: str | None, limit: int
    ) -> tuple[list[ProjectRow], bool]:
        return repo.visible_project_page(
            tx, actor_id=wire.principal.actor_id,
            upper_ord=upper, after_at=after_at, after_id=after_id, limit=limit,
        )

    def build_page(
        rows: list[ProjectRow], watermark: int, next_cursor: str | None
    ) -> ProjectSummaryPage:
        return repo.project_summary_page(rows, watermark, next_cursor)

    return await _list_page(
        request, _OPS["listProjects"], _GLOBAL_SCOPE, listing, build_page
    )


async def get_project(request: Request) -> ProjectDetail:
    # #3 项目详情+三种子索引+内外水位同一读事务。
    wire: WireInputs = request.state.wire
    parts = _components(request.app.state.municipal_runtime)
    repo = ProjectRepository()
    project_id = wire.path_params["project_id"]
    with parts.connections.read_uow() as tx:
        _gate_visible(parts.access, tx, wire)
        row = repo.project_row(tx, project_id)
        if row is None:
            raise reject(
                HTTPStatus.NOT_FOUND, ErrorCode.RESOURCE_NOT_FOUND,
                "资源不存在或不可见", wire.request_id, details={"field": "project_id"},
            )
        watermark = committed_watermark(tx)
        detail = repo.project_detail(row, tx, watermark)
    return detail


async def create_process_design(
    request: Request, payload: ProcessDesignCreateRequest
) -> ProcessDesignDetail | Response:
    # #4 项目内建稳定设计身份（空版本清单/null 头+回执）。
    repo = ProjectRepository()

    def perform(
        tx: UnitOfWork, wire: WireInputs
    ) -> tuple[object, str, Callable[[int], BaseModel]]:
        row = create_aggregate(
            tx, project_id=wire.path_params["project_id"], kind=_KIND_DESIGN,
            label_zh=payload.label_zh, occurred_at=_utc_now(),
        )
        return row, row.aggregate_id, lambda watermark: repo.process_design_detail(
            row, watermark
        )

    return await _run_keyed_command(request, perform)


async def list_process_designs(request: Request) -> ProcessDesignSummaryPage:
    # #5 项目/类型 keyset（head_revision 数字或 null）。
    repo = ProjectRepository()
    project_id: str = request.state.wire.path_params["project_id"]

    def listing(
        tx: UnitOfWork, upper: int, after_at: str | None, after_id: str | None, limit: int
    ) -> tuple[list[AggregateRow], bool]:
        return repo.aggregate_page(tx, project_id=project_id, kind=_KIND_DESIGN,
                                   upper_ord=upper, after_at=after_at,
                                   after_id=after_id, limit=limit)

    def build_page(
        rows: list[AggregateRow], watermark: int, next_cursor: str | None
    ) -> ProcessDesignSummaryPage:
        return repo.process_design_summary_page(rows, project_id, watermark, next_cursor)

    return await _list_page(
        request, _OPS["listProcessDesigns"], project_id, listing, build_page
    )


async def create_case(request: Request, payload: CaseCreateRequest) -> CaseDetail | Response:
    # #9 同项目可复用的稳定案例身份（初始无版本+回执）。
    repo = ProjectRepository()

    def perform(
        tx: UnitOfWork, wire: WireInputs
    ) -> tuple[object, str, Callable[[int], BaseModel]]:
        row = create_aggregate(
            tx, project_id=wire.path_params["project_id"], kind=_KIND_CASE,
            label_zh=payload.label_zh, occurred_at=_utc_now(),
        )
        return row, row.aggregate_id, lambda watermark: repo.case_detail(row, watermark)

    return await _run_keyed_command(request, perform)


async def list_cases(request: Request) -> CaseSummaryPage:
    # #10 项目/类型 keyset（不能复用 #5 游标——operation 绑定校验）。
    repo = ProjectRepository()
    project_id: str = request.state.wire.path_params["project_id"]

    def listing(
        tx: UnitOfWork, upper: int, after_at: str | None, after_id: str | None, limit: int
    ) -> tuple[list[AggregateRow], bool]:
        return repo.aggregate_page(
            tx, project_id=project_id, kind=_KIND_CASE, upper_ord=upper,
            after_at=after_at, after_id=after_id, limit=limit,
        )

    def build_page(
        rows: list[AggregateRow], watermark: int, next_cursor: str | None
    ) -> CaseSummaryPage:
        return repo.case_summary_page(rows, project_id, watermark, next_cursor)

    return await _list_page(request, _OPS["listCases"], project_id, listing, build_page)


async def create_site_layout(
    request: Request, payload: SiteLayoutCreateRequest
) -> SiteLayoutDetail | Response:
    # #14 建独立父身份（严格 {}；head:null——不建空版本）。
    _ = payload
    repo = ProjectRepository()

    def perform(
        tx: UnitOfWork, wire: WireInputs
    ) -> tuple[object, str, Callable[[int], BaseModel]]:
        row = create_aggregate(
            tx, project_id=wire.path_params["project_id"], kind=_KIND_LAYOUT,
            label_zh="", occurred_at=_utc_now(),
        )

        def build_detail(watermark: int) -> SiteLayoutDetail:
            return repo.site_layout_detail(row, wire.path_params["project_id"], watermark)

        return row, row.aggregate_id, build_detail

    return await _run_keyed_command(request, perform)


for _operation_id, _bound_endpoint in (
    ("createProject", create_project),
    ("listProjects", list_projects),
    ("getProject", get_project),
    ("createProcessDesign", create_process_design),
    ("listProcessDesigns", list_process_designs),
    ("createCase", create_case),
    ("listCases", list_cases),
    ("createSiteLayout", create_site_layout),
):
    project_router.routes.append(_route(_OPS[_operation_id], _bound_endpoint))
