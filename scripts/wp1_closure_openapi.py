"""closure source 子命令判定规则：OpenAPI /api/v2 段冻结面复核（openapi_v2_section 判定链）。

输入:  --openapi（入库件 api-contracts/openapi.json）
输出:  Verdict 判定数据（openapi_v2_section：名称/状态/详情/命中/排除/未执行；
       命中含 RFC 6901 JSON Pointer
"""

# ══════════════════════════════════════════════════════════════════
# 规格（WP1 S4c，2026-11-25；implementation-plan §5.3、§7.2；api-contract
#   §8；C-14；主控批复 Q4；S4c-R 返工 2026-12-04——独审 R1–R5 及主控残差
#   口径）：source 子命令的 openapi_v2_section 判定（C-03 §7.6.1 拆件形态：
#   入口只留编排与报告，判定规则归各判定模块；遍历与结构诊断再拆至
#   wp1_closure_openapi_structure.py——「行数预算只以拆分文件满足」）。
#   纯标准库、系统 Python 直跑；不 import pydantic 与 waterprint/waterprint_
#   server 包——对入库件 JSON 做结构判定。
#
# 【公开接口】1 名（TOML 登记；check_structure 双向校验）
#   openapi_v2_section_check(openapi_path) -> Verdict
#
# 【v2 段边界】唯一归属规则在遍历件 openapi_walk（完整 /api/v2 路径段）；
#   计数、遍历、扫描三面共用其同一份输出（R1）。以 /api/v2 起始却不属
#   段内的键只入数据面（adjacent_prefixed）——不单因相邻命名空间存在而
#   判 fail；仅当实际段计数不符时，在计数命中内指明疑似错分的相关路径。
#
# 【判定面】＝C-14 冻结面的字面期望（写死在本模块，不取自产品代码生成；
#   版本面随 WP2-b1 C-15/D1 迁移 3.1.1→3.2.0；WP2-b2 2026-12-10 随 D2/D3
#   契约演进批同步：info 3.0.0、路径 34、操作 40、单通道 38、tag 10 名）：
#   1 版本面：openapi=3.2.0 且 info.version=3.0.0；
#   2 v2 路径恰 34；
#   3 v2 操作恰 40（v2 path item 下的 HTTP 方法操作数）；
#   4 operationId：逐个 v2 操作须有驼峰 operationId（字符串且含大写字母；
#     R2——归属逐操作判定，不靠全文驼峰总数代偿）；全文档驼峰恰 40 且全局
#     唯一（重复报指针）。不建逐端点字面表；
#   5 security：securitySchemes 恰 {httpBearer, sseTokenQuery}；v2 40 操作
#     全声明 security＝非空数组，逐条目须为恰含一个获准方案的对象（R3——
#     空对象、多方案同条目、未获准方案、scopes 非字符串数组均按条目指针
#     报告）。合法形状恰两种（api-contract §5；主控 2026-12-04）：单通道恰
#     38＝仅 Bearer；双通道恰 2＝Bearer＋SSE 备选（sseTokenQuery），次序不
#     敏感——同一方案重复两次不是双通道，仅 query token 的单项不是单通道；
#   6 v2 tag 恰 10 名：v2-ai/v2-artifacts/v2-cases/v2-events/v2-meta/
#     v2-process-designs/v2-projects/v2-runs/v2-settings/v2-site-layouts；逐项须为字符串
#     （非字符串按序号指针报告）；
#   7 v2 全部 4xx/5xx 错误响应：content 须含 application/json，且该媒体的
#     schema.$ref 必须精确指向 #/components/schemas/ErrorEnvelope（R4——
#     只校验 application/json 的实际引用；schema、响应及媒体对象上的
#     描述、样例、注解不参与判定，其他媒体类型不扩大
#     校验面，同名字样不能抵扣）；
#   8 base_hash/latest 扫描面限定 v2 路径段内：v2 子树无 base_hash 键、无含
#     latest 的路径段（旧面 OpsChainResponse/latest_calc 等子串不在扫描面，
#     不误报——主控裁定 Q4）。
#
# 【结构异常】（R5）遍历所及的 paths、path item、操作（遍历件登记）与
#   responses、响应、security 条目、tags（本模块登记）任一处类型不符
#   OpenAPI 结构，即以指针登记命中并跳过该子树——其余面与其余操作照常
#   判定，不以异常或 traceback 代替报告。已知边界（主控 2026-12-04：R1–R7
#   外不扩）：嵌套深度超出解释器递归上限的入库件不属本判定面（严格解析
#   与扫描遍历均沿用递归）。
#
# 【判定口径】逐面独立判定，不因前项失败中断；命中一律携带 RFC 6901
#   JSON Pointer（~ → ~0、/ → ~1）；计数面在无单点违规对象时以集合指针
#   （如 /paths）登记。范围声明（excluded）如实记录扫描面限定——旧面不在
#   本判定范围。
#
# 【fail-closed】入库件缺失/不可解析/顶层非对象：status=fail＋登记未执行
#   项「逐面比对未执行」，绝不冒充通过（数据包判定链同口径）。
#
# 【依赖】依赖方向单一：本模块 → wp1_closure_openapi_structure →
#   wp1_closure_common；全仓无循环 import、无函数内 import。Verdict 与
#   PASS/FAIL 自 wp1_closure_common import，另以私有名 import 其 _keyset_
#   diff、_pointer、_read_json；自遍历件 import 公开名 openapi_walk 并以
#   私有名取用其 _Operation、_at_path、_brief、_kind（同目录兄弟模块间的
#   私有 import，主控裁定 C）。
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from wp1_closure_common import (  # noqa: E402
    FAIL,
    PASS,
    Verdict,
    _keyset_diff,
    _pointer,
    _read_json,
)
from wp1_closure_openapi_structure import (  # noqa: E402
    _Operation,
    _at_path,
    _brief,
    _kind,
    openapi_walk,
)

__all__ = ["openapi_v2_section_check"]

_NAME = "openapi_v2_section"
_V2_SEGMENT = "/api/v2"
#: C-14 冻结面（字面期望；2026-11-25 主控批复 Q4，不取自产品代码生成；
#: 版本随 WP2-b1 C-15/D1 迁移 3.2.0——2026-12-10）
_OPENAPI_VERSION = "3.2.0"
_INFO_VERSION = "3.0.0"  # WP2-b2（ADR-041）：与 info.version/ApiMeta 联动
_V2_PATHS_EXPECTED = 34  # WP2-b2：32→34（run-options＋settings）
_V2_OPERATIONS_EXPECTED = 40  # WP2-b2：37→40（#37～#39）
_CAMEL_EXPECTED = 40
_BEARER_SCHEME, _SSE_QUERY_SCHEME = "httpBearer", "sseTokenQuery"
#: securitySchemes 恰两方案：Bearer 主通道＋SSE 端点的 query token 备选通道
_SCHEMES_EXPECTED = frozenset({_BEARER_SCHEME, _SSE_QUERY_SCHEME})
_SCHEMES_NOTE = "/".join(sorted(_SCHEMES_EXPECTED))
_V2_SINGLE_EXPECTED, _V2_DOUBLE_EXPECTED = 38, 2  # WP2-b2：35→38
_V2_TAGS_EXPECTED = frozenset({
    "v2-ai", "v2-artifacts", "v2-cases", "v2-events", "v2-meta",
    "v2-process-designs", "v2-projects", "v2-runs", "v2-settings",  # WP2-b2
    "v2-site-layouts",
})
_ENVELOPE = "ErrorEnvelope"
#: 面 7 仅比较实际引用的目标值，允许 schema 自带说明。
_ENVELOPE_REF = f"#/components/schemas/{_ENVELOPE}"
_JSON_MEDIA_TYPE = "application/json"
_FORBIDDEN_KEY = "base_hash"
_FORBIDDEN_PATH_TOKEN = "latest"
#: 计数命中内指明疑似错分路径的条数上限（R1 残差口径）
_SUSPECT_LIMIT = 8
#: 范围声明（排除项）：如实报告本判定的扫描面限定
_SCOPE_EXCLUDED = (
    "扫描面限定 /api/v2 路径段：旧面（含 OpsChainResponse/latest_calc 等"
    "子串）不在本判定范围（主控裁定 Q4）",
)


def _is_camel(name: object) -> bool:
    """驼峰 operationId 判定（C-14 调研口径：字符串且含大写字母）。"""
    return isinstance(name, str) and any(char.isupper() for char in name)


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
        where = "/info/version" if isinstance(info, dict) else "/info"
        hits.append(f"{where}: info.version {version!r} ≠ 冻结值 {_INFO_VERSION!r}")
    return hits


def _count_hits(
    v2_paths: set[str], adjacent: tuple[str, ...], v2_operations: tuple[_Operation, ...]
) -> list[str]:
    """面 2＋3：v2 路径数、v2 操作数的冻结计数（R1 残差口径）。

    邻接前缀键不单因存在而命中；仅当实际段计数不符时，在同一命中内指明
    疑似错分的相关路径（fail 归因＝实际数量减少，非邻接命名空间在场）。
    """
    hits: list[str] = []
    if len(v2_paths) != _V2_PATHS_EXPECTED:
        message = f"/paths: /api/v2 路径 {len(v2_paths)} ≠ 冻结值 {_V2_PATHS_EXPECTED}"
        if adjacent:
            shown = "、".join(_pointer("/paths", path) for path in adjacent[:_SUSPECT_LIMIT])
            more = "" if len(adjacent) <= _SUSPECT_LIMIT else f"…等 {len(adjacent)} 条"
            message += f"（相邻命名空间疑为 v2 路径错分，不计入本段：{shown}{more}）"
        hits.append(message)
    if len(v2_operations) != _V2_OPERATIONS_EXPECTED:
        hits.append(
            f"/paths: /api/v2 操作 {len(v2_operations)} ≠ 冻结值 {_V2_OPERATIONS_EXPECTED}"
        )
    return hits


def _operation_id_hits(
    operations: tuple[_Operation, ...], v2_operations: tuple[_Operation, ...]
) -> list[str]:
    """面 4：逐个 v2 操作的 operationId 须为驼峰；全文档驼峰恰 37 且全局唯一。"""
    hits: list[str] = []
    for path, method, operation in v2_operations:
        operation_id = operation.get("operationId")
        if not _is_camel(operation_id):
            hits.append(
                f"{_at_path('/paths', path, method, 'operationId')}: "
                f"v2 操作 operationId 须为驼峰（含大写字母）字符串，现为 {_brief(operation_id)}"
            )
    seen: dict[str, list[str]] = {}
    for path, method, operation in operations:
        operation_id = operation.get("operationId")
        if isinstance(operation_id, str):
            seen.setdefault(operation_id, []).append(
                _at_path("/paths", path, method, "operationId")
            )
    camel = [name for name in seen if _is_camel(name)]
    if len(camel) != _CAMEL_EXPECTED:
        hits.append(f"/paths: 驼峰 operationId {len(camel)} ≠ 冻结值 {_CAMEL_EXPECTED}")
    for name, pointers in sorted(seen.items()):
        for duplicate in pointers[1:]:
            hits.append(f"{duplicate}: operationId 重复：{name}")
    return hits


def _scheme_names(security: list, at: str, hits: list[str]) -> list[str]:
    """security 各条目的获准方案名；条目不合法即记命中（条目指针）且不入列。

    合法条目＝恰含一个键的对象，键为获准方案，值为 scopes 字符串数组。
    """
    names: list[str] = []
    for index, requirement in enumerate(security):
        at_entry = _pointer(at, index)
        if not isinstance(requirement, dict) or len(requirement) != 1:
            hits.append(
                f"{at_entry}: security 条目须为恰含一个 scheme 的对象，现为 {_brief(requirement)}"
            )
            continue
        name = next(iter(requirement))
        scopes = requirement[name]
        if name not in _SCHEMES_EXPECTED:
            hits.append(
                f"{at_entry}: security 条目引用未获准 scheme {name!r}"
                f"（获准＝securitySchemes 冻结键集 {_SCHEMES_NOTE}）"
            )
        elif not (isinstance(scopes, list) and all(isinstance(scope, str) for scope in scopes)):
            hits.append(
                f"{at_entry}: scheme {name!r} 的 scopes 须为字符串数组，现为 {_kind(scopes)}"
            )
        else:
            names.append(name)
    return names


def _security_hits(
    document: dict, v2_operations: tuple[_Operation, ...]
) -> list[str]:
    """面 5：securitySchemes 键集恰二；v2 操作逐条目合法。

    单通道恰 35＝仅 Bearer；双通道恰 2＝Bearer＋SSE 备选（两种获准且不同的方案）。
    """
    hits: list[str] = []
    components = document.get("components")
    schemes = components.get("securitySchemes") if isinstance(components, dict) else None
    if not isinstance(schemes, dict):
        hits.append(
            f"/components/securitySchemes: securitySchemes 须为对象（现为 {_kind(schemes)}）"
        )
    elif diff := _keyset_diff(set(schemes), _SCHEMES_EXPECTED):
        hits.append(f"/components/securitySchemes: 键集不符（{diff}）")
    single = double = 0
    for path, method, operation in v2_operations:
        security = operation.get("security")
        at = _at_path("/paths", path, method, "security")
        if not isinstance(security, list) or not security:
            hits.append(f"{at}: v2 操作未声明 security（须为非空数组，现为 {_kind(security)}）")
            continue
        names = _scheme_names(security, at, hits)
        if len(names) < len(security):
            continue  # 条目级命中已报；本操作不计入单/双通道
        if len(names) == 1 and names == [_BEARER_SCHEME]:
            single += 1
        elif len(names) == 1:
            hits.append(
                f"{at}: security 单通道须为 {_BEARER_SCHEME!r}（{_SSE_QUERY_SCHEME!r} "
                f"仅为 SSE 备选，不作单通道），现为 {_brief(security)}"
            )
        elif len(names) == _V2_DOUBLE_EXPECTED and names[0] != names[1]:
            double += 1
        elif len(names) == _V2_DOUBLE_EXPECTED:
            # 重复报在第二条目（第二次出现者即重复项）的指针上
            hits.append(
                f"{_pointer(at, 1)}: security 双通道须为两种获准且不同的方案（{names[0]!r} 重复）"
            )
        else:
            hits.append(
                f"{at}: security 通道数 {len(names)} 超冻结面（至多 {_V2_DOUBLE_EXPECTED}）"
            )
    if single != _V2_SINGLE_EXPECTED or double != _V2_DOUBLE_EXPECTED:
        hits.append(
            f"/paths: v2 security 通道分布 单通道 {single}≠{_V2_SINGLE_EXPECTED}"
            f" 或 双通道 {double}≠{_V2_DOUBLE_EXPECTED}"
        )
    return hits


def _tag_hits(v2_operations: tuple[_Operation, ...]) -> list[str]:
    """面 6：v2 tag 恰 10 名（清单冻结；WP2-b2 增 v2-settings）。

    逐项须为字符串；越名与非法项按序号指针报告，缺名汇总登记。
    """
    hits: list[str] = []
    present: set[str] = set()
    for path, method, operation in v2_operations:
        tags = operation.get("tags")
        if not isinstance(tags, list):
            hits.append(
                f"{_at_path('/paths', path, method, 'tags')}: tags 须为数组（现为 {_kind(tags)}）"
            )
            continue
        at = _at_path("/paths", path, method, "tags")
        for index, tag in enumerate(tags):
            if not isinstance(tag, str):
                hits.append(f"{_pointer(at, index)}: tag 非字符串：{_brief(tag)}")
            elif tag not in _V2_TAGS_EXPECTED:
                hits.append(f"{_pointer(at, index)}: v2 tag 越冻结清单：{tag!r}")
            else:
                present.add(tag)
    if diff := _keyset_diff(present, _V2_TAGS_EXPECTED):
        hits.append(f"/paths: v2 tag 集合与冻结 10 名不符（{diff}）")
    return hits


def _error_response_hits(response: object, code: str, at: str) -> list[str]:
    """单个 4xx/5xx 响应对象的信封判定（R4 残差口径）。

    只校验 application/json 的实际 schema 引用恰为 ErrorEnvelope 单一 $ref；
    描述、样例、注解（x-*）与附加的其他媒体类型（schema 任意）不在校验面，
    同名字样不能抵扣；媒体对象结构异常仍按指针报告。
    """
    if not isinstance(response, dict):
        return [f"{at}: {code} 响应须为对象（现为 {_kind(response)}）"]
    content = response.get("content")
    if not isinstance(content, dict):
        return [f"{at}: {code} 响应未引用 {_ENVELOPE}（content 须为对象，现为 {_kind(content)}）"]
    if not content:
        return [f"{at}: {code} 响应未引用 {_ENVELOPE}（content 不得为空对象）"]
    hits: list[str] = []
    if _JSON_MEDIA_TYPE not in content:
        hits.append(f"{at}: {code} 响应未引用 {_ENVELOPE}（content 缺 {_JSON_MEDIA_TYPE}）")
    else:
        at_media = _pointer(_pointer(at, "content"), _JSON_MEDIA_TYPE)
        media = content[_JSON_MEDIA_TYPE]
        if not isinstance(media, dict):
            hits.append(f"{at_media}: 媒体类型须为对象（现为 {_kind(media)}）")
        else:
            schema = media.get("schema")
            if not isinstance(schema, dict) or schema.get("$ref") != _ENVELOPE_REF:
                hits.append(
                    f"{at_media}/schema: {code} 响应未引用 {_ENVELOPE}"
                    f"（$ref 须为 {_ENVELOPE_REF!r}，现有 schema 为 {_brief(schema)}）"
                )
    for media_type, media in content.items():
        if media_type != _JSON_MEDIA_TYPE and not isinstance(media, dict):
            hits.append(
                f"{_pointer(_pointer(at, 'content'), media_type)}: "
                f"媒体类型须为对象（现为 {_kind(media)}）"
            )
    return hits


def _envelope_hits(
    v2_operations: tuple[_Operation, ...]
) -> tuple[list[str], int]:
    """面 7：v2 全部 4xx/5xx 响应引用 ErrorEnvelope。返回（命中, 4xx/5xx 响应数）。"""
    hits: list[str] = []
    errors = 0
    for path, method, operation in v2_operations:
        responses = operation.get("responses")
        at = _at_path("/paths", path, method)
        if not isinstance(responses, dict):
            hits.append(
                f"{_pointer(at, 'responses')}: responses 须为对象（现为 {_kind(responses)}）"
            )
            continue
        for code, response in responses.items():
            if not str(code).startswith(("4", "5")):
                continue
            errors += 1
            hits.extend(_error_response_hits(response, str(code), _at_path(at, "responses", code)))
    return hits, errors


def _scan_hits(paths: dict, v2_paths: set[str]) -> list[str]:
    """面 8：/api/v2 段内无 base_hash 键、无含 latest 的路径段（键面精确匹配）。"""
    hits: list[str] = [
        f"{_pointer('/paths', path)}: 路径段含 {_FORBIDDEN_PATH_TOKEN!r}"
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

    for path in sorted(v2_paths):
        item = paths.get(path)
        if isinstance(item, dict):
            walk(item, _pointer("/paths", path))
    return hits


def openapi_v2_section_check(openapi_path: Path) -> Verdict:
    """openapi_v2_section：C-14 冻结面逐面复核（版本/边界计数/ID/安全通道/tag/信封/扫描面）。"""
    document, unreadable = _read_json(openapi_path)
    if not isinstance(document, dict):
        message = f"{_NAME}: OpenAPI 入库件不可读或不可解析（{unreadable or '顶层须为对象'}）"
        return Verdict(
            _NAME, FAIL, message, (message,), _SCOPE_EXCLUDED,
            ("逐面比对未执行：入库件不可用",),
        )
    walk = openapi_walk(document)
    hits: list[str] = list(walk.structure_hits)
    hits.extend(_version_hits(document))
    hits.extend(_count_hits(set(walk.v2_paths), walk.adjacent_prefixed, walk.v2_operations))
    hits.extend(_operation_id_hits(walk.operations, walk.v2_operations))
    hits.extend(_security_hits(document, walk.v2_operations))
    hits.extend(_tag_hits(walk.v2_operations))
    envelope_hits, errors = _envelope_hits(walk.v2_operations)
    hits.extend(envelope_hits)
    hits.extend(_scan_hits(walk.paths, set(walk.v2_paths)))
    detail = (
        f"OpenAPI /api/v2 段冻结面（C-14 字面期望）：openapi {_OPENAPI_VERSION}、"
        f"info {_INFO_VERSION}；v2 路径 {len(walk.v2_paths)}、操作 {len(walk.v2_operations)}；"
        f"4xx/5xx 响应 {errors} 个全须引用 {_ENVELOPE}；扫描面限定 /api/v2 路径段"
    )
    return Verdict(_NAME, FAIL if hits else PASS, detail, tuple(hits), _SCOPE_EXCLUDED, ())
