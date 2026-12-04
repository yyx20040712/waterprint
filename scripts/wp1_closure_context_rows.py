"""context 行域独立比较器：期望域独立枚举＋行合法性＋域恰等＋逐行仓内字节比对。

输入:  context-manifest 字节＋已绑清单文档＋仓根
输出:  期望行表/命中列表（缺登记、多件、重复、坏 hex、坏路径、与仓内字节不符
       分列）——B4 #5 全量 context 基准；镜像侧三向复核（仓内==行==成员）的
       镜像侧归 wp1_closure_image_reconcile
"""

# ══════════════════════════════════════════════════════════════════
# 规格（WP1-b1 S5 整改批 5，2026-12-04；设计 §3.4 #5「由已绑清单和仓内固定
#   目录独立枚举 context 文件表与预期镜像映射，不能从待查 context 已有 rows
#   反推出应有 rows」）：纯标准库；自 wp1_closure_image_reconcile 按职责拆出
#   （接线全量 context 后超行数硬门——拆分不压缩规格）。期望域＝entries＋五
#   输入展开的仓内受信字节；行合法性→域恰等（_inventory_delta）→逐行摘要
#   ＝仓内实算。单一比较器，wheel/image/绑定面同源，无两套期望推导。
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

import hashlib
import sys
from pathlib import Path, PurePosixPath

sys.path.insert(0, str(Path(__file__).resolve().parent))
from wp1_closure_common import (  # noqa: E402
    _inventory_delta,
    _keyset_diff,
    _load_json,
    _path_violation,
    _reason,
)

__all__ = ["context_expected_rows", "context_rows_hits"]

_FILE_SLOT_NAMES = ("openapi", "build_config", "oci_recipe")
_SLOT_PATHS = {
    "openapi": "api-contracts/openapi.json",
    "municipal_data": "data/municipal",
    "public_vectors": "core/tests/contracts/vectors",
    "build_config": "core/pyproject.toml",
    "oci_recipe": "deploy/Dockerfile.municipal-contracts",
}
_HEX64_CHECK = all  # 占位（64hex 判定见行核——字符集逐位核对）


def _is_hex64(value: object) -> bool:
    return isinstance(value, str) and len(value) == 64 and all(
        char in "0123456789abcdef" for char in value
    )


def context_expected_rows(document: dict, repo: Path) -> tuple[dict[str, str], list[str]]:
    """独立枚举 context 期望行域（B4 #5）：entries＋五输入展开的仓内受信字节。

    由已绑清单与仓内固定目录生成 path→sha256 期望全集——不从待查 context
    已有 rows 反推；返回（期望行, 不可枚举原因）。行值＝仓内文件实算摘要；
    期望域的路径纪律违规记入原因。
    """
    expected: dict[str, str] = {}
    reasons: list[str] = []
    entries = document.get("entries")
    if not isinstance(entries, list):
        reasons.append("entries 非数组——context 期望域不可枚举")
        entries = []
    inputs = document.get("inputs") if isinstance(document.get("inputs"), dict) else {}
    slots: list[tuple[str, str | None]] = [
        (slot, spec.get("path") if isinstance((spec := inputs.get(slot)), dict) else None)
        for slot in _SLOT_PATHS
    ]
    file_slot_paths = {_SLOT_PATHS[slot] for slot in _FILE_SLOT_NAMES}
    for rel in [*(value for value in entries if isinstance(value, str)),
                *(path for _slot, path in slots
                  if isinstance(path, str) and path in file_slot_paths)]:
        if violation := _path_violation(rel, repo):
            reasons.append(f"context 期望域路径违规（{violation}）：{rel!r}")
            continue
        if rel in expected:
            continue
        source = repo.joinpath(*PurePosixPath(rel).parts)
        if not source.is_file():
            reasons.append(f"context 期望域文件不可枚举（不在场）：{rel}")
            continue
        expected[rel] = hashlib.sha256(source.read_bytes()).hexdigest()
    for slot, path in slots:  # 目录槽展开（文件槽已在上方按精确路径收录）
        if not isinstance(path, str) or path in file_slot_paths:
            continue
        root = repo.joinpath(*PurePosixPath(path).parts)
        if not root.is_dir():
            reasons.append(f"inputs/{slot} 登记目录不可枚举：{path}")
            continue
        for node in sorted(root.rglob("*")):
            if node.is_file():
                rel = f"{path}/{node.relative_to(root).as_posix()}"
                expected[rel] = hashlib.sha256(node.read_bytes()).hexdigest()
    return expected, reasons


def context_rows_hits(context_bytes: bytes, document: dict, repo: Path) -> list[str]:
    """context 行域比较器（B4 #5；独立可测，批 5 经绑定面启用）。

    行合法性（恰 path/sha256、合法路径、唯一、64hex）→ 域恰等独立期望
    （_inventory_delta：缺/多/重复分列）→ 逐行摘要＝仓内受信输入字节实算。
    """
    hits: list[str] = []
    try:
        rows_document = _load_json(context_bytes)
    except ValueError as exc:
        return [f"context-manifest 不可严格解析（{_reason(exc)}）"]
    rows = rows_document.get("files") if isinstance(rows_document, dict) else None
    if not isinstance(rows, list) or not rows:
        return [f"context-manifest files 须非空数组：{type(rows).__name__}"]
    actual: dict[str, str] = {}
    for position, row in enumerate(rows):
        edge = f"files[{position}]"
        if not isinstance(row, dict):
            hits.append(f"context {edge} 须为对象：{type(row).__name__}")
            continue
        if diff := _keyset_diff(set(row), frozenset({"path", "sha256"})):
            hits.append(f"context {edge} 键集{diff}")
            continue
        rel, digest = row["path"], row["sha256"]
        if violation := _path_violation(rel, repo):
            hits.append(f"context {edge} 路径违规（{violation}）：{rel!r}")
            continue
        if not (isinstance(digest, str) and _is_hex64(digest)):
            hits.append(f"context {edge} sha256 须 64 位小写十六进制：{digest!r}")
            continue
        if rel in actual:
            hits.append(f"context 行路径重复（禁止覆盖）：{rel}")
        actual[rel] = digest
    expected, reasons = context_expected_rows(document, repo)
    hits.extend(reasons)
    delta = _inventory_delta(sorted(expected), sorted(actual))
    hits.extend(f"context 行缺登记：{rel}" for rel in delta.missing)
    hits.extend(f"context 行多于期望域（多件）：{rel}" for rel in delta.extra)
    for rel in sorted(set(actual) & set(expected)):
        if actual[rel] != expected[rel]:
            hits.append(
                f"context 行与仓内受信输入字节不符：{rel} 登记={actual[rel]} 实算={expected[rel]}"
            )
    return hits


