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
from wp1_closure_common import FAIL, PASS, Verdict, _load_json, _reason  # noqa: E402
from wp1_closure_context_rows import context_rows_hits  # noqa: E402
from wp1_closure_release_manifest import bind_release_manifest  # noqa: E402
from wp1_closure_image_archive import (  # noqa: E402
    LAYOUT_CONTEXT_MEMBER,
    OPENAPI_MEMBER,
    WHEEL_PREFIX,
)
from wp1_closure_layer_history import LayerInventory  # noqa: E402
from wp1_closure_manifest_invariants import INPUT_PATHS_FIXED as _INPUT_PATHS_FIXED  # noqa: E402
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
    trusted: dict[str, str], mapped: dict[str, str], inner: dict[str, bytes],
    repo: Path | None = None,
) -> list[str]:
    """三向字节复核（B4 #5）：仓内受信输入字节 == context 行 == 镜像成员哈希。

    缺件归 presence 恰等命中；repo=None 时退化为双向（独立比较器复用）。
    """
    hits: list[str] = []
    for repo_rel, member in sorted(mapped.items()):
        if member not in inner:
            continue  # 缺件已由 presence 恰等命中
        declared = trusted.get(repo_rel)
        if declared is None:
            hits.append(
                f"受信 context-manifest 缺 {repo_rel} 登记——{member} 字节不可复核"
            )
            continue
        actual = hashlib.sha256(inner[member]).hexdigest()
        if declared != actual:
            hits.append(
                f"镜像内 {member} 与受信 context-manifest 字节不符（疑似被替换）"
                f"登记={declared} 实算={actual}"
            )
            continue
        if repo is not None and (repo / repo_rel).is_file():
            repo_digest = hashlib.sha256((repo / repo_rel).read_bytes()).hexdigest()
            if repo_digest != declared:
                hits.append(
                    f"仓内输入 {repo_rel} 与 context 行不符（登记与仓内漂移）"
                    f"行={declared} 仓内实算={repo_digest}"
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
        hits.extend(context_rows_hits(context_bytes, document, repo))  # 行域恰等独立期望＋行＝仓内字节
        trusted = _context_entry_digests(context_bytes)
        hits.extend(_byte_reconcile_hits(
            trusted, _mapped_members(document, trusted), inner, repo))
    verdict = Verdict(
        "image_artifact_presence", FAIL if hits else PASS,
        f"无歧义账本 {len(union)} ≡ 登记面映射 {len(expected)}（wheel 恰一＋context 行域恰等＋三向字节复核）",
        tuple(hits), _FACE_EXCLUDED,
    )
    return verdict, wheels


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


def _pre_scan_scope_verdict(inspection, binding) -> Verdict:
    """预扫范围判定：prepared 空态纪律＋B1/M3 诊断归属（声明 prepared 归此）。"""
    hits = [f"prepared 空态纪律：{error}" for error in inspection.state_errors]
    hits.extend(inspection.errors)
    hits.extend(binding.reasons)
    if hits:
        return Verdict(
            "reconciliation_scope", FAIL,
            "prepared 形状/空态纪律破坏——摘要对账未执行且本清单不得进入构建",
            tuple(hits), ("digests 摘要对账未执行（prepared 声明但形状/空态破坏）",),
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
    """清单绑定判定：inspection＋绑定两段；按已证状态选择义务（B1/M3 一份前置）。

    prepared＝预扫（scope 显式标注对账未执行；B1/M3 诊断归本判定）；
    released＝最终全量（三槽＋标识绑定＋版本＋交叉约束＋context 登记锚）；
    非法状态＝digest_reconciliation 一定 fail（只报非法，不尝试 released）。
    清单不可用＝单张 fail 判定＋两项未执行（不冒充通过）。
    """
    binding = bind_release_manifest(release_manifest, registry_version=None, repo=repo)
    inspection = binding.inspection
    if not binding.document:
        return (Verdict(
            "image_manifest_readable", FAIL,
            "发布清单不可用，对账两项未执行",
            tuple(binding.reasons), (),
            ("image_artifact_presence/image_digest_reconciliation: 清单不可用，未执行",),
        ),)
    presence, wheels = _presence_verdict(binding.document, repo, inventory)
    document = binding.document
    if inspection.state == "prepared":
        return presence, _pre_scan_scope_verdict(inspection, binding)
    hits = [*inspection.state_errors, *inspection.errors, *binding.reasons]
    if inspection.state != "released":
        hits.insert(0, f"清单 status 非法（预扫仅认 prepared，最终认 released）：{inspection.status!r}")
    hits.extend(_digest_hits(
        inspection, inventory, expected_id, proof_hits,
        wheels, image_ref, inspect_id, inspect_error,
    ))
    detail = (
        "三槽摘要 ↔ 构建物（镜像内 context-manifest/wheel 字节＋inspect .Id 绑定"
        f" 引用图证得期望标识；status={inspection.status!r}；绑定交叉约束单源）"
    )
    return presence, Verdict(
        "image_digest_reconciliation", FAIL if hits else PASS, detail, tuple(hits), (),
    )


def _digest_hits(
    inspection, inventory: LayerInventory, expected_id: str,
    proof_hits: tuple[str, ...], wheels: list[str], image_ref: str,
    inspect_id: str, inspect_error: str,
) -> list[str]:
    """released 三槽↔构建物实算＋标识绑定＋版本＋image_ref（绑定理由已并入调用方）。"""
    inner = inventory.files
    digests = inspection.digests
    artifact = inspection.artifact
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
        # released 先确立 context 整体登记哈希再以其为锚（行域恰等已在 presence）
        reconcile(
            "context_manifest_sha256",
            hashlib.sha256(inner[LAYOUT_CONTEXT_MEMBER]).hexdigest(),
        )
    else:
        hits.append(f"镜像缺 {LAYOUT_CONTEXT_MEMBER}，context_manifest_sha256 无对账基准")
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
    return hits



