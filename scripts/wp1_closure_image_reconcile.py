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
from wp1_closure_image_archive import (  # noqa: E402
    LAYOUT_CONTEXT_MEMBER,
    OPENAPI_MEMBER,
    WHEEL_PREFIX,
)
from wp1_closure_layer_history import LayerInventory  # noqa: E402
from wp1_closure_release_manifest import _INPUT_PATHS_FIXED  # noqa: E402
from wp1_closure_sources import module_file  # noqa: E402

__all__ = ["manifest_verdicts"]

_HEX64 = re.compile(r"^[0-9a-f]{64}$")
# 冻结映射：受信 context-manifest 的仓相对路径 → 镜像内成员（单文件槽）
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
    document: dict, inventory: LayerInventory, expected_id: str,
    wheels: list[str], image_ref: str, inspect_id: str, inspect_error: str, repo: Path,
) -> Verdict:
    """image_digest_reconciliation：三槽＋标识绑定＋版本＋交叉约束（released 最终态）。

    expected_id＝归档 descriptor 链期望标识（save 扫描面与 inspect 标识绑定的
    同一不可变对象；批 2 起由 OCI 图核 DescriptorProof 给出）。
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

    # B4：inspect .Id 须等于归档 descriptor 链期望标识（save↔inspect 同一对象）
    if inspect_id != expected_id:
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
) -> tuple[Verdict, ...]:
    """清单绑定判定：预扫（prepared）显式标注／最终（released）全量执法。

    清单不可用＝单张 fail 判定＋两项未执行（不冒充通过）；presence/摘要
    与分层判定消费同一类型史账本（B3：无歧义视图才可取数）。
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
        document, inventory, expected_id, wheels, image_ref, inspect_id, inspect_error, repo
    )
