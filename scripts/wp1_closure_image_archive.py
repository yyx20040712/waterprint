"""closure image 子命令的 docker save 归档解析与逐层扫描（格式面，无判定语义）。

输入:  docker save 导出的 tar（docker-archive 兼容面：manifest.json；containerd
       存储另含 index.json/oci-layout）
输出:  SaveArchive＝外层物理账本（blob 原字节、成员类型、重名、协议元数据
       原字节）＋逐层成员扫描结果；descriptor 链判定归 wp1_closure_oci_graph
       （本件按头取原字节，不决定 pass/fail）
"""

# ══════════════════════════════════════════════════════════════════
# 规格（WP1-b1 S5ab 整改 2026-12-04，B3/B4；自 wp1_closure_image 按职责
#   拆出——行数预算只以拆分满足，先登记后建）。纯标准库（tarfile/hashlib/
#   json）。
#
# 【外层物理账本】（B4：读取外 tar 保留物理重数/类型）
#   1 manifest.json/index.json/oci-layout 原字节按头取出（严格解析归判定核
#     wp1_closure_oci_graph——descriptor 链、OCI/classic 分支、diff_ids 绑定
#     与期望标识全部在该核证得，本件不再自行决定标识）。
#   2 外层重名与目录/非文件成员类型随账本携带（引用目标须恰一普通成员，
#     重名覆盖即拒）；协议成员 index.json/oci-layout 的存在性与类型证据按
#     物理头保留（index_raw 只在普通文件时取字节、oci-layout 在场标记看
#     全部头类型、oci_layout_raw 只在普通文件时取字节——目录形协议成员不
#     能被投影成「不存在」，收尾波）。
#   3 manifest.json 缺席＝致命不可解析（非 docker-archive 兼容面）；其严格
#     JSON 解析失败亦致命（旧版非严格 json.loads 升级为 _load_json）。
#
# 【逐层扫描】（B3：全部 tar 头检查）
#   逐成员按 TarInfo 类型分类：普通文件（内容可提取）、目录、符号链接、
#   其他（fifo/dev 等）——类型随成员返回，判定面据此执法（目录型 whiteout、
#   范围外符号链接、跨层文件重名均不可见即漏）。
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

import sys
import tarfile
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path, PurePosixPath

sys.path.insert(0, str(Path(__file__).resolve().parent))
from wp1_closure_common import _load_json, _reason  # noqa: E402

__all__ = [
    "MemberInfo",
    "SaveArchive",
    "read_save_tar",
    "scan_layer",
    "layer_file_members",
    "all_members",
    "inner_members",
    "union_names",
    "is_text_member",
    "layer_events",
    "LAYOUT_TOP",
    "LAYOUT_DIRS",
    "LAYOUT_CONTEXT_MEMBER",
    "WHEEL_PREFIX",
    "OPENAPI_MEMBER",
]

# ── 制品布局冻结面（deploy/Dockerfile.municipal-contracts 的 COPY 面；
#    判定面与对账面共用单一来源；build_config/oci_recipe 是构建输入非制品
#    内容，不入镜像）──
LAYOUT_TOP = "artifacts"
LAYOUT_DIRS = frozenset({"wheel", "openapi", "data", "vectors"})
LAYOUT_CONTEXT_MEMBER = "artifacts/context-manifest.json"
WHEEL_PREFIX = "artifacts/wheel/"
OPENAPI_MEMBER = "artifacts/openapi/openapi.json"

_TEXT_SUFFIXES = frozenset({
    ".json", ".py", ".txt", ".md", ".toml", ".yaml", ".yml", ".xml", ".cfg", ".ini", ".sh",
})


@dataclass(frozen=True)
class MemberInfo:
    """单成员 tar 头（B3：类型/链接目标/大小随成员携带）。"""

    name: str
    kind: str  # "file" | "dir" | "symlink" | "other"
    linkname: str = ""
    size: int = 0


@dataclass(frozen=True)
class SaveArchive:
    """docker save tar 的外层物理账本（引用图判定归 wp1_closure_oci_graph）。"""

    blobs: dict[str, bytes]                 # 普通成员原字节（按头读取）
    member_kinds: dict[str, str]            # 全部物理头的类型（file/dir/symlink/other）
    duplicates: tuple[str, ...]             # 外层重名（禁止覆盖）
    manifest_raw: bytes                     # manifest.json 原字节（严格解析归判定核）
    index_raw: bytes | None                 # index.json 原字节（非普通文件/缺席=None）
    oci_layout: bool                        # oci-layout 物理成员在场（任意头类型）
    oci_layout_raw: bytes | None = None     # oci-layout 普通文件原字节（严格解析归判定核）


def read_save_tar(tar_path: Path) -> tuple[SaveArchive | None, str]:
    """读 docker save tar 外层：返回（SaveArchive 物理账本, 致命失败原因）。

    致命不可解析（tar 损坏/缺 manifest.json/manifest.json 严格解析失败）
    返回原因非空＝None；其余一切形状/引用问题归 wp1_closure_oci_graph 判定。
    """
    blobs: dict[str, bytes] = {}
    kinds: dict[str, str] = {}
    seen: set[str] = set()
    duplicates: list[str] = []
    try:
        with tarfile.open(tar_path, mode="r:*") as outer:
            for info in outer.getmembers():
                name = PurePosixPath(info.name).as_posix()
                kind = (
                    "file" if info.isfile()
                    else "dir" if info.isdir()
                    else "symlink" if info.issym() else "other"
                )
                if name in seen:
                    duplicates.append(name)
                    continue  # 重名物理头逐个可见，字节不覆盖
                seen.add(name)
                kinds[name] = kind
                if kind == "file":
                    blobs[name] = outer.extractfile(info).read()
    except (OSError, tarfile.TarError) as exc:
        return None, f"save tar 不可解析（{_reason(exc)}）"
    manifest_raw = blobs.get("manifest.json")
    if manifest_raw is None:
        return None, "save tar 不可解析：缺 manifest.json（非 docker-archive 兼容面）"
    try:
        _load_json(manifest_raw)
    except ValueError as exc:
        return None, f"manifest.json 不可严格解析（{_reason(exc)}）"
    return SaveArchive(
        blobs=blobs,
        member_kinds=kinds,
        duplicates=tuple(duplicates),
        manifest_raw=manifest_raw,
        index_raw=blobs.get("index.json"),
        oci_layout="oci-layout" in kinds,   # 协议成员证据按物理头（目录形不投影成不存在）
        oci_layout_raw=blobs.get("oci-layout"),
    ), ""


def layer_file_members(archive: SaveArchive, layer: str) -> list[tuple[MemberInfo, bytes]]:
    """单层普通文件成员（头＋内容字节）；层 blob 缺席＝空表（判定面已归因）。"""
    data = archive.blobs.get(layer)
    if data is None:
        return []
    members: list[tuple[MemberInfo, bytes]] = []
    with tarfile.open(fileobj=BytesIO(data), mode="r:*") as tar:
        for info in tar.getmembers():
            name = PurePosixPath(info.name).as_posix()
            if info.isfile():
                members.append((MemberInfo(name, "file", size=info.size), tar.extractfile(info).read()))
    return members


def all_members(archive: SaveArchive, layer: str) -> list[MemberInfo]:
    """单层全部成员头（含目录/符号链接/其他——B3 类型面不遗漏）。"""
    data = archive.blobs.get(layer)
    if data is None:
        return []
    members: list[MemberInfo] = []
    with tarfile.open(fileobj=BytesIO(data), mode="r:*") as tar:
        for info in tar.getmembers():
            name = PurePosixPath(info.name).as_posix()
            if info.isdir():
                members.append(MemberInfo(name, "dir"))
            elif info.issym():
                members.append(MemberInfo(name, "symlink", linkname=info.linkname))
            elif info.isfile():
                members.append(MemberInfo(name, "file", size=info.size))
            else:
                members.append(MemberInfo(name, "other"))
    return members


def inner_members(archive: SaveArchive, layers: tuple[str, ...]) -> dict[str, bytes]:
    """跨层内层文件成员字节表（同名后层覆盖——判定面先查跨层重名）。"""
    members: dict[str, bytes] = {}
    for layer in layers:
        for _info, data in layer_file_members(archive, layer):
            members[_info.name] = data
    return members


def union_names(archive: SaveArchive, layers: tuple[str, ...]) -> set[str]:
    """全部层普通文件成员名并集。"""
    names: set[str] = set()
    for layer in layers:
        names.update(info.name for info, _ in layer_file_members(archive, layer))
    return names


def layer_events(archive: SaveArchive, layer: str) -> list[tuple]:
    """单层逐物理头事件流（B3 观察单位；同层重复头逐个携带各自字节）。

    事件＝(头序, 原名, 类型, 链接目标, 大小, 字节或 None)；类型面
    file/dir/symlink/other，非普通文件不解码字节。判定核（类型史账本）
    消费本流——同名键控字典投影（layer_file_members/scan_layer）不得再作
    未验证的裁决依据。
    """
    data = archive.blobs.get(layer)
    if data is None:
        return []
    events: list[tuple] = []
    with tarfile.open(fileobj=BytesIO(data), mode="r:*") as tar:
        for index, info in enumerate(tar.getmembers()):
            name = PurePosixPath(info.name).as_posix()
            if info.isdir():
                events.append((index, name, "dir", "", 0, None))
            elif info.issym():
                events.append((index, name, "symlink", info.linkname, 0, None))
            elif info.isfile():
                events.append(
                    (index, name, "file", "", info.size, tar.extractfile(info).read())
                )
            else:
                events.append((index, name, "other", info.linkname or "", 0, None))
    return events


def is_text_member(name: str) -> bool:
    """文本面成员判定（登记文本后缀）。"""
    return PurePosixPath(name).suffix.lower() in _TEXT_SUFFIXES


def scan_layer(
    archive: "SaveArchive", layer: str
) -> list[tuple[MemberInfo, bytes | None]]:
    """单层全部成员（头＋文件内容；非文件成员内容=None）——判定面单遍执法。"""
    members: list[tuple[MemberInfo, bytes | None]] = all_members(archive, layer)
    contents = {
        info.name: data
        for info, data in layer_file_members(archive, layer)
    }
    return [
        (info, contents.get(info.name)) if info.kind == "file" else (info, None)
        for info in members
    ]
