"""municipal 原始线包装：原始头/URI/正文边界、可信鉴权与严格 JSON 绑定。

输入:  ASGI scope 原始字段（headers 原始 (bytes,bytes) 行、raw_path、原始
       query_string——构造映射/依赖解析/Pydantic 验证之前）；已匹配的
       DeclaredOperation；runtime 授权服务
输出:  MunicipalRoute（APIRoute 子类：get_route_handler 外层包装——仅已匹配
       municipal 操作，D−I 仍 404/405）；municipal_bearer（httpBearer 安全
       方案——反射 security 面）；WireInputs（state 暂存的原始输入与 L0
       指纹/幂等作用域）
"""

# ══════════════════════════════════════════════════════════════════
# 规格说明（WP2-B3 设计 §4.1——镜像测试 server/tests/wp2/test_idempotency.py
# 原始线三 nodeid 与 ST auth_visibility）
# 【H1】头名 ASCII 大小写无关在原始行上分组、构造映射前处理；指纹白名单
#   content-type/idempotency-key/if-match 与 Authorization 均单值消费——重复
#   即使同值也拒（白名单三头：POST=400 malformed_request／GET=422
#   validation_failed；Authorization 歧义恒 401 authentication_required，
#   读写均不验两个值中「碰巧有效」的一个）；单行 If-Match 多标签/弱/星/空由
#   L0 判 422（合法 opaque-tag 内逗号不是重复行）；其他未消费头无含义。
# 【正文】仅声明 JSON 媒体（application/json 或 +json）受理；不支持的
#   Content-Encoding 拒；按实际读取累计限制（Content-Length 在场核对等值，
#   分块同限）——不先无限缓冲；严格解析（重复键/坏 UTF-8→L0 canonical 422）
#   后交同一公开请求模型 model_validate（缓存原始字节，原生 typed endpoint
#   实际绑定同一数据）。
# 【H2】有键 POST 的原始 query 不经 parse_qs——原样交 L0 前像（?flag/空段/
#   坏转义→400；?flag= 有值为空；字面 + 不转空格；同名保序）。GET 只拒已
#   声明 query 单值歧义与越界（limit 1/100/1000 引用公开声明），无关参数
#   不解释、不冒 400（无指纹即无 H2 面——§4.1 拒绝面边界）。W4 起 GET 单
#   值解析迁 municipal_queries（语义原样）；声明 query 携 after_seq 的事件
#   路由改走 parse_event_inputs（区分未提供/空/零/非零——§5.1 接缝）。
# 【鉴权】每次尝试重鉴权：Bearer 单值解析（大小写无关 scheme、非空 token）
#   →runtime.access 常时比较→None 即 401 authentication_required；内接缝
#   （scope.actor_id 与指纹 auth_subject 不同源）fail closed 409。
#   W5 起 #27（BEARER_OR_SSE_TOKEN_QUERY 安全档）双通道（§5.1 OR）：有
#   Authorization 头以头为准（错误头不降级到 query）、歧义恒 401；仅无头
#   时允许唯一 query token 回退——核验共用 ProjectAccess.authenticate；重复
#   /空凭据/未认证均 401；该安全档的 WireInputs 不保存含凭据的 raw_query。
# 【作用域】IdempotencyScope 在此按路径形态构造：路径含 {project_id}＝路径父
#   （#2/#4/#9/#14 等），#1 createProject 恒 global；聚合路径（#6/#11/#15）
#   project_scope 暂为 global 占位——publish 受理读内经聚合门同一存储读解析
#   为聚合真实父项目（municipal_publish._scoped_command，回执快查之前——B1）。
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

import uuid
from collections.abc import Callable, Coroutine
from dataclasses import dataclass
from http import HTTPStatus
from typing import Any, Final

from fastapi import Request, Response
from fastapi.routing import APIRoute
from fastapi.security import HTTPBearer
from pydantic import BaseModel, ValidationError
from starlette.routing import request_response
from waterprint.contracts.canonical_json import parse_json_strict
from waterprint.contracts.error_catalog import ErrorCode
from waterprint.contracts.idempotency_conditional_save import IdempotencyScope
from waterprint.contracts.request_fingerprint import (
    RequestFingerprintInput,
    compute_request_fingerprint,
)
from waterprint.contracts.schema_common import FrozenMapping

from waterprint_server.routers.municipal_protocol import new_request_id, reject
from waterprint_server.routers.municipal_queries import (
    EventInputs,
    parse_event_inputs,
    parse_get_query,
    parse_sse_query_token,
)
from waterprint_server.services.municipal_access import Principal, ProjectAccess
from waterprint_server.services.municipal_limits import MUNICIPAL_READ_LIMIT_BYTES
from waterprint_server.services.openapi_catalog_common import (
    DeclaredOperation,
    SecurityMode,
)

__all__ = ["MunicipalRoute", "WireInputs", "municipal_bearer"]

municipal_bearer: Final = HTTPBearer(
    scheme_name="httpBearer", description="受保端点静态 token（Authorization: Bearer <token>）"
)

_FINGERPRINT_HEADERS: Final[tuple[str, ...]] = ("content-type", "idempotency-key", "if-match")
_IDEMPOTENCY_HEADER: Final[str] = "Idempotency-Key"
_GLOBAL_SCOPE: Final[str] = "global"
_BEARER_SCHEME: Final[str] = "bearer"
# 正文读流累计上限（声明面＝municipal_limits.MUNICIPAL_READ_LIMIT_BYTES
# ——settings.max_upload_mb 缺省同值口径；实际读取累计核对，非先验缓冲承诺）
_READ_LIMIT_BYTES: Final[int] = MUNICIPAL_READ_LIMIT_BYTES
_UUID_VERSION: Final[int] = 4  # canonical UUIDv4 版本代号（L0 Id 文法）
# 事件面判定键（#27/#28 声明 query 携 after_seq——§5.1；事件输入走
# parse_event_inputs 单独解析，不经通用单值解析的缺省 "" 填充）。
_EVENT_CURSOR_PARAM: Final[str] = "after_seq"


@dataclass(frozen=True)
class WireInputs:
    """包装层暂存（request.state.wire）——胶水消费的原始输入与 L0 判定输入。"""

    principal: Principal
    raw_path: str
    raw_query: str
    body: bytes | None
    model: object | None
    query: dict[str, str | int]
    path_params: dict[str, str]
    request_id: str
    fingerprint: str | None = None
    scope: IdempotencyScope | None = None
    events: EventInputs | None = None  # 事件 GET 输入（W4 接缝——非事件路由恒 None）


class MunicipalRoute(APIRoute):
    """已匹配 municipal 操作的最外层包装（依赖解析/正文验证之前取原始字段）。

    APIRoute.__init__ 会先以基类处理器建 self.app；declared 绑定后重建——
    最终 app 恒为包装处理器（基类形态只在构造瞬间存在，不可达）。
    """

    declared: DeclaredOperation | None = None

    def __init__(
        self, path: str, endpoint: object, *, declared: DeclaredOperation, **kwargs: object
    ) -> None:
        super().__init__(path, endpoint, **kwargs)  # type: ignore[arg-type]
        self.declared = declared
        self.app = request_response(self.get_route_handler())

    def get_route_handler(self) -> Callable[[Request], Coroutine[Any, Any, Response]]:
        inner = super().get_route_handler()
        declared = self.declared
        if declared is None:  # 构造期占位（super().__init__ 内调用；随即重建）
            return inner

        async def wire(request: Request) -> Response:
            await _prepare(request, declared)
            return await inner(request)

        return wire


async def _prepare(request: Request, declared: DeclaredOperation) -> None:
    """原始线判定（§4.1）：头→鉴权→正文/query→路径→指纹与幂等作用域。"""
    request_id = request.state.request_id = new_request_id()
    scope = request.scope
    raw_path_field = scope.get("raw_path")
    if not isinstance(raw_path_field, bytes):
        raise reject(
            HTTPStatus.BAD_REQUEST, ErrorCode.MALFORMED_REQUEST,
            "请求行原始路径不可靠取得", request_id,
        )
    raw_path = raw_path_field.decode("latin-1")  # obs-text 可逆解码（L0 校 ASCII）
    raw_query = bytes(scope.get("query_string") or b"").decode("latin-1")
    grouped: dict[str, list[str]] = {}
    for raw_name, raw_value in scope.get("headers") or []:
        grouped.setdefault(raw_name.decode("latin-1").lower(), []).append(
            raw_value.decode("latin-1")
        )
    post = declared.method == "POST"

    # H1：消费头单值歧义（同值也拒；不取 first/last、不拼逗号）
    for name in _FINGERPRINT_HEADERS:
        if len(grouped.get(name, [])) > 1:
            if post:
                raise reject(
                    HTTPStatus.BAD_REQUEST, ErrorCode.MALFORMED_REQUEST,
                    f"头 {name} 以大小写变体重复出现（同值亦拒）", request_id,
                )
            raise reject(
                HTTPStatus.UNPROCESSABLE_ENTITY, ErrorCode.VALIDATION_FAILED,
                f"头 {name} 单值歧义（不取其一）", request_id, details={"field": name},
            )
    authorizations = grouped.get("authorization", [])
    if len(authorizations) > 1:
        # 鉴权歧义恒拒 401（读写均然——不验两个值中「碰巧有效」的一个；§4.1）
        raise reject(
            HTTPStatus.UNAUTHORIZED,
            ErrorCode.AUTHENTICATION_REQUIRED,
            "Authorization 单值歧义（不验其中碰巧有效的一个）",
            request_id,
        )

    # 鉴权（每次尝试重鉴权；先于正文解码与依赖解析）
    principal = _authenticate_request(request, declared, authorizations, raw_query, request_id)

    body: bytes | None = None
    model: object | None = None
    if post:
        body, model = await _read_and_validate(request, grouped, declared, request_id)
    if any(spec.name == _EVENT_CURSOR_PARAM for spec in declared.query_params):
        # 事件面（#27/#28）：事件输入单独解析——区分未提供/空/零/非零、解码
        # 恰一次、重复不后值覆盖（§5.1）；通用单值解析的缺省 "" 填充不判游标。
        events = parse_event_inputs(
            declared, raw_query, request_id,
            header_values=grouped.get("last-event-id"),
        )
        query: dict[str, str | int] = {}
    else:
        events = None
        query = parse_get_query(declared, raw_query, request_id)
    path_params = _validated_path_params(request, declared, request_id)

    fingerprint: str | None = None
    idem_scope: IdempotencyScope | None = None
    if any(spec.name == _IDEMPOTENCY_HEADER for spec in declared.header_params):
        # H2：原始 query 原样交 L0（不经 parse_qs——L0 负责形态拒绝）
        request_fingerprint_input = RequestFingerprintInput(
            method=declared.method,
            path=raw_path,
            query=raw_query,
            headers=FrozenMapping({name: values[0] for name, values in sorted(grouped.items())}),
            auth_subject=principal.actor_id,
            body=body,
        )
        fingerprint = compute_request_fingerprint(request_fingerprint_input).value
        scope_value = (
            path_params["project_id"] if "{project_id}" in declared.path else _GLOBAL_SCOPE
        )
        idem_scope = IdempotencyScope(
            actor_id=principal.actor_id,
            operation_id=declared.operation_id,
            project_scope=scope_value,
            idempotency_key=grouped.get("idempotency-key", [""])[0],
        )
        ensure_scope_coherence(
            idem_scope, request_fingerprint_input.auth_subject, request_id
        )
    request.state.wire = WireInputs(
        principal=principal,
        raw_path=raw_path,
        # #27 不保存含凭据的 raw_query（§5.1 日志脱敏面——凭据解析已在原始线完成）。
        raw_query=(
            "" if declared.security is SecurityMode.BEARER_OR_SSE_TOKEN_QUERY else raw_query
        ),
        body=body,
        model=model,
        query=query,
        path_params=path_params,
        request_id=request_id,
        fingerprint=fingerprint,
        scope=idem_scope,
        events=events,
    )
    request.state.principal = principal


def ensure_scope_coherence(
    scope: IdempotencyScope, auth_subject: str, request_id: str
) -> None:
    """内接缝 fail closed（§4.2.3）：scope.actor_id 与指纹主体同源同值。"""
    if scope.actor_id != auth_subject:
        raise reject(
            HTTPStatus.CONFLICT, ErrorCode.IDEMPOTENCY_CONFLICT,
            "幂等作用域与鉴权主体不同源——零业务效果拒绝", request_id,
            details={"conflict_type": "scope_subject_mismatch"},
        )


def _authenticate(request: Request, header_value: str | None, request_id: str) -> Principal:
    """Bearer 单值解析→runtime 授权服务（None 即 401；回环空 token 不可匿名）。"""
    if header_value is None:
        raise reject(
            HTTPStatus.UNAUTHORIZED, ErrorCode.AUTHENTICATION_REQUIRED,
            "缺 Bearer 凭据", request_id,
        )
    scheme, separator, raw_token = header_value.partition(" ")
    token = raw_token.strip()
    if (
        scheme.lower() != _BEARER_SCHEME
        or not separator
        or not token
        or token != raw_token  # 凭据值首尾空白=无唯一有效 Bearer（不裁剪受理）
    ):
        raise reject(
            HTTPStatus.UNAUTHORIZED, ErrorCode.AUTHENTICATION_REQUIRED,
            "无唯一有效 Bearer 凭据", request_id,
        )
    access = request.app.state.municipal_runtime.access
    assert isinstance(access, ProjectAccess)  # lifespan 已开（未开=500 fail closed）
    principal = access.authenticate(token)
    if principal is None:
        raise reject(
            HTTPStatus.UNAUTHORIZED, ErrorCode.AUTHENTICATION_REQUIRED,
            "凭据未通过解析", request_id,
        )
    return principal


def _authenticate_request(
    request: Request,
    declared: DeclaredOperation,
    authorizations: list[str],
    raw_query: str,
    request_id: str,
) -> Principal:
    """按安全档分派鉴权（每次尝试重鉴权；先于正文解码与依赖解析）。

    #27 双通道（§5.1 OR）：有 Authorization 头以头为准（错误头不降级）、仅
    无头时唯一 query token 回退——核验共用 ProjectAccess.authenticate；其余
    操作仅 Bearer（query token 无认证效果）。
    """
    if declared.security is SecurityMode.BEARER_OR_SSE_TOKEN_QUERY:
        return (
            _authenticate(request, authorizations[0], request_id)
            if authorizations
            else _authenticate_sse_query(request, raw_query, request_id)
        )
    return _authenticate(request, authorizations[0] if authorizations else None, request_id)


def _authenticate_sse_query(request: Request, raw_query: str, request_id: str) -> Principal:
    """#27 query token 回退核验（共用 ProjectAccess.authenticate——§5.1）。

    解析层（municipal_queries.parse_sse_query_token）裁定重复/空/解码失败
    均 401；此处只做常时比较核验（None 即 401，静态文案）。
    """
    token = parse_sse_query_token(raw_query, request_id)
    access = request.app.state.municipal_runtime.access
    assert isinstance(access, ProjectAccess)  # lifespan 已开（未开=500 fail closed）
    principal = access.authenticate(token)
    if principal is None:
        raise reject(
            HTTPStatus.UNAUTHORIZED, ErrorCode.AUTHENTICATION_REQUIRED,
            "凭据未通过解析", request_id,
        )
    return principal


async def _read_and_validate(
    request: Request, grouped: dict[str, list[str]],
    declared: DeclaredOperation, request_id: str,
) -> tuple[bytes, object]:
    """有界读正文→核对声明媒体/长度→严格解析→同一公开模型校验。"""
    encodings = grouped.get("content-encoding", [])
    if any(value.strip().lower() != "identity" for value in encodings):
        raise reject(
            HTTPStatus.BAD_REQUEST, ErrorCode.MALFORMED_REQUEST,
            "不接受未支持的内容编码", request_id,
        )
    content_type = grouped.get("content-type", [""])[0]
    media = content_type.partition(";")[0].strip().lower()
    if media != "application/json" and not media.partition("/")[2].endswith("+json"):
        raise reject(
            HTTPStatus.BAD_REQUEST, ErrorCode.MALFORMED_REQUEST,
            "声明 JSON 的命令须为 application/json 媒体", request_id,
        )
    declared_length = _content_length(grouped, request_id)
    raw = await _read_bounded(request, request_id)
    if declared_length is not None and len(raw) != declared_length:
        raise reject(
            HTTPStatus.BAD_REQUEST, ErrorCode.MALFORMED_REQUEST,
            "Content-Length 与实际读取字节数不符", request_id,
        )
    parse_json_strict(raw)  # 重复键/坏 UTF-8→L0 canonical 422（不放宽 strict）
    model_type = declared.request_model
    if not isinstance(model_type, type) or not issubclass(model_type, BaseModel):
        raise reject(
            HTTPStatus.INTERNAL_SERVER_ERROR, ErrorCode.INTERNAL_ERROR,
            "声明操作缺单根请求模型", request_id,
        )
    try:
        model = model_type.model_validate_json(raw)  # 原始 JSON 严格绑定（§4.1——tuple 字段合法）
    except ValidationError as exc:
        raise reject(
            HTTPStatus.UNPROCESSABLE_ENTITY, ErrorCode.VALIDATION_FAILED,
            "请求体未通过声明模型校验", request_id,
            details={"errors": [{"loc": [str(item) for item in error["loc"]],
                                 "type": str(error["type"])} for error in exc.errors()]},
        ) from exc
    request._body = raw  # noqa: SLF001  # 缓存原始字节：原生绑定不再读 receive

    async def _validated_json() -> object:
        return model  # §4.1：公开 json() 交回已校验单根模型（原生 typed endpoint 实际绑定）

    request.json = _validated_json  # type: ignore[method-assign]  # 不再二次解析原始线
    return raw, model


def _content_length(grouped: dict[str, list[str]], request_id: str) -> int | None:
    values = grouped.get("content-length", [])
    if not values:
        return None
    raw = values[0].strip()
    if not raw.isdigit():
        raise reject(
            HTTPStatus.BAD_REQUEST, ErrorCode.MALFORMED_REQUEST,
            "Content-Length 非十进制数字", request_id,
        )
    declared = int(raw)
    if declared > _READ_LIMIT_BYTES:
        raise reject(
            HTTPStatus.BAD_REQUEST, ErrorCode.MALFORMED_REQUEST,
            "声明正文超读流累计上限", request_id,
        )
    return declared


async def _read_bounded(request: Request, request_id: str) -> bytes:
    """按实际读取累计限制（有无 Content-Length/分块都验；不先无限缓冲）。"""
    receive = request._receive  # noqa: SLF001  # ASGI receive 通道（包装层唯一读取点）
    chunks: list[bytes] = []
    total = 0
    while True:
        message = await receive()
        message_type = message.get("type")
        if message_type == "http.disconnect":
            raise reject(
                HTTPStatus.BAD_REQUEST, ErrorCode.MALFORMED_REQUEST,
                "客户端断开", request_id,
            )
        chunk = bytes(message.get("body", b""))
        total += len(chunk)
        if total > _READ_LIMIT_BYTES:
            raise reject(
                HTTPStatus.BAD_REQUEST, ErrorCode.MALFORMED_REQUEST,
                "正文超读流累计上限", request_id,
            )
        chunks.append(chunk)
        if not message.get("more_body", False):
            return b"".join(chunks)


def _validated_path_params(
    request: Request, declared: DeclaredOperation, request_id: str
) -> dict[str, str]:
    """路径参数逐个按 L0 Id 文法校验（模板占位与实际值一一对应）。"""
    params = {str(name): str(value) for name, value in request.path_params.items()}
    template_names = {
        piece.strip("{}") for piece in declared.path.split("/") if piece.startswith("{")
    }
    if set(params) != template_names:
        raise reject(
            HTTPStatus.BAD_REQUEST, ErrorCode.MALFORMED_REQUEST,
            "路径参数与声明模板不符", request_id,
        )
    for name, value in params.items():
        if not _is_canonical_uuid4(value):
            raise reject(
                HTTPStatus.UNPROCESSABLE_ENTITY, ErrorCode.VALIDATION_FAILED,
                f"路径参数 {name} 非 canonical UUIDv4", request_id, details={"field": name},
            )
    return params


def _is_canonical_uuid4(value: str) -> bool:
    """canonical UUIDv4 小写连字符判定（独立本地面——不调 L0 判定表）。"""
    try:
        parsed = uuid.UUID(value)
    except ValueError:
        return False
    return parsed.version == _UUID_VERSION and str(parsed) == value
