"""closure image 子命令判定规则：发布清单绑定对账（presence 字节复核＋三槽摘要＋交叉约束）。

输入:  发布清单（严格解析）＋仓根＋LayerInventory（完整层事件流类型史账本，
       B3 无歧义视图）＋受扫镜像引用＋docker inspect .Id
输出:  Verdict 判定数据（image_artifact_presence／reconciliation_scope 或
       image_digest_reconciliation：名称/状态/详情/命中/排除/未执行）
"""

# ══════════════════════════════════════════════════════════════════
# 规格（WP1-b1 S5ab 整改 2026-12-04，B4/M3；自 wp1_closure_image 按职责
#   拆出——行数预算只以拆分满足，先登记后建）。
#
# 【两态】（M3：预扫与最终显式区分，主控裁定）
#   prepared＝预扫：presence（并集恰等＋逐件字节复核）照常；
#   reconciliation_scope 显式登记「摘要对账未执行」（排除项如实披露）；
#   released＝最终全量：三槽摘要 ↔ 构建物＋inspect .Id 绑定 descriptor 链
#   期望标识＋版本对账＋公开模块/shim 交叉约束＋image_ref 绑定。
#
# 【B4 字节复核】镜像内 context-manifest.json 先对账
#   digests.context_manifest_sha256（受信基准），再按冻结映射逐件比对
#   OpenAPI/municipal 数据/向量字节（目录槽逐文件：context-manifest 登记的
#   仓相对路径 → 镜像内路径＝槽前缀＋槽内相对路径）——替换攻击即命中；
#   build_config/oci_recipe 是构建输入非制品内容（排除项）。
#
# 【依赖】依赖方向单一：本模块 → wp1_closure_common＋wp1_closure_image_archive
#   ＋wp1_closure_sources（module_file 与其解析根）；全仓无循环 import、
#   无函数内 import。公开面恰 1 名 manifest_verdicts（TOML 登记）。
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

import hashlib
import io
import json
import re
import sys
import zipfile
from pathlib import Path, PurePosixPath

sys.path.insert(0, str(Path(__file__).resolve().parent))
from wp1_closure_common import (  # noqa: E402
    FAIL,
    PASS,
    Verdict,
    _inventory_delta,
    _keyset_diff,
    _load_json,
    _path_violation,
    _reason,
)
from wp1_closure_image_archive import (  # noqa: E402
    LAYOUT_CONTEXT_MEMBER,
    OPENAPI_MEMBER,
    WHEEL_PREFIX,
)
from wp1_closure_layer_history import LayerInventory  # noqa: E402
from wp1_closure_release_manifest import _INPUT_PATHS_FIXED  # noqa: E402
from wp1_closure_sources import module_file  # noqa: E402

__all__ = ["manifest_verdicts", "context_expected_rows", "context_rows_hits"]

_HEX64 = re.compile(r"^[0-9a-f]{64}$")
# 冻结映射：受信 context-manifest 的仓相对路径 → 镜像内成员（单文件槽）
_FILE_SLOT_NAMES = ("openapi", "build_config", "oci_recipe")
_CONTEXT_MEMBER_MAP = {
    "api-contracts/openapi.json": OPENAPI_MEMBER,
}
# 目录槽前缀映射（镜像内路径＝槽前缀＋槽内相对路径）
_DIR_SLOT_PREFIX = (
    ("municipal_data", "artifacts/data/municipal/"),
    ("public_vectors", "artifacts/vectors/"),
)
_FACE_EXCLUDED = (
    "build_config/oci_recipe 为构建输入非制品内容（配方本身不入镜像）",
)


def _expected_members(document: dict, repo: Path) -> tuple[set[str], list[str]]:
    """登记面 → 镜像内路径映射的期望成员集（缺登记/不可枚举的原因列表）。"""
    expected: set[str] = {LAYOUT_CONTEXT_MEMBER}
    reasons: list[str] = []
    inputs = document.get("inputs") if isinstance(document.get("inputs"), dict) else {}
    spec = inputs.get("openapi")
    if isinstance(spec, dict) and isinstance(spec.get("path"), str):
        expected.add(OPENAPI_MEMBER)
    else:
        reasons.append("inputs/openapi 不在场，映射期望缺件")
    for slot, prefix in _DIR_SLOT_PREFIX:
        spec = inputs.get(slot)
        path = None
        if isinstance(spec, dict) and isinstance(spec.get("path"), str):
            path = PurePosixPath(spec["path"])
        if path is None:
            reasons.append(f"inputs/{slot} 不在场，映射期望缺件")
            continue
        root = repo.joinpath(*path.parts)
        if not root.is_dir():
            reasons.append(f"inputs/{slot} 登记目录不可枚举：{spec.get('path')}")
            continue
        expected.update(
            f"{prefix}{node.relative_to(root).as_posix()}"
            for node in sorted(root.rglob("*")) if node.is_file()
        )
    return expected, reasons


def _context_entry_digests(context_bytes: bytes) -> dict[str, str]:
    """受信 context-manifest 的逐文件 sha256 表（不可解析=空表）。"""
    try:
        document = json.loads(context_bytes.decode("utf-8"))
        return {
            entry["path"]: entry["sha256"]
            for entry in document.get("files", [])
            if isinstance(entry, dict)
            and isinstance(entry.get("path"), str)
            and isinstance(entry.get("sha256"), str)
        }
    except (ValueError, AttributeError):
        return {}


def _mapped_members(
    document: dict, trusted: dict[str, str]
) -> dict[str, str]:
    """受信登记路径 → 镜像内成员的逐件映射（冻结映射；路径不在册者不入）。"""
    mapped = dict(_CONTEXT_MEMBER_MAP)
    inputs = document.get("inputs") if isinstance(document.get("inputs"), dict) else {}
    for slot, prefix in _DIR_SLOT_PREFIX:
        spec = inputs.get(slot)
        path = spec.get("path") if isinstance(spec, dict) and isinstance(
            spec.get("path"), str) else None
        if path is None:
            continue
        prefix_inner = f"{path}/"
        mapped.update(
            (rel, f"{prefix}{rel[len(prefix_inner):]}")
            for rel in trusted if rel.startswith(prefix_inner)
        )
    return mapped


def _byte_reconcile_hits(
    trusted: dict[str, str], mapped: dict[str, str], inner: dict[str, bytes]
) -> list[str]:
    """受信 context-manifest ↔ 镜像内成员逐件字节复核（B4；缺件归 presence）。"""
    hits: list[str] = []
    for repo_rel, member in sorted(mapped.items()):
        if member not in inner:
            continue  # 缺件已由 presence 恰等命中
        declared = trusted.get(repo_rel)
        if declared is None:
            hits.append(
                f"受信 context-manifest 缺 {repo_rel} 登记——{member} 字节不可复核"
            )
        elif declared != hashlib.sha256(inner[member]).hexdigest():
            hits.append(
                f"镜像内 {member} 与受信 context-manifest 字节不符（疑似被替换）"
                f"登记={declared} 实算={hashlib.sha256(inner[member]).hexdigest()}"
            )
    return hits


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
        for slot in _INPUT_PATHS_FIXED
    ]
    file_slot_paths = {_INPUT_PATHS_FIXED[slot] for slot in _FILE_SLOT_NAMES}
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
        if not (isinstance(digest, str) and _HEX64.fullmatch(digest)):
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


def _presence_verdict(
    document: dict, repo: Path, inventory: LayerInventory,
) -> tuple[Verdict, list[str]]:
    """image_artifact_presence：无歧义账本恰等＋受信 context-manifest 逐件字节复核（B3/B4）。"""
    union = set(inventory.files)
    inner = inventory.files
    expected, reasons = _expected_members(document, repo)
    wheels = sorted(
        name for name in union if name.startswith(WHEEL_PREFIX) and name.endswith(".whl")
    )
    if len(wheels) != 1:
        reasons.append(f"镜像内 wheel 须恰一（{WHEEL_PREFIX}*.whl）：{wheels}")
    else:
        expected.add(wheels[0])
    hits = [f"镜像多于登记面（休眠内容）：{name}" for name in sorted(union - expected)]
    hits.extend(f"登记面未装入镜像：{name}" for name in sorted(expected - union))
    hits.extend(reasons)
    if not inventory.trusted:
        hits.append(
            "层账本不可信（路径违规/类型史冲突）——presence 以无歧义视图计算，"
            f"不可投影路径不签发通过：{list(inventory.ambiguous)}"
        )
    context_bytes = inner.get(LAYOUT_CONTEXT_MEMBER)
    if context_bytes is None:
        hits.append(f"镜像缺 {LAYOUT_CONTEXT_MEMBER}——逐件字节复核无受信基准")
    else:
        trusted = _context_entry_digests(context_bytes)
        hits.extend(_byte_reconcile_hits(trusted, _mapped_members(document, trusted), inner))
    verdict = Verdict(
        "image_artifact_presence", FAIL if hits else PASS,
        f"无歧义账本 {len(union)} ≡ 登记面映射 {len(expected)}（wheel 恰一＋逐件字节复核）",
        tuple(hits), _FACE_EXCLUDED,
    )
    return verdict, wheels


def _digest_verdict(
    document: dict, inventory: LayerInventory, expected_id: str, proof_hits: tuple[str, ...],
    wheels: list[str], image_ref: str, inspect_id: str, inspect_error: str, repo: Path,
) -> Verdict:
    """image_digest_reconciliation：三槽＋标识绑定＋版本＋交叉约束（released 最终态）。

    expected_id＝归档引用图证得的期望标识（B4，由 DescriptorProof 给出）；
    图命中时为空串，标识绑定义务以 proof_hits 归因（拒拿字符串作 identity）。
    """
    inner = inventory.files
    """image_digest_reconciliation：三槽＋标识绑定＋版本＋交叉约束（released 最终态）。"""
    digests = document.get("digests") if isinstance(document.get("digests"), dict) else {}
    artifact = document.get("artifact") if isinstance(document.get("artifact"), dict) else {}
    hits: list[str] = []

    def reconcile(slot: str, actual: str, note: str = "") -> None:
        declared = digests.get(slot)
        if not (isinstance(declared, str) and _HEX64.fullmatch(declared)):
            hits.append(f"digests/{slot} 须 64 位小写十六进制：{declared!r}")
        elif actual and declared != actual:
            hits.append(
                f"digests/{slot} 与构建物不符（疑似被篡改）登记={declared!r} 实算={actual!r}"
            )
        elif not actual:
            hits.append(f"digests/{slot} 实算未成（{note}）")

    # B4：inspect .Id 须等于归档引用图证得的期望标识（save↔inspect 同一对象）
    if proof_hits:
        hits.append(
            "引用图未证得期望标识（图命中归 docker_export，拒拿字符串作 identity）"
            f"inspect={inspect_id or '<不可得>'}"
        )
    elif inspect_id != expected_id:
        hits.append(
            "docker inspect .Id 与 save 归档期望标识不符（save/inspect 未绑定同一不可变对象）"
            f"归档期望={expected_id} inspect={inspect_id or '<不可得>'}"
        )
    if LAYOUT_CONTEXT_MEMBER in inner:
        reconcile(
            "context_manifest_sha256",
            hashlib.sha256(inner[LAYOUT_CONTEXT_MEMBER]).hexdigest(),
        )
    else:
        hits.append(
            f"镜像缺 {LAYOUT_CONTEXT_MEMBER}，context_manifest_sha256 无对账基准"
        )
    if len(wheels) == 1:
        reconcile("wheel_sha256", hashlib.sha256(inner[wheels[0]]).hexdigest())
    else:
        hits.append(f"镜像内 wheel 非恰一，wheel_sha256 无对账基准：{wheels}")
    reconcile("oci_image_digest", inspect_id, inspect_error)
    declared_ref = artifact.get("image_ref")
    if declared_ref is not None and declared_ref != image_ref:
        hits.append(
            f"artifact/image_ref 与受扫引用不符（清单≠镜像）：登记={declared_ref!r}"
            f" 受扫={image_ref!r}"
        )
    if len(wheels) == 1:
        declared_version = artifact.get("version")
        metadata_version = _wheel_metadata_version(inner[wheels[0]])
        if declared_version and metadata_version != declared_version:
            hits.append(
                "artifact/version 与镜像内 wheel METADATA 不符（疑似伪造）："
                f"登记={declared_version!r} wheel={metadata_version!r}"
            )
    inputs = document.get("inputs") if isinstance(document.get("inputs"), dict) else {}
    for slot, expected_path in _INPUT_PATHS_FIXED.items():
        spec = inputs.get(slot)
        actual = spec.get("path") if isinstance(spec, dict) else None
        if actual is not None and actual != expected_path:
            hits.append(
                f"inputs/{slot} 路径须恰为 {expected_path!r}：{actual!r}（清单交叉约束，B1）"
            )
    for dotted in document.get("public_modules") or []:
        if isinstance(dotted, str) and module_file(dotted) is None:
            hits.append(f"public_modules 解析不到仓内模块：{dotted}（清单交叉约束）")
    for value in document.get("package_root_shims") or []:
        if isinstance(value, str) and (
            not value.endswith("__init__.py") or not (repo / value).is_file()
        ):
            hits.append(
                f"package_root_shims 须为在场的包根 __init__.py：{value}（清单交叉约束）"
            )
    detail = (
        "三槽摘要 ↔ 构建物（镜像内 context-manifest/wheel 字节＋inspect .Id 绑定"
        f" descriptor 链期望标识；status={document.get('status')!r}）"
    )
    return Verdict("image_digest_reconciliation", FAIL if hits else PASS, detail, tuple(hits), ())


def _wheel_metadata_version(wheel_bytes: bytes) -> str:
    """镜像内 wheel 的 METADATA Version（不可得=空串）。"""
    try:
        with zipfile.ZipFile(io.BytesIO(wheel_bytes)) as archive:
            name = next(
                (n for n in archive.namelist() if n.endswith(".dist-info/METADATA")), "")
            if not name:
                return ""
            text = archive.read(name).decode("utf-8", "replace")
        fields: dict[str, str] = {}
        for line in text.splitlines():
            if not line.strip():
                break
            key, sep, value = line.partition(":")
            if sep:
                fields.setdefault(key.strip().lower(), value.strip())
        return fields.get("version", "")
    except (OSError, zipfile.BadZipFile, KeyError):
        return ""


def _pre_scan_scope_verdict(document: dict) -> Verdict:
    """预扫范围判定：prepared 空态纪律（摘要/版本/引用槽须全空，混槽即命中）。"""
    hits: list[str] = []
    digests = document.get("digests") if isinstance(document.get("digests"), dict) else {}
    hits.extend(
        f"prepared 空态纪律：digests/{slot} 须空串（混槽即虚构摘要）：{value!r}"
        for slot, value in sorted(digests.items()) if value != ""
    )
    artifact = document.get("artifact") if isinstance(document.get("artifact"), dict) else {}
    hits.extend(
        f"prepared 空态纪律：artifact/{slot} 须空串：{artifact.get(slot)!r}"
        for slot in ("version", "image_ref") if artifact.get(slot)  # 非空真值即混槽
    )
    if hits:
        return Verdict(
            "reconciliation_scope", FAIL,
            "prepared 混槽——摘要对账未执行且空态纪律被破坏",
            tuple(hits), ("digests 摘要对账未执行（prepared 混槽拒）",),
        )
    return Verdict(
        "reconciliation_scope", PASS,
        "预扫口径（status='prepared'）：digests 空态无登记基准——摘要对账未执行，"
        "本结果不得作为最终判定（最终判定须以 released 态清单复扫）",
        (), ("digests 摘要对账未执行（prepared 空态）",),
    )


def manifest_verdicts(
    release_manifest: Path,
    repo: Path,
    inventory: LayerInventory,
    image_ref: str,
    inspect_id: str,
    inspect_error: str,
    expected_id: str = "",
    proof_hits: tuple[str, ...] = (),
) -> tuple[Verdict, ...]:
    """清单绑定判定：预扫（prepared）显式标注／最终（released）全量执法。

    清单不可用＝单张 fail 判定＋两项未执行（不冒充通过）；presence/摘要
    与分层判定消费同一类型史账本（B3：无歧义视图才可取数）；expected_id
    ＝引用图证得的期望标识（B4，图命中时为空串并以 proof_hits 归因）。
    """
    try:
        document = _load_json(release_manifest.read_bytes())
        if not isinstance(document, dict):
            raise ValueError("顶层须为对象")
    except (OSError, ValueError) as exc:
        return (Verdict(
            "image_manifest_readable", FAIL,
            "发布清单不可用，对账两项未执行",
            (f"发布清单不可读或不可解析（{_reason(exc)}）：{release_manifest.name}",),
            (),
            ("image_artifact_presence/image_digest_reconciliation: 清单不可用，未执行",),
        ),)
    if document.get("status") == "prepared":
        presence, _wheels = _presence_verdict(document, repo, inventory)
        return presence, _pre_scan_scope_verdict(document)
    presence, wheels = _presence_verdict(document, repo, inventory)
    return presence, _digest_verdict(
        document, inventory, expected_id, proof_hits, wheels, image_ref, inspect_id, inspect_error, repo
    )
