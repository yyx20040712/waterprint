"""closure source 子命令判定规则：OpenAPI /api/v2 段冻结面复核（openapi_v2_section 判定链）。

输入:  --openapi（入库件 api-contracts/openapi.json）
输出:  Verdict 判定数据（openapi_v2_section：名称/状态/详情/命中/排除/未执行；
       Check 包装与报告归 check_municipal_closure）；命中含 RFC 6901 JSON Pointer
"""

# ══════════════════════════════════════════════════════════════════
# 规格（WP1 S4c，2026-11-25；implementation-plan §5.3、§7.2；api-contract
#   §8；C-14；主控批复 Q4）：source 子命令的 openapi_v2_section 判定
#   （C-03 §7.6.1 拆件形态：入口只留编排与报告，判定规则归各判定模块）。
#   纯标准库、系统 Python 直跑；不 import pydantic 与 waterprint/
#   waterprint_server 包——对入库件 JSON 做结构判定。
#
# 【公开接口】1 名（TOML 登记；check_structure 双向校验）
#   openapi_v2_section_check(openapi_path) -> Verdict
#
# 【判定面】＝C-14 冻结面的字面期望（写死在本模块，不取自产品代码生成）：
#   1 版本面：openapi=3.1.1 且 info.version=2.0.0；
#   2 v2 路径恰 32（/api/v2 前缀的 path 键数）；
#   3 v2 操作恰 37（v2 path item 下的 HTTP 方法操作数）；
#   4 驼峰 operationId 恰 37 且全文档全局唯一（驼峰＝含大写字母，与
#     C-14 调研口径一致：37 个驼峰恰为 v2 全部操作）；
#   5 securitySchemes 恰 {httpBearer, sseTokenQuery}，且 v2 37 操作全
#     声明 security（35 单通道＋2 双通道，双通道＝security 数组含两个
#     scheme 条目）；
#   6 v2 tag 恰 9 名：v2-ai/v2-artifacts/v2-cases/v2-events/v2-meta/
#     v2-process-designs/v2-projects/v2-runs/v2-site-layouts；
#   7 v2 全部 4xx/5xx 错误响应引用 ErrorEnvelope；
#   8 base_hash/latest 扫描面限定 /api/v2 路径段内：v2 子树无 base_hash
#     键、无含 latest 的路径段（旧面 OpsChainResponse/latest_calc 等
#     子串不在扫描面，不误报——主控裁定 Q4）。
#
# 【判定口径】逐面独立判定，不因前项失败中断；命中一律携带 RFC 6901
#   JSON Pointer（~ → ~0、/ → ~1，_pointer 助手）；计数面在无单点违规
#   对象时以集合指针（如 /paths）登记。范围声明（excluded）如实记录
#   扫描面限定——旧面不在本判定范围。
#
# 【fail-closed】入库件缺失/不可解析/顶层非对象：status=fail＋登记未执行
#   项「逐面比对未执行」，绝不冒充通过（数据包判定链同口径）。
#
# 【依赖】依赖方向单一：本模块 → wp1_closure_common；全仓无循环 import、
#   无函数内 import。Verdict 与 PASS/FAIL 自 wp1_closure_common import；
#   另以私有名 import 其 _keyset_diff、_pointer、_read_json（同目录兄弟
#   模块间的私有 import，主控裁定 C）。自身无私有助手模块。
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Iterator

sys.path.insert(0, str(Path(__file__).resolve().parent))
from wp1_closure_common import (  # noqa: E402
    FAIL,
    PASS,
    Verdict,
    _keyset_diff,
    _pointer,
    _read_json,
)

__all__ = ["openapi_v2_section_check"]

_NAME = "openapi_v2_section"
_V2_PREFIX = "/api/v2"
_METHODS = ("get", "put", "post", "delete", "options", "head", "patch", "trace")

# ── C-14 冻结面（字面期望；2026-11-25 主控批复 Q4，不取自产品代码生成）──
_OPENAPI_VERSION = "3.1.1"
_INFO_VERSION = "2.0.0"
_V2_PATHS_EXPECTED = 32
_V2_OPERATIONS_EXPECTED = 37
_CAMEL_EXPECTED = 37
_SCHEMES_EXPECTED = frozenset({"httpBearer", "sseTokenQuery"})
_V2_SINGLE_EXPECTED, _V2_DOUBLE_EXPECTED = 35, 2
_V2_TAGS_EXPECTED = frozenset({
    "v2-ai", "v2-artifacts", "v2-cases", "v2-events", "v2-meta",
    "v2-process-designs", "v2-projects", "v2-runs", "v2-site-layouts",
})
_ENVELOPE = "ErrorEnvelope"
_FORBIDDEN_KEY = "base_hash"
_FORBIDDEN_PATH_TOKEN = "latest"
#: 范围声明（排除项）：如实报告本判定的扫描面限定
_SCOPE_EXCLUDED = (
    "扫描面限定 /api/v2 路径段：旧面（含 OpsChainResponse/latest_calc 等"
    "子串）不在本判定范围（主控裁定 Q4）",
)


def _operations(document: dict, v2_only: bool) -> Iterator[tuple[str, str, dict]]:
    """遍历操作：(路径, 方法, 操作对象)；v2_only 限定 /api/v2 前缀路径。"""
    paths = document.get("paths")
    if not isinstance(paths, dict):
        return
    for path, item in paths.items():
        if not isinstance(path, str) or not isinstance(item, dict):
            continue
        if v2_only and not path.startswith(_V2_PREFIX):
            continue
        for method in _METHODS:
            operation = item.get(method)
            if isinstance(operation, dict):
                yield path, method, operation


def _at_path(pointer: str, path: str, method: str, *segments: object) -> str:
    """操作子树指针：/paths/<路径~1转义>/<方法>/<后续段>。"""
    at = _pointer(_pointer(pointer, path), method)
    for segment in segments:
        at = _pointer(at, segment)
    return at


def _version_hits(document: dict) -> list[str]:
    """面 1：openapi 与 info.version 的冻结值。"""
    hits: list[str] = []
    if document.get("openapi") != _OPENAPI_VERSION:
        hits.append(
            f"/openapi: openapi {document.get('openapi')!r} ≠ 冻结值 {_OPENAPI_VERSION!r}"
        )
    info = document.get("info")
    version = info.get("version") if isinstance(info, dict) else None
    if version != _INFO_VERSION:
        hits.append(
            f"/info/version: info.version {version!r} ≠ 冻结值 {_INFO_VERSION!r}"
        )
    return hits


def _count_hits(document: dict, v2_paths: set[str]) -> tuple[list[str], int]:
    """面 2＋3：v2 路径数与 v2 操作数的冻结计数。返回（命中, v2 操作数）。"""
    hits: list[str] = []
    if len(v2_paths) != _V2_PATHS_EXPECTED:
        hits.append(
            f"/paths: /api/v2 路径 {len(v2_paths)} ≠ 冻结值 {_V2_PATHS_EXPECTED}"
        )
    v2_operations = sum(1 for _ in _operations(document, v2_only=True))
    if v2_operations != _V2_OPERATIONS_EXPECTED:
        hits.append(
            f"/paths: /api/v2 操作 {v2_operations} ≠ 冻结值 {_V2_OPERATIONS_EXPECTED}"
        )
    return hits, v2_operations


def _operation_id_hits(document: dict) -> list[str]:
    """面 4：驼峰 operationId 恰 37；全文档 operationId 全局唯一（重复报指针）。"""
    seen: dict[str, list[str]] = {}
    for path, method, operation in _operations(document, v2_only=False):
        operation_id = operation.get("operationId")
        if isinstance(operation_id, str):
            seen.setdefault(operation_id, []).append(_at_path("/paths", path, method, "operationId"))
    hits: list[str] = []
    camel = [name for name in seen if any(char.isupper() for char in name)]
    if len(camel) != _CAMEL_EXPECTED:
        hits.append(f"/paths: 驼峰 operationId {len(camel)} ≠ 冻结值 {_CAMEL_EXPECTED}")
    for name, pointers in sorted(seen.items()):
        for duplicate in pointers[1:]:
            hits.append(f"{duplicate}: operationId 重复：{name}")
    return hits


def _security_hits(document: dict) -> list[str]:
    """面 5：securitySchemes 键集恰二；v2 操作全声明 security（单 35＋双 2）。"""
    hits: list[str] = []
    components = document.get("components")
    schemes = components.get("securitySchemes") if isinstance(components, dict) else None
    if not isinstance(schemes, dict):
        hits.append("/components/securitySchemes: securitySchemes 须为对象")
    elif diff := _keyset_diff(set(schemes), _SCHEMES_EXPECTED):
        hits.append(f"/components/securitySchemes: 键集不符（{diff}）")
    single = double = undeclared = 0
    for path, method, operation in _operations(document, v2_only=True):
        security = operation.get("security")
        channels = len(security) if isinstance(security, list) else 0
        if channels == 0:
            undeclared += 1
            hits.append(
                f"{_at_path('/paths', path, method, 'security')}: v2 操作未声明 security"
            )
        elif channels == 1:
            single += 1
        elif channels == 2:
            double += 1
        else:
            hits.append(
                f"{_at_path('/paths', path, method, 'security')}: security 通道数 {channels} 超冻结面（至多 2）"
            )
    if single != _V2_SINGLE_EXPECTED or double != _V2_DOUBLE_EXPECTED:
        hits.append(
            f"/paths: v2 security 通道分布 单通道 {single}≠{_V2_SINGLE_EXPECTED}"
            f" 或 双通道 {double}≠{_V2_DOUBLE_EXPECTED}"
        )
    return hits


def _tag_hits(document: dict) -> list[str]:
    """面 6：v2 tag 恰 9 名（清单冻结）；越名报操作指针，缺名汇总登记。"""
    hits: list[str] = []
    present: set[str] = set()
    for path, method, operation in _operations(document, v2_only=True):
        tags = operation.get("tags")
        if not isinstance(tags, list):
            hits.append(f"{_at_path('/paths', path, method, 'tags')}: tags 须为数组")
            continue
        at = _at_path("/paths", path, method, "tags")
        for tag in tags:
            present.add(tag) if isinstance(tag, str) else hits.append(f"{at}: tag 非字符串：{tag!r}")
        hits.extend(
            f"{at}: v2 tag 越冻结清单：{tag!r}" for tag in tags if tag not in _V2_TAGS_EXPECTED
        )
    if diff := _keyset_diff(present, _V2_TAGS_EXPECTED):
        hits.append(f"/paths: v2 tag 集合与冻结 9 名不符（{diff}）")
    return hits


def _envelope_hits(document: dict) -> list[str]:
    """面 7：v2 全部 4xx/5xx 错误响应引用 ErrorEnvelope（序列化含式判定）。"""
    hits: list[str] = []
    for path, method, operation in _operations(document, v2_only=True):
        responses = operation.get("responses")
        if not isinstance(responses, dict):
            continue
        for code, response in responses.items():
            code_text = str(code)
            if not (code_text.startswith("4") or code_text.startswith("5")):
                continue
            serialized = json.dumps(response, ensure_ascii=False)
            if _ENVELOPE not in serialized:
                hits.append(
                    f"{_at_path('/paths', path, method, 'responses', code)}"
                    f": {code_text} 响应未引用 {_ENVELOPE}"
                )
    return hits


def _scan_hits(document: dict, v2_paths: set[str]) -> list[str]:
    """面 8：/api/v2 段内无 base_hash 键、无含 latest 的路径段（键面精确匹配）。"""
    hits: list[str] = [
        f"/paths/{path.replace('~', '~0').replace('/', '~1')}: 路径段含 {_FORBIDDEN_PATH_TOKEN!r}"
        for path in sorted(v2_paths)
        if _FORBIDDEN_PATH_TOKEN in path
    ]

    def walk(node: object, pointer: str) -> None:
        if isinstance(node, dict):
            for key, value in node.items():
                at = _pointer(pointer, key)
                if key == _FORBIDDEN_KEY:
                    hits.append(f"{at}: v2 段出现禁用键 {_FORBIDDEN_KEY}")
                walk(value, at)
        elif isinstance(node, list):
            for index, item in enumerate(node):
                walk(item, f"{pointer}/{index}")

    paths = document.get("paths")
    if isinstance(paths, dict):
        for path in sorted(v2_paths):
            item = paths.get(path)
            if isinstance(item, dict):
                walk(item, _pointer("/paths", path))
    return hits


def openapi_v2_section_check(openapi_path: Path) -> Verdict:
    """openapi_v2_section：C-14 冻结面逐面复核（版本/计数/唯一性/security/tag/信封/扫描面）。"""
    document, unreadable = _read_json(openapi_path)
    if not isinstance(document, dict):
        message = f"{_NAME}: OpenAPI 入库件不可读或不可解析（{unreadable or '顶层须为对象'}）"
        return Verdict(
            _NAME, FAIL, message, (message,), _SCOPE_EXCLUDED,
            ("逐面比对未执行：入库件不可用",),
        )
    paths = document.get("paths")
    v2_paths = {
        path for path in (paths if isinstance(paths, dict) else ())
        if isinstance(path, str) and path.startswith(_V2_PREFIX)
    }
    hits: list[str] = []
    errors = 0
    hits.extend(_version_hits(document))
    count_hits, v2_operations = _count_hits(document, v2_paths)
    hits.extend(count_hits)
    hits.extend(_operation_id_hits(document))
    hits.extend(_security_hits(document))
    hits.extend(_tag_hits(document))
    envelope_hits = _envelope_hits(document)
    hits.extend(envelope_hits)
    for path, method, operation in _operations(document, v2_only=True):
        responses = operation.get("responses")
        if isinstance(responses, dict):
            errors += sum(
                1 for code in responses
                if str(code).startswith(("4", "5"))
            )
    hits.extend(_scan_hits(document, v2_paths))
    detail = (
        f"OpenAPI /api/v2 段冻结面（C-14 字面期望）：openapi {_OPENAPI_VERSION}、"
        f"info {_INFO_VERSION}；v2 路径 {len(v2_paths)}、操作 {v2_operations}；"
        f"4xx/5xx 响应 {errors} 个全须引用 {_ENVELOPE}；扫描面限定 /api/v2 路径段"
    )
    return Verdict(_NAME, FAIL if hits else PASS, detail, tuple(hits), _SCOPE_EXCLUDED, ())
