"""OpenAPI 声明清单基座：契约常量、操作声明类型、参数/头规格与安全档（WP1-b1 S4b）。

输入:  api-contract §1（OpenAPI 版本）、§4.1～§4.2（路径前缀/tag/清单规模）、§5
       （安全声明）、§7（info.version）；events §5.2（错误码→HTTP 映射）、§6.1
       与 §7.1（幂等键/条件保存头）；integration-notes §7.5（H-O04 分页上限）
输出:  契约常量；DeclaredOperation 与参数/头规格类型；ResponseKind／SecurityMode；
       错误档组合与八个具名参数/头实例；OpenapiContractError
"""

# ══════════════════════════════════════════════════════════════════
# 规格说明（WP1-b1 S4b，2026-11-24；api-contract §1/§4～§7；events §5～§7；
# 主控裁定 C-14；WP2-b2 D2/D3=B 扩展 2026-12-10——ADR-041）
#
# 【公开接口】47 名（TOML 登记；check_structure 双向校验）
#   契约常量：API_VERSION（入库件 info.version，单一来源；WP2-b2 裁决＝3.0.0）、
#     OPENAPI_VERSION（3.2.0——AC-1；WP2-b1 C-15/D1 迁移：3.1.1 的 Media Type
#     Object 不允许 itemSchema、3.2 正式定义，SSE 声明形状原样保留）、
#     V2_PATH_PREFIX（/api/v2/）、V2_TAGS（十个 tag——WP2-b2 增 v2-settings）、
#     EXPECTED_DECLARED_OPERATIONS／EXPECTED_DECLARED_PATHS（清单轴 40／34）、
#     REQUIRED_SECURITY_SCHEMES（新段只引用、不自带的两个安全方案名）、
#     PAGE_DEFAULT_LIMIT／PAGE_MAX_LIMIT（分页上限）、ID_SCHEMA（L0 Id 的
#     JSON Schema——路径参数与查询过滤共用）、OPTIONS_MAX_BODY_BYTES／
#     SETTINGS_MAX_BODY_BYTES（#37/#39 请求体原始字节上限——WP2-b2 拟初值）。
#   声明类型：DeclaredOperation（frozen dataclass，一条声明操作）；
#     QueryParamSpec／HeaderParamSpec／ResponseHeaderSpec（frozen dataclass）；
#     ErrorStatusSpec（WP2-b2 §2 新增错误状态：逐操作允许码＋响应头）、
#     ErrorExampleSpec（WP2-b2 §3：发布 409 首发竞争示例）、
#     RequestUnionSpec（WP2-b2 #37/#39：命名判别联合请求根）、
#     EditRepresentationSpec（D3=B：同 URI text/plain 编辑基线表示）。
#   枚举：ResponseKind（json／sse／binary）、SecurityMode（两个安全档）。
#   错误档组合（方案 §3.2「错误状态码」列的字母组，域件共用）：ERR_CREATE、
#     ERR_CREATE_NESTED、ERR_READ_LIST、ERR_READ_BY_ID、ERR_CONFLICT_READ、
#     ERR_EVENT_STREAM、ERR_META；WP2-b2 §2 新增状态档（逐操作并入，不进
#     旧七档）：EXTRA_FORBIDDEN、EXTRA_RATE_LIMITED、EXTRA_SERVICE_503、
#     EXTRA_RUN_SERVICE_503（含 worker_unavailable——仅 #17）。
#   具名参数/头：IdempotencyKeyHeader、IfMatchHeader、EtagResponseHeader、
#     IdempotencyReplayedHeader、EtagEditResponseHeader（D3：仅 text/plain
#     变体必有）、VaryResponseHeader（D3：Accept＋Origin 合并）、
#     RetryAfterResponseHeader（429 必带）、RetryAfterOptionalResponseHeader
#     （503 可选）、CacheControlNoStoreResponseHeader（设置面不缓存）、
#     CursorParam、LimitParam、AfterSeqParam、
#     PageQuery（＝CursorParam＋LimitParam）；EDIT_REPRESENTATION（D3 声明）。
#   异常：OpenapiContractError（清单/合并契约违反；定义于本件，其余件 import）。
#
# 【行为规格】
#   R1 版本：入库件 info.version＝API_VERSION（SemVer，契约变更流程升版；
#      WP2-b2 用户裁决 3.0.0，与 ApiMeta.api_version Literal/制品 api_version
#      联动）；运行期 FastAPI(version=...) 不在本件管辖（Q11——双时态说明归 S6）。
#   R2 成功码：一律 200；仅清单各自指定（#17＝202，events §6.2）。
#   R3 分页：limit＝integer，minimum 1、default 100、maximum 1000（H-O04
#      主控批准 2026-11-23——integration-notes §7.5）；cursor 可选无默认值；
#      after_seq≥0 不设默认值（两者缺省＝只收 live，events §4.1）。
#   R4 错误档（events §5.2）：A＝401 全部；V＝422 有路径/查询/请求体者；
#      M＝400 有 JSON 请求体者；N＝404 按 ID 寻址或请求体内含资源引用者；
#      C＝409（带幂等键的创建与条件保存、取消、事件流、正式下载）；I＝500
#      全部；U＝502 仅 #32。403／429／503 按 WP2-b2 §2 精确集合逐操作以
#      EXTRA_* 并入（403 不列 cloud_blocked、普通 503 不列 worker_unavailable），
#      不改旧七档、不新增 L0 枚举。状态码一律经 http.HTTPStatus 成员表达。
#   R5 安全（api-contract §5；AC-6）：逐操作显式 security；BEARER＝
#      [{httpBearer}]，BEARER_OR_SSE_TOKEN_QUERY＝[{httpBearer},{sseTokenQuery}]
#      （OR 语义）；新主干公开例外清单＝空；token 查询参数只经安全方案表达。
#   R6 幂等键（events §6.1；Q12）：全部创建类 POST 必填 Idempotency-Key
#      （格式＝canonical UUIDv4 小写连字符，与 L0 Id 的 schema 同形）；
#      #20 取消不设；#37/#39 同（WP2-b2）。
#   R7 条件保存（events §7.1；Q13）：#6/#11/#15 请求头 If-Match（可选——
#      首次发布可省略；文法＝RFC 9110 强 entity-tag）与响应头 ETag（必填）
#      ＋Idempotency-Replayed（可选，重放标记）。读面不声明 ETag——例外＝
#      D3=B 的三个授权详情 GET：text/plain 编辑变体必有 ETag（可原样回送
#      发布 If-Match），默认 JSON 变体不发送（headers.ETag required=false）。
#   R8 数值声明面（C-14 追裁）：本件是 server 侧契约常量的唯一数值声明面
#      （docs/architecture.md §4.3 精确声明文件表在册——原
#      check_magic_numbers WHITELIST_DECLARATION 登记，2026-12-11 宪法收敛
#      批迁至该表）；其余八件与 main.py 不新增允许集外数值字面量，
#      也不以乘积/和式伪装。
#      WP2-b2 增两常量（§1 拟初值，B10 实测后改公开边界须再走变更流程）：
#      OPTIONS_MAX_BODY_BYTES=65536／SETTINGS_MAX_BODY_BYTES=32768。
#      b3 整改 m4 增两 municipal 存储声明数值（真源链：§4.3 表行预算满，
#      在既有声明面本件登记并于此注明——MUNICIPAL_READ_LIMIT_BYTES 与
#      settings.max_upload_mb 缺省 10 同值口径（MiB 读流累计上限）；
#      MUNICIPAL_CURSOR_MAX_CHARS 为游标负载＋MAC 远上限，消费面＝
#      municipal_wire / municipal_keyset）。
#   R9 本件是数据基座，不是路由表：不挂路由、不 import fastapi、不 import
#      waterprint.registry；声明值只被清单域件与 openapi_schema 消费。
#
# 【测试要求】core/tests/server_contracts/test_openapi_catalog.py 与
#   test_wp2_b2_contract.py（server uv 显式执行）。
# 【参照】api-contract §1/§4～§7；events §4.1/§5.2/§6.1/§7.1；C-14；
#   ADR-041；.zcode dev-troupe wp2/b2-design/design.md §1～§3/§6
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from http import HTTPStatus
from typing import Any, Final

from pydantic import BaseModel, TypeAdapter
from waterprint.contracts.error_catalog import ErrorCode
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
    "EXTRA_FORBIDDEN",
    "EXTRA_RATE_LIMITED",
    "EXTRA_RUN_SERVICE_503",
    "EXTRA_SERVICE_503",
    "ID_SCHEMA",
    "MUNICIPAL_CURSOR_MAX_CHARS",
    "MUNICIPAL_READ_LIMIT_BYTES",
    "OPENAPI_VERSION",
    "OPTIONS_MAX_BODY_BYTES",
    "PAGE_DEFAULT_LIMIT",
    "PAGE_MAX_LIMIT",
    "REQUIRED_SECURITY_SCHEMES",
    "SETTINGS_MAX_BODY_BYTES",
    "V2_PATH_PREFIX",
    "V2_TAGS",
    "AfterSeqParam",
    "CacheControlNoStoreResponseHeader",
    "CursorParam",
    "DeclaredOperation",
    "EditRepresentation",
    "EditRepresentationSpec",
    "ErrorExampleSpec",
    "ErrorStatusSpec",
    "EtagEditResponseHeader",
    "EtagResponseHeader",
    "HeaderParamSpec",
    "IdempotencyKeyHeader",
    "IdempotencyReplayedHeader",
    "IfMatchHeader",
    "LimitParam",
    "OpenapiContractError",
    "PageQuery",
    "QueryParamSpec",
    "RequestUnionSpec",
    "ResponseHeaderSpec",
    "ResponseKind",
    "RetryAfterOptionalResponseHeader",
    "RetryAfterResponseHeader",
    "SecurityMode",
    "VaryResponseHeader",
]

#: 入库件 info.version（api-contract §7：SemVer，导出器自单一常量写入；
#: WP2-b2 用户裁决 3.0.0——§5：与 ApiMeta.api_version Literal/制品 api_version
#: 联动，不改 /api/v2、事件 schema_version、legacy 面）
API_VERSION: Final[str] = "3.0.0"
#: 文档 OpenAPI 版本（api-contract AC-1；WP2-b1 C-15/D1 迁移 3.1.1→3.2.0——
#: OAS 3.1.1 media-type $defs 以 unevaluatedProperties:false 拒绝 itemSchema，
#: 3.2 正式定义之；两条 SSE 声明形状不变）
OPENAPI_VERSION: Final[str] = "3.2.0"
#: 新主干路径前缀（api-contract §4.1：与旧 16 前缀零交集）
V2_PATH_PREFIX: Final[str] = "/api/v2/"
#: 十个 tag（api-contract §4.1：v2-<资源名>；C-14 Q8——每操作恰一个；
#: WP2-b2 增 v2-settings＝全局设置域 #38/#39）
V2_TAGS: Final[tuple[str, ...]] = (
    "v2-projects",
    "v2-process-designs",
    "v2-cases",
    "v2-site-layouts",
    "v2-runs",
    "v2-artifacts",
    "v2-events",
    "v2-ai",
    "v2-settings",
    "v2-meta",
)
# 清单轴规模（api-contract §4.2：36 编号行＝37 操作＋WP2-b2 #37～#39＝40 操作，
# #30 含两个 GET；34 条新路径＝40 操作减去 6 条双方法路径［5 旧＋settings 新增］）
# ——独立期望，不由清单派生
EXPECTED_DECLARED_OPERATIONS: Final[int] = 40
EXPECTED_DECLARED_PATHS: Final[int] = 34
# 分页上限（H-O04/IP-O04：分页默认 100／最大 1000——主控批准 2026-11-23，
# integration-notes §7.5；C-14 Q6）
PAGE_DEFAULT_LIMIT: Final[int] = 100
PAGE_MAX_LIMIT: Final[int] = 1000
#: #37 登记请求体原始字节上限（WP2-b2 §1 拟初值：identity 原始 JSON 与规范化
#: 输出均受限，读流中累计、不只信 Content-Length；B10 实测后改公开边界须再走
#: 契约变更流程——非既有业务政策推导值）
OPTIONS_MAX_BODY_BYTES: Final[int] = 65536
#: #39 设置写请求体原始字节上限（WP2-b2 §1 拟初值；同上）
SETTINGS_MAX_BODY_BYTES: Final[int] = 32768
#: municipal 原始线正文读流累计上限（＝settings.max_upload_mb 缺省 10 的 MiB 口径；
#: §4.3 声明面登记——表行预算满，真源链注本件规格头 R8；消费面＝municipal_wire）
MUNICIPAL_READ_LIMIT_BYTES: Final[int] = 10 * 2**20
#: municipal 游标负载有界解码上限（负载＋MAC 的远上限——防长串资源耗尽；消费面
#: ＝municipal_keyset；同 §4.3 声明面登记，真源链注规格头 R8）
MUNICIPAL_CURSOR_MAX_CHARS: Final[int] = 2**2 * 10**3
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
class ErrorStatusSpec:
    """Q7 新增错误状态档（WP2-b2 §2）：逐操作并入的状态＋允许码＋响应头。

    codes 须为 L0 ErrorCode 成员且经 ERROR_HTTP_STATUS 映射到本状态
    （validate_catalog 校验每码相符）；403 不列 cloud_blocked、普通 503 不列
    worker_unavailable——由逐操作登记精确承载，不由全目录反查派生。
    """

    status: HTTPStatus
    codes: tuple[ErrorCode, ...]
    headers: tuple[ResponseHeaderSpec, ...] = ()


@dataclass(frozen=True)
class ErrorExampleSpec:
    """错误响应示例（WP2-b2 §3）：仅在登记状态的 application/json 媒体上追加 examples。

    不以示例替换或抵扣 schema $ref——示例只是原 ErrorEnvelope 引用旁的
    firstPublishRace 完整脱敏十字段（expected_base 恰零长诊断串）。
    """

    status: HTTPStatus
    name: str
    value: dict[str, Any]


@dataclass(frozen=True)
class RequestUnionSpec:
    """命名判别联合请求根（WP2-b2 #37/#39）：判别联合本身即请求体。

    成员为严格 pydantic 模型类且判别字段为必填单值 Literal；openapi_schema
    据此组装 {oneOf: [成员 $ref], discriminator}——不包 options/actions
    包装对象（§1：#37 的请求不是通用上传包装）。
    """

    name: str
    discriminator: str
    members: tuple[type[BaseModel], ...]


@dataclass(frozen=True)
class EditRepresentationSpec:
    """同 URI 编辑基线表示（D3=B；WP2-b2 §3）：详情 GET 的 text/plain 变体。

    仅 Accept: text/plain 明确优先时选择；响应必有 ETag（该不可变版本基线的
    强 entity-tag，可原样回送对应发布的 If-Match）；默认 JSON 变体不发送该
    ETag——OpenAPI 公共 header 表无法表达「仅某一媒体必有」，以 required=false
    ＋描述＋两变体真实 HTTP 断言承载（B3 波验收）。
    """

    media_type: str
    body_schema: dict[str, Any]
    description: str


@dataclass(frozen=True)
class DeclaredOperation:
    """一条声明操作（api-contract §4.2 的一行；#30 拆为两条）。

    字段即契约登记项：定位（number/method/path/operation_id）、文案
    （summary/tag/description）、波次与授权锚（wave/authority）、实现标记
    （implemented）、成功响应（success_status/response_kind/response_model）、
    错误集（error_statuses＋extra_errors）与安全档（security）；输入面与响应头
    带空缺省——request_model（GET 与无体 POST 为 None；判别联合根为
    RequestUnionSpec）、request_max_bytes（requestBody.x-wp-max-body-bytes）、
    query_params、header_params、response_headers、extra_errors（WP2-b2 §2
    新增状态）、edit_representation（D3 编辑表示）。路径参数不登记——由 path
    模板的 {name} 自动生成。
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
    request_model: type[BaseModel] | RequestUnionSpec | None = None
    query_params: tuple[QueryParamSpec, ...] = ()
    header_params: tuple[HeaderParamSpec, ...] = ()
    response_headers: tuple[ResponseHeaderSpec, ...] = ()
    request_max_bytes: int | None = None
    description: str = ""
    extra_errors: tuple[ErrorStatusSpec, ...] = ()
    edit_representation: EditRepresentationSpec | None = None
    error_examples: tuple[ErrorExampleSpec, ...] = ()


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
#: 响应头 Retry-After（429 必带；十进制整秒——WP2-b2 §2）
RetryAfterResponseHeader: Final[ResponseHeaderSpec] = ResponseHeaderSpec(
    "Retry-After", {"type": "integer", "minimum": 1}, required=True,
    description="限流必带：十进制整秒，不小于下一次允许尝试的时间",
)
#: 响应头 Retry-After（503 可选：仅在可预测恢复时带；未知恢复时长不编造）
RetryAfterOptionalResponseHeader: Final[ResponseHeaderSpec] = ResponseHeaderSpec(
    "Retry-After", {"type": "integer", "minimum": 1},
    description="仅在可预测恢复时带：十进制整秒（WP2-b2 §2）",
)
#: 响应头 Cache-Control（#38/#39 设置读/写不缓存——WP2-b2 §1）
CacheControlNoStoreResponseHeader: Final[ResponseHeaderSpec] = ResponseHeaderSpec(
    "Cache-Control", {"type": "string"}, required=True,
    description="no-store——设置状态投影与只写命令回执不缓存",
)
#: 响应头 Vary（D3 三个授权详情 GET：Accept 协商＋CORS Origin 合并）
VaryResponseHeader: Final[ResponseHeaderSpec] = ResponseHeaderSpec(
    "Vary", {"type": "string"}, required=True,
    description="Accept（编辑表示协商）与 Origin（CORS）合并（WP2-b2 D3）",
)
#: 响应头 ETag（D3 三个授权详情 GET：仅 text/plain 编辑变体必有——required=false
#: ＋描述承载「仅某一媒体必有」，默认 JSON 变体不发送；可原样回送发布 If-Match）
EtagEditResponseHeader: Final[ResponseHeaderSpec] = ResponseHeaderSpec(
    "ETag", {"type": "string"}, required=False,
    description=(
        "仅 text/plain 编辑变体必有（默认 JSON 变体不发送）：该不可变版本基线的"
        "强 entity-tag，可原样回送对应发布操作的 If-Match（WP2-b2 D3）"
    ),
)
#: D3 编辑基线表示声明（三个授权详情 GET 的 200 增设 text/plain 变体）
EditRepresentation: Final[EditRepresentationSpec] = EditRepresentationSpec(
    media_type="text/plain",
    body_schema={"type": "string"},
    description=(
        "编辑基线表示：正文＝所请求的显式版本 ID（ASCII UUIDv4、无换行、"
        "identity 编码）；仅 Accept: text/plain 明确优先时选择，响应必有 ETag"
        "（该不可变版本基线的强 entity-tag，可原样回送对应发布操作的 If-Match）；"
        "默认 application/json 变体不发送该 ETag（WP2-b2 D3）"
    ),
)

# ── Q7 新增错误状态档（WP2-b2 §2 精确集合——逐操作以 extra_errors 并入，
#    不改上列七个旧基础错误档；允许码逐操作登记，不用全目录反查派生）────
#: 403 permission_denied：已认证但无对应写/设置权限；不列 cloud_blocked
#: （WP7 外发，本组不宣称；未知/不可见按 ID 读取统一 404 不泄露存在性）
EXTRA_FORBIDDEN: Final[ErrorStatusSpec] = ErrorStatusSpec(
    HTTPStatus.FORBIDDEN, (ErrorCode.PERMISSION_DENIED,),
)
#: 429 rate_limited：有界准入/限流拒绝新意图；必带 Retry-After（整秒）
EXTRA_RATE_LIMITED: Final[ErrorStatusSpec] = ErrorStatusSpec(
    HTTPStatus.TOO_MANY_REQUESTS, (ErrorCode.RATE_LIMITED,),
    headers=(RetryAfterResponseHeader,),
)
#: 503 storage_unavailable/service_reconciling：存储/SecretStore 不可服务或
#: 在线对账；Retry-After 仅可预测恢复时带（可选）；不列 worker_unavailable
EXTRA_SERVICE_503: Final[ErrorStatusSpec] = ErrorStatusSpec(
    HTTPStatus.SERVICE_UNAVAILABLE,
    (ErrorCode.STORAGE_UNAVAILABLE, ErrorCode.SERVICE_RECONCILING),
    headers=(RetryAfterOptionalResponseHeader,),
)
#: 503 含 worker_unavailable（仅 #17：有合法选项但生产无该 kind 执行能力/池
#: 暂不可用——拒绝新执行、零业务副作用；可恢复与未装能力分开 retryable）
EXTRA_RUN_SERVICE_503: Final[ErrorStatusSpec] = ErrorStatusSpec(
    HTTPStatus.SERVICE_UNAVAILABLE,
    (
        ErrorCode.STORAGE_UNAVAILABLE,
        ErrorCode.WORKER_UNAVAILABLE,
        ErrorCode.SERVICE_RECONCILING,
    ),
    headers=(RetryAfterOptionalResponseHeader,),
)
