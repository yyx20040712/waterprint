"""声明清单·版本域：不可变版本记录的发布与读取（WP1-b1 S4b；WP2-b2 D3——ADR-041）。

输入:  openapi_catalog_common（DeclaredOperation、常量、参数/头实例、错误档、
       EditRepresentation）；openapi_models／openapi_models_requests（响应与
       请求模型引用）
输出:  CASE_VERSION_OPERATIONS、DESIGN_REVISION_OPERATIONS、SITE_LAYOUT_REVISION_OPERATIONS
"""

# ══════════════════════════════════════════════════════════════════
# 规格说明（WP1-b1 S4b，2026-11-24；api-contract §4.2；AC-4～AC-6；C-14；
# WP2-b2 D3=B 扩展 2026-12-10——ADR-041）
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
#   R4 D3 编辑基线表示（WP2-b2 §3）：三个授权详情 GET（#7/#12/#16）在同一
#      operation 的 200.content 增 text/plain 变体（EditRepresentation）＋
#      headers.ETag（required=false——仅 text/plain 变体必有）与 Vary
#      （Accept＋Origin 合并）；默认 JSON 变体不发送该 ETag、仍在同事务给
#      snapshot_seq；#8/#13 content、列表、Draft、SSE 不增加编辑 ETag。
#      503 按 WP2-b2 §2 并入（无 403）。
#   R5 首发竞争示例（WP2-b2 §3）：三个发布 409 在原 ErrorEnvelope $ref 旁追加
#      examples.firstPublishRace——完整脱敏十字段，expected_base 恰零长诊断串
#      （不缺字段、非 null、非含引号 HTTP entity-tag），其余字段取获胜提交的
#      真实形态；示例不抵扣错误模型引用。
# 【测试要求】core/tests/server_contracts/test_openapi_catalog.py 与
#   test_wp2_b2_contract.py（server uv 显式执行）。
# 【参照】api-contract §4.2 #6～#8、#11～#13、#15、#16；C-14；ADR-041
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

from http import HTTPStatus
from typing import Final

from waterprint_server.services.openapi_catalog_common import (
    ERR_CREATE_NESTED,
    ERR_READ_BY_ID,
    EXTRA_FORBIDDEN,
    EXTRA_SERVICE_503,
    V2_PATH_PREFIX,
    DeclaredOperation,
    EditRepresentation,
    ErrorExampleSpec,
    EtagEditResponseHeader,
    EtagResponseHeader,
    HeaderParamSpec,
    IdempotencyKeyHeader,
    IdempotencyReplayedHeader,
    IfMatchHeader,
    ResponseHeaderSpec,
    ResponseKind,
    SecurityMode,
    VaryResponseHeader,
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
#: D3 编辑表示响应头（WP2-b2 §3）：条件 ETag（仅 text/plain 变体必有）＋Vary
_EDIT_RESPONSE_HEADERS: Final[tuple[ResponseHeaderSpec, ...]] = (
    EtagEditResponseHeader, VaryResponseHeader,
)


def _race_example(resource_type: str) -> dict[str, object]:
    """首发竞争 409 示例（脱敏字面；§7.3 十字段全集；expected_base 恰零长串）。"""
    return {
        "code": "save_base_conflict",
        "message": "版本头已前进：另一首次发布已抢先提交（expected_base 为空＝首发无基线）",
        "details": {
            "conflict_type": "version_head_advanced",
            "resource_type": resource_type,
            "resource_id": "1f0e6dad-b9c6-4a3e-8d2f-6c7a9b1e4f55",
            "expected_base": "",
            "current_base": (
                '"9c1f7b3d8e2a4c5f6a7b8c9d0e1f2a3b4c5d6e7f8a9b0c1d2e3f4a5b6c7d8e9f"'
            ),
            "current_version_id": "5d4c3b2a-1e9f-4a7b-8c5d-4e3f2a1b0c9d",
            "current_content_hash": (
                "3b6a27bcceb6a42d62a3a80299a73a71cf0c9d8f2d1a07b5c9a4c6b1e8d7f2a9"
            ),
            "updated_by": "7e3d1c9a-4b2f-4e8a-9c1d-5f6a7b8e9d0c",
            "updated_at": "2026-12-10T08:30:00.123456+00:00",
            "winning_request_id": "9a8b7c6d-5e4f-4a3b-8c9d-0e1f2a3b4c5d",
        },
        "request_id": "2c1d0e9f-8a7b-4c6d-9e0f-1a2b3c4d5e6f",
        "retryable": False,
    }


#: 三个发布各自的 409 示例（resource_type 按聚合收窄——L0 SaveBaseConflictDetails）
_RACE_EXAMPLES: Final[dict[str, ErrorExampleSpec]] = {
    "publishDesignRevision": ErrorExampleSpec(
        HTTPStatus.CONFLICT, "firstPublishRace", _race_example("ProcessDesign"),
    ),
    "publishCaseVersion": ErrorExampleSpec(
        HTTPStatus.CONFLICT, "firstPublishRace", _race_example("Case"),
    ),
    "publishSiteLayoutRevision": ErrorExampleSpec(
        HTTPStatus.CONFLICT, "firstPublishRace", _race_example("SiteLayout"),
    ),
}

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
        extra_errors=(EXTRA_FORBIDDEN, EXTRA_SERVICE_503),
        error_examples=(_RACE_EXAMPLES["publishDesignRevision"],),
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
        response_headers=_EDIT_RESPONSE_HEADERS,
        extra_errors=(EXTRA_SERVICE_503,),
        edit_representation=EditRepresentation,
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
        extra_errors=(EXTRA_SERVICE_503,),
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
        extra_errors=(EXTRA_FORBIDDEN, EXTRA_SERVICE_503),
        error_examples=(_RACE_EXAMPLES["publishCaseVersion"],),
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
        response_headers=_EDIT_RESPONSE_HEADERS,
        extra_errors=(EXTRA_SERVICE_503,),
        edit_representation=EditRepresentation,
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
        extra_errors=(EXTRA_SERVICE_503,),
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
        extra_errors=(EXTRA_FORBIDDEN, EXTRA_SERVICE_503),
        error_examples=(_RACE_EXAMPLES["publishSiteLayoutRevision"],),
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
        response_headers=_EDIT_RESPONSE_HEADERS,
        extra_errors=(EXTRA_SERVICE_503,),
        edit_representation=EditRepresentation,
    ),
)
