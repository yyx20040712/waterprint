"""声明清单·版本域：不可变版本记录的发布与读取（WP1-b1 S4b）。

输入:  openapi_catalog_common（DeclaredOperation、常量、参数/头实例、错误档）；
       openapi_models／openapi_models_requests（响应与请求模型引用）
输出:  CASE_VERSION_OPERATIONS、DESIGN_REVISION_OPERATIONS、SITE_LAYOUT_REVISION_OPERATIONS
"""

# ══════════════════════════════════════════════════════════════════
# 规格说明（WP1-b1 S4b，2026-11-24；api-contract §4.2；AC-4～AC-6；C-14）
#
# 【公开接口】
#   DESIGN_REVISION_OPERATIONS（3 条）：工艺版本三条（#6 发布、#7 元数据、#8 本体）
#   CASE_VERSION_OPERATIONS（3 条）：案例版本三条（#11 发布、#12 元数据、#13 本体）
#   SITE_LAYOUT_REVISION_OPERATIONS（2 条）：厂区布局版本两条（#15 发布、#16 读取）
# 【行为规格】
#   R1 每条＝api-contract §4.2 对应行的登记项：operationId 驼峰「动词＋资源」
#      （无下划线，与旧面 <函数名>_api_… 式不相撞）；summary＝「用途」列原文
#      （单元格内 a6 处置注记不入公开文案）；tag 恰一个；wave／authority
#      原样记录实现波次与授权锚；implemented=False（WP2 起逐波实现）。
#   R2 成功码一律 200，例外各条注明（C-14 Q5）；创建类 POST 携必填
#      Idempotency-Key（C-14 Q12）；路径参数由 path 模板自动生成，不登记。
#   R3 条件保存（events §7.1；C-14 Q13）：三个发布操作请求头 If-Match（可选
#      ——首次发布可省略），响应头 ETag（必填）与 Idempotency-Replayed。
# 【测试要求】core/tests/server_contracts/test_openapi_catalog.py（server uv
#   显式执行）。
# 【参照】api-contract §4.2 #6～#8、#11～#13、#15、#16；C-14
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

from http import HTTPStatus
from typing import Final

from waterprint_server.services.openapi_catalog_common import (
    ERR_CREATE_NESTED,
    ERR_READ_BY_ID,
    V2_PATH_PREFIX,
    DeclaredOperation,
    EtagResponseHeader,
    HeaderParamSpec,
    IdempotencyKeyHeader,
    IdempotencyReplayedHeader,
    IfMatchHeader,
    ResponseHeaderSpec,
    ResponseKind,
    SecurityMode,
)
from waterprint_server.services.openapi_models import (
    CaseVersionContent,
    CaseVersionDetail,
    DesignRevisionContent,
    DesignRevisionDetail,
    SiteLayoutRevisionDetail,
)
from waterprint_server.services.openapi_models_requests import (
    CaseVersionCreateRequest,
    DesignRevisionCreateRequest,
    SiteLayoutRevisionCreateRequest,
)

__all__ = [
    "CASE_VERSION_OPERATIONS",
    "DESIGN_REVISION_OPERATIONS",
    "SITE_LAYOUT_REVISION_OPERATIONS",
]

_AUTHORITY: Final[str] = "api-contract §4.2 #{number}（AC-4；U-2 2026-11-23）"
_P: Final[str] = V2_PATH_PREFIX

#: 条件保存请求头：幂等键＋可选 If-Match（events §6.1/§7.1）
_SAVE_HEADERS: Final[tuple[HeaderParamSpec, ...]] = (
    IdempotencyKeyHeader, IfMatchHeader,
)
#: 条件保存响应头：新版本 ETag＋重放标记
_SAVE_RESPONSE_HEADERS: Final[tuple[ResponseHeaderSpec, ...]] = (
    EtagResponseHeader, IdempotencyReplayedHeader,
)

DESIGN_REVISION_OPERATIONS: Final[tuple[DeclaredOperation, ...]] = (
    DeclaredOperation(
        number="6",
        method="POST",
        path=f"{_P}process-designs/{{design_id}}/revisions",
        operation_id="publishDesignRevision",
        summary="发布 DesignRevision（条件保存 409）",
        tag="v2-process-designs",
        wave="WP2",
        authority=_AUTHORITY.format(number="6"),
        implemented=False,
        request_model=DesignRevisionCreateRequest,
        success_status=HTTPStatus.OK,
        response_kind=ResponseKind.JSON,
        response_model=DesignRevisionDetail,
        error_statuses=ERR_CREATE_NESTED,
        security=SecurityMode.BEARER,
        header_params=_SAVE_HEADERS,
        response_headers=_SAVE_RESPONSE_HEADERS,
    ),
    DeclaredOperation(
        number="7",
        method="GET",
        path=f"{_P}design-revisions/{{revision_id}}",
        operation_id="getDesignRevision",
        summary="不可变记录元数据",
        tag="v2-process-designs",
        wave="WP2",
        authority=_AUTHORITY.format(number="7"),
        implemented=False,
        success_status=HTTPStatus.OK,
        response_kind=ResponseKind.JSON,
        response_model=DesignRevisionDetail,
        error_statuses=ERR_READ_BY_ID,
        security=SecurityMode.BEARER,
    ),
    DeclaredOperation(
        number="8",
        method="GET",
        path=f"{_P}design-revisions/{{revision_id}}/content",
        operation_id="getDesignRevisionContent",
        summary="记录 JSON 本体（CAS）",
        tag="v2-process-designs",
        wave="WP2",
        authority=_AUTHORITY.format(number="8"),
        implemented=False,
        success_status=HTTPStatus.OK,
        response_kind=ResponseKind.JSON,
        response_model=DesignRevisionContent,
        error_statuses=ERR_READ_BY_ID,
        security=SecurityMode.BEARER,
    ),
)

CASE_VERSION_OPERATIONS: Final[tuple[DeclaredOperation, ...]] = (
    DeclaredOperation(
        number="11",
        method="POST",
        path=f"{_P}cases/{{case_id}}/versions",
        operation_id="publishCaseVersion",
        summary="发布 CaseVersion（boundary_signature 不符→明确拒绝）",
        tag="v2-cases",
        wave="WP2",
        authority=_AUTHORITY.format(number="11"),
        implemented=False,
        request_model=CaseVersionCreateRequest,
        success_status=HTTPStatus.OK,
        response_kind=ResponseKind.JSON,
        response_model=CaseVersionDetail,
        error_statuses=ERR_CREATE_NESTED,
        security=SecurityMode.BEARER,
        header_params=_SAVE_HEADERS,
        response_headers=_SAVE_RESPONSE_HEADERS,
    ),
    DeclaredOperation(
        number="12",
        method="GET",
        path=f"{_P}case-versions/{{version_id}}",
        operation_id="getCaseVersion",
        summary="不可变记录元数据",
        tag="v2-cases",
        wave="WP2",
        authority=_AUTHORITY.format(number="12"),
        implemented=False,
        success_status=HTTPStatus.OK,
        response_kind=ResponseKind.JSON,
        response_model=CaseVersionDetail,
        error_statuses=ERR_READ_BY_ID,
        security=SecurityMode.BEARER,
    ),
    DeclaredOperation(
        number="13",
        method="GET",
        path=f"{_P}case-versions/{{version_id}}/content",
        operation_id="getCaseVersionContent",
        summary="记录 JSON 本体（CAS）",
        tag="v2-cases",
        wave="WP2",
        authority=_AUTHORITY.format(number="13"),
        implemented=False,
        success_status=HTTPStatus.OK,
        response_kind=ResponseKind.JSON,
        response_model=CaseVersionContent,
        error_statuses=ERR_READ_BY_ID,
        security=SecurityMode.BEARER,
    ),
)

SITE_LAYOUT_REVISION_OPERATIONS: Final[tuple[DeclaredOperation, ...]] = (
    DeclaredOperation(
        number="15",
        method="POST",
        path=f"{_P}site-layouts/{{layout_id}}/revisions",
        operation_id="publishSiteLayoutRevision",
        summary="发布 SiteLayout revision（条件保存）",
        tag="v2-site-layouts",
        wave="WP2（WP5 载荷细化）",
        authority=_AUTHORITY.format(number="15"),
        implemented=False,
        request_model=SiteLayoutRevisionCreateRequest,
        success_status=HTTPStatus.OK,
        response_kind=ResponseKind.JSON,
        response_model=SiteLayoutRevisionDetail,
        error_statuses=ERR_CREATE_NESTED,
        security=SecurityMode.BEARER,
        header_params=_SAVE_HEADERS,
        response_headers=_SAVE_RESPONSE_HEADERS,
    ),
    DeclaredOperation(
        number="16",
        method="GET",
        path=f"{_P}layout-revisions/{{revision_id}}",
        operation_id="getLayoutRevision",
        summary="不可变记录读取",
        tag="v2-site-layouts",
        wave="WP2（WP5 载荷细化）",
        authority=_AUTHORITY.format(number="16"),
        implemented=False,
        success_status=HTTPStatus.OK,
        response_kind=ResponseKind.JSON,
        response_model=SiteLayoutRevisionDetail,
        error_statuses=ERR_READ_BY_ID,
        security=SecurityMode.BEARER,
    ),
)
