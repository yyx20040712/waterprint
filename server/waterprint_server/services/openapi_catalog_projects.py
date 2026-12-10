"""声明清单·聚合域：项目／工艺设计／案例／厂区布局的聚合级操作（WP1-b1 S4b）。

输入:  openapi_catalog_common（DeclaredOperation、常量、参数/头实例、错误档）；
       openapi_models／openapi_models_requests（响应与请求模型引用）
输出:  CASE_OPERATIONS、PROCESS_DESIGN_OPERATIONS、PROJECT_OPERATIONS、SITE_LAYOUT_OPERATIONS
"""

# ══════════════════════════════════════════════════════════════════
# 规格说明（WP1-b1 S4b，2026-11-24；api-contract §4.2；AC-4～AC-6；C-14）
#
# 【公开接口】
#   PROJECT_OPERATIONS（3 条）：项目域三条（#1 创建、#2 列表、#3 详情）
#   PROCESS_DESIGN_OPERATIONS（2 条）：工艺设计聚合两条（#4 创建、#5 列表）
#   CASE_OPERATIONS（2 条）：案例聚合两条（#9 创建、#10 列表）
#   SITE_LAYOUT_OPERATIONS（1 条）：厂区布局聚合一条（#14 创建）
# 【行为规格】
#   R1 每条＝api-contract §4.2 对应行的登记项：operationId 驼峰「动词＋资源」
#      （无下划线，与旧面 <函数名>_api_… 式不相撞）；summary＝「用途」列原文
#      （单元格内 a6 处置注记不入公开文案）；tag 恰一个；wave／authority
#      原样记录实现波次与授权锚；implemented=False（WP2 起逐波实现）。
#   R2 成功码一律 200，例外各条注明（C-14 Q5）；创建类 POST 携必填
#      Idempotency-Key（C-14 Q12）；路径参数由 path 模板自动生成，不登记。
#   R3 带 Idempotency-Key 的创建操作，响应头带 Idempotency-Replayed（可选——方案
#      §3.3 通则；events §6.1 重放标记）。
# 【测试要求】core/tests/server_contracts/test_openapi_catalog.py（server uv
#   显式执行）。
# 【参照】api-contract §4.2 #1～#5、#9、#10、#14；C-14
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

from http import HTTPStatus
from typing import Final

from waterprint_server.services.openapi_catalog_common import (
    ERR_CREATE,
    ERR_CREATE_NESTED,
    ERR_READ_BY_ID,
    ERR_READ_LIST,
    EXTRA_FORBIDDEN,
    EXTRA_SERVICE_503,
    V2_PATH_PREFIX,
    DeclaredOperation,
    HeaderParamSpec,
    IdempotencyKeyHeader,
    IdempotencyReplayedHeader,
    PageQuery,
    ResponseHeaderSpec,
    ResponseKind,
    SecurityMode,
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

__all__ = [
    "CASE_OPERATIONS",
    "PROCESS_DESIGN_OPERATIONS",
    "PROJECT_OPERATIONS",
    "SITE_LAYOUT_OPERATIONS",
]

_AUTHORITY: Final[str] = "api-contract §4.2 #{number}（AC-4；U-2 2026-11-23）"
_P: Final[str] = V2_PATH_PREFIX

_IDEMPOTENCY: Final[tuple[HeaderParamSpec, ...]] = (IdempotencyKeyHeader,)
_REPLAYED: Final[tuple[ResponseHeaderSpec, ...]] = (IdempotencyReplayedHeader,)

PROJECT_OPERATIONS: Final[tuple[DeclaredOperation, ...]] = (
    DeclaredOperation(
        number="1",
        method="POST",
        path=f"{_P}projects",
        operation_id="createProject",
        summary="创建项目",
        tag="v2-projects",
        wave="WP2",
        authority=_AUTHORITY.format(number="1"),
        implemented=False,
        request_model=ProjectCreateRequest,
        success_status=HTTPStatus.OK,
        response_kind=ResponseKind.JSON,
        response_model=ProjectDetail,
        error_statuses=ERR_CREATE,
        security=SecurityMode.BEARER,
        header_params=_IDEMPOTENCY,
        response_headers=_REPLAYED,
        extra_errors=(EXTRA_FORBIDDEN, EXTRA_SERVICE_503),
    ),
    DeclaredOperation(
        number="2",
        method="GET",
        path=f"{_P}projects",
        operation_id="listProjects",
        summary="项目列表（cursor 分页）",
        tag="v2-projects",
        wave="WP2",
        authority=_AUTHORITY.format(number="2"),
        implemented=False,
        success_status=HTTPStatus.OK,
        response_kind=ResponseKind.JSON,
        response_model=ProjectSummaryPage,
        error_statuses=ERR_READ_LIST,
        security=SecurityMode.BEARER,
        query_params=PageQuery,
        extra_errors=(EXTRA_SERVICE_503,),
    ),
    DeclaredOperation(
        number="3",
        method="GET",
        path=f"{_P}projects/{{project_id}}",
        operation_id="getProject",
        summary="项目详情、版本头索引与项目级一致快照索引",
        tag="v2-projects",
        wave="WP2",
        authority=_AUTHORITY.format(number="3"),
        implemented=False,
        success_status=HTTPStatus.OK,
        response_kind=ResponseKind.JSON,
        response_model=ProjectDetail,
        error_statuses=ERR_READ_BY_ID,
        security=SecurityMode.BEARER,
        extra_errors=(EXTRA_SERVICE_503,),
    ),
)

PROCESS_DESIGN_OPERATIONS: Final[tuple[DeclaredOperation, ...]] = (
    DeclaredOperation(
        number="4",
        method="POST",
        path=f"{_P}projects/{{project_id}}/process-designs",
        operation_id="createProcessDesign",
        summary="创建 ProcessDesign",
        tag="v2-process-designs",
        wave="WP2",
        authority=_AUTHORITY.format(number="4"),
        implemented=False,
        request_model=ProcessDesignCreateRequest,
        success_status=HTTPStatus.OK,
        response_kind=ResponseKind.JSON,
        response_model=ProcessDesignDetail,
        error_statuses=ERR_CREATE_NESTED,
        security=SecurityMode.BEARER,
        header_params=_IDEMPOTENCY,
        response_headers=_REPLAYED,
        extra_errors=(EXTRA_FORBIDDEN, EXTRA_SERVICE_503),
    ),
    DeclaredOperation(
        number="5",
        method="GET",
        path=f"{_P}projects/{{project_id}}/process-designs",
        operation_id="listProcessDesigns",
        summary="设计列表",
        tag="v2-process-designs",
        wave="WP2",
        authority=_AUTHORITY.format(number="5"),
        implemented=False,
        success_status=HTTPStatus.OK,
        response_kind=ResponseKind.JSON,
        response_model=ProcessDesignSummaryPage,
        error_statuses=ERR_READ_BY_ID,
        security=SecurityMode.BEARER,
        query_params=PageQuery,
        extra_errors=(EXTRA_SERVICE_503,),
    ),
)

CASE_OPERATIONS: Final[tuple[DeclaredOperation, ...]] = (
    DeclaredOperation(
        number="9",
        method="POST",
        path=f"{_P}projects/{{project_id}}/cases",
        operation_id="createCase",
        summary="创建 Case",
        tag="v2-cases",
        wave="WP2",
        authority=_AUTHORITY.format(number="9"),
        implemented=False,
        request_model=CaseCreateRequest,
        success_status=HTTPStatus.OK,
        response_kind=ResponseKind.JSON,
        response_model=CaseDetail,
        error_statuses=ERR_CREATE_NESTED,
        security=SecurityMode.BEARER,
        header_params=_IDEMPOTENCY,
        response_headers=_REPLAYED,
        extra_errors=(EXTRA_FORBIDDEN, EXTRA_SERVICE_503),
    ),
    DeclaredOperation(
        number="10",
        method="GET",
        path=f"{_P}projects/{{project_id}}/cases",
        operation_id="listCases",
        summary="案例列表",
        tag="v2-cases",
        wave="WP2",
        authority=_AUTHORITY.format(number="10"),
        implemented=False,
        success_status=HTTPStatus.OK,
        response_kind=ResponseKind.JSON,
        response_model=CaseSummaryPage,
        error_statuses=ERR_READ_BY_ID,
        security=SecurityMode.BEARER,
        query_params=PageQuery,
        extra_errors=(EXTRA_SERVICE_503,),
    ),
)

SITE_LAYOUT_OPERATIONS: Final[tuple[DeclaredOperation, ...]] = (
    DeclaredOperation(
        number="14",
        method="POST",
        path=f"{_P}projects/{{project_id}}/site-layouts",
        operation_id="createSiteLayout",
        summary="创建 SiteLayout",
        tag="v2-site-layouts",
        wave="WP2（首消费 WP5）",
        authority=_AUTHORITY.format(number="14"),
        implemented=False,
        request_model=SiteLayoutCreateRequest,
        success_status=HTTPStatus.OK,
        response_kind=ResponseKind.JSON,
        response_model=SiteLayoutDetail,
        error_statuses=ERR_CREATE_NESTED,
        security=SecurityMode.BEARER,
        header_params=_IDEMPOTENCY,
        response_headers=_REPLAYED,
        extra_errors=(EXTRA_FORBIDDEN, EXTRA_SERVICE_503),
    ),
)
