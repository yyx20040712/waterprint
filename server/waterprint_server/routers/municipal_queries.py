"""municipal 查询解析：GET 单值解析与事件输入判定（W4 生效面）。

输入:  DeclaredOperation（声明 query 面——schema 与公开边界同一渲染原语单源）、
       原始 query_string（构造映射前未解码原文）、request_id
输出:  parse_get_query（#1–16 语义原样——自 municipal_wire 按职责迁出）；
       parse_event_inputs/EventInputs（事件面：区分未提供/空/零/非零、百分号
       解码恰一次＋严格 UTF-8、解码后同名识别、重复不后值覆盖、游标 ASCII
       十进制文法＋去前导零、limit 公开 1..1000——WP2-B4 设计 §5.1）
"""

# ══════════════════════════════════════════════════════════════════
# 规格（WP2-B4 设计 §5.1——镜像测试 server/tests/wp2/test_event_replay.py
# 入参负例节点；期望真源=norms PROTOCOL 生效段）
# 【迁出】parse_get_query 及其私有助手自 municipal_wire 原样迁入——#1–16 的
#   单值歧义/缺值/limit 边界拒绝语义零变化（请求指纹与 POST 面仍在 wire）。
# 【事件输入】区分未提供（None/缺省页长）与空值（文法即拒）；查询名与值
#   百分号解码恰一次（坏转义保留原文交文法面拒）、严格 UTF-8（解码失败按
#   参数定码）；解码后同名并入单值歧义识别（重复同值亦拒——不后值覆盖）；
#   未声明参数不赋予含义（无重连头/通用 cursor/第二位置语义——不依赖未
#   声明字段）。
# 【游标】只收 ASCII 十进制非负整数（空/缺等号/负/符号/浮点/指数/乱码/非
#   数字→422 event_cursor_invalid）；去前导零后返回数字串——不在此转整数，
#   与可接受水位的长度/字典序比较及判定归 ReplayService.cursor_start（超长
#   数不触发 Python/SQLite 溢出）。GET 不为这些判定添加 400。
# 【limit】严格同法（ASCII 十进制＋去前导零＋按长度/字典序比公开上界再转
#   整数）；公开 1..1000、缺省 100（声明 schema default 单源）；错为 422
#   validation_failed。
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

import urllib.parse
from dataclasses import dataclass
from http import HTTPStatus
from typing import Any, Final

from waterprint.contracts.error_catalog import ErrorCode

from waterprint_server.routers.municipal_protocol import MunicipalHttpError, reject
from waterprint_server.services.openapi_catalog_common import (
    PAGE_DEFAULT_LIMIT,
    PAGE_MAX_LIMIT,
    DeclaredOperation,
    QueryParamSpec,
)

__all__ = ["EventInputs", "parse_event_inputs", "parse_get_query"]

_PAGE_PARAM: Final[str] = "limit"  # 公开页长参数名（声明面单源）
_CURSOR_PARAM: Final[str] = "after_seq"  # 事件游标参数名（#27/#28 同名——§5.1）


@dataclass(frozen=True)
class EventInputs:
    """事件 GET 输入（§5.1——判定值不在此转整数）。

    after_seq：None=未提供（缺省首次）；否则=ASCII 十进制数字串原文（去前
    导零、与可接受水位的长度/字典序比较及过期/越界判定归
    ReplayService.cursor_start——跨包单点）。
    limit：已解析页长（缺省 100；公开 1..1000）。
    """

    after_seq: str | None
    limit: int


class _DecodeError(Exception):  # 内部控制流（解析层→调用方按参数定码）
    """百分号解码/严格 UTF-8 失败（解码恰一次——不二次解码、不静默替换）。"""


def _decode_component(raw: str) -> str:
    """百分号解码恰一次＋严格 UTF-8（坏转义保留原文——文法面必拒）。"""
    try:
        return urllib.parse.unquote_to_bytes(raw).decode("utf-8")
    except UnicodeDecodeError as exc:
        raise _DecodeError from exc


def _cursor_reject(request_id: str) -> MunicipalHttpError:
    """游标文法拒绝（静态安全文案——不回显原始输入）。"""
    return reject(
        HTTPStatus.UNPROCESSABLE_ENTITY,
        ErrorCode.EVENT_CURSOR_INVALID,
        "after_seq 须为十进制非负整数（空、负、符号、浮点、指数、乱码均拒）",
        request_id,
    )


def _value_decode_reject(name: str, request_id: str) -> MunicipalHttpError:
    """参数值解码失败按参数定码（游标值→invalid；其余→validation_failed）。"""
    if name == _CURSOR_PARAM:
        return _cursor_reject(request_id)
    return reject(
        HTTPStatus.UNPROCESSABLE_ENTITY,
        ErrorCode.VALIDATION_FAILED,
        f"查询参数 {name} 值非严格 UTF-8（解码恰一次）",
        request_id,
        details={"field": name},
    )


def parse_get_query(
    declared: DeclaredOperation, raw_query: str, request_id: str
) -> dict[str, str | int]:
    """GET 声明 query 单值解析（歧义/越界→422；无关参数不解释——§4.1 原样）。"""
    declared_specs = {spec.name: spec for spec in declared.query_params}
    seen: dict[str, str] = {}
    for segment in raw_query.split("&") if raw_query else []:
        name, separator, value = segment.partition("=")
        if name not in declared_specs:
            continue  # 未声明参数不赋予含义（GET 无指纹面——不冒 400）
        if name in seen:
            raise reject(
                HTTPStatus.UNPROCESSABLE_ENTITY, ErrorCode.VALIDATION_FAILED,
                f"查询参数 {name} 单值歧义（不取其一）", request_id, details={"field": name},
            )
        if not separator or not value:
            raise reject(
                HTTPStatus.UNPROCESSABLE_ENTITY, ErrorCode.VALIDATION_FAILED,
                f"查询参数 {name} 缺值", request_id, details={"field": name},
            )
        seen[name] = value
    query: dict[str, str | int] = {}
    for name, spec in declared_specs.items():
        raw = seen.get(name)
        if name == _PAGE_PARAM:
            query[name] = _page_limit(spec, raw, request_id)
        else:
            query[name] = raw if raw is not None else ""
    return query


def _page_limit(spec: QueryParamSpec, raw: str | None, request_id: str) -> int:
    """limit 解析（#1–16 原样迁入：缺省/边界引用公开声明 schema 单源）。"""
    schema: dict[str, Any] = spec.schema
    raw_value = _limit_default(schema, raw)
    if not isinstance(raw_value, str):
        return raw_value
    if not raw_value.isascii() or not raw_value.isdigit():
        raise reject(
            HTTPStatus.UNPROCESSABLE_ENTITY, ErrorCode.VALIDATION_FAILED,
            "limit 须为十进制整数", request_id, details={"field": "limit"},
        )
    value = int(raw_value)
    minimum, maximum = schema.get("minimum"), schema.get("maximum")
    if (
        not isinstance(minimum, int) or not isinstance(maximum, int)
        or value < minimum or value > maximum
    ):
        raise reject(
            HTTPStatus.UNPROCESSABLE_ENTITY, ErrorCode.VALIDATION_FAILED,
            f"limit 越公开边界（{minimum}～{maximum}）", request_id,
            details={"field": "limit"},
        )
    return value


def _limit_default(schema: dict[str, Any], raw: str | None) -> str | int:
    """缺省值（公开声明 default=100）；显式值原样返回（#1–16 原样迁入）。"""
    if raw is not None:
        return raw
    default = schema.get("default")
    return default if isinstance(default, int) else PAGE_DEFAULT_LIMIT


def parse_event_inputs(
    declared: DeclaredOperation, raw_query: str, request_id: str
) -> EventInputs:
    """事件 GET 输入解析（§5.1——GET 不为这些判定添加 400，拒绝全为 422）。"""
    declared_specs = {spec.name: spec for spec in declared.query_params}
    seen: dict[str, str] = {}
    for segment in raw_query.split("&") if raw_query else []:
        name_raw, separator, value_raw = segment.partition("=")
        try:
            name = _decode_component(name_raw)
        except _DecodeError as exc:
            raise reject(
                HTTPStatus.UNPROCESSABLE_ENTITY, ErrorCode.VALIDATION_FAILED,
                "查询参数名非严格 UTF-8（解码恰一次）", request_id,
            ) from exc
        if name not in declared_specs:
            continue  # 未声明参数不赋予含义（无第二位置语义——不依赖未声明字段）
        if name in seen:
            raise reject(
                HTTPStatus.UNPROCESSABLE_ENTITY, ErrorCode.VALIDATION_FAILED,
                f"查询参数 {name} 单值歧义（重复查询不后值覆盖，同值亦拒）",
                request_id, details={"field": name},
            )
        try:
            seen[name] = _decode_component(value_raw) if separator else ""
        except _DecodeError as exc:
            raise _value_decode_reject(name, request_id) from exc
    return EventInputs(
        after_seq=_event_cursor(seen.get(_CURSOR_PARAM), request_id),
        limit=_event_limit(declared_specs.get(_PAGE_PARAM), seen.get(_PAGE_PARAM), request_id),
    )


def _event_cursor(raw: str | None, request_id: str) -> str | None:
    """游标文法（ASCII 十进制非负整数——原文数字串直返，不转整数防溢出）。

    去前导零与判定（长度/字典序比水位）归 ReplayService.cursor_start 单点。
    """
    if raw is None:
        return None  # 未提供＝缺省首次（判定面 a=C）
    if not raw or not raw.isascii() or not raw.isdigit():
        raise _cursor_reject(request_id)
    return raw


def _event_limit(spec: QueryParamSpec | None, raw: str | None, request_id: str) -> int:
    """limit 解析（缺省/公开 1..1000；文法同游标同法＋长度/字典序比上界防溢出）。"""
    if spec is None:
        return PAGE_DEFAULT_LIMIT  # 未声明页长参数的事件面（无 limit 输入位）
    schema: dict[str, Any] = spec.schema
    if raw is None:
        default = schema.get("default")
        return default if isinstance(default, int) else PAGE_DEFAULT_LIMIT
    if not raw or not raw.isascii() or not raw.isdigit():
        raise reject(
            HTTPStatus.UNPROCESSABLE_ENTITY, ErrorCode.VALIDATION_FAILED,
            "limit 须为十进制整数（空、符号、浮点、指数、乱码均拒）",
            request_id, details={"field": "limit"},
        )
    normalized = raw.lstrip("0") or "0"
    maximum = schema.get("maximum")
    bound = str(maximum) if isinstance(maximum, int) else str(PAGE_MAX_LIMIT)
    if len(normalized) > len(bound) or (len(normalized) == len(bound) and normalized > bound):
        raise reject(
            HTTPStatus.UNPROCESSABLE_ENTITY, ErrorCode.VALIDATION_FAILED,
            f"limit 越公开边界（1～{bound}）", request_id, details={"field": "limit"},
        )
    value = int(normalized)  # 长度/字典序比较后转换——不越上界（防溢出）
    minimum = schema.get("minimum")
    if not isinstance(minimum, int) or value < minimum:
        raise reject(
            HTTPStatus.UNPROCESSABLE_ENTITY, ErrorCode.VALIDATION_FAILED,
            "limit 低于公开下界", request_id, details={"field": "limit"},
        )
    return value
