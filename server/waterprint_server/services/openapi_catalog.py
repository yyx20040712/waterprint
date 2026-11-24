"""声明清单装配：事件与握手域、全清单装配与自检（WP1-b1 S4b）。

输入:  四个清单域件（projects／revisions／runs／ai）；openapi_catalog_common；
       L0 EventEnvelopePage（#28 响应）；openapi_models（ApiMeta）
输出:  EVENT_OPERATIONS、META_OPERATIONS、DECLARED_OPERATIONS、validate_catalog
"""

# ══════════════════════════════════════════════════════════════════
# 规格说明（WP1-b1 S4b，2026-11-24；api-contract §4.2/§5；AC-4/AC-6/AC-7；C-14）
#
# 【公开接口】
#   EVENT_OPERATIONS（2 条）：#27 项目事件流（SSE 双通道）、#28 持久事件拉取。
#   META_OPERATIONS（1 条）：#36 API/data 版本握手。
#   DECLARED_OPERATIONS（37 条）：按 #1～#36 顺序装配四个域件与上述两域。
#   validate_catalog(operations) -> None：清单自检，违反即抛 OpenapiContractError。
#
# 【行为规格】
#   R1 事件流（events §4.1；C-14 Q7）：#27 查询 after_seq（不设默认值）＋请求头
#      Last-Event-ID（可选，≥0），成功响应 SSE；两通道同带 409（游标过期）。
#   R2 握手（api-contract §5）：#36 默认受保护；无输入面，故不声明 422。
#   R3 validate_catalog（方案 §5）：条数＝37、路径条数＝32（白名单常量——独立
#      期望，不由清单派生）；operationId 唯一；(method, path) 唯一；路径以
#      /api/v2/ 起头且不含 latest；tag 属于 V2_TAGS；summary 非空；wave 与
#      authority 非空；implemented 全为 False；同一模型不同时充当请求根与
#      响应根（避免 FastAPI -Input/-Output 分裂）。消息列出全部违反项。
#   R4 本件是数据声明，不是路由表：不挂路由、不 import fastapi；文档生成在
#      openapi_schema。
#
# 【测试要求】core/tests/server_contracts/test_openapi_catalog.py（server uv
#   显式执行）。
# 【参照】api-contract §4.2 #27/#28/#36；events §4.1；C-14
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

from collections import Counter
from collections.abc import Sequence
from http import HTTPStatus
from typing import Final

from waterprint.contracts.event_envelope import EventEnvelopePage

from waterprint_server.services.openapi_catalog_ai import (
    AI_APPROVAL_OPERATIONS,
    AI_RUN_LINK_OPERATIONS,
    AI_SESSION_OPERATIONS,
    AI_TURN_OPERATIONS,
)
from waterprint_server.services.openapi_catalog_common import (
    ERR_CONFLICT_READ,
    ERR_META,
    EXPECTED_DECLARED_OPERATIONS,
    EXPECTED_DECLARED_PATHS,
    V2_PATH_PREFIX,
    V2_TAGS,
    AfterSeqParam,
    DeclaredOperation,
    HeaderParamSpec,
    LimitParam,
    OpenapiContractError,
    ResponseKind,
    SecurityMode,
)
from waterprint_server.services.openapi_catalog_projects import (
    CASE_OPERATIONS,
    PROCESS_DESIGN_OPERATIONS,
    PROJECT_OPERATIONS,
    SITE_LAYOUT_OPERATIONS,
)
from waterprint_server.services.openapi_catalog_revisions import (
    CASE_VERSION_OPERATIONS,
    DESIGN_REVISION_OPERATIONS,
    SITE_LAYOUT_REVISION_OPERATIONS,
)
from waterprint_server.services.openapi_catalog_runs import ARTIFACT_OPERATIONS, RUN_OPERATIONS
from waterprint_server.services.openapi_models import ApiMeta

__all__ = [
    "DECLARED_OPERATIONS",
    "EVENT_OPERATIONS",
    "META_OPERATIONS",
    "validate_catalog",
]

_AUTHORITY: Final[str] = "api-contract §4.2 #{number}（AC-4；U-2 2026-11-23）"
_P: Final[str] = V2_PATH_PREFIX
_SSE: Final[ResponseKind] = ResponseKind.SSE
_DUAL_CHANNEL: Final[SecurityMode] = SecurityMode.BEARER_OR_SSE_TOKEN_QUERY

#: 请求头 Last-Event-ID（标准 SSE 重连游标；events §4.1）
_LAST_EVENT_ID: Final[HeaderParamSpec] = HeaderParamSpec(
    "Last-Event-ID", {"type": "integer", "minimum": 0}, description="标准 SSE 重连游标"
)

EVENT_OPERATIONS: Final[tuple[DeclaredOperation, ...]] = (
    DeclaredOperation(
        number="27",
        method="GET",
        path=f"{_P}projects/{{project_id}}/events",
        operation_id="getEventStream",
        summary=(
            "项目事件流（含 AI 域事件；SSE，text/event-stream；"
            "after_seq/Last-Event-ID 重连补发）"
        ),
        tag="v2-events",
        wave="WP2",
        authority=_AUTHORITY.format(number="27"),
        implemented=False,
        success_status=HTTPStatus.OK,
        response_kind=_SSE,
        response_model=None,
        error_statuses=ERR_CONFLICT_READ,
        security=_DUAL_CHANNEL,
        query_params=(AfterSeqParam,),
        header_params=(_LAST_EVENT_ID,),
    ),
    DeclaredOperation(
        number="28",
        method="GET",
        path=f"{_P}projects/{{project_id}}/event-log",
        operation_id="pullEventLog",
        summary="持久事件拉取回放",
        tag="v2-events",
        wave="WP2（序号作用域归 events-errors-idempotency.md）",
        authority=_AUTHORITY.format(number="28"),
        implemented=False,
        success_status=HTTPStatus.OK,
        response_kind=ResponseKind.JSON,
        response_model=EventEnvelopePage,
        error_statuses=ERR_CONFLICT_READ,
        security=SecurityMode.BEARER,
        query_params=(AfterSeqParam, LimitParam),
    ),
)

META_OPERATIONS: Final[tuple[DeclaredOperation, ...]] = (
    DeclaredOperation(
        number="36",
        method="GET",
        path=f"{_P}meta",
        operation_id="getApiMeta",
        summary="API/data 版本握手",
        tag="v2-meta",
        wave="WP2",
        authority=_AUTHORITY.format(number="36"),
        implemented=False,
        success_status=HTTPStatus.OK,
        response_kind=ResponseKind.JSON,
        response_model=ApiMeta,
        error_statuses=ERR_META,
        security=SecurityMode.BEARER,
    ),
)

#: 全清单（api-contract §4.2 的 37 个操作，按编号顺序；#30 两 GET 相邻）
DECLARED_OPERATIONS: Final[tuple[DeclaredOperation, ...]] = (
    *PROJECT_OPERATIONS,
    *PROCESS_DESIGN_OPERATIONS,
    *DESIGN_REVISION_OPERATIONS,
    *CASE_OPERATIONS,
    *CASE_VERSION_OPERATIONS,
    *SITE_LAYOUT_OPERATIONS,
    *SITE_LAYOUT_REVISION_OPERATIONS,
    *RUN_OPERATIONS,
    *ARTIFACT_OPERATIONS,
    *EVENT_OPERATIONS,
    *AI_SESSION_OPERATIONS,
    *AI_TURN_OPERATIONS,
    *AI_APPROVAL_OPERATIONS,
    *AI_RUN_LINK_OPERATIONS,
    *META_OPERATIONS,
)


def _scale_problems(operations: Sequence[DeclaredOperation]) -> list[str]:
    problems = []
    if len(operations) != EXPECTED_DECLARED_OPERATIONS:
        problems.append(f"条数 {len(operations)} != {EXPECTED_DECLARED_OPERATIONS}")
    if len({operation.path for operation in operations}) != EXPECTED_DECLARED_PATHS:
        problems.append(f"路径条数 != {EXPECTED_DECLARED_PATHS}")
    return problems


def _uniqueness_problems(operations: Sequence[DeclaredOperation]) -> list[str]:
    identifiers = Counter(operation.operation_id for operation in operations)
    endpoints = Counter((operation.method, operation.path) for operation in operations)
    problems = [
        f"operationId 重复：{name}" for name, count in sorted(identifiers.items()) if count > 1
    ]
    return problems + [
        f"端点重复：{method} {path}" for (method, path), count in sorted(endpoints.items())
        if count > 1
    ]


def _entry_problems(operation: DeclaredOperation) -> list[str]:
    problems = []
    if not operation.path.startswith(V2_PATH_PREFIX):
        problems.append(f"{operation.operation_id}：路径越出 {V2_PATH_PREFIX}——{operation.path}")
    if "latest" in operation.path:
        problems.append(f"{operation.operation_id}：路径含 latest——{operation.path}")
    if operation.tag not in V2_TAGS:
        problems.append(f"{operation.operation_id}：非法 tag——{operation.tag}")
    if not operation.summary:
        problems.append(f"{operation.operation_id}：summary 为空")
    if not operation.wave or not operation.authority:
        problems.append(f"{operation.operation_id}：wave 与 authority 须非空")
    if operation.implemented:
        problems.append(f"{operation.operation_id}：本波 implemented 须为 False")
    return problems


def _root_clash_problems(operations: Sequence[DeclaredOperation]) -> list[str]:
    request_roots = {op.request_model for op in operations if op.request_model is not None}
    response_roots = {op.response_model for op in operations if op.response_model is not None}
    return [
        f"同一模型兼作请求根与响应根：{model.__name__}"
        for model in sorted(request_roots & response_roots, key=lambda item: item.__name__)
    ]


def validate_catalog(operations: Sequence[DeclaredOperation]) -> None:
    """清单自检（规格 R3）：任一违反即抛 OpenapiContractError，消息列出全部违反项。"""
    problems = [*_scale_problems(operations), *_uniqueness_problems(operations)]
    for operation in operations:
        problems.extend(_entry_problems(operation))
    problems.extend(_root_clash_problems(operations))
    if problems:
        raise OpenapiContractError("；".join(problems))
