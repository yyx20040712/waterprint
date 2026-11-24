"""closure source 子命令判定规则：结构文件形状与独立快照全等（registry_catalog 判定链的结构段）。

输入:  manifest 登记文件清单（files）＋数据包根＋显式 registry_version＋独立快照路径
输出:  structure_catalog_hits：结构文件 ↔ 独立快照的全部命中（list[str]）；
       不可执行时登记未执行项并返回原因命中
"""

# ══════════════════════════════════════════════════════════════════
# 规格（WP1-b1 S3b，2026-11-23；registry-boundary §4.2～§4.3、§1.1.1、§5.1；
#   test-plan §2.7～§2.8；主控裁定 C-11；拆分见 C-13 第 7 条与再拆裁定）：
#   source 子命令 registry_catalog 判定链的结构段（C-03 §7.6.1 拆件形态：
#   入口只留编排与报告）。纯标准库、系统 Python 直跑；不 import pydantic 与
#   waterprint/waterprint_server 包——对已解析 JSON 做结构判定（键集精确、
#   字面量值、形状），口径同 L0 模型与装载器，不复用其代码。判定规则逐条：
#
# 【公开接口】1 名（TOML 登记；check_structure 双向校验）
#   structure_catalog_hits(files, base, version, snapshot, skipped)：取
#   role＝unit_definitions 的登记文件，与独立快照比对；返回命中清单，并把
#   「结构目录比对未执行」的原因追加进 skipped（调用方登记为未执行项）。
#
# 【判定链】逐条规则：
#   1 独立快照行可用性（_snapshot_rows／_rows_usable）：独立快照缺失/不可
#     解析/形状不合（definitions 须为非空行数组且逐字段类型精确，bool 不冒充
#     int）→ 返回原因命中并登记未执行项「结构目录比对未执行：独立快照不可用」。
#   2 结构文件定位与读取：登记路径越出数据包或文件不在场 → 返回命中并登记
#     未执行项；不可读/不可解析同理（fail closed）。
#   3 结构文件顶层（_envelope_hits）：须为对象；键集精确为 {schema_version,
#     registry_version, definitions}；registry_version＝显式入参（版本混装即拒）；
#     definitions 须为数组；逐项须为对象；unit_type 全目录唯一。
#   4 逐定义（_header_hits）：键集精确（11 键，不含 unit_definition_hash）；不得
#     自带 unit_definition_hash；字面量 registry_version＝显式入参、business_line＝
#     municipal、definition_status＝pending；label_zh 非空字符串；unit_type/
#     label_zh 含 mine（不区分大小写）直接拒（独立于快照全等的矿井水缺席防线）；
#     数值/布尔叶一律拒（_numeric_hits——生产数值声明）。
#   5 端口（_ports_hits）：非空数组；每项恰三键 {port_id, fluid, direction}；
#     port_id 非空字符串且定义内唯一；fluid∈{WATER, SLUDGE}；direction∈{IN, OUT}。
#   6 规格槽（_slots_hits／_ref_hits）：四类槽 parameter_spec_refs/
#     formula_spec_refs/constraint_spec_refs/condition_mapping_spec_refs 须为引用
#     数组（不得为裸 pending、布尔、null、对象）；每条引用恰五键 PendingSpecRef——
#     不得出现 spec_key/version/spec_hash（伪造 VersionedSpecRef 即拒）、键集精确
#     为五键、ref_kind＝PendingSpecRef、expected_spec_kind＝槽名对应（parameter/
#     formula/constraint/condition_mapping）、status＝pending_formal_text、
#     expected_spec_key 为 null 或非空字符串、since 为 ISO 日历日期字符串（正验
#     格式后再拒 2026-02-30 一类）；公式槽、约束槽各恰一条。
#   7 来源引用（_source_refs_hits）：数组；每项恰两键 {source_id, clause}，
#     source_id 非空，clause 为字符串或 null。
#   8 独立快照全等（_snapshot_hits，序＝声明序）：定义数量；unit_type 序与成员
#     （首处差异定位，错位行不再级联）；unit_type 相同的行——label_zh、ports、
#     source_refs 与快照投影全等，参数槽 expected_spec_key 序列＝快照
#     parameter_expected_spec_keys，condition_mapping_spec_refs 槽数＝快照
#     condition_mapping_slot_count。
#
# 【fail-closed】输入缺失/不可解析即 fail 并登记未执行项；任一未执行项绝不
#   冒充通过。范围声明（excluded）由调用方 registry_catalog_check 登记。
#
# 【依赖】依赖方向单一：本模块 → wp1_closure_common；全仓无循环 import、无
#   函数内 import。以私有名 import wp1_closure_common 的 _DEFINITION_ROLE、
#   _keyset_diff、_pointer、_read_json、_resolve_registered（同目录兄弟模块间的
#   私有 import，主控裁定 C，保留私有名）。调用方＝wp1_closure_registry。
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

import re
import sys
from collections.abc import Iterator
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from wp1_closure_common import (  # noqa: E402
    _DEFINITION_ROLE,
    _keyset_diff,
    _pointer,
    _read_json,
    _resolve_registered,
)

__all__ = ["structure_catalog_hits"]

_STRUCTURE_KEYS = frozenset({"schema_version", "registry_version", "definitions"})
_DEFINITION_KEYS = frozenset({
    "unit_type",
    "registry_version",
    "business_line",
    "definition_status",
    "label_zh",
    "parameter_spec_refs",
    "formula_spec_refs",
    "constraint_spec_refs",
    "condition_mapping_spec_refs",
    "ports",
    "source_refs",
})
_PORT_KEYS = frozenset({"port_id", "fluid", "direction"})
_FLUIDS, _DIRECTIONS = ("WATER", "SLUDGE"), ("IN", "OUT")
_REF_KEYS = frozenset({"ref_kind", "expected_spec_kind", "expected_spec_key", "status", "since"})
_FORGED_KEYS = frozenset({"spec_key", "version", "spec_hash"})
_SOURCE_REF_KEYS = frozenset({"source_id", "clause"})
#: 规格槽字段 → expected_spec_kind（registry §1.1.1 / C-06 四类）
_SLOTS = (
    ("parameter_spec_refs", "parameter"),
    ("formula_spec_refs", "formula"),
    ("constraint_spec_refs", "constraint"),
    ("condition_mapping_spec_refs", "condition_mapping"),
)
#: 结构版本各恰一条的槽（C-10.2；两类计数不在结构基线表内，不造计数）
_EXACTLY_ONE = {"formula_spec_refs": "公式槽", "constraint_spec_refs": "约束槽"}
#: PendingSpecRef.since＝ISO 日历日期字符串（L0 Date 的字符串标量形态）
_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
#: 独立快照行字段 → 期望 JSON 类型（bool 不冒充 int）
_ROW_TYPES = {
    "unit_type": str,
    "label_zh": str,
    "business_line": str,
    "definition_status": str,
    "port_count": int,
    "ports": list,
    "parameter_slot_count": int,
    "parameter_expected_spec_keys": list,
    "condition_mapping_slot_count": int,
    "expected_source_refs": list,
    "expected_unit_definition_hash": str,
}


def _ref_hits(ref: object, kind: str, at: str) -> list[str]:
    """单条规格引用：恰五键 PendingSpecRef＋字面量；裸 pending 与伪造 VersionedSpecRef 拒。"""
    if not isinstance(ref, dict):
        return [f"{at}: 规格引用须为五键 PendingSpecRef 对象（裸 pending）：{ref!r}"]
    if forged := sorted(_FORGED_KEYS & set(ref)):
        return [f"{at}: 伪造 VersionedSpecRef 形状（不得出现 spec_key/version/spec_hash）：{forged}"]
    if diff := _keyset_diff(set(ref), _REF_KEYS):
        return [f"{at}: 引用键集须精确为五键（{diff}）"]
    literals = (
        ("ref_kind", "PendingSpecRef"),
        ("expected_spec_kind", kind),
        ("status", "pending_formal_text"),
    )
    hits = [
        f"{at}/{field}: 须为 {expected!r}，现为 {ref[field]!r}"
        for field, expected in literals
        if ref[field] != expected
    ]
    key = ref["expected_spec_key"]
    if key is not None and (not isinstance(key, str) or not key):
        hits.append(f"{at}/expected_spec_key: 须为 null 或非空字符串，现为 {key!r}")
    since = ref["since"]
    try:  # 真实日历日期：正验格式后再拒 2026-02-30 一类
        valid_since = (
            isinstance(since, str)
            and bool(_DATE_RE.match(since))
            and bool(date.fromisoformat(since))
        )
    except ValueError:
        valid_since = False
    if not valid_since:
        hits.append(f"{at}/since: 须为 ISO 日期字符串，现为 {since!r}")
    return hits


def _slots_hits(definition: dict[str, object], at: str) -> list[str]:
    """四类规格槽：须为引用数组（非裸 pending）；逐条五键字面量；公式/约束槽各恰一条。"""
    hits: list[str] = []
    for field, kind in _SLOTS:
        refs = definition.get(field)
        if not isinstance(refs, list):
            hits.append(f"{at}/{field}: 规格槽须为引用数组（不得为裸 pending）：{refs!r}")
            continue
        hits.extend(
            hit
            for index, ref in enumerate(refs)
            for hit in _ref_hits(ref, kind, f"{at}/{field}/{index}")
        )
        if field in _EXACTLY_ONE and len(refs) != 1:
            hits.append(f"{at}/{field}: {_EXACTLY_ONE[field]}须恰一条，现 {len(refs)} 条")
    return hits


def _ports_hits(ports: object, at: str) -> list[str]:
    """端口：非空数组、每项恰三键、fluid/direction 字面量、port_id 非空且定义内唯一。"""
    if not isinstance(ports, list) or not ports:
        return [f"{at}/ports: 须为非空数组"]
    hits: list[str] = []
    for index, port in enumerate(ports):
        where = f"{at}/ports/{index}"
        if not isinstance(port, dict) or (diff := _keyset_diff(set(port), _PORT_KEYS)):
            hits.append(
                f"{where}: 端口须恰为三键 {{port_id, fluid, direction}}"
                f"（{diff if isinstance(port, dict) else '非对象'}）"
            )
            continue
        port_id = port.get("port_id")
        if not isinstance(port_id, str) or not port_id:
            hits.append(f"{where}/port_id: 须为非空字符串")
        elif any(
            item.get("port_id") == port_id
            for item in ports[:index]
            if isinstance(item, dict)
        ):
            hits.append(f"{where}/port_id: 定义内重复：{port_id!r}")
        if port.get("fluid") not in _FLUIDS:
            hits.append(f"{where}/fluid: 须为 WATER 或 SLUDGE，现为 {port.get('fluid')!r}")
        if port.get("direction") not in _DIRECTIONS:
            hits.append(f"{where}/direction: 须为 IN 或 OUT，现为 {port.get('direction')!r}")
    return hits


def _numeric_hits(node: object, pointer: str) -> Iterator[str]:
    """结构版本的数值/布尔叶（生产数值声明）：非字符串、非 null 的叶即命中。"""
    if isinstance(node, dict):
        for key, value in node.items():
            yield from _numeric_hits(value, _pointer(pointer, key))
    elif isinstance(node, list):
        for index, item in enumerate(node):
            yield from _numeric_hits(item, f"{pointer}/{index}")
    elif node is not None and not isinstance(node, str):
        yield f"{pointer}: 结构版本不得出现数值或布尔叶（生产数值声明）：{node!r}"


def _source_refs_hits(refs: object, at: str) -> list[str]:
    """来源引用：数组，每项恰两键 {source_id, clause}，source_id 非空，clause 为字符串或 null。"""
    if not isinstance(refs, list):
        return [f"{at}/source_refs: 须为数组"]
    hits: list[str] = []
    for index, ref in enumerate(refs):
        if isinstance(ref, dict) and not _keyset_diff(set(ref), _SOURCE_REF_KEYS):
            valid = (
                isinstance(ref["source_id"], str)
                and bool(ref["source_id"])
                and (ref["clause"] is None or isinstance(ref["clause"], str))
            )
        else:
            valid = False
        if not valid:
            hits.append(
                f"{at}/source_refs/{index}: 来源引用须恰为两键 {{source_id, clause}}"
                "（source_id 非空，clause 字符串或 null）"
            )
    return hits


def _header_hits(definition: dict[str, object], at: str, version: str) -> list[str]:
    """单定义（不涉快照）：键集、字面量、标签、矿井水缺席、数值叶、端口、规格槽、来源引用。"""
    hits: list[str] = []
    if diff := _keyset_diff(set(definition), _DEFINITION_KEYS):
        hits.append(f"{at}: 定义键集须精确（{diff}）")
    if "unit_definition_hash" in definition:
        hits.append(f"{at}/unit_definition_hash: 定义文件不得自带摘要（装载时由前像计算）")
    literals = (
        ("registry_version", version),
        ("business_line", "municipal"),
        ("definition_status", "pending"),
    )
    hits.extend(
        f"{at}/{field}: 须为 {expected!r}，现为 {definition.get(field)!r}"
        for field, expected in literals
        if definition.get(field) != expected
    )
    if not isinstance(definition.get("label_zh"), str) or not definition["label_zh"]:
        hits.append(f"{at}/label_zh: 须为非空字符串")
    # unit_type/label_zh 含 mine 直接拒（独立于快照全等的矿井水缺席防线）
    hits.extend(
        f"{at}/{field}: 含矿井水标识（矿井水不进入目录）：{definition[field]!r}"
        for field in ("unit_type", "label_zh")
        if isinstance(definition.get(field), str)
        and "mine" in definition[field].casefold()
    )
    hits.extend(_numeric_hits(definition, at))
    hits.extend(_ports_hits(definition.get("ports"), at))
    hits.extend(_slots_hits(definition, at))
    hits.extend(_source_refs_hits(definition.get("source_refs"), at))
    return hits


def _snapshot_hits(definitions: list[dict[str, object]], rows: list[dict[str, object]]) -> list[str]:
    """与独立快照全等（序＝声明序）：数量、unit_type、label_zh、端口、参数槽键序、工况映射槽数、来源引用。"""
    hits: list[str] = []
    if len(definitions) != len(rows):
        hits.append(f"definitions: 定义数量 {len(definitions)} ≠ 独立快照 {len(rows)}")
    types = [item.get("unit_type") for item in definitions]
    expected_types = [row["unit_type"] for row in rows]
    if types != expected_types:  # 序与成员一条命中（首处差异定位），错位行不再级联
        pairs = list(zip(types, expected_types, strict=False))
        first = next(
            (index for index, (actual, expected) in enumerate(pairs) if actual != expected),
            len(pairs),
        )
        hits.append(
            f"definitions/{first}/unit_type: 与独立快照不符"
            f"（快照 {expected_types[first:first + 1]!r}；unit_type 序与成员≠快照）"
        )
    for index, (definition, row) in enumerate(zip(definitions, rows, strict=False)):
        at = f"definitions/{index}"
        if definition.get("unit_type") != row["unit_type"]:
            continue
        projected = (
            ("label_zh", row["label_zh"]),
            ("ports", row["ports"]),
            ("source_refs", row["expected_source_refs"]),
        )
        hits.extend(
            f"{at}/{field}: 与独立快照不符（快照 {expected!r})"
            for field, expected in projected
            if definition.get(field) != expected
        )
        refs = definition.get("parameter_spec_refs")
        if isinstance(refs, list) and all(isinstance(ref, dict) for ref in refs):
            keys = [ref.get("expected_spec_key") for ref in refs]
            if keys != row["parameter_expected_spec_keys"]:
                hits.append(
                    f"{at}/parameter_spec_refs: 参数槽键与序与独立快照不符"
                    f"（快照 {row['parameter_expected_spec_keys']!r}）"
                )
        mapping = definition.get("condition_mapping_spec_refs")
        if isinstance(mapping, list) and len(mapping) != row["condition_mapping_slot_count"]:
            hits.append(
                f"{at}/condition_mapping_spec_refs: 工况映射槽数 {len(mapping)} "
                f"≠ 快照 {row['condition_mapping_slot_count']}"
            )
    return hits


def _envelope_hits(document: object, rows: list[dict[str, object]], version: str) -> list[str]:
    """结构文件顶层：键集精确、版本一致、definitions 为对象数组 → 逐定义形状＋快照全等。"""
    if not isinstance(document, dict):
        return ["结构文件: 顶层须为对象"]
    hits: list[str] = []
    if diff := _keyset_diff(set(document), _STRUCTURE_KEYS):
        hits.append(
            f"结构文件: 顶层键集须精确为 {{schema_version, registry_version, definitions}}"
            f"（{diff}）"
        )
    if document.get("registry_version") != version:
        hits.append(
            f"结构文件/registry_version: 与显式 registry_version 不符（版本混装）："
            f"{document.get('registry_version')!r}"
        )
    definitions = document.get("definitions")
    if not isinstance(definitions, list):
        return [*hits, "结构文件/definitions: 须为数组"]
    hits.extend(
        f"definitions/{index}: 定义须为对象"
        for index, item in enumerate(definitions)
        if not isinstance(item, dict)
    )
    types = [item.get("unit_type") for item in definitions if isinstance(item, dict)]
    duplicates = sorted({kind for kind in types if isinstance(kind, str) and types.count(kind) > 1})
    if duplicates:
        hits.append(f"definitions: unit_type 须全目录唯一，重复：{duplicates}")
    hits.extend(
        hit
        for index, item in enumerate(definitions)
        if isinstance(item, dict)
        for hit in _header_hits(item, f"definitions/{index}", version)
    )
    # 非对象按空定义占位计数
    hits.extend(
        _snapshot_hits([item if isinstance(item, dict) else {} for item in definitions], rows)
    )
    return hits


def _rows_usable(rows: object) -> bool:
    """独立快照行形状：非空数组，逐行为对象且逐字段类型精确（bool 不冒充 int）。"""
    if not isinstance(rows, list) or not rows:
        return False
    return all(
        isinstance(row, dict)
        and all(type(row.get(key)) is expected for key, expected in _ROW_TYPES.items())
        for row in rows
    )


def _snapshot_rows(snapshot: Path) -> tuple[list[dict[str, object]] | None, str]:
    """独立快照行（声明序）与不可用原因；缺失/不可解析/形状不合即不可用（fail closed）。"""
    document, reason = _read_json(snapshot)
    rows = document.get("definitions") if isinstance(document, dict) else None
    if not _rows_usable(rows):
        return None, f"独立快照{reason or '形状不可用（definitions 须为非空行数组且逐字段类型正确）'}"
    return rows, ""


def structure_catalog_hits(
    files: list[dict[str, object]], base: Path, version: str, snapshot: Path, skipped: list[str]
) -> list[str]:
    """结构文件 ↔ 独立快照；快照不可用或结构文件不可读/不可解析即 fail 并登记未执行项。"""
    rows, reason = _snapshot_rows(snapshot)
    if rows is None:
        skipped.append("结构目录比对未执行：独立快照不可用")
        return [reason]
    path = next(entry["path"] for entry in files if entry["role"] == _DEFINITION_ROLE)
    target = _resolve_registered(path, base)
    document, reason = (
        _read_json(target) if target is not None and target.is_file()
        else (None, "不在场或路径越出数据包")
    )
    if reason:
        skipped.append(f"结构目录比对未执行：结构文件{reason}")
        return [f"结构文件{reason}：{path!r}"]
    return _envelope_hits(document, rows, version)
