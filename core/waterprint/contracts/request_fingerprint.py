"""request_fingerprint 请求规范化前像与幂等请求摘要（WP1 S4a）。

输入:  events-errors-idempotency §6.3（与 run_fingerprint 分离）、§6.4
       （request_fingerprint 七键前像、请求规范化细则与不可规范化边界）、
       §5.2（malformed_request）；hashing §4.1（request_fingerprint 域标签）、
       §12.1（build_request_preimage / compute_request_fingerprint 签名）
输出:  RequestFingerprintInput 原始请求输入模型；build_request_preimage
       规范化前像（JsonObject）；compute_request_fingerprint 域摘要
       （DigestResult）
"""

# ══════════════════════════════════════════════════════════════════
# 规格说明（WP1-b1 S4a，2026-11-23；events §6.3～§6.4；hashing §4.1/§12.1；
#           主控裁定 C-12；文件拆分依据＝用户 2026-11-23 指示：行数预算只以
#           拆分文件满足——并入 run_fingerprint.py 的自然篇幅逼近预算）
#
# 【公开接口】3 名（TOML 登记；check_structure 双向校验）
#   RequestFingerprintInput{method,path,query,headers,auth_subject,body}：
#     原始请求的严格冻结输入模型（全字段必填、extra=forbid＋strict＋frozen）。
#     method/path/query 为线上原文（query＝不含前导 "?" 的查询组件）；headers
#     为原始头名→原始值映射（头名大小写不限，可携带 Authorization 等任意头）；
#     body 为原始字节，None＝无正文。
#   build_request_preimage(request) -> JsonObject：events §6.4 七键前像
#     {schema_version, method, path, query, headers, auth_subject, body_digest}，
#     schema_version 固定 request_preimage/v1。
#   compute_request_fingerprint(request) -> DigestResult：域 request_fingerprint
#     ＝hash_semantic(HashDomain("request_fingerprint"),
#     build_request_preimage(request))；域分离只在前像层做一次。
#
# 【行为规格】
#   R1 method：须为 HTTP 令牌（RFC 9110 §5.6.2 tchar），转大写。
#   R2 path：须为以 / 起始的 origin-form 绝对路径，字符限 RFC 3986 pchar 与
#      "/"；按 §6.2.2 做语法基线规范化——unreserved 字符的 %XX 解码、其余
#      %XX 十六进制大写；不折叠大小写、不去尾斜杠、不合并点段。
#   R3 query：按 & 切段，每段以首个 "=" 分 name=value；名称与值取百分号解码
#      后的 UTF-8 字符串（"+" 原样，不作空格）；同名多值保持请求相对顺序
#      （多值为数组、单值为字符串）；按参数名码点序产出；无查询参数为 {}。
#   R4 headers：仅白名单三头 content-type / idempotency-key / if-match 进入
#      （头名小写）；未携带的不出现；值去首尾 OWS 后原样进入；content-type
#      另做媒体类型与参数名小写、参数按名排序（参数值原样）。白名单外的头
#      只校验头名形态，值不读取、不投影——Authorization、X-Request-ID、
#      User-Agent、时间类头不进前像、不改指纹（凭据主体只经 auth_subject）。
#   R5 auth_subject：照常入前像（同主体换令牌指纹不变，主体变更指纹即变）。
#   R6 body_digest：声明 JSON（content-type 媒体类型为 application/json 或子
#      类型以 +json 结尾——C-12.4 默认口径）→严格解析（重复键拒绝）后取
#      canonical 字节的无域标签 SHA-256；未声明 JSON→原始字节摘要；无正文
#      （None 或空字节，且未声明 JSON）→零字节序列摘要。复用 canonical_json.
#      hash_evidence_bytes，不另调 hashlib。
#   R7 请求不可规范化（C-12.5）→CanonicalizationError，code＝malformed_request
#      （events §5.2 400 行），path 定位字段，零部分前像：
#      method 非令牌；path 非 origin-form、含非 ASCII / 控制字符 / RFC 3986
#      未许可字符、百分号编码非法或不完整；query 含空参数段、无等号段、
#      未许可字符、非法编码或解码后非 UTF-8；头名非令牌、白名单头以大小写
#      变体重复、白名单头值含非 ASCII 或控制字符；content-type 不可解析
#      （媒体类型非 type/subtype、参数名非令牌 / 值为空〔缺 "=" 时值必为空〕/
#      参数名重复 / 引号未闭合）。
#   R8 声明 JSON 而正文不能严格解析（含声明 JSON 而正文为空）：
#      CanonicalizationError 不改包自然抛出（canonical_malformed_json /
#      canonical_duplicate_key / canonical_lone_surrogate 等），不转译。
#   R9 与 run_fingerprint 分离（hashing §6.3）：域标签各自独立、互不派生；
#      Idempotency-Key 只进本前像，不参与任何工程哈希。
#   R10 数值约定：本文件不在魔法数字声明面白名单，字符集一律以字符串常量
#      声明（RFC 3986 unreserved、RFC 9110 tchar 等），源码整数只出现 0/1/2。
#
# 【禁止】import 内部其他模块（canonical_json、error_catalog、schema_common
#   除外）；直接调用 hashlib；读取白名单外头的值。
# 【测试要求】tests/contracts/test_request_fingerprint.py（H21 前像级向量对拍
#   ＋规范化层独立向量＋正向行为）；tests/contracts/
#   test_request_fingerprint_rejection.py（拒绝面）。
# 【参照】events §6.3～§6.4；hashing §4.1/§12.1；RFC 3986 §2.1/§2.3/§3.3/
#   §3.4/§6.2.2；RFC 9110 §5.6
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

from waterprint.contracts.canonical_json import (
    CanonicalizationError,
    DigestResult,
    HashDomain,
    canonicalize_json,
    hash_evidence_bytes,
    hash_semantic,
    parse_json_strict,
)
from waterprint.contracts.error_catalog import ErrorCode
from waterprint.contracts.schema_common import (
    FrozenMapping,
    JsonObject,
    JsonValue,
    StrictFrozenModel,
)

__all__ = [
    "RequestFingerprintInput",
    "build_request_preimage",
    "compute_request_fingerprint",
]

_REQUEST_PREIMAGE_VERSION = "request_preimage/v1"
_CONTENT_TYPE = "content-type"
_CONTENT_TYPE_PATH = "headers/content-type"
# RFC 3986 §2.3 unreserved＝ALPHA / DIGIT / "-" / "." / "_" / "~"
_ALPHA_DIGITS = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789"
_UNRESERVED = frozenset(_ALPHA_DIGITS + "-._~")
# RFC 3986 §3.3：pchar＝unreserved / pct-encoded / sub-delims / ":" / "@"；段间 "/"
_PCHAR_EXTRA = frozenset("!$&'()*+,;=:@/")
# RFC 3986 §3.4：query＝*( pchar / "/" / "?" )——pchar 已含 "/"，另加 "?"
_QUERY_EXTRA = _PCHAR_EXTRA | frozenset("?")
# RFC 9110 §5.6.2 tchar：HTTP 令牌字符（method 与 field-name 的字符集）
_TOKEN_CHARS = frozenset(_ALPHA_DIGITS + "!#$%&'*+-.^_`|~")
_HEX_DIGITS = frozenset("0123456789abcdefABCDEF")
# 百分号编码 "%XX" 的十六进制位数（RFC 3986 §2.1）
_PCT_DIGITS = 2
# events §6.4 headers 行的白名单三头
_HEADER_WHITELIST = frozenset({"content-type", "idempotency-key", "if-match"})
# HTTP 字段值首尾可去的空白（OWS＝SP / HTAB；RFC 9110 §5.6.4）
_OWS = " \t"


class RequestFingerprintInput(StrictFrozenModel):
    """request_fingerprint 的原始请求输入（events §6.4；hashing §12.1 签名）。

    method/path/query 为线上原文（query 不含前导 "?"）；headers 为原始头名→原始
    值（可携带 Authorization 等任意头，投影只取白名单三头）；body 为原始字节，
    None＝无正文。规范化与拒绝在 build_request_preimage 内进行（拒绝码
    malformed_request）。
    """

    method: str
    path: str
    query: str
    headers: FrozenMapping[str, str]
    auth_subject: str
    body: bytes | None


def _malformed(message: str, path: str) -> CanonicalizationError:
    """请求不可规范化 → malformed_request（events §5.2 400 行；C-12.5）。"""
    return CanonicalizationError(ErrorCode.MALFORMED_REQUEST.value, message, path)


def _is_token(text: str) -> bool:
    """非空且全为 HTTP 令牌字符（RFC 9110 §5.6.2）。"""
    return bool(text) and all(char in _TOKEN_CHARS for char in text)


def _pct_triplet(text: str, index: int, label: str) -> str:
    """text[index] 为 "%"：校验 %XX 并按 RFC 3986 §6.2.2.1 规范化，返回该片段。"""
    pair = text[index + 1 :][:_PCT_DIGITS]
    if len(pair) != _PCT_DIGITS or not all(digit in _HEX_DIGITS for digit in pair):
        raise _malformed(f"{label} 含非法或不完整的百分号编码", label)
    # 单字节→码点相同的单字符，仅用于与 unreserved（ASCII）字符集比较；
    # 解码出的字节 ≥ 0x80 时不在 unreserved 内，片段按 hex 大写原样保留。
    decoded = chr(bytes.fromhex(pair)[0])
    return decoded if decoded in _UNRESERVED else "%" + pair.upper()


def _checked_uri_text(text: str, allowed: frozenset[str], label: str) -> str:
    """URI 组件逐字符校验并做语法基线规范化（RFC 3986 §6.2.2.1）。

    非 "%" 字符须属 allowed（字符集全为 ASCII 可见字符，故同时拒绝非 ASCII 与
    控制字符）；unreserved 的 %XX 解码，其余 %XX 的十六进制大写。
    """
    pieces: list[str] = []
    index = 0
    while index < len(text):
        char = text[index]
        if char == "%":
            pieces.append(_pct_triplet(text, index, label))
            index += 1 + _PCT_DIGITS
            continue
        if char not in allowed:
            raise _malformed(f"{label} 含非 ASCII、控制字符或 RFC 3986 未许可字符", label)
        pieces.append(char)
        index += 1
    return "".join(pieces)


def _normalize_method(method: str) -> str:
    """HTTP 方法名大写（events §6.4 method 行）；非令牌形态拒绝。"""
    if not _is_token(method):
        raise _malformed("method 非 HTTP 令牌形态", "method")
    return method.upper()


def _normalize_path(path: str) -> str:
    """路径语法基线规范化（RFC 3986 §6.2.2）；不折叠大小写、不去尾斜杠、不合并点段。"""
    if not path.startswith("/"):
        raise _malformed("path 须为以 / 起始的 origin-form 绝对路径", "path")
    return _checked_uri_text(path, _UNRESERVED | _PCHAR_EXTRA, "path")


def _percent_decode(text: str, label: str) -> str:
    """百分号解码为 UTF-8 字符串（RFC 3986 §2.1）；"+" 不作空格。"""
    data = bytearray()
    index = 0
    while index < len(text):
        char = text[index]
        if char != "%":
            data.append(ord(char))  # 原文已经 _checked_uri_text 校验为 ASCII
            index += 1
            continue
        data += bytes.fromhex(text[index + 1 :][:_PCT_DIGITS])
        index += 1 + _PCT_DIGITS
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise _malformed(f"query 的{label}百分号解码后不是合法 UTF-8", "query") from exc


def _normalize_query(query: str) -> JsonObject:
    """查询参数规范化（events §6.4 query 行）。

    按 & 切段、每段以首个 "=" 分 name=value；名称与值取百分号解码后的字符串；
    同名多值保持请求相对顺序（多值为数组，单值为字符串）；按参数名码点序产出。
    """
    # 原文逐字符校验（字符集与 %XX 合法性）；百分号解码留给分段之后
    _checked_uri_text(query, _UNRESERVED | _QUERY_EXTRA, "query")
    grouped: dict[str, list[JsonValue]] = {}
    for piece in (query.split("&") if query else ()):
        raw_name, separator, raw_value = piece.partition("=")
        if not piece or not separator:
            raise _malformed("query 含空参数段或无等号的参数段", "query")
        name = _percent_decode(raw_name, "参数名")
        grouped.setdefault(name, []).append(_percent_decode(raw_value, "参数值"))
    return {
        name: grouped[name] if len(grouped[name]) > 1 else grouped[name][0]
        for name in sorted(grouped)
    }


def _split_outside_quotes(text: str) -> list[str]:
    """按引号外的 ";" 切分 content-type（引号内 ";" 属参数值；引号须闭合）。"""
    pieces: list[str] = []
    current = ""
    quoted = False
    escaped = False
    for char in text:
        if escaped:
            escaped = False
        elif quoted and char == "\\":
            escaped = True
        elif char == '"':
            quoted = not quoted
        elif char == ";" and not quoted:
            pieces.append(current)
            current = ""
            continue
        current += char
    if quoted:
        raise _malformed("content-type 参数值的引号未闭合", _CONTENT_TYPE_PATH)
    pieces.append(current)
    return pieces


def _normalize_content_type(raw: str) -> str:
    """content-type 规范化：媒体类型与参数名小写、参数按名排序，参数值原样。"""
    pieces = _split_outside_quotes(raw)
    media = pieces[0].strip(_OWS).lower()
    main_type, slash, subtype = media.partition("/")
    if not slash or not _is_token(main_type) or not _is_token(subtype):
        raise _malformed("content-type 媒体类型不可解析（须为 type/subtype）", _CONTENT_TYPE_PATH)
    parameters: dict[str, str] = {}
    for piece in pieces[1:]:
        raw_name, _, raw_value = piece.partition("=")
        name = raw_name.strip(_OWS).lower()
        value = raw_value.strip(_OWS)
        # 缺 "=" 的片段经 partition 得到的值必为空，与"值为空"同在此拒绝
        if not _is_token(name) or not value:
            raise _malformed("content-type 参数不可解析（须为 name=value）", _CONTENT_TYPE_PATH)
        if name in parameters:
            raise _malformed("content-type 参数名重复", _CONTENT_TYPE_PATH)
        parameters[name] = value
    return media + "".join(f"; {name}={parameters[name]}" for name in sorted(parameters))


def _whitelisted_headers(request: RequestFingerprintInput) -> dict[str, str]:
    """白名单三头投影（events §6.4 headers 行）。

    白名单外的头只校验头名形态，值不读取、不投影——Authorization 等凭据与
    X-Request-ID / User-Agent / 时间类头不进前像；白名单头值去首尾 OWS 后原样
    进入，content-type 另做规范化。
    """
    selected: dict[str, str] = {}
    for raw_name, raw_value in request.headers.items():
        if not _is_token(raw_name):
            raise _malformed("头名非 HTTP 令牌形态", "headers")
        name = raw_name.lower()
        if name not in _HEADER_WHITELIST:
            continue
        if name in selected:
            raise _malformed(f"白名单头 {name} 以大小写变体重复出现", f"headers/{name}")
        value = raw_value.strip(_OWS)
        if any(
            not char.isascii() or (not char.isprintable() and char != "\t") for char in value
        ):
            raise _malformed(f"头 {name} 的值含非 ASCII 或控制字符", f"headers/{name}")
        selected[name] = value
    if _CONTENT_TYPE in selected:
        selected[_CONTENT_TYPE] = _normalize_content_type(selected[_CONTENT_TYPE])
    return dict(sorted(selected.items()))


def _declares_json(content_type: str | None) -> bool:
    """JSON 正文判定（C-12.4 默认口径）：application/json 或子类型以 +json 结尾。"""
    if content_type is None:
        return False
    media = content_type.partition(";")[0]
    return media == "application/json" or media.partition("/")[2].endswith("+json")


def _body_digest(body: bytes | None, content_type: str | None) -> str:
    """规范化正文摘要（events §6.4 body_digest 行）。

    声明 JSON→严格解析（重复键拒绝）后的 canonical 字节摘要，解析失败（含正文为
    空）不改包抛出；未声明 JSON→原始字节摘要；无正文且未声明 JSON→零字节序列
    摘要。摘要不加域标签，复用 canonical_json.hash_evidence_bytes（hashlib 单点）。
    """
    data = body or b""
    if _declares_json(content_type):
        data = canonicalize_json(parse_json_strict(data))
    return hash_evidence_bytes(data)


def build_request_preimage(request: RequestFingerprintInput) -> JsonObject:
    """request_fingerprint 前像（events §6.4 七键；Authorization 等白名单外头不入）。

    校验顺序同 HTTP 报文：method→path→query→headers→body；任一不可规范化即
    抛出，零部分前像。
    """
    method = _normalize_method(request.method)
    path = _normalize_path(request.path)
    query = _normalize_query(request.query)
    headers = _whitelisted_headers(request)
    return {
        "schema_version": _REQUEST_PREIMAGE_VERSION,
        "method": method,
        "path": path,
        "query": query,
        "headers": dict(headers),
        "auth_subject": request.auth_subject,
        "body_digest": _body_digest(request.body, headers.get(_CONTENT_TYPE)),
    }


def compute_request_fingerprint(request: RequestFingerprintInput) -> DigestResult:
    """request_fingerprint 域摘要（events §6.4 第 1 条：域分离只在前像层做一次）。"""
    return hash_semantic(HashDomain("request_fingerprint"), build_request_preimage(request))
