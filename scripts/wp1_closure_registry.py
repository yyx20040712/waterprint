"""closure source 子命令判定规则：24 类结构注册目录比对与数据包清单完整性/禁入引用。

输入:  --data-root（manifest.json＋登记文件）＋显式 registry_version＋独立快照
       （缺省 core/tests/contracts/vectors/municipal_registry_v1.json）
输出:  Verdict 判定数据（registry_catalog、data_package：名称/状态/详情/命中/排除/
       未执行；Check 包装与报告归 check_municipal_closure）；命中含 文件与
       JSON Pointer 或 定义序号
"""

# ══════════════════════════════════════════════════════════════════
# 规格（WP1-b1 S3b，2026-11-23；registry-boundary §4.2～§4.3、§1.1.1、§5.1；
#   test-plan §2.7～§2.8；implementation-plan §7.2；主控裁定 C-11）：
#   source 子命令的 registry_catalog 与 data_package 两项判定（C-03 §7.6.1
#   拆件形态：入口只留编排与报告）。纯标准库、系统 Python 直跑；不 import
#   pydantic 与 waterprint/waterprint_server 包——对已解析 JSON 做结构判定
#   （键集精确、字面量值、形状），口径同 L0 模型与装载器，不复用其代码。
#
# 【registry_catalog】manifest 在场、严格解析（重复键拒）、键集精确、绑定
#   版本＝显式 registry_version、角色规则同装载器 → 登记文件路径/在场/原始
#   字节摘要 → 结构文件顶层与逐定义形状字面量（pending＋五键 PendingSpecRef；
#   裸 pending、额外键、缺键、伪造 VersionedSpecRef、数值叶一律拒）→ 与独立
#   快照全等（数量、unit_type 序、label、端口、参数槽键序、工况映射槽数、
#   来源引用）；unit_type/label_zh 含 mine 直接拒。逐条规则见 scripts/README。
# 【data_package】文件清单恰等「manifest 登记文件 ∪ {manifest.json}」（未登记
#   即休眠内容）；UTF-8 可解码；JSON 结构遍历键与字符串值禁 mine_water*、
#   factor.mine_*、removal.mine_*、mine_43836 与 unit_kinds 含 mine（报文件与
#   JSON Pointer）；非 JSON 文本按同组令牌文本扫描并在 detail 标注。令牌按
#   "含"式且不区分大小写匹配。运行期 actual_dependency_index 归 WP3，记
#   excluded（不记 not_implemented）。
# 【fail-closed】输入缺失/不可解析即 fail 并登记未执行项；可独立执行的检查
#   不被先失败阻断，但任一未执行项绝不冒充通过。
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date
from pathlib import Path, PurePosixPath
from typing import NoReturn

__all__ = ["DEFAULT_REGISTRY_SNAPSHOT", "Verdict", "registry_data_checks"]

PASS, FAIL = "pass", "fail"
#: 独立快照缺省路径（仓库相对；入口 --registry-snapshot 可覆盖）
DEFAULT_REGISTRY_SNAPSHOT = "core/tests/contracts/vectors/municipal_registry_v1.json"
_MANIFEST = "manifest.json"
_MANIFEST_KEYS = frozenset({"schema_version", "registry_version", "files"})
_ENTRY_KEYS = frozenset({"role", "path", "sha256"})
_ROLES = ("unit_definitions", "quantity_policies")
_DEFINITION_ROLE, _POLICY_ROLE = _ROLES
_STRUCTURE_KEYS = frozenset({"schema_version", "registry_version", "definitions"})
_DEFINITION_KEYS = frozenset({"unit_type", "registry_version", "business_line", "definition_status", "label_zh", "parameter_spec_refs", "formula_spec_refs",
                              "constraint_spec_refs", "condition_mapping_spec_refs", "ports", "source_refs"})
_PORT_KEYS = frozenset({"port_id", "fluid", "direction"})
_FLUIDS, _DIRECTIONS = ("WATER", "SLUDGE"), ("IN", "OUT")
_REF_KEYS = frozenset({"ref_kind", "expected_spec_kind", "expected_spec_key", "status", "since"})
_FORGED_KEYS = frozenset({"spec_key", "version", "spec_hash"})
_SOURCE_REF_KEYS = frozenset({"source_id", "clause"})
#: 规格槽字段 → expected_spec_kind（registry §1.1.1 / C-06 四类）
_SLOTS = (("parameter_spec_refs", "parameter"), ("formula_spec_refs", "formula"), ("constraint_spec_refs", "constraint"), ("condition_mapping_spec_refs", "condition_mapping"))
#: 结构版本各恰一条的槽（C-10.2；两类计数不在结构基线表内，不造计数）
_EXACTLY_ONE = {"formula_spec_refs": "公式槽", "constraint_spec_refs": "约束槽"}
#: PendingSpecRef.since＝ISO 日历日期字符串（L0 Date 的字符串标量形态）
_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_MINE_TOKENS = ("mine_water", "factor.mine_", "removal.mine_", "mine_43836")
_UNIT_KINDS = "unit_kinds"
_JSON, _TEXT = "json", "text"
#: 独立快照行字段 → 期望 JSON 类型（bool 不冒充 int）
_ROW_TYPES = {"unit_type": str, "label_zh": str, "business_line": str, "definition_status": str, "port_count": int, "ports": list, "parameter_slot_count": int,
              "parameter_expected_spec_keys": list, "condition_mapping_slot_count": int, "expected_source_refs": list, "expected_unit_definition_hash": str}
#: 范围声明（排除项）：如实报告本判定不覆盖的面
_CATALOG_EXCLUDED = ("quantity_policies 登记文件只判路径/在场/摘要（行形状与自述 registry_version 的装载期校验归其装载器）",
                    "快照 expected_unit_definition_hash 不在本判定重算（定义文件不载摘要，装载时由前像计算；归 REG 镜像测试）")
_PACKAGE_EXCLUDED = ("运行期 actual_dependency_index（Run 实际依赖索引）是 WP3 产物，WP1 无该制品——不在数据包静态键面范围，归 WP3",)


@dataclass(frozen=True)
class Verdict:
    """单项判定数据：status∈{pass, fail}；hits=命中；excluded=排除项；not_run=未执行项。"""

    name: str
    status: str
    detail: str
    hits: tuple[str, ...] = ()
    excluded: tuple[str, ...] = ()
    not_run: tuple[str, ...] = ()


def registry_data_checks(root: Path, registry_version: str, snapshot: Path) -> tuple[Verdict, Verdict]:
    """source 的 registry_catalog 与 data_package 两项判定（C-11）：manifest 读一次，两项共用。"""
    manifest, unreadable = _read_json(root / _MANIFEST)
    if not isinstance(manifest, dict):
        manifest, unreadable = None, f"manifest.json: {unreadable or '顶层须为对象'}"
    elif not isinstance(manifest.get("files"), list):
        manifest, unreadable = None, "manifest.json/files: 须为数组"
    return (_registry_catalog(root, registry_version, snapshot, manifest, unreadable), _data_package(root, manifest, unreadable))


def _reject_constant(token: str) -> NoReturn:
    raise ValueError(f"非严格 JSON 常量 {token}")


def _unique_object(pairs: list[tuple[str, object]]) -> dict[str, object]:
    """object_pairs_hook：重复键即拒（严格解析）。"""
    if len({key for key, _ in pairs}) != len(pairs):
        raise ValueError(f"重复键：{[key for key, _ in pairs]}")
    return dict(pairs)


def _load_json(data: bytes) -> object:
    """严格解析：UTF-8 解码、重复键拒、NaN/Infinity 拒；失败抛 ValueError。"""
    return json.loads(data.decode("utf-8"), object_pairs_hook=_unique_object, parse_constant=_reject_constant)


def _pointer(parent: str, token: object) -> str:
    """RFC 6901 JSON Pointer 片段（~ → ~0、/ → ~1）。"""
    return f"{parent}/{str(token).replace('~', '~0').replace('/', '~1')}"


def _reason(exc: BaseException) -> str:
    """异常的可读原因（OSError 取系统文案；不含本地绝对路径）。"""
    return (exc.strerror or type(exc).__name__) if isinstance(exc, OSError) else str(exc)


def _read_json(path: Path) -> tuple[object, str]:
    """读文件并严格解析；返回（解析值, 失败原因），成功时原因为空串。"""
    try:
        return _load_json(path.read_bytes()), ""
    except (OSError, ValueError) as exc:
        return None, f"不可读或不可解析（{_reason(exc)}）"


def _keyset_diff(actual: set[str], expected: frozenset[str]) -> str | None:
    """键集差异说明（相等=None）。"""
    extra, missing = sorted(actual - expected), sorted(expected - actual)
    return None if not extra and not missing else f"多={extra} 缺={missing}"


def _resolve_registered(relative: object, base: Path) -> Path | None:
    """登记路径 → 数据包内规范路径（经 resolve）；非字符串或越出数据包=None。"""
    if not isinstance(relative, str) or not relative:
        return None
    target = base.joinpath(*PurePosixPath(relative).parts).resolve()
    return target if target.is_relative_to(base) else None


def _path_violation(relative: object, base: Path) -> str | None:
    """登记路径约束（同装载器 R1）：数据包内相对 posix 路径；返回违规说明，合规=None。"""
    if not isinstance(relative, str) or not relative:
        return "须为非空字符串"
    pure = PurePosixPath(relative)
    if pure.is_absolute():
        return "绝对路径"
    if not pure.parts:
        return "空路径"
    if ".." in pure.parts:
        return "含 .."
    if "\\" in relative:
        return "含反斜杠"
    return None if _resolve_registered(relative, base) is not None else "符号链接逃逸出数据包"


def _manifest_hits(manifest: dict[str, object], version: str) -> list[str]:
    """manifest 形状：顶层键集、绑定版本、files 数组、登记项键集与类型、角色规则。"""
    hits: list[str] = []
    if diff := _keyset_diff(set(manifest), _MANIFEST_KEYS):
        hits.append(f"manifest.json: 键集须精确为 {{schema_version, registry_version, files}}（{diff}）")
    bound = manifest.get("registry_version")
    if bound != version:
        hits.append(f"manifest.json/registry_version: 绑定版本 {bound!r} ≠ 显式 registry_version {version!r}")
    files = manifest.get("files")
    if not isinstance(files, list):
        return [*hits, "manifest.json/files: 须为数组"]
    roles: list[object] = []
    for index, entry in enumerate(files):
        if not isinstance(entry, dict):
            hits.append(f"files/{index}: 登记项须为对象")
            continue
        if diff := _keyset_diff(set(entry), _ENTRY_KEYS):
            hits.append(f"files/{index}: 登记项键集须精确为 {{role, path, sha256}}（{diff}）")
        if not all(isinstance(entry.get(key), str) for key in _ENTRY_KEYS):
            hits.append(f"files/{index}: role/path/sha256 须为字符串")
            continue
        if entry["role"] not in _ROLES:
            hits.append(f"files/{index}/role: 未知 role {entry['role']!r}")
        roles.append(entry["role"])
    if roles.count(_DEFINITION_ROLE) != 1:
        hits.append(f"manifest.json/files: unit_definitions 须恰登记一条（现 {roles.count(_DEFINITION_ROLE)} 条）")
    if _POLICY_ROLE not in roles:
        hits.append("manifest.json/files: 须至少登记一条 quantity_policies")
    return hits


def _registered_hits(files: list[dict[str, object]], base: Path) -> list[str]:
    """逐登记文件：路径约束 → 在场 → 原始字节 sha256＝登记值。"""
    hits: list[str] = []
    for index, entry in enumerate(files):
        at = f"files/{index}"
        violation = _path_violation(entry["path"], base)
        target = _resolve_registered(entry["path"], base)
        if violation:
            hits.append(f"{at}/path: 登记文件路径须为数据包内相对路径（{violation}）：{entry['path']!r}")
        elif target is None:
            hits.append(f"{at}: 登记文件路径越出数据包：{entry['path']!r}")
        elif not target.is_file():
            hits.append(f"{at}: 登记文件不在场：{entry['path']!r}")
        else:
            try:
                digest = hashlib.sha256(target.read_bytes()).hexdigest()
            except OSError as exc:
                hits.append(f"{at}: 登记文件不可读（{_reason(exc)}）")
                continue
            if digest != entry["sha256"]:
                hits.append(f"{at}/sha256: 登记文件摘要不符（原始字节 sha256 ≠ manifest 登记）：{entry['path']!r}")
    return hits


def _ref_hits(ref: object, kind: str, at: str) -> list[str]:
    """单条规格引用：恰五键 PendingSpecRef＋字面量；裸 pending 与伪造 VersionedSpecRef 拒。"""
    if not isinstance(ref, dict):
        return [f"{at}: 规格引用须为五键 PendingSpecRef 对象（裸 pending）：{ref!r}"]
    if forged := sorted(_FORGED_KEYS & set(ref)):
        return [f"{at}: 伪造 VersionedSpecRef 形状（不得出现 spec_key/version/spec_hash）：{forged}"]
    if diff := _keyset_diff(set(ref), _REF_KEYS):
        return [f"{at}: 引用键集须精确为五键（{diff}）"]
    literals = (("ref_kind", "PendingSpecRef"), ("expected_spec_kind", kind), ("status", "pending_formal_text"))
    hits = [f"{at}/{field}: 须为 {expected!r}，现为 {ref[field]!r}" for field, expected in literals if ref[field] != expected]
    key = ref["expected_spec_key"]
    if key is not None and (not isinstance(key, str) or not key):
        hits.append(f"{at}/expected_spec_key: 须为 null 或非空字符串，现为 {key!r}")
    since = ref["since"]
    try:  # 真实日历日期：正验格式后再拒 2026-02-30 一类
        valid_since = isinstance(since, str) and bool(_DATE_RE.match(since)) and bool(date.fromisoformat(since))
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
        hits.extend(hit for index, ref in enumerate(refs) for hit in _ref_hits(ref, kind, f"{at}/{field}/{index}"))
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
            hits.append(f"{where}: 端口须恰为三键 {{port_id, fluid, direction}}（{diff if isinstance(port, dict) else '非对象'}）")
            continue
        port_id = port.get("port_id")
        if not isinstance(port_id, str) or not port_id:
            hits.append(f"{where}/port_id: 须为非空字符串")
        elif any(item.get("port_id") == port_id for item in ports[:index] if isinstance(item, dict)):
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
    return [f"{at}/source_refs/{index}: 来源引用须恰为两键 {{source_id, clause}}（source_id 非空，clause 字符串或 null）"
            for index, ref in enumerate(refs) if not (isinstance(ref, dict) and not _keyset_diff(set(ref), _SOURCE_REF_KEYS)
            and isinstance(ref["source_id"], str) and bool(ref["source_id"]) and (ref["clause"] is None or isinstance(ref["clause"], str)))]


def _header_hits(definition: dict[str, object], at: str, version: str) -> list[str]:
    """单定义（不涉快照）：键集、字面量、标签、矿井水缺席、数值叶、端口、规格槽、来源引用。"""
    hits: list[str] = []
    if diff := _keyset_diff(set(definition), _DEFINITION_KEYS):
        hits.append(f"{at}: 定义键集须精确（{diff}）")
    if "unit_definition_hash" in definition:
        hits.append(f"{at}/unit_definition_hash: 定义文件不得自带摘要（装载时由前像计算）")
    literals = (("registry_version", version), ("business_line", "municipal"), ("definition_status", "pending"))
    hits.extend(f"{at}/{field}: 须为 {expected!r}，现为 {definition.get(field)!r}"
                for field, expected in literals if definition.get(field) != expected)
    if not isinstance(definition.get("label_zh"), str) or not definition["label_zh"]:
        hits.append(f"{at}/label_zh: 须为非空字符串")
    # unit_type/label_zh 含 mine 直接拒（独立于快照全等的矿井水缺席防线）
    hits.extend(f"{at}/{field}: 含矿井水标识（矿井水不进入目录）：{definition[field]!r}"
                for field in ("unit_type", "label_zh")
                if isinstance(definition.get(field), str) and "mine" in definition[field].casefold())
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
    types, expected_types = [item.get("unit_type") for item in definitions], [row["unit_type"] for row in rows]
    if types != expected_types:  # 序与成员一条命中（首处差异定位），错位行不再级联
        pairs = list(zip(types, expected_types, strict=False))
        first = next((index for index, (actual, expected) in enumerate(pairs) if actual != expected), len(pairs))
        hits.append(f"definitions/{first}/unit_type: 与独立快照不符（快照 {expected_types[first:first + 1]!r}；unit_type 序与成员≠快照）")
    for index, (definition, row) in enumerate(zip(definitions, rows, strict=False)):
        at = f"definitions/{index}"
        if definition.get("unit_type") != row["unit_type"]:
            continue
        projected = (("label_zh", row["label_zh"]), ("ports", row["ports"]), ("source_refs", row["expected_source_refs"]))
        hits.extend(f"{at}/{field}: 与独立快照不符（快照 {expected!r})" for field, expected in projected if definition.get(field) != expected)
        refs = definition.get("parameter_spec_refs")
        if isinstance(refs, list) and all(isinstance(ref, dict) for ref in refs):
            keys = [ref.get("expected_spec_key") for ref in refs]
            if keys != row["parameter_expected_spec_keys"]:
                hits.append(f"{at}/parameter_spec_refs: 参数槽键与序与独立快照不符（快照 {row['parameter_expected_spec_keys']!r}）")
        mapping = definition.get("condition_mapping_spec_refs")
        if isinstance(mapping, list) and len(mapping) != row["condition_mapping_slot_count"]:
            hits.append(f"{at}/condition_mapping_spec_refs: 工况映射槽数 {len(mapping)} ≠ 快照 {row['condition_mapping_slot_count']}")
    return hits


def _envelope_hits(document: object, rows: list[dict[str, object]], version: str) -> list[str]:
    """结构文件顶层：键集精确、版本一致、definitions 为对象数组 → 逐定义形状＋快照全等。"""
    if not isinstance(document, dict):
        return ["结构文件: 顶层须为对象"]
    hits: list[str] = []
    if diff := _keyset_diff(set(document), _STRUCTURE_KEYS):
        hits.append(f"结构文件: 顶层键集须精确为 {{schema_version, registry_version, definitions}}（{diff}）")
    if document.get("registry_version") != version:
        hits.append(f"结构文件/registry_version: 与显式 registry_version 不符（版本混装）：{document.get('registry_version')!r}")
    definitions = document.get("definitions")
    if not isinstance(definitions, list):
        return [*hits, "结构文件/definitions: 须为数组"]
    hits.extend(f"definitions/{index}: 定义须为对象" for index, item in enumerate(definitions) if not isinstance(item, dict))
    types = [item.get("unit_type") for item in definitions if isinstance(item, dict)]
    duplicates = sorted({kind for kind in types if isinstance(kind, str) and types.count(kind) > 1})
    if duplicates:
        hits.append(f"definitions: unit_type 须全目录唯一，重复：{duplicates}")
    hits.extend(hit for index, item in enumerate(definitions) if isinstance(item, dict) for hit in _header_hits(item, f"definitions/{index}", version))
    hits.extend(_snapshot_hits([item if isinstance(item, dict) else {} for item in definitions], rows))  # 非对象按空定义占位计数
    return hits


def _snapshot_rows(snapshot: Path) -> tuple[list[dict[str, object]] | None, str]:
    """独立快照行（声明序）与不可用原因；缺失/不可解析/形状不合即不可用（fail closed）。"""
    document, reason = _read_json(snapshot)
    rows = document.get("definitions") if isinstance(document, dict) else None
    usable = isinstance(rows, list) and bool(rows) and all(isinstance(row, dict) and all(type(row.get(key)) is expected for key, expected in _ROW_TYPES.items()) for row in rows)
    if not usable:
        return None, f"独立快照{reason or '形状不可用（definitions 须为非空行数组且逐字段类型正确）'}"
    return rows, ""


def _structure_hits(files: list[dict[str, object]], base: Path, version: str, snapshot: Path, skipped: list[str]) -> list[str]:
    """结构文件 ↔ 独立快照；快照不可用或结构文件不可读/不可解析即 fail 并登记未执行项。"""
    rows, reason = _snapshot_rows(snapshot)
    if rows is None:
        skipped.append("结构目录比对未执行：独立快照不可用")
        return [reason]
    path = next(entry["path"] for entry in files if entry["role"] == _DEFINITION_ROLE)
    target = _resolve_registered(path, base)
    document, reason = _read_json(target) if target is not None and target.is_file() else (None, "不在场或路径越出数据包")
    if reason:
        skipped.append(f"结构目录比对未执行：结构文件{reason}")
        return [f"结构文件{reason}：{path!r}"]
    return _envelope_hits(document, rows, version)


def _registry_catalog(root: Path, version: str, snapshot: Path, manifest: dict[str, object] | None, unreadable: str) -> Verdict:
    """registry_catalog：manifest → 登记文件 → 结构文件 ↔ 独立快照。"""
    hits: list[str] = []
    skipped: list[str] = []
    base = (root / _MANIFEST).resolve().parent
    files: list[dict[str, object]] = []
    if manifest is None:
        hits.append(unreadable)
    else:
        hits.extend(_manifest_hits(manifest, version))
        raw_files = manifest.get("files", [])
        if not hits and isinstance(raw_files, list):
            files = [entry for entry in raw_files if isinstance(entry, dict)]
        hits.extend(_registered_hits(files, base))
        if files:
            hits.extend(_structure_hits(files, base, version, snapshot, skipped))
    if not files:
        skipped.append("登记文件核对与结构目录比对未执行：manifest.json 不可用或形状/版本不合")
    detail = ("24 类结构注册目录比对（manifest 形状与版本、登记文件路径/在场/原始字节摘要、结构文件形状与字面量、独立快照全等）")
    return Verdict("registry_catalog", FAIL if hits else PASS, detail, tuple(hits), _CATALOG_EXCLUDED, tuple(skipped))


def _mine_tokens(text: object) -> tuple[str, ...]:
    """文本命中的禁入令牌（不区分大小写的含式匹配）；非字符串=无命中。"""
    folded = text.casefold() if isinstance(text, str) else ""
    return tuple(token for token in _MINE_TOKENS if token in folded)


def _json_hits(node: object, pointer: str, rel: str) -> list[str]:
    """结构遍历：键与字符串值的禁入令牌；unit_kinds 数组条目含 mine。"""
    hits: list[str] = []
    if isinstance(node, dict):
        for key, value in node.items():
            at = _pointer(pointer, key)
            if tokens := _mine_tokens(key):
                hits.append(f"{rel}: {at} 键含禁入令牌 {list(tokens)}")
            if key == _UNIT_KINDS and isinstance(value, list):
                hits.extend(f"{rel}: {at}/{index} unit_kinds 条目含矿井水标识：{item!r}" for index, item in enumerate(value)
                            if isinstance(item, str) and "mine" in item.casefold())
            hits.extend(_json_hits(value, at, rel))
    elif isinstance(node, list):
        for index, item in enumerate(node):
            hits.extend(_json_hits(item, f"{pointer}/{index}", rel))
    elif tokens := _mine_tokens(node):
        hits.append(f"{rel}: {pointer} 字符串值含禁入令牌 {list(tokens)}")
    return hits


def _text_hits(text: str, rel: str) -> list[str]:
    """非 JSON 文本文件的文本扫描（同组令牌）；报首个命中行号。"""
    lines = [number for number, line in enumerate(text.splitlines(), start=1) if _mine_tokens(line)]
    return [f"文本扫描命中禁入令牌 {list(_mine_tokens(text))}：{rel}:{lines[0]}"] if lines else []


def _scan_file(path: Path, rel: str, hits: list[str]) -> str | None:
    """单文件内容扫描：UTF-8 可解码；.json 结构遍历，其余文本扫描。返回扫描方式，未扫描=None。"""
    try:
        data = path.read_bytes()
        text = data.decode("utf-8")
    except OSError as exc:
        hits.append(f"文件不可读（{_reason(exc)}）：{rel}")
        return None
    except UnicodeDecodeError:
        hits.append(f"不可解码为 UTF-8：{rel}")
        return None
    if not rel.endswith(".json"):
        hits.extend(_text_hits(text, rel))
        return _TEXT
    try:
        document = _load_json(data)
    except ValueError as exc:
        hits.append(f"JSON 不可解析（{_reason(exc)}）：{rel}")
        return None
    hits.extend(_json_hits(document, "", rel))
    return _JSON


def _data_package(root: Path, manifest: dict[str, object] | None, unreadable: str) -> Verdict:
    """data_package：文件清单恰等＋UTF-8 可解码＋JSON 结构遍历/文本扫描禁入令牌。"""
    hits: list[str] = []
    skipped: list[str] = []
    base = (root / _MANIFEST).resolve().parent
    # 符号链接一律计入清单（指向目录的也不展开），防旧目录整目录带入
    actual = sorted(path.relative_to(root).as_posix() for path in root.rglob("*") if path.is_symlink() or not path.is_dir())
    if manifest is None:
        hits.append(unreadable)
        skipped.append("文件清单比对未执行：manifest.json 不可用")
    else:
        # 清单比对用登记文件在数据包内的规范相对路径（越出数据包的登记路径不计，归注册目录判定拒绝）
        files = manifest.get("files", [])
        targets = (_resolve_registered(entry.get("path"), base) for entry in files if isinstance(entry, dict)) if isinstance(files, list) else ()
        registered = {target.relative_to(base).as_posix() for target in targets if target is not None}
        expected = registered | {_MANIFEST}
        hits.extend(f"出现未登记文件（休眠内容）：{rel}" for rel in actual if rel not in expected)
        hits.extend(f"登记文件不在场：{rel}" for rel in sorted(registered - set(actual)))
    kinds = [_scan_file(root / rel, rel, hits) for rel in actual]
    texts = [rel for rel, kind in zip(actual, kinds, strict=True) if kind == _TEXT]
    detail = (f"数据包静态键面：文件 {len(actual)} 个；结构遍历 JSON {kinds.count(_JSON)} 个；"
              f"文本扫描 {len(texts)} 个（{'、'.join(texts) or '无'}）")
    return Verdict("data_package", FAIL if hits else PASS, detail, tuple(hits), _PACKAGE_EXCLUDED, tuple(skipped))
