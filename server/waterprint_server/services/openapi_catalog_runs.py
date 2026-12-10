"""声明清单·运行域：Run 与 Artifact（WP1-b1 S4b；WP2-b2 增 #37——ADR-041）。

输入:  openapi_catalog_common（DeclaredOperation、常量、参数/头实例、错误档）；
       L0 Run（#18 kind 过滤的枚举来源）与 RunCreateRequest（#17 请求体）、
       BlobRef（#37 命令回执）；openapi_models／openapi_models_requests
       （响应模型引用与 #37 判别联合请求根）
输出:  ARTIFACT_OPERATIONS、OPTIONS_OPERATIONS、RUN_OPERATIONS
"""

# ══════════════════════════════════════════════════════════════════
# 规格说明（WP1-b1 S4b，2026-11-24；api-contract §4.2；AC-4～AC-6；C-14；
# WP2-b2 §1 增 #37 2026-12-10——ADR-041）
#
# 【公开接口】
#   RUN_OPERATIONS（6 条）：Run 六条（#17 创建、#18 列表、#19 详情、#20 取消、
#      #22 候选分页与 #21 结果读取）
#   ARTIFACT_OPERATIONS（4 条）：Artifact 四条（#23 列表、#24 读取、#25 下载、
#      #26 审计下载）
#   OPTIONS_OPERATIONS（1 条，WP2-b2）：#37 run-options 登记（装配序在
#      META_OPERATIONS 之后——编号顺序 36 后再 37～39）。
# 【行为规格】
#   R1 每条＝api-contract §4.2 对应行的登记项：operationId 驼峰「动词＋资源」
#      （无下划线，与旧面 <函数名>_api_… 式不相撞）；summary＝「用途」列原文
#      （单元格内 a6 处置注记不入公开文案）；tag 恰一个；wave／authority
#      原样记录实现波次与授权锚；implemented=False（WP2 起逐波实现）。
#   R2 成功码一律 200，例外各条注明（C-14 Q5）；创建类 POST 携必填
#      Idempotency-Key（C-14 Q12）；路径参数由 path 模板自动生成，不登记。
#   R3 #17（C-14 Q1＝方案 A）：请求体直接声明 L0 RunCreateRequest，成功码 202
#      （events §6.2），响应带 Idempotency-Replayed；kind 选项对象的登记途径
#      ＝WP2-b2 #37（本件 OPTIONS_OPERATIONS）。
#   R4 #18 过滤：project_id 必填、kind 可选（C-14 Q6）；#23 project_id 必填。
#   R5 #25／#26 成功响应为 binary（application/octet-stream 通用声明，实际
#      媒体类型按产物声明——C-14 Q9）；#25 带 409（formal gate 拒绝）。
#   R6 #37（WP2-b2 §1）：POST /projects/{project_id}/run-options——命令回执
#      而非业务读模型（200＝L0 BlobRef，恰 {content_digest, schema_version}，
#      可整体赋给 #17 input_snapshot.kind_options_ref）；请求体＝L0 四 kind
#      分支判别联合本身（RegisterRunOptionsRequest）；必填 Idempotency-Key、
#      可选 Idempotency-Replayed；body 上限 OPTIONS_MAX_BODY_BYTES；
#      403/429/503 按 §2 逐操作并入（429 必带 Retry-After；#37 的 503 不含
#      worker_unavailable——该码仅 #17）。
# 【测试要求】core/tests/server_contracts/test_openapi_catalog.py 与
#   test_wp2_b2_contract.py（server uv 显式执行）。
# 【参照】api-contract §4.2 #17～#26；C-14；ADR-041（WP2-b2 设计 §1 #37）
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

from http import HTTPStatus
from typing import Final, get_args, get_type_hints

from waterprint.contracts.run_options import BlobRef
from waterprint.contracts.run_schema import Run, RunCreateRequest

from waterprint_server.services.openapi_catalog_common import (
    ERR_CONFLICT_READ,
    ERR_CREATE_NESTED,
    ERR_READ_BY_ID,
    ERR_READ_LIST,
    EXTRA_FORBIDDEN,
    EXTRA_RATE_LIMITED,
    EXTRA_RUN_SERVICE_503,
    EXTRA_SERVICE_503,
    ID_SCHEMA,
    OPTIONS_MAX_BODY_BYTES,
    V2_PATH_PREFIX,
    CursorParam,
    DeclaredOperation,
    HeaderParamSpec,
    IdempotencyKeyHeader,
    IdempotencyReplayedHeader,
    LimitParam,
    PageQuery,
    QueryParamSpec,
    ResponseHeaderSpec,
    ResponseKind,
    SecurityMode,
)
from waterprint_server.services.openapi_models import (
    ArtifactDetail,
    ArtifactSummaryPage,
    CandidateEvaluationPage,
    ResultDetail,
    RunDetail,
    RunSummaryPage,
)
from waterprint_server.services.openapi_models_requests import RegisterRunOptionsRequest

__all__ = [
    "ARTIFACT_OPERATIONS",
    "OPTIONS_OPERATIONS",
    "RUN_OPERATIONS",
]

_AUTHORITY: Final[str] = "api-contract §4.2 #{number}（AC-4；U-2 2026-11-23）"
_P: Final[str] = V2_PATH_PREFIX

#: #18 kind 过滤：枚举取 L0 Run.kind（四值，L0 定义序）
_RUN_KIND_FILTER: Final[QueryParamSpec] = QueryParamSpec(
    "kind",
    {"type": "string", "enum": list(get_args(get_type_hints(Run)["kind"]))},
    description="Run kind 过滤（缺省＝不过滤）",
)

_IDEMPOTENCY: Final[tuple[HeaderParamSpec, ...]] = (IdempotencyKeyHeader,)
_REPLAYED: Final[tuple[ResponseHeaderSpec, ...]] = (IdempotencyReplayedHeader,)
_PROJECT_FILTER: Final[QueryParamSpec] = QueryParamSpec(
    "project_id", ID_SCHEMA, required=True, description="按项目过滤（必填）"
)
#: #18 查询面：project_id 必填＋kind 可选＋cursor 分页
_RUN_FILTER_QUERY: Final[tuple[QueryParamSpec, ...]] = (
    _PROJECT_FILTER, _RUN_KIND_FILTER, CursorParam, LimitParam,
)
#: #23 查询面：project_id 必填＋cursor 分页
_ARTIFACT_FILTER_QUERY: Final[tuple[QueryParamSpec, ...]] = (
    _PROJECT_FILTER, CursorParam, LimitParam,
)

RUN_OPERATIONS: Final[tuple[DeclaredOperation, ...]] = (
    DeclaredOperation(
        number="17",
        method="POST",
        path=f"{_P}runs",
        operation_id="createRun",
        summary="创建 Run（四 kind 判别联合请求体；幂等键头；Run 创建时冻结完整快照）",
        tag="v2-runs",
        wave="WP2；calculate 首实装 WP3、explore WP4、spatial/export WP5",
        authority=_AUTHORITY.format(number="17"),
        implemented=False,
        request_model=RunCreateRequest,
        success_status=HTTPStatus.ACCEPTED,
        response_kind=ResponseKind.JSON,
        response_model=RunDetail,
        error_statuses=ERR_CREATE_NESTED,
        security=SecurityMode.BEARER,
        header_params=_IDEMPOTENCY,
        response_headers=_REPLAYED,
        extra_errors=(EXTRA_FORBIDDEN, EXTRA_RATE_LIMITED, EXTRA_RUN_SERVICE_503),
    ),
    DeclaredOperation(
        number="18",
        method="GET",
        path=f"{_P}runs",
        operation_id="listRuns",
        summary="Run 列表",
        tag="v2-runs",
        wave="WP2",
        authority=_AUTHORITY.format(number="18"),
        implemented=False,
        success_status=HTTPStatus.OK,
        response_kind=ResponseKind.JSON,
        response_model=RunSummaryPage,
        error_statuses=ERR_READ_LIST,
        security=SecurityMode.BEARER,
        query_params=_RUN_FILTER_QUERY,
        extra_errors=(EXTRA_SERVICE_503,),
    ),
    DeclaredOperation(
        number="19",
        method="GET",
        path=f"{_P}runs/{{run_id}}",
        operation_id="getRun",
        summary="Run 详情（状态机状态、fingerprint）",
        tag="v2-runs",
        wave="WP2",
        authority=_AUTHORITY.format(number="19"),
        implemented=False,
        success_status=HTTPStatus.OK,
        response_kind=ResponseKind.JSON,
        response_model=RunDetail,
        error_statuses=ERR_READ_BY_ID,
        security=SecurityMode.BEARER,
        extra_errors=(EXTRA_SERVICE_503,),
    ),
    DeclaredOperation(
        number="20",
        method="POST",
        path=f"{_P}runs/{{run_id}}/cancel",
        operation_id="cancelRun",
        summary="取消（幂等；queued/running 语义归 state-machines.md）",
        tag="v2-runs",
        wave="WP2",
        authority=_AUTHORITY.format(number="20"),
        implemented=False,
        success_status=HTTPStatus.OK,
        response_kind=ResponseKind.JSON,
        response_model=RunDetail,
        error_statuses=ERR_CONFLICT_READ,
        security=SecurityMode.BEARER,
        extra_errors=(EXTRA_FORBIDDEN, EXTRA_SERVICE_503),
    ),
    DeclaredOperation(
        number="21",
        method="GET",
        path=f"{_P}runs/{{run_id}}/result",
        operation_id="getRunResult",
        summary="Result 读取（按 kind 分型；无隐式 latest——只经显式 run_id）",
        tag="v2-runs",
        wave="WP2（结构）；内容 WP3～WP5",
        authority=_AUTHORITY.format(number="21"),
        implemented=False,
        success_status=HTTPStatus.OK,
        response_kind=ResponseKind.JSON,
        response_model=ResultDetail,
        error_statuses=ERR_READ_BY_ID,
        security=SecurityMode.BEARER,
        extra_errors=(EXTRA_SERVICE_503,),
    ),
    DeclaredOperation(
        number="22",
        method="GET",
        path=f"{_P}runs/{{run_id}}/candidates",
        operation_id="listRunCandidates",
        summary="explore 候选分页（comparison set 语义）",
        tag="v2-runs",
        wave="WP4（载荷与分页语义归 WP4）",
        authority=_AUTHORITY.format(number="22"),
        implemented=False,
        success_status=HTTPStatus.OK,
        response_kind=ResponseKind.JSON,
        response_model=CandidateEvaluationPage,
        error_statuses=ERR_READ_BY_ID,
        security=SecurityMode.BEARER,
        query_params=PageQuery,
    ),
)

ARTIFACT_OPERATIONS: Final[tuple[DeclaredOperation, ...]] = (
    DeclaredOperation(
        number="23",
        method="GET",
        path=f"{_P}artifacts",
        operation_id="listArtifacts",
        summary="交付物列表",
        tag="v2-artifacts",
        wave="WP5",
        authority=_AUTHORITY.format(number="23"),
        implemented=False,
        success_status=HTTPStatus.OK,
        response_kind=ResponseKind.JSON,
        response_model=ArtifactSummaryPage,
        error_statuses=ERR_READ_LIST,
        security=SecurityMode.BEARER,
        query_params=_ARTIFACT_FILTER_QUERY,
    ),
    DeclaredOperation(
        number="24",
        method="GET",
        path=f"{_P}artifacts/{{artifact_id}}",
        operation_id="getArtifact",
        summary="ArtifactDescriptor 读取",
        tag="v2-artifacts",
        wave="WP5",
        authority=_AUTHORITY.format(number="24"),
        implemented=False,
        success_status=HTTPStatus.OK,
        response_kind=ResponseKind.JSON,
        response_model=ArtifactDetail,
        error_statuses=ERR_READ_BY_ID,
        security=SecurityMode.BEARER,
    ),
    DeclaredOperation(
        number="25",
        method="GET",
        path=f"{_P}artifacts/{{artifact_id}}/content",
        operation_id="downloadArtifactContent",
        summary="产物文件下载（binary；服务端 formal gate fail closed+来源校验）",
        tag="v2-artifacts",
        wave="WP5",
        authority=_AUTHORITY.format(number="25"),
        implemented=False,
        success_status=HTTPStatus.OK,
        response_kind=ResponseKind.BINARY,
        response_model=None,
        error_statuses=ERR_CONFLICT_READ,
        security=SecurityMode.BEARER,
    ),
    DeclaredOperation(
        number="26",
        method="GET",
        path=f"{_P}artifacts/{{artifact_id}}/audit-download",
        operation_id="downloadArtifactAuditView",
        summary="验证撤回产物的审计视图下载（持续撤回标识）",
        tag="v2-artifacts",
        wave="WP5（行为规格归 evaluation-verification-artifact-schemas.md）",
        authority=_AUTHORITY.format(number="26"),
        implemented=False,
        success_status=HTTPStatus.OK,
        response_kind=ResponseKind.BINARY,
        response_model=None,
        error_statuses=ERR_READ_BY_ID,
        security=SecurityMode.BEARER,
    ),
)

#: WP2-b2（ADR-041）#37：Run kind 选项登记（选项组；装配序在 META 之后）
OPTIONS_OPERATIONS: Final[tuple[DeclaredOperation, ...]] = (
    DeclaredOperation(
        number="37",
        method="POST",
        path=f"{_P}projects/{{project_id}}/run-options",
        operation_id="registerRunOptions",
        summary="登记 Run kind 选项（四 kind 判别联合请求体；幂等键头；BlobRef 回执）",
        tag="v2-runs",
        wave="WP2（登记/校验语义归 B5；限额初值待 B10 实测复核）",
        authority="WP2-b2 D2/D3=B（ADR-041；wp2/b2-design/design.md §1 #37）",
        implemented=False,
        request_model=RegisterRunOptionsRequest,
        request_max_bytes=OPTIONS_MAX_BODY_BYTES,
        success_status=HTTPStatus.OK,
        response_kind=ResponseKind.JSON,
        response_model=BlobRef,
        error_statuses=ERR_CREATE_NESTED,
        security=SecurityMode.BEARER,
        header_params=(IdempotencyKeyHeader,),
        response_headers=(IdempotencyReplayedHeader,),
        extra_errors=(EXTRA_FORBIDDEN, EXTRA_RATE_LIMITED, EXTRA_SERVICE_503),
        description=(
            "登记 Run kind 选项并取得 CAS 回执（命令回执而非业务读模型，可整体"
            "赋给 #17 RunCreateRequest 的 input_snapshot.kind_options_ref）。"
            "首批受支持 (kind, schema_version)＝calculate/explore/spatial/export"
            " 各 1.0.0，未知版本拒绝。请求体＝四 kind 判别联合本身（各行必有"
            " schema_version 与 kind，额外字段拒绝、可空槽显式 null）；仅接收"
            " application/json 原始 JSON——PUT bytes、multipart、路径与 URL"
            " 传参、客户端声明的外层摘要/项目/大小/任意扩展字典均不接收；原始"
            "字节上限 65536（identity 与规范化输出均受限，读流中累计）。服务端"
            "重算 canonical 摘要并 CAS 安全发布；登记不启动 worker、不授予"
            " formal/云执行权。"
        ),
    ),
)
