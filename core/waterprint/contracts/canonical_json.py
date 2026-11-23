"""受控 RFC 8785 canonicalizer、严格解析、域注册与 hash_semantic（WP1 S1；S4a 增一码）。

输入:  hashing §2 通用 JSON 值（JsonValue）或原始 JSON 字节（parse_json_strict）
输出:  canonical UTF-8 字节（无 BOM/尾换行）；hash_semantic 域分离 SHA-256
       DigestResult；hash_evidence_bytes 证据原始字节摘要（不加域标签）
"""

# ══════════════════════════════════════════════════════════════════
# 规格说明（WP1-b1 S1，2026-11-23；hashing §2/§4/§12；H-R01/02/04；
#           S4a 2026-11-23：C-12 parse 专属错误码）
#
# 【公开接口】7 名（TOML 登记）
#   canonicalize_json(value) -> bytes        受控 RFC 8785 序列化（通用域）
#   parse_json_strict(data: bytes) -> JsonValue  严格原始 JSON 解析
#       （拒重复键/lone surrogate/非有限/越安全域整数/BOM）
#   hash_semantic(domain, preimage) -> DigestResult  语义哈希唯一入口
#   hash_evidence_bytes(data: bytes) -> str  证据原始字节 SHA-256（§4.1：
#       不加域标签、不调 canonicalizer；落点=本文件保持 hashlib 单点）
#   HashDomain(purpose, kind)          域标签注册（§4.1 全表；禁止自由拼接）
#   DigestResult{value,domain_label,canonical_version,hash_algorithm,
#       preimage_schema_version}       内部只读返回值（§12.1）
#   CanonicalizationError(code,message,path)  §2.5 稳定错误
#
# 【行为规格】
#   R1 键按 UTF-16 码元无符号字典序（递归每层）；数组保序；字符串原码位
#      保留，引号/反斜线/控制符按 RFC 8785 转义（小写 \u00xx），/ 不转义；
#      不做 NFC/NFD/NFKC/NFKD 与大小写折叠（H-R04）。
#   R2 数值：int 仅 I-JSON 安全整数 ±(2^53-1)（H-R02）；float 仅有限
#      binary64，按 ECMAScript Number::toString 最短往返输出——
#      [FIXED_MIN,FIXED_LIMIT) 定点形式，区间外指数形式（小写 e、正指数
#      带 +、无前导零指数）；1 与 1.0 同字节；±0.0 → "0"。
#   R3 语义前像（hash_semantic）递归拒绝任何未预处理 float
#      （canonical_unprocessed_float）；通用入口保留 double 能力。
#   R4 bool 先于 int 判定；tuple/set/Decimal/模型等未显式转换类型拒绝
#      （canonical_unsupported_type——parse_json_strict 收到非字节输入同码）；
#      错误在任何摘要返回前抛出。
#   R5 摘要输入 = ASCII(domain_label) || 0x00 || canonical_utf8_bytes；
#      64 位小写 hex（§2.1）。禁止 json.dumps(sort_keys=True) 后摘要、
#      禁止 hashlib.sha1；hashlib.sha256 全库唯此模块调用（§12.3）。
#   R6 H-O04 资源上限（主控 2026-11-23 批准，IP-O04）：输入字节
#      INPUT_MAX_BYTES（parse 侧）、canonical 输出字节同限（摘要侧）、
#      嵌套深度 MAX_DEPTH、单对象键数 MAX_OBJECT_KEYS——超限
#      canonical_resource_limit（系统错误，不得转工程 unknown）。
#   R7 【C-12 2026-11-23，S4a】parse_json_strict 的拒绝码：原始字节不是合法
#      JSON 文档→canonical_malformed_json（JSON 语法错误/BOM，或 UTF-8 严格
#      解码失败且非法字节不是编码的代理项）；原始字节中的编码代理项（CESU-8
#      形态，如 ED A0 80）→canonical_lone_surrogate（hashing §2.5 第 2 行）。
#      判定＝严格解码失败后，只在失败路径上以 errors="surrogatepass" 二次
#      解码：成功即非法字节全为编码代理项，仍失败即 malformed_json。S1 以
#      异常 reason 文本含 "surrogate" 判定，而 CPython 严格解码器的 reason
#      从不含该词（死分支，被别名掩盖）；自 S4a 起 canonical_unsupported_
#      type 不再承载 parse 失败（别名退役，integration-notes §7.8 第 5 条）。
#
# 【禁止】import 内部其他模块（TYPE_CHECKING 类型引用除外）；第三方
#   canonical 库；round( 哈希预处理。
#
# 【测试要求】tests/contracts/test_canonical_json.py（V/R/D 向量＋资源上限
#   三态＋域注册＋独立 sha256sum 复核＋R7 parse 拒绝码三态）。
# 【参照】hashing §2/§4.1/§11/§12；RFC 8785
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from math import isfinite
from typing import TYPE_CHECKING

if TYPE_CHECKING:  # 运行期零依赖（schema_common 仅类型面；闭包执法口径）
    from waterprint.contracts.schema_common import (  # noqa: F401
        JsonObject,
        JsonValue,
    )

__all__ = [
    "CanonicalizationError",
    "DigestResult",
    "HashDomain",
    "canonicalize_json",
    "hash_evidence_bytes",
    "hash_semantic",
    "parse_json_strict",
]

CANONICAL_VERSION = "jcs-rfc8785/v1"
HASH_ALGORITHM = "sha256"
HASH_PROFILE = "jcs-rfc8785+sha256/v1"
_DOMAIN_PREFIX = "waterprint"
# H-O04 资源上限（主控批准 2026-11-23；integration-notes §7.5）
INPUT_MAX_BYTES = 16 * 1024 * 1024  # canonical 输入 16 MiB
MAX_DEPTH = 64  # 嵌套深度 64
MAX_OBJECT_KEYS = 4096  # 单对象键数 4096
# I-JSON 安全整数界 ±(2^53-1)（hashing §2.2；H-R02）
SAFE_INTEGER_LIMIT = 9007199254740991
# ECMAScript 定点形式区间 [1e-6, 1e21)（RFC 8785 §3.2.2.3）
FIXED_MIN = 1e-6
FIXED_LIMIT = 1e21

# 域标签注册表（hashing §4.1 全表）：无 kind 族与带 kind 枚举族
_DOMAINS_NO_KIND = frozenset({
    "process_hash", "design_space", "case_hash", "layout_hash", "condition_hash",
    "view_hash", "comparison_semantics_hash", "verification_snapshot", "method",
    "request_fingerprint", "boundary_signature", "geometry", "unit_definition",
    "ai_context", "ai_params", "approval_context",
})
_RUN_KINDS = ("calculate", "explore", "spatial", "export")
_DOMAINS_WITH_KIND = {
    "evaluation_hash": _RUN_KINDS,
    "run_fingerprint": _RUN_KINDS,
    "result_content": _RUN_KINDS,
    "result_source_set": ("spatial", "export"),
    "versioned_spec": ("formula", "parameter", "constraint", "condition_mapping"),
}

# RFC 8785 字符串转义表（\u00xx 小写 hex；/ 不转义）
_CONTROL_LIMIT = 0x20  # JSON 控制字符区上界（RFC 8785 §3.2.2.2）
_SHORT_ESCAPES = {
    0x08: b"\\b", 0x09: b"\\t", 0x0A: b"\\n", 0x0C: b"\\f",
    0x0D: b"\\r", 0x22: b'\\"', 0x5C: b"\\\\",
}


class CanonicalizationError(Exception):
    """canonicalizer 拒绝（hashing §2.5）：code/message/path（JSON Pointer，根=""）。"""

    def __init__(self, code: str, message: str, path: str = "") -> None:
        super().__init__(f"[{code}] path={path!r} {message}")
        self.code = code
        self.message = message
        self.path = path


@dataclass(frozen=True)
class HashDomain:
    """注册域标签（§4.1）：waterprint/<purpose>[.<kind>]/<hash_profile>。

    purpose/kind 只允许注册表枚举；非法或非 ASCII → canonical_invalid_domain。
    """

    purpose: str
    kind: str | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.purpose, str) or not self.purpose.isascii():
            raise CanonicalizationError(
                "canonical_invalid_domain", f"域 purpose 非法：{self.purpose!r}"
            )
        if self.kind is None:
            if self.purpose not in _DOMAINS_NO_KIND:
                raise CanonicalizationError(
                    "canonical_invalid_domain",
                    f"域 purpose 未注册或必须带 kind：{self.purpose!r}",
                )
        elif not isinstance(self.kind, str) or not self.kind.isascii():
            raise CanonicalizationError(
                "canonical_invalid_domain", f"域 kind 非法：{self.kind!r}"
            )
        elif self.kind not in _DOMAINS_WITH_KIND.get(self.purpose, ()):
            raise CanonicalizationError(
                "canonical_invalid_domain",
                f"域 {self.purpose!r} 不接受 kind {self.kind!r}",
            )

    @property
    def label(self) -> str:
        """完整域标签（§2.1 格式；进入摘要输入）。"""
        suffix = f".{self.kind}" if self.kind is not None else ""
        return f"{_DOMAIN_PREFIX}/{self.purpose}{suffix}/{HASH_PROFILE}"


@dataclass(frozen=True)
class DigestResult:
    """语义摘要只读返回值（§12.1）：value 落库，其余入审计元数据。"""

    value: str
    domain_label: str
    canonical_version: str
    hash_algorithm: str
    preimage_schema_version: str | None


def _pointer(parent: str, key: str) -> str:
    """JSON Pointer 子路径（~ 与 / 转义，RFC 6901）。"""
    return f"{parent}/{key.replace('~', '~0').replace('/', '~1')}"


def _reject_surrogate(text: str, path: str) -> None:
    """lone surrogate 拒绝（UTF-8 严格编码失败即含代理项半区）。"""
    try:
        text.encode("utf-8")
    except UnicodeEncodeError as exc:
        raise CanonicalizationError(
            "canonical_lone_surrogate", "字符串或键含 lone surrogate", path
        ) from exc


def _dump_string(value: str, out: bytearray, path: str) -> None:
    _reject_surrogate(value, path)
    out.append(0x22)
    for char in value:
        code = ord(char)
        escape = _SHORT_ESCAPES.get(code)
        if escape is not None:
            out += escape
        elif code < _CONTROL_LIMIT:
            out += f"\\u{code:04x}".encode("ascii")
        else:
            out += char.encode("utf-8")
    out.append(0x22)


def _format_double(value: float, path: str) -> bytes:
    """ECMAScript Number::toString 最短往返格式（RFC 8785 §3.2.2.3）。"""
    if not isfinite(value):
        raise CanonicalizationError(
            "canonical_non_finite_number", f"数值非有限：{value!r}", path
        )
    if value == 0.0:
        return b"0"
    sign = b"-" if value < 0 else b""
    mantissa, _, exponent = repr(abs(value)).partition("e")
    point = mantissa.index(".") if "." in mantissa else len(mantissa)
    digits = mantissa.replace(".", "")
    exp10 = int(exponent) if exponent else 0
    stripped = digits.lstrip("0")
    leading = len(digits) - len(stripped)  # <1 的数前导零个数
    digits = stripped.rstrip("0") or "0"  # 有效数字
    exponent10 = point + exp10 - leading  # value = 0.digits × 10^exponent10
    if FIXED_MIN <= abs(value) < FIXED_LIMIT:  # 定点形式
        if exponent10 <= 0:
            body = b"0." + b"0" * (-exponent10) + digits.encode("ascii")
        elif exponent10 >= len(digits):
            body = digits.encode("ascii") + b"0" * (exponent10 - len(digits))
        else:
            body = (
                digits[:exponent10].encode("ascii")
                + b"."
                + digits[exponent10:].encode("ascii")
            )
    else:  # 指数形式（小写 e；正指数带 +；指数无前导零）
        head = digits[0].encode("ascii")
        tail = b"." + digits[1:].encode("ascii") if len(digits) > 1 else b""
        power = exponent10 - 1
        marker = b"+" if power >= 0 else b""
        body = head + tail + b"e" + marker + str(power).encode("ascii")
    return sign + body


def _canonicalize_into(
    value: object, out: bytearray, *, semantic: bool, depth: int, path: str
) -> None:
    """递归序列化（R1～R4/R6）；semantic=True 时拒绝未预处理 float。"""
    if value is None:
        out += b"null"
    elif isinstance(value, bool):  # 必须先于 int（§2.2）
        out += b"true" if value else b"false"
    elif isinstance(value, int):
        if not -SAFE_INTEGER_LIMIT <= value <= SAFE_INTEGER_LIMIT:
            raise CanonicalizationError(
                "canonical_integer_out_of_range", f"整数越 I-JSON 安全域：{value!r}", path
            )
        out += str(value).encode("ascii")
    elif isinstance(value, float):
        if semantic:
            raise CanonicalizationError(
                "canonical_unprocessed_float",
                "语义前像含未预处理 float（先转 EngineeringQuantity）",
                path,
            )
        out += _format_double(value, path)
    elif isinstance(value, str):
        _dump_string(value, out, path)
    elif isinstance(value, (list, dict)):
        _dump_container(value, out, semantic=semantic, depth=depth, path=path)
    else:
        raise CanonicalizationError(
            "canonical_unsupported_type", f"未显式转换的类型：{type(value).__name__}", path
        )


def _dump_container(
    value: list[object] | dict[object, object],
    out: bytearray,
    *,
    semantic: bool,
    depth: int,
    path: str,
) -> None:
    """数组/对象序列化（R1/R6：保序、键序、深度与键数执法）。"""
    if depth >= MAX_DEPTH:
        raise CanonicalizationError(
            "canonical_resource_limit", f"嵌套深度超 {MAX_DEPTH}", path
        )
    if isinstance(value, list):
        out.append(0x5B)
        for index, item in enumerate(value):
            if index:
                out.append(0x2C)
            _canonicalize_into(
                item, out, semantic=semantic, depth=depth + 1, path=f"{path}/{index}"
            )
        out.append(0x5D)
        return
    if len(value) > MAX_OBJECT_KEYS:
        raise CanonicalizationError(
            "canonical_resource_limit", f"单对象键数超 {MAX_OBJECT_KEYS}", path
        )
    keys: list[str] = []
    for key in list(value):  # 键合法化先于排序（非 str 键/代理项半区在此拒绝）
        if not isinstance(key, str):
            raise CanonicalizationError(
                "canonical_non_string_key", f"object 键不是 str：{key!r}", path
            )
        _reject_surrogate(key, path)
        keys.append(key)
    out.append(0x7B)
    for index, key in enumerate(
        sorted(keys, key=lambda k: k.encode("utf-16-be", "surrogatepass"))
    ):
        if index:
            out.append(0x2C)
        _dump_string(key, out, path)
        out.append(0x3A)
        _canonicalize_into(
            value[key], out, semantic=semantic, depth=depth + 1,
            path=_pointer(path, key),
        )
    out.append(0x7D)


def _finish(out: bytearray) -> bytes:
    """输出尺寸执法（R6：canonical 输出同受 16 MiB 上限）。"""
    if len(out) > INPUT_MAX_BYTES:
        raise CanonicalizationError(
            "canonical_resource_limit", f"canonical 输出字节超 {INPUT_MAX_BYTES}"
        )
    return bytes(out)


def canonicalize_json(value: object) -> bytes:
    """受控 RFC 8785 序列化（通用域；float 允许，语义域见 hash_semantic）。"""
    out: bytearray = bytearray()
    _canonicalize_into(value, out, semantic=False, depth=0, path="")
    return _finish(out)


def _scan_depth(text: str) -> None:
    """解析前深度预检（防深嵌套在 json 递归内爆栈；R6）。"""
    depth = 0
    in_string = False
    escaped = False
    for char in text:
        if in_string:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                in_string = False
        elif char == '"':
            in_string = True
        elif char in "[{":
            depth += 1
            if depth > MAX_DEPTH:
                raise CanonicalizationError(
                    "canonical_resource_limit", f"JSON 嵌套深度超 {MAX_DEPTH}"
                )
        elif char in "]}":
            depth -= 1


def _reject_constant(name: str) -> None:
    raise CanonicalizationError(
        "canonical_non_finite_number", f"JSON 常量非有限：{name}"
    )


def _object_no_duplicates(pairs: list[tuple[str, object]]) -> dict[str, object]:
    seen: set[str] = set()
    for key, _ in pairs:
        if key in seen:
            raise CanonicalizationError(
                "canonical_duplicate_key", f"原始 JSON 对象键重复：{key!r}"
            )
        seen.add(key)
    return dict(pairs)


def _validate_parsed(value: object, path: str) -> None:
    """解析后值域校验：有限 float、安全整数、lone surrogate。"""
    if isinstance(value, bool) or value is None:
        return
    if isinstance(value, int):
        if not -SAFE_INTEGER_LIMIT <= value <= SAFE_INTEGER_LIMIT:
            raise CanonicalizationError(
                "canonical_integer_out_of_range", f"整数越 I-JSON 安全域：{value!r}", path
            )
    elif isinstance(value, float):
        if not isfinite(value):
            raise CanonicalizationError(
                "canonical_non_finite_number", f"数值非有限：{value!r}", path
            )
    elif isinstance(value, str):
        _reject_surrogate(value, path)
    elif isinstance(value, list):
        for index, item in enumerate(value):
            _validate_parsed(item, f"{path}/{index}")
    elif isinstance(value, dict):
        for key, item in value.items():
            _reject_surrogate(key, _pointer(path, key))
            _validate_parsed(item, _pointer(path, key))


def parse_json_strict(data: bytes) -> object:
    """严格原始 JSON 解析（§2.2/§2.5：非合法 JSON 文档、重复键、lone surrogate、
    非有限、越界整数拒绝）。"""
    if not isinstance(data, (bytes, bytearray)):
        raise CanonicalizationError(
            "canonical_unsupported_type", "parse_json_strict 只接受字节输入"
        )
    if len(data) > INPUT_MAX_BYTES:
        raise CanonicalizationError(
            "canonical_resource_limit", f"输入字节超 {INPUT_MAX_BYTES}"
        )
    try:
        text = bytes(data).decode("utf-8")
    except UnicodeDecodeError as exc:
        # R7：只在失败路径上二次解码——surrogatepass 成功＝非法字节全为编码代理项
        try:
            bytes(data).decode("utf-8", errors="surrogatepass")
        except UnicodeDecodeError:
            raise CanonicalizationError(
                "canonical_malformed_json", "输入不是合法 UTF-8"
            ) from exc
        raise CanonicalizationError(
            "canonical_lone_surrogate", "输入字节含 lone surrogate"
        ) from exc
    _scan_depth(text)
    try:
        value = json.loads(
            text, parse_constant=_reject_constant, object_pairs_hook=_object_no_duplicates
        )
    except json.JSONDecodeError as exc:
        raise CanonicalizationError(
            "canonical_malformed_json",
            f"不是合法 JSON 文档：{exc.msg}（col {exc.colno}）",
        ) from exc
    _validate_parsed(value, "")
    return value


def hash_semantic(domain: object, preimage: object) -> DigestResult:
    """语义哈希唯一入口（R3/R5）：域分离摘要，全库唯一语义 SHA-256 点。"""
    if not isinstance(domain, HashDomain):
        raise CanonicalizationError(
            "canonical_invalid_domain", "domain 必须是注册的 HashDomain"
        )
    if not isinstance(preimage, dict):
        raise CanonicalizationError(
            "canonical_unsupported_type",
            f"语义前像必须是对象：{type(preimage).__name__}",
        )
    out: bytearray = bytearray()
    _canonicalize_into(preimage, out, semantic=True, depth=0, path="")
    canonical_bytes = _finish(out)
    payload = domain.label.encode("ascii") + b"\0" + canonical_bytes
    schema_version = preimage.get("schema_version")
    return DigestResult(
        value=hashlib.sha256(payload).hexdigest(),
        domain_label=domain.label,
        canonical_version=CANONICAL_VERSION,
        hash_algorithm=HASH_ALGORITHM,
        preimage_schema_version=(
            schema_version if isinstance(schema_version, str) else None
        ),
    )


def hash_evidence_bytes(data: bytes) -> str:
    """证据原始字节 SHA-256（§4.1 a6）：不加域标签、不做 canonical 化。"""
    return hashlib.sha256(data).hexdigest()
