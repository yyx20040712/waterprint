"""声明清单装配：事件与握手域、设置域、全清单装配与自检（WP1-b1 S4b；WP2-b2——ADR-041）。

输入:  四个清单域件（projects／revisions／runs／ai）；openapi_catalog_common；
       L0 EventEnvelopePage（#28 响应）；openapi_models（ApiMeta、
       RuntimeSettingsDetail）；openapi_models_requests（SettingsWriteRequest）
输出:  EVENT_OPERATIONS、META_OPERATIONS、SETTINGS_OPERATIONS、
       DECLARED_OPERATIONS、validate_catalog
"""

# ══════════════════════════════════════════════════════════════════
# 规格说明（WP1-b1 S4b，2026-11-24；api-contract §4.2/§5；AC-4/AC-6/AC-7；C-14；
# WP2-b2 §1/§2 增设置域与逐错误自检 2026-12-10——ADR-041）
#
# 【公开接口】
#   EVENT_OPERATIONS（2 条）：#27 项目事件流（SSE 双通道）、#28 持久事件拉取。
#   META_OPERATIONS（1 条）：#36 API/data 版本握手。
#   SETTINGS_OPERATIONS（2 条，WP2-b2）：#38 全局设置读、#39 全局设置只写
#      （tag v2-settings；装配序在 META 之后——编号顺序 36 后再 37～39）。
#   DECLARED_OPERATIONS（40 条）：按编号顺序装配四个域件、事件/握手/设置域
#      与 runs 域件的 OPTIONS_OPERATIONS（#37）。
#   validate_catalog(operations) -> None：清单自检，违反即抛 OpenapiContractError。
#
# 【行为规格】
#   R1 事件流（events §4.1；C-14 Q7）：#27 查询 after_seq（不设默认值）＋请求头
#      Last-Event-ID（可选，≥0），成功响应 SSE；两通道同带 409（游标过期）。
#   R2 握手（api-contract §5）：#36 默认受保护；无输入面，故不声明 422。
#   R3 validate_catalog（方案 §5）：条数＝40、路径条数＝34（白名单常量——独立
#      期望，不由清单派生）；operationId 唯一；(method, path) 唯一；路径以
#      /api/v2/ 起头且不含 latest；tag 属于 V2_TAGS；summary 非空；wave 与
#      authority 非空；implemented 全为 False；同一模型不同时充当请求根与
#      响应根（避免 FastAPI -Input/-Output 分裂）；extra_errors 每码经 L0
#      ERROR_HTTP_STATUS 映射相符且不与基础档重复（WP2-b2 §2）。消息列出
#      全部违反项。
#   R4 设置域（WP2-b2 §1）：#38 GET /settings——全局部署/本机设置脱敏状态
#      基础投影（非项目字段），无 body/query/幂等键，403/503 按 §2 并入、
#      不造 422；#39 POST /settings——受保护只写命令（SettingsWriteRequest
#      严格 action 联合），必填 Idempotency-Key，成功回执＝同一 RuntimeSettings
#      Detail 脱敏模型（从不回显请求），Cache-Control: no-store。
#   R5 本件是数据声明，不是路由表：不挂路由、不 import fastapi；文档生成在
#      openapi_schema。
#
# 【测试要求】core/tests/server_contracts/test_openapi_catalog.py 与
#   test_wp2_b2_contract.py（server uv 显式执行）。
# 【参照】api-contract §4.2 #27/#28/#36；events §4.1；C-14；ADR-041
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

from collections import Counter
from collections.abc import Sequence
from http import HTTPStatus
from typing import Final

from pydantic import BaseModel
from waterprint.contracts.error_catalog import ERROR_HTTP_STATUS
from waterprint.contracts.event_envelope import EventEnvelopePage

from waterprint_server.services.openapi_catalog_ai import (
    AI_APPROVAL_OPERATIONS,
    AI_RUN_LINK_OPERATIONS,
    AI_SESSION_OPERATIONS,
    AI_TURN_OPERATIONS,
)
from waterprint_server.services.openapi_catalog_common import (
    ERR_CONFLICT_READ,
    ERR_CREATE,
    ERR_META,
    EXPECTED_DECLARED_OPERATIONS,
    EXPECTED_DECLARED_PATHS,
    EXTRA_FORBIDDEN,
    EXTRA_RATE_LIMITED,
    EXTRA_SERVICE_503,
    SETTINGS_MAX_BODY_BYTES,
    V2_PATH_PREFIX,
    V2_TAGS,
    AfterSeqParam,
    CacheControlNoStoreResponseHeader,
    DeclaredOperation,
    HeaderParamSpec,
    IdempotencyKeyHeader,
    IdempotencyReplayedHeader,
    LimitParam,
    OpenapiContractError,
    RequestUnionSpec,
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
from waterprint_server.services.openapi_catalog_runs import (
    ARTIFACT_OPERATIONS,
    OPTIONS_OPERATIONS,
    RUN_OPERATIONS,
)
from waterprint_server.services.openapi_models import ApiMeta, RuntimeSettingsDetail
from waterprint_server.services.openapi_models_requests import SettingsWriteRequest

__all__ = [
    "DECLARED_OPERATIONS",
    "EVENT_OPERATIONS",
    "META_OPERATIONS",
    "SETTINGS_OPERATIONS",
    "validate_catalog",
]

_AUTHORITY: Final[str] = "api-contract §4.2 #{number}（AC-4；U-2 2026-11-23）"
_AUTHORITY_B2: Final[str] = "WP2-b2 D2/D3=B（ADR-041；wp2/b2-design/design.md §1 #{number}）"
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
        extra_errors=(EXTRA_SERVICE_503,),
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
        extra_errors=(EXTRA_SERVICE_503,),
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

#: WP2-b2（ADR-041）#38/#39：全局设置读/只写（设置域）
SETTINGS_OPERATIONS: Final[tuple[DeclaredOperation, ...]] = (
    DeclaredOperation(
        number="38",
        method="GET",
        path=f"{_P}settings",
        operation_id="getRuntimeSettings",
        summary="全局部署/本机设置读取（脱敏状态投影；不是项目字段；不缓存）",
        tag="v2-settings",
        wave="WP2（消费 B7）",
        authority=_AUTHORITY_B2.format(number="38"),
        implemented=False,
        success_status=HTTPStatus.OK,
        response_kind=ResponseKind.JSON,
        response_model=RuntimeSettingsDetail,
        error_statuses=ERR_META,
        security=SecurityMode.BEARER,
        response_headers=(CacheControlNoStoreResponseHeader,),
        extra_errors=(EXTRA_FORBIDDEN, EXTRA_SERVICE_503),
    ),
    DeclaredOperation(
        number="39",
        method="POST",
        path=f"{_P}settings",
        operation_id="updateRuntimeSettings",
        summary="全局设置只写命令（set/clear 严格 action 联合；幂等键头；回执同一脱敏状态）",
        tag="v2-settings",
        wave="WP2（消费 B7；限额初值待 B10 实测复核）",
        authority=_AUTHORITY_B2.format(number="39"),
        implemented=False,
        request_model=SettingsWriteRequest,
        request_max_bytes=SETTINGS_MAX_BODY_BYTES,
        success_status=HTTPStatus.OK,
        response_kind=ResponseKind.JSON,
        response_model=RuntimeSettingsDetail,
        error_statuses=ERR_CREATE,
        security=SecurityMode.BEARER,
        header_params=(IdempotencyKeyHeader,),
        response_headers=(
            CacheControlNoStoreResponseHeader,
            IdempotencyReplayedHeader,
        ),
        extra_errors=(EXTRA_FORBIDDEN, EXTRA_RATE_LIMITED, EXTRA_SERVICE_503),
        description=(
            "受保护的只写命令：仅 set_api_key/clear_api_key 两个 action（严格"
            "联合、额外字段拒绝；set 携 writeOnly 秘密、clear 不得携 api_key）。"
            "成功回执＝同一脱敏状态投影（has_api_key/source/completeness），"
            "从不回显请求；只读部署注入下 set/clear 拒绝（403 permission_denied）。"
            "请求体原始字节上限 32768；响应不缓存（Cache-Control: no-store）。"
        ),
    ),
)

#: 全清单（api-contract §4.2 的 37 操作＋WP2-b2 #37～#39＝40 个操作，按编号
#: 顺序；#30 两 GET 相邻；37～39 装配在 36 之后）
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
    *OPTIONS_OPERATIONS,
    *SETTINGS_OPERATIONS,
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


def _extra_error_problems(operations: Sequence[DeclaredOperation]) -> list[str]:
    """WP2-b2 §2 自检：extra_errors 每码经 L0 ERROR_HTTP_STATUS 映射相符且不与基础档重复。"""
    problems = []
    for operation in operations:
        declared = {status.value for status in operation.error_statuses}
        for spec in operation.extra_errors:
            label = f"{operation.operation_id} 错误状态 {spec.status.value}"
            if spec.status.value in declared:
                problems.append(f"{label}：与基础错误档重复登记")
            for code in spec.codes:
                if ERROR_HTTP_STATUS.get(code) is not spec.status:
                    problems.append(
                        f"{label}：错误码 {code.value} 与 L0 ERROR_HTTP_STATUS 映射不符"
                    )
    return problems


def _root_clash_problems(operations: Sequence[DeclaredOperation]) -> list[str]:
    def _root_name(model: type[BaseModel] | RequestUnionSpec) -> str:
        if isinstance(model, RequestUnionSpec):
            return model.name
        return model.__name__

    request_roots = {
        _root_name(op.request_model) for op in operations if op.request_model is not None
    }
    response_roots = {
        op.response_model.__name__ for op in operations if op.response_model is not None
    }
    return [
        f"同一模型兼作请求根与响应根：{name}"
        for name in sorted(request_roots & response_roots)
    ]


def validate_catalog(operations: Sequence[DeclaredOperation]) -> None:
    """清单自检（规格 R3）：任一违反即抛 OpenapiContractError，消息列出全部违反项。"""
    problems = [
        *_scale_problems(operations),
        *_uniqueness_problems(operations),
        *_extra_error_problems(operations),
    ]
    for operation in operations:
        problems.extend(_entry_problems(operation))
    problems.extend(_root_clash_problems(operations))
    if problems:
        raise OpenapiContractError("；".join(problems))
