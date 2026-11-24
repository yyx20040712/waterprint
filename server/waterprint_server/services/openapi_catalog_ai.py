"""声明清单·AI 域：会话／轮次／审批／运行链接（WP1-b1 S4b）。

输入:  openapi_catalog_common（DeclaredOperation、常量、参数/头实例、错误档）；
       openapi_models／openapi_models_requests（响应与请求模型引用）
输出:  AI_APPROVAL_OPERATIONS、AI_RUN_LINK_OPERATIONS、AI_SESSION_OPERATIONS、AI_TURN_OPERATIONS
"""

# ══════════════════════════════════════════════════════════════════
# 规格说明（WP1-b1 S4b，2026-11-24；api-contract §4.2；AC-4～AC-6；C-14）
#
# 【公开接口】
#   AI_SESSION_OPERATIONS（3 条）：AI 会话三条（#29 创建、#30 列表与详情两个 GET）
#   AI_TURN_OPERATIONS（2 条）：AiTurn 两条（#31 发起、#32 流式推送）
#   AI_APPROVAL_OPERATIONS（2 条）：审批两条（#33 读取、#34 决定）
#   AI_RUN_LINK_OPERATIONS（1 条）：AiRunLink 一条（#35 查询）
# 【行为规格】
#   R1 每条＝api-contract §4.2 对应行的登记项：operationId 驼峰「动词＋资源」
#      （无下划线，与旧面 <函数名>_api_… 式不相撞）；summary＝「用途」列原文
#      （单元格内 a6 处置注记不入公开文案）；tag 恰一个；wave／authority
#      原样记录实现波次与授权锚；implemented=False（WP2 起逐波实现）。
#   R2 成功码一律 200，例外各条注明（C-14 Q5）；创建类 POST 携必填
#      Idempotency-Key（C-14 Q12）；路径参数由 path 模板自动生成，不登记。
#   R3 #30 拆两条独立 operationId（listAiSessions／getAiSession），授权锚同指
#      #30；#30a project_id 可选、#35 turn_id 必填（C-14 Q6）。
#   R4 #32 为 SSE 双通道安全档（api-contract AC-7）：仅 live 推送，重连/回放
#      走 #27；502 仅此一处（C-14 Q7）。
# 【测试要求】core/tests/server_contracts/test_openapi_catalog.py（server uv
#   显式执行）。
# 【参照】api-contract §4.2 #29～#35（#30 两 GET）；C-14
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

from http import HTTPStatus
from typing import Final

from waterprint_server.services.openapi_catalog_common import (
    ERR_CREATE_NESTED,
    ERR_EVENT_STREAM,
    ERR_READ_BY_ID,
    ERR_READ_LIST,
    ID_SCHEMA,
    V2_PATH_PREFIX,
    CursorParam,
    DeclaredOperation,
    HeaderParamSpec,
    IdempotencyKeyHeader,
    IdempotencyReplayedHeader,
    LimitParam,
    QueryParamSpec,
    ResponseHeaderSpec,
    ResponseKind,
    SecurityMode,
)
from waterprint_server.services.openapi_models import (
    AiRunLinkPage,
    AiSessionDetail,
    AiSessionSummaryPage,
    AiTurnDetail,
    ApprovalRequestDetail,
    ApprovalResult,
)
from waterprint_server.services.openapi_models_requests import (
    AiSessionCreateRequest,
    AiTurnCreateRequest,
    ApprovalDecisionRequest,
)

__all__ = [
    "AI_APPROVAL_OPERATIONS",
    "AI_RUN_LINK_OPERATIONS",
    "AI_SESSION_OPERATIONS",
    "AI_TURN_OPERATIONS",
]

_AUTHORITY: Final[str] = "api-contract §4.2 #{number}（AC-4；U-2 2026-11-23）"
_P: Final[str] = V2_PATH_PREFIX

_IDEMPOTENCY: Final[tuple[HeaderParamSpec, ...]] = (IdempotencyKeyHeader,)
_REPLAYED: Final[tuple[ResponseHeaderSpec, ...]] = (IdempotencyReplayedHeader,)
#: #30a 查询面：project_id 可选＋cursor 分页
_SESSION_FILTER_QUERY: Final[tuple[QueryParamSpec, ...]] = (
    QueryParamSpec("project_id", ID_SCHEMA, description="按项目过滤（可选）"),
    CursorParam,
    LimitParam,
)
#: #35 查询面：turn_id 必填＋cursor 分页
_RUN_LINK_FILTER_QUERY: Final[tuple[QueryParamSpec, ...]] = (
    QueryParamSpec("turn_id", ID_SCHEMA, required=True, description="按 AiTurn 过滤（必填）"),
    CursorParam,
    LimitParam,
)

AI_SESSION_OPERATIONS: Final[tuple[DeclaredOperation, ...]] = (
    DeclaredOperation(
        number="29",
        method="POST",
        path=f"{_P}ai/sessions",
        operation_id="createAiSession",
        summary="创建 AI 会话",
        tag="v2-ai",
        wave="WP7（Schema 名归 ai-contracts.md）",
        authority=_AUTHORITY.format(number="29"),
        implemented=False,
        request_model=AiSessionCreateRequest,
        success_status=HTTPStatus.OK,
        response_kind=ResponseKind.JSON,
        response_model=AiSessionDetail,
        error_statuses=ERR_CREATE_NESTED,
        security=SecurityMode.BEARER,
        header_params=_IDEMPOTENCY,
        response_headers=_REPLAYED,
    ),
    DeclaredOperation(
        number="30a",
        method="GET",
        path=f"{_P}ai/sessions",
        operation_id="listAiSessions",
        summary="会话列表",
        tag="v2-ai",
        wave="WP7",
        authority=_AUTHORITY.format(number="30"),
        implemented=False,
        success_status=HTTPStatus.OK,
        response_kind=ResponseKind.JSON,
        response_model=AiSessionSummaryPage,
        error_statuses=ERR_READ_LIST,
        security=SecurityMode.BEARER,
        query_params=_SESSION_FILTER_QUERY,
    ),
    DeclaredOperation(
        number="30b",
        method="GET",
        path=f"{_P}ai/sessions/{{session_id}}",
        operation_id="getAiSession",
        summary="会话详情（含 turns 索引）",
        tag="v2-ai",
        wave="WP7",
        authority=_AUTHORITY.format(number="30"),
        implemented=False,
        success_status=HTTPStatus.OK,
        response_kind=ResponseKind.JSON,
        response_model=AiSessionDetail,
        error_statuses=ERR_READ_BY_ID,
        security=SecurityMode.BEARER,
    ),
)

AI_TURN_OPERATIONS: Final[tuple[DeclaredOperation, ...]] = (
    DeclaredOperation(
        number="31",
        method="POST",
        path=f"{_P}ai/sessions/{{session_id}}/turns",
        operation_id="createAiTurn",
        summary="发起 AiTurn（非 Run）",
        tag="v2-ai",
        wave="WP7",
        authority=_AUTHORITY.format(number="31"),
        implemented=False,
        request_model=AiTurnCreateRequest,
        success_status=HTTPStatus.OK,
        response_kind=ResponseKind.JSON,
        response_model=AiTurnDetail,
        error_statuses=ERR_CREATE_NESTED,
        security=SecurityMode.BEARER,
        header_params=_IDEMPOTENCY,
        response_headers=_REPLAYED,
    ),
    DeclaredOperation(
        number="32",
        method="GET",
        path=f"{_P}ai/turns/{{turn_id}}/stream",
        operation_id="streamAiTurn",
        summary="AiTurn 流式事件（SSE）",
        tag="v2-ai",
        wave="WP7",
        authority=_AUTHORITY.format(number="32"),
        implemented=False,
        success_status=HTTPStatus.OK,
        response_kind=ResponseKind.SSE,
        response_model=None,
        error_statuses=ERR_EVENT_STREAM,
        security=SecurityMode.BEARER_OR_SSE_TOKEN_QUERY,
    ),
)

AI_APPROVAL_OPERATIONS: Final[tuple[DeclaredOperation, ...]] = (
    DeclaredOperation(
        number="33",
        method="GET",
        path=f"{_P}ai/approvals/{{approval_id}}",
        operation_id="getApprovalRequest",
        summary="ApprovalRequest 读取",
        tag="v2-ai",
        wave="WP7",
        authority=_AUTHORITY.format(number="33"),
        implemented=False,
        success_status=HTTPStatus.OK,
        response_kind=ResponseKind.JSON,
        response_model=ApprovalRequestDetail,
        error_statuses=ERR_READ_BY_ID,
        security=SecurityMode.BEARER,
    ),
    DeclaredOperation(
        number="34",
        method="POST",
        path=f"{_P}ai/approvals/{{approval_id}}/decide",
        operation_id="decideApproval",
        summary="批准/拒绝（幂等键；context_stale 语义归 state-machines.md）",
        tag="v2-ai",
        wave="WP7",
        authority=_AUTHORITY.format(number="34"),
        implemented=False,
        request_model=ApprovalDecisionRequest,
        success_status=HTTPStatus.OK,
        response_kind=ResponseKind.JSON,
        response_model=ApprovalResult,
        error_statuses=ERR_CREATE_NESTED,
        security=SecurityMode.BEARER,
        header_params=_IDEMPOTENCY,
        response_headers=_REPLAYED,
    ),
)

AI_RUN_LINK_OPERATIONS: Final[tuple[DeclaredOperation, ...]] = (
    DeclaredOperation(
        number="35",
        method="GET",
        path=f"{_P}ai/run-links",
        operation_id="listAiRunLinks",
        summary="AiRunLink 查询",
        tag="v2-ai",
        wave="WP7",
        authority=_AUTHORITY.format(number="35"),
        implemented=False,
        success_status=HTTPStatus.OK,
        response_kind=ResponseKind.JSON,
        response_model=AiRunLinkPage,
        error_statuses=ERR_READ_LIST,
        security=SecurityMode.BEARER,
        query_params=_RUN_LINK_FILTER_QUERY,
    ),
)
