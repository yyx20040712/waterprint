"""OpenAPI 声明清单基座：契约常量、操作声明类型、参数/头规格与安全档（WP1-b1 S4b）。

输入:  api-contract §1（OpenAPI 版本）、§4.1～§4.2（路径前缀/tag/清单规模）、§5
       （安全声明）、§7（info.version）；events §5.2（错误码→HTTP 映射）、§6.1
       与 §7.1（幂等键/条件保存头）；integration-notes §7.5（H-O04 分页上限）
输出:  契约常量；DeclaredOperation 与参数/头规格类型；ResponseKind／SecurityMode；
       错误档组合与八个具名参数/头实例；OpenapiContractError
"""

# ══════════════════════════════════════════════════════════════════
# 规格说明（WP1-b1 S4b，2026-11-24；api-contract §1/§4～§7；events §5～§7；
# 主控裁定 C-14 Q5～Q8/Q12/Q13）
#
# 【公开接口】32 名（TOML 登记；check_structure 双向校验）
#   契约常量：API_VERSION（入库件 info.version，单一来源）、OPENAPI_VERSION
#     （3.2.0——AC-1；WP2-b1 C-15/D1 迁移：3.1.1 的 Media Type Object 不允许
#     itemSchema、3.2 正式定义，SSE 声明形状原样保留）、V2_PATH_PREFIX（/api/v2/）、
#     V2_TAGS（九个 tag）、
#     EXPECTED_DECLARED_OPERATIONS／EXPECTED_DECLARED_PATHS（清单轴 37／32）、
#     REQUIRED_SECURITY_SCHEMES（新段只引用、不自带的两个安全方案名）、
#     PAGE_DEFAULT_LIMIT／PAGE_MAX_LIMIT（分页上限）、ID_SCHEMA（L0 Id 的
#     JSON Schema——路径参数与查询过滤共用）。
#   声明类型：DeclaredOperation（frozen dataclass，一条声明操作）；
#     QueryParamSpec／HeaderParamSpec／ResponseHeaderSpec（frozen dataclass）。
#   枚举：ResponseKind（json／sse／binary）、SecurityMode（两个安全档）。
#   错误档组合（方案 §3.2「错误状态码」列的字母组，域件共用）：ERR_CREATE、
#     ERR_CREATE_NESTED、ERR_READ_LIST、ERR_READ_BY_ID、ERR_CONFLICT_READ、
#     ERR_EVENT_STREAM、ERR_META。
#   具名参数/头：IdempotencyKeyHeader、IfMatchHeader、EtagResponseHeader、
#     IdempotencyReplayedHeader、CursorParam、LimitParam、AfterSeqParam、
#     PageQuery（＝CursorParam＋LimitParam）。
#   异常：OpenapiContractError（清单/合并契约违反；定义于本件，其余件 import）。
#
# 【行为规格】
#   R1 版本：入库件 info.version＝API_VERSION（SemVer，契约变更流程升版）；
#      运行期 FastAPI(version=...) 不在本件管辖（Q11——双时态说明归 S6）。
#   R2 成功码：一律 200；仅清单各自指定（#17＝202，events §6.2）。
#   R3 分页：limit＝integer，minimum 1、default 100、maximum 1000（H-O04
#      主控批准 2026-11-23——integration-notes §7.5）；cursor 可选无默认值；
#      after_seq≥0 不设默认值（两者缺省＝只收 live，events §4.1）。
#   R4 错误档（events §5.2）：A＝401 全部；V＝422 有路径/查询/请求体者；
#      M＝400 有 JSON 请求体者；N＝404 按 ID 寻址或请求体内含资源引用者；
#      C＝409（带幂等键的创建与条件保存、取消、事件流、正式下载）；I＝500
#      全部；U＝502 仅 #32。403／429／503 本波不声明（Q7）。状态码一律经
#      http.HTTPStatus 成员表达。
#   R5 安全（api-contract §5；AC-6）：逐操作显式 security；BEARER＝
#      [{httpBearer}]，BEARER_OR_SSE_TOKEN_QUERY＝[{httpBearer},{sseTokenQuery}]
#      （OR 语义）；新主干公开例外清单＝空；token 查询参数只经安全方案表达。
#   R6 幂等键（events §6.1；Q12）：全部创建类 POST 必填 Idempotency-Key
#      （格式＝canonical UUIDv4 小写连字符，与 L0 Id 的 schema 同形）；
#      #20 取消不设。
#   R7 条件保存（events §7.1；Q13）：#6/#11/#15 请求头 If-Match（可选——
#      首次发布可省略；文法＝RFC 9110 强 entity-tag）与响应头 ETag（必填）
#      ＋Idempotency-Replayed（可选，重放标记）。读面不声明 ETag。
#   R8 数值声明面（C-14 追裁）：本件是 server 侧契约常量的唯一数值声明面
#      （scripts/check_magic_numbers.py WHITELIST_DECLARATION 精确登记）；
#      其余八件与 main.py 不新增白名单外数值字面量，也不以乘积/和式伪装。
#   R9 本件是数据基座，不是路由表：不挂路由、不 import fastapi、不 import
#      waterprint.registry；声明值只被清单域件与 openapi_schema 消费。
#
# 【测试要求】core/tests/server_contracts/test_openapi_catalog.py（server uv
#   显式执行）。
# 【参照】api-contract §1/§4～§7；events §4.1/§5.2/§6.1/§7.1；C-14
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from http import HTTPStatus
from typing import Any, Final

from pydantic import BaseModel, TypeAdapter
from waterprint.contracts.schema_common import Cursor, Id

__all__ = [
    "API_VERSION",
    "ERR_CONFLICT_READ",
    "ERR_CREATE",
    "ERR_CREATE_NESTED",
    "ERR_EVENT_STREAM",
    "ERR_META",
    "ERR_READ_BY_ID",
    "ERR_READ_LIST",
    "EXPECTED_DECLARED_OPERATIONS",
    "EXPECTED_DECLARED_PATHS",
    "ID_SCHEMA",
    "OPENAPI_VERSION",
    "PAGE_DEFAULT_LIMIT",
    "PAGE_MAX_LIMIT",
    "REQUIRED_SECURITY_SCHEMES",
    "V2_PATH_PREFIX",
    "V2_TAGS",
    "AfterSeqParam",
    "CursorParam",
    "DeclaredOperation",
    "EtagResponseHeader",
    "HeaderParamSpec",
    "IdempotencyKeyHeader",
    "IdempotencyReplayedHeader",
    "IfMatchHeader",
    "LimitParam",
    "OpenapiContractError",
    "PageQuery",
    "QueryParamSpec",
    "ResponseHeaderSpec",
    "ResponseKind",
    "SecurityMode",
]

#: 入库件 info.version（api-contract §7：SemVer，导出器自单一常量写入）
API_VERSION: Final[str] = "2.0.0"
#: 文档 OpenAPI 版本（api-contract AC-1；WP2-b1 C-15/D1 迁移 3.1.1→3.2.0——
#: OAS 3.1.1 media-type $defs 以 unevaluatedProperties:false 拒绝 itemSchema，
#: 3.2 正式定义之；两条 SSE 声明形状不变）
OPENAPI_VERSION: Final[str] = "3.2.0"
#: 新主干路径前缀（api-contract §4.1：与旧 16 前缀零交集）
V2_PATH_PREFIX: Final[str] = "/api/v2/"
#: 九个 tag（api-contract §4.1：v2-<资源名>；C-14 Q8——每操作恰一个）
V2_TAGS: Final[tuple[str, ...]] = (
    "v2-projects",
    "v2-process-designs",
    "v2-cases",
    "v2-site-layouts",
    "v2-runs",
    "v2-artifacts",
    "v2-events",
    "v2-ai",
    "v2-meta",
)
# 清单轴规模（api-contract §4.2：36 编号行＝37 操作，#30 含两个 GET；
# 32 条新路径＝37 操作减去 5 条双方法路径）——独立期望，不由清单派生
EXPECTED_DECLARED_OPERATIONS: Final[int] = 37
EXPECTED_DECLARED_PATHS: Final[int] = 32
# 分页上限（H-O04/IP-O04：分页默认 100／最大 1000——主控批准 2026-11-23，
# integration-notes §7.5；C-14 Q6）
PAGE_DEFAULT_LIMIT: Final[int] = 100
PAGE_MAX_LIMIT: Final[int] = 1000
#: 新段引用的安全方案名——必须已在反射面 securitySchemes 中（新段不自带定义）
REQUIRED_SECURITY_SCHEMES: Final[tuple[str, ...]] = ("httpBearer", "sseTokenQuery")
#: L0 Id 的 JSON Schema（UUIDv4 小写连字符）——路径参数与查询过滤共用
ID_SCHEMA: Final[dict[str, Any]] = TypeAdapter(Id).json_schema()


class OpenapiContractError(ValueError):
    """清单或合并契约违反（fail closed；消息列出相撞项或违反项）。"""


class ResponseKind(StrEnum):
    """成功响应形态（api-contract §4.2：除 SSE/下载外全部 application/json）。"""

    JSON = "json"
    SSE = "sse"
    BINARY = "binary"


class SecurityMode(StrEnum):
    """安全档（api-contract §5）。"""

    BEARER = "bearer"
    BEARER_OR_SSE_TOKEN_QUERY = "bearer_or_sse_token_query"


@dataclass(frozen=True)
class QueryParamSpec:
    """查询参数声明：schema 为 JSON Schema 字典；required 缺省 False。"""

    name: str
    schema: dict[str, Any]
    required: bool = False
    description: str = ""


@dataclass(frozen=True)
class HeaderParamSpec:
    """请求头声明（结构同 QueryParamSpec；in 由消费方置 header）。"""

    name: str
    schema: dict[str, Any]
    required: bool = False
    description: str = ""


@dataclass(frozen=True)
class ResponseHeaderSpec:
    """响应头声明（OpenAPI Response Object 的 headers 成员）。"""

    name: str
    schema: dict[str, Any]
    required: bool = False
    description: str = ""


@dataclass(frozen=True)
class DeclaredOperation:
    """一条声明操作（api-contract §4.2 的一行；#30 拆为两条）。

    字段即契约登记项：定位（number/method/path/operation_id）、文案
    （summary/tag）、波次与授权锚（wave/authority）、实现标记（implemented）、
    成功响应（success_status/response_kind/response_model）、错误集
    （error_statuses）与安全档（security）；输入面与响应头带空缺省——
    request_model（GET 与无体 POST 为 None）、query_params、header_params、
    response_headers。路径参数不登记——由 path 模板的 {name} 自动生成。
    """

    number: str
    method: str
    path: str
    operation_id: str
    summary: str
    tag: str
    wave: str
    authority: str
    implemented: bool
    success_status: HTTPStatus
    response_kind: ResponseKind
    response_model: type[BaseModel] | None
    error_statuses: tuple[HTTPStatus, ...]
    security: SecurityMode
    request_model: type[BaseModel] | None = None
    query_params: tuple[QueryParamSpec, ...] = ()
    header_params: tuple[HeaderParamSpec, ...] = ()
    response_headers: tuple[ResponseHeaderSpec, ...] = ()


# 错误档字母（方案 §3.1）——状态码经 HTTPStatus 成员表达
_AUTHENTICATION: Final[HTTPStatus] = HTTPStatus.UNAUTHORIZED  # A：全部操作
_VALIDATION: Final[HTTPStatus] = HTTPStatus.UNPROCESSABLE_ENTITY  # V：有输入面
_MALFORMED: Final[HTTPStatus] = HTTPStatus.BAD_REQUEST  # M：有 JSON 请求体
_NOT_FOUND: Final[HTTPStatus] = HTTPStatus.NOT_FOUND  # N：按 ID 寻址/资源引用
_CONFLICT: Final[HTTPStatus] = HTTPStatus.CONFLICT  # C：并发/状态/幂等冲突
_INTERNAL: Final[HTTPStatus] = HTTPStatus.INTERNAL_SERVER_ERROR  # I：全部操作
_UPSTREAM: Final[HTTPStatus] = HTTPStatus.BAD_GATEWAY  # U：仅 #32

#: M,A,C,V,I——顶层创建（#1）
ERR_CREATE: Final[tuple[HTTPStatus, ...]] = (
    _MALFORMED, _AUTHENTICATION, _CONFLICT, _VALIDATION, _INTERNAL,
)
#: M,A,N,C,V,I——挂在具名父资源下的创建与条件保存发布
ERR_CREATE_NESTED: Final[tuple[HTTPStatus, ...]] = (
    _MALFORMED, _AUTHENTICATION, _NOT_FOUND, _CONFLICT, _VALIDATION, _INTERNAL,
)
#: A,V,I——无路径 ID 的列表读
ERR_READ_LIST: Final[tuple[HTTPStatus, ...]] = (_AUTHENTICATION, _VALIDATION, _INTERNAL)
#: A,N,V,I——按 ID 寻址的读
ERR_READ_BY_ID: Final[tuple[HTTPStatus, ...]] = (
    _AUTHENTICATION, _NOT_FOUND, _VALIDATION, _INTERNAL,
)
#: A,N,C,V,I——带 409 语义的读/命令（取消、事件流、正式下载）
ERR_CONFLICT_READ: Final[tuple[HTTPStatus, ...]] = (
    _AUTHENTICATION, _NOT_FOUND, _CONFLICT, _VALIDATION, _INTERNAL,
)
#: A,N,V,I,U——AI Turn 流式推送（#32：502 仅此一处）
ERR_EVENT_STREAM: Final[tuple[HTTPStatus, ...]] = (
    _AUTHENTICATION, _NOT_FOUND, _VALIDATION, _INTERNAL, _UPSTREAM,
)
#: A,I——无输入面的握手（#36）
ERR_META: Final[tuple[HTTPStatus, ...]] = (_AUTHENTICATION, _INTERNAL)

_STRONG_ETAG_DESCRIPTION: Final[str] = (
    "RFC 9110 §8.8.3 强 entity-tag：双引号包裹、内部至少一个 ASCII 字符；"
    "禁止 *、弱校验值与多值（events §7.1）"
)

#: 查询 cursor（可选，无默认值；不透明游标）
CursorParam: Final[QueryParamSpec] = QueryParamSpec(
    "cursor", TypeAdapter(Cursor).json_schema(), description="分页游标（上一页 next_cursor）"
)
#: 查询 limit（有默认值即在 schema 写 default——K2）
LimitParam: Final[QueryParamSpec] = QueryParamSpec(
    "limit",
    {
        "type": "integer",
        "minimum": 1,  # 非空页
        "maximum": PAGE_MAX_LIMIT,
        "default": PAGE_DEFAULT_LIMIT,
    },
    description=f"每页条数（1～{PAGE_MAX_LIMIT}，缺省 {PAGE_DEFAULT_LIMIT}）",
)
#: 查询 after_seq（≥0，不设默认值——缺省与 0 语义不同，events §4.1）
AfterSeqParam: Final[QueryParamSpec] = QueryParamSpec(
    "after_seq", {"type": "integer", "minimum": 0}, description="补发该序号之后的持久事件"
)
#: cursor 分页查询对
PageQuery: Final[tuple[QueryParamSpec, ...]] = (CursorParam, LimitParam)

#: 请求头 Idempotency-Key（必填；格式与 L0 Id 同形——events §6.1）
IdempotencyKeyHeader: Final[HeaderParamSpec] = HeaderParamSpec(
    "Idempotency-Key", ID_SCHEMA, required=True, description="幂等键：canonical UUIDv4 小写连字符"
)
#: 请求头 If-Match（可选：首次发布可省略——events §7.1）
IfMatchHeader: Final[HeaderParamSpec] = HeaderParamSpec(
    "If-Match", {"type": "string"}, description=_STRONG_ETAG_DESCRIPTION
)
#: 响应头 ETag（必填：本次读写的 base_version_token——events §7.1）
EtagResponseHeader: Final[ResponseHeaderSpec] = ResponseHeaderSpec(
    "ETag", {"type": "string"}, required=True, description="版本头基线 token（强 entity-tag）"
)
#: 响应头 Idempotency-Replayed（可选：命中已存结果时为 true——events §6.1）
IdempotencyReplayedHeader: Final[ResponseHeaderSpec] = ResponseHeaderSpec(
    "Idempotency-Replayed", {"type": "boolean"}, description="重放标记：true＝返回已存结果"
)
