"""closure source 子命令判定规则：24 类结构注册目录比对（registry_catalog 判定链的 manifest 段与编排）。

输入:  --data-root（manifest.json＋登记文件）＋显式 registry_version＋独立快照
       （缺省 core/tests/contracts/vectors/municipal_registry_v1.json）；manifest
       已由入口读一次并以参数传入
输出:  Verdict 判定数据（registry_catalog：名称/状态/详情/命中/排除/未执行；
       Check 包装与报告归 check_municipal_closure）；命中含 文件与 JSON Pointer
       或 定义序号
"""

# ══════════════════════════════════════════════════════════════════
# 规格（WP1-b1 S3b，2026-11-23；registry-boundary §4.2～§4.3、§1.1.1、§5.1；
#   test-plan §2.7～§2.8；implementation-plan §7.2；主控裁定 C-11；拆分见
#   C-13 第 7 条与再拆裁定）：source 子命令 registry_catalog 判定（C-03
#   §7.6.1 拆件形态：入口只留编排与报告）。本模块承载 manifest 形状与版本、
#   登记文件、链编排；结构文件形状与独立快照全等段在
#   wp1_closure_registry_structure，Verdict 与严格 JSON/路径助手在
#   wp1_closure_common。纯标准库、系统 Python 直跑；不 import pydantic 与
#   waterprint/waterprint_server 包——对已解析 JSON 做结构判定（键集精确、
#   字面量值、形状），口径同 L0 模型与装载器，不复用其代码。
#
# 【公开接口】2 名（TOML 登记；check_structure 双向校验）
#   DEFAULT_REGISTRY_SNAPSHOT：独立快照缺省路径（仓库相对；入口
#     --registry-snapshot 可覆盖）。
#   registry_catalog_check(root, version, snapshot, manifest, unreadable)：
#     manifest 与 unreadable 由入口 registry_data_checks 读一次后传入
#     （manifest 不可用＝None＋原因）。Verdict 不在本模块定义、不做门面
#     再导出（定义于 wp1_closure_common）。
#
# 【registry_catalog 判定链】逐条规则：
#   1 manifest 读取与严格解析由入口完成；顶层须为对象、files 须为数组，否则
#     manifest 记为不可用（本判定记命中并登记未执行项）。
#   2 manifest 形状（_manifest_hits）：顶层键集精确为 {schema_version,
#     registry_version, files}；绑定 registry_version＝显式入参；files 须为
#     数组；登记项须为对象、键集精确为 {role, path, sha256} 且三值均为字符串；
#     role∈{unit_definitions, quantity_policies}；unit_definitions 恰登记一条；
#     quantity_policies 至少登记一条（角色规则同装载器）。
#   3 登记文件（_registered_hits，逐条）：路径须为数据包内相对 posix 路径
#     （非空字符串、非绝对路径、无 ..、无反斜杠、经 resolve 后不越出数据包——
#     即无符号链接逃逸）；在场；原始字节 sha256＝登记值；不可读写明原因。
#   4 结构文件 ↔ 独立快照（wp1_closure_registry_structure.structure_catalog_hits）：
#     独立快照行可用性、结构文件定位与读取、结构文件顶层与逐定义形状、独立
#     快照全等——规则逐条见该模块；不可执行时登记未执行项「结构目录比对
#     未执行」。
#   5 编排次序（registry_catalog_check）：manifest 不可用 → 只记原因命中并
#     登记未执行项「登记文件核对与结构目录比对未执行」；否则 manifest 形状
#     与版本 → 登记文件 → 结构段（manifest 形状或版本有命中、或 files 非数组
#     时不展开登记文件与结构段）。
#   6 范围声明（excluded，如实报告本判定不覆盖的面）：quantity_policies 登记
#     文件只判路径/在场/摘要（行形状与自述 registry_version 的装载期校验归其
#     装载器）；快照 expected_unit_definition_hash 不在本判定重算（定义文件不载
#     摘要，装载时由前像计算；归 REG 镜像测试）。
#
# 【fail-closed】输入缺失/不可解析即 fail 并登记未执行项；可独立执行的检查
#   不被先失败阻断，但任一未执行项绝不冒充通过。
#
# 【依赖】依赖方向单一：本模块 → wp1_closure_registry_structure、
#   wp1_closure_common；全仓无循环 import、无函数内 import。以私有名 import
#   wp1_closure_common 的 _DEFINITION_ROLE、_MANIFEST、_POLICY_ROLE、_ROLES、
#   _keyset_diff、_path_violation、_reason、_resolve_registered（同目录兄弟模块
#   间的私有 import，主控裁定 C，保留私有名）。调用方＝入口
#   check_municipal_closure。
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

import hashlib
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from wp1_closure_common import (  # noqa: E402
    FAIL,
    PASS,
    _DEFINITION_ROLE,
    _MANIFEST,
    _POLICY_ROLE,
    _ROLES,
    Verdict,
    _keyset_diff,
    _path_violation,
    _reason,
    _resolve_registered,
)
from wp1_closure_registry_structure import structure_catalog_hits  # noqa: E402

__all__ = ["DEFAULT_REGISTRY_SNAPSHOT", "registry_catalog_check"]

#: 独立快照缺省路径（仓库相对；入口 --registry-snapshot 可覆盖）
DEFAULT_REGISTRY_SNAPSHOT = "core/tests/contracts/vectors/municipal_registry_v1.json"
_MANIFEST_KEYS = frozenset({"schema_version", "registry_version", "files"})
_ENTRY_KEYS = frozenset({"role", "path", "sha256"})
#: 范围声明（排除项）：如实报告本判定不覆盖的面
_CATALOG_EXCLUDED = (
    "quantity_policies 登记文件只判路径/在场/摘要"
    "（行形状与自述 registry_version 的装载期校验归其装载器）",
    "快照 expected_unit_definition_hash 不在本判定重算"
    "（定义文件不载摘要，装载时由前像计算；归 REG 镜像测试）",
)


def _manifest_hits(manifest: dict[str, object], version: str) -> list[str]:
    """manifest 形状：顶层键集、绑定版本、files 数组、登记项键集与类型、角色规则。"""
    hits: list[str] = []
    if diff := _keyset_diff(set(manifest), _MANIFEST_KEYS):
        hits.append(
            f"manifest.json: 键集须精确为 {{schema_version, registry_version, files}}"
            f"（{diff}）"
        )
    bound = manifest.get("registry_version")
    if bound != version:
        hits.append(
            f"manifest.json/registry_version: 绑定版本 {bound!r} "
            f"≠ 显式 registry_version {version!r}"
        )
    files = manifest.get("files")
    if not isinstance(files, list):
        return [*hits, "manifest.json/files: 须为数组"]
    roles: list[object] = []
    for index, entry in enumerate(files):
        if not isinstance(entry, dict):
            hits.append(f"files/{index}: 登记项须为对象")
            continue
        if diff := _keyset_diff(set(entry), _ENTRY_KEYS):
            hits.append(
                f"files/{index}: 登记项键集须精确为 {{role, path, sha256}}"
                f"（{diff}）"
            )
        if not all(isinstance(entry.get(key), str) for key in _ENTRY_KEYS):
            hits.append(f"files/{index}: role/path/sha256 须为字符串")
            continue
        if entry["role"] not in _ROLES:
            hits.append(f"files/{index}/role: 未知 role {entry['role']!r}")
        roles.append(entry["role"])
    if roles.count(_DEFINITION_ROLE) != 1:
        hits.append(
            f"manifest.json/files: unit_definitions 须恰登记一条"
            f"（现 {roles.count(_DEFINITION_ROLE)} 条）"
        )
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
            hits.append(
                f"{at}/path: 登记文件路径须为数据包内相对路径（{violation}）："
                f"{entry['path']!r}"
            )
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
                hits.append(
                    f"{at}/sha256: 登记文件摘要不符（原始字节 sha256 ≠ manifest 登记）："
                    f"{entry['path']!r}"
                )
    return hits


def registry_catalog_check(
    root: Path,
    version: str,
    snapshot: Path,
    manifest: dict[str, object] | None,
    unreadable: str,
) -> Verdict:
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
            hits.extend(structure_catalog_hits(files, base, version, snapshot, skipped))
    if not files:
        skipped.append("登记文件核对与结构目录比对未执行：manifest.json 不可用或形状/版本不合")
    detail = (
        "24 类结构注册目录比对（manifest 形状与版本、登记文件路径/在场/原始字节摘要、"
        "结构文件形状与字面量、独立快照全等）"
    )
    return Verdict(
        "registry_catalog",
        FAIL if hits else PASS,
        detail,
        tuple(hits),
        _CATALOG_EXCLUDED,
        tuple(skipped),
    )
