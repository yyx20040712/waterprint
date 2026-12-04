"""closure image 子命令的 docker save 归档解析与逐层扫描（格式面，无判定语义）。

输入:  docker save 导出的 tar（docker-archive 兼容面：manifest.json 的
       Config/Layers 指向 blobs；containerd 存储另含 index.json/oci-layout）
输出:  SaveArchive 结构（descriptor 链核验后的配置对象/层名/blobs/内层成员
       字节表）＋逐层成员扫描结果；命中/排除由判定面（wp1_closure_image）
       语义化——本件只做格式解析与扫描，不决定 pass/fail
"""

# ══════════════════════════════════════════════════════════════════
# 规格（WP1-b1 S5ab 整改 2026-12-04，B3/B4；自 wp1_closure_image 按职责
#   拆出——行数预算只以拆分满足，先登记后建）。纯标准库（tarfile/hashlib/
#   json）。
#
# 【descriptor 链核验】（B4：坏 descriptor 不静默；save↔inspect 绑定）
#   1 manifest.json 须存在且恰一 descriptor（多/零 descriptor＝格式命中——
#     审核探针 image-extra-descriptor 的第二 descriptor 含坏指针）。
#   2 Config blob 须在场且为 JSON 对象；Layers 逐 blob 须在场。
#   3 期望镜像标识（expected_id）＝index.json manifests[0].digest 的 hex
#     （containerd 存储：docker inspect .Id 即该 OCI manifest/index 摘要，
#     不等于 Config blob 摘要）；index.json 缺席（classic 存储）时＝Config
#     blob 摘要。判定面将 inspect .Id 与本期望值比对——save 扫描面与
#     inspect 标识绑定同一不可变对象。
#
# 【逐层扫描】（B3：全部 tar 头检查）
#   逐成员按 TarInfo 类型分类：普通文件（内容可提取）、目录、符号链接、
#   其他（fifo/dev 等）——类型随成员返回，判定面据此执法（目录型 whiteout、
#   范围外符号链接、跨层文件重名均不可见即漏）。
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

import json
import sys
import tarfile
from dataclasses import dataclass, field
from io import BytesIO
from pathlib import Path, PurePosixPath

sys.path.insert(0, str(Path(__file__).resolve().parent))
from wp1_closure_common import _reason  # noqa: E402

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
    """docker save tar 的 descriptor 链核验结果。"""

    layers: tuple[str, ...]
    config: dict
    config_digest: str          # Config blob 摘要（classic 存储的 .Id 形态）
    expected_id: str            # inspect .Id 应相等的期望 hex（index 优先，回退 config）
    blobs: dict[str, bytes]
    format_hits: tuple[str, ...] = field(default_factory=tuple)  # 格式面命中（坏 descriptor 等）


def read_save_tar(tar_path: Path) -> tuple[SaveArchive | None, str]:
    """读 docker save tar：返回（SaveArchive, 失败原因）。

    格式面命中（多 descriptor/缺 blob/坏 index）记入 SaveArchive.format_hits
    （判定面语义化），致命不可解析（tar 损坏/缺 manifest.json/config 不可读）
    返回原因＝None。
    """
    blobs: dict[str, bytes] = {}
    try:
        with tarfile.open(tar_path, mode="r:*") as outer:
            for info in outer.getmembers():
                if info.isfile():
                    blobs[PurePosixPath(info.name).as_posix()] = outer.extractfile(info).read()
    except (OSError, tarfile.TarError) as exc:
        return None, f"save tar 不可解析（{_reason(exc)}）"
    manifest_raw = blobs.get("manifest.json")
    if manifest_raw is None:
        return None, "save tar 不可解析：缺 manifest.json（非 docker-archive 兼容面）"
    format_hits: list[str] = []
    try:
        descriptors = json.loads(manifest_raw.decode("utf-8"))
        if not isinstance(descriptors, list) or len(descriptors) != 1:
            format_hits.append(
                f"manifest.json 须恰一 descriptor：实际 {len(descriptors)} 个"
                "（坏/多 descriptor 不静默）"
            )
        descriptor = descriptors[0]
        layers = [PurePosixPath(name).as_posix() for name in descriptor["Layers"]]
        config_raw = blobs[descriptor["Config"]]
        config = json.loads(config_raw.decode("utf-8"))
        if not isinstance(config, dict):
            raise ValueError("配置须为对象")
    except (ValueError, KeyError, IndexError, TypeError) as exc:
        return None, f"manifest.json/config 解析失败（{_reason(exc)}）"
    config_digest = _blob_digest(descriptor["Config"])
    missing = [name for name in layers if name not in blobs]
    format_hits.extend(
        f"层 blob 不在场（manifest.json Layers 与 blobs 不符）：{name}" for name in missing
    )
    expected_id = config_digest
    index_raw = blobs.get("index.json")
    if index_raw is not None:
        try:
            index = json.loads(index_raw.decode("utf-8"))
            expected_id = index["manifests"][0]["digest"].removeprefix("sha256:")
            if len(index.get("manifests", [])) != 1:
                format_hits.append(
                    f"index.json manifests 须恰一：实际 {len(index.get('manifests', []))} 个"
                )
        except (ValueError, KeyError, IndexError, TypeError, AttributeError) as exc:
            format_hits.append(f"index.json 不可解析（{_reason(exc)}）——标识绑定退化")
    return SaveArchive(
        layers=tuple(layers),
        config=config,
        config_digest=config_digest,
        expected_id=expected_id,
        blobs=blobs,
        format_hits=tuple(format_hits),
    ), ""


def _blob_digest(blob_name: str) -> str:
    """blob 路径 blobs/sha256/<hex> → hex（内容寻址形态即摘要）。"""
    return PurePosixPath(blob_name).name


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
