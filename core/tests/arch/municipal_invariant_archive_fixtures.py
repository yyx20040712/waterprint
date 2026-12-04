"""两态不变量测试的归档正形工厂：artifacts 布局层事件、context 63 件、
   docker 兼容＋OCI index 双面合成 save tar、fake save/inspect 传输替身。

输入:  受控清单副本（仓内真实输入字节）＋tmp_path
输出:  完整合成镜像归档（ descriptor 链自洽：config rootfs diff_ids＝层 tar
       字节实算、docker manifest.json 与 OCI image manifest 同一 config/层
       向量、index.json 声明 image manifest 摘要）与可注入的传输替身
"""

# ══════════════════════════════════════════════════════════════════
# 规格（WP1-b1 S5 整改第二波，2026-12-04；设计 §5 组织）：非收集助手，
# 消费面＝test_municipal_artifact_states.py 与
# test_municipal_archive_invariants.py，importlib 路径装载。
#
# 【正形派生】镜像内容正形＝登记面（inputs 展开＋恰一 wheel＋context）的
#   仓内真实字节；context 文件域＝entries∪五输入展开（63 件，逐件独立实算
#   摘要）。合成 save tar 为 docker-archive 兼容面与 OCI index 双面并存
#   （containerd 存储形态）：manifest.json 的 Config/Layers 与 OCI image
#   manifest 引用同一组 blob，config rootfs.diff_ids＝未压缩层 tar 字节
#   SHA-256（按序）。
#
# 【期望值纪律】image id＝index 所指 image manifest 原字节 SHA-256（独立实
#   算，不从被测实现取得）。夹具绝不向仓内写文件。
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

import hashlib
import io
import json
import shutil
import tarfile
from dataclasses import dataclass
from pathlib import Path

from municipal_invariant_manifest_fixtures import REPO_ROOT, WHEEL_FILENAME

IMAGE_REF = "waterprint-municipal-contracts:wp1"
IMAGE_WHEEL_MEMBER = f"artifacts/wheel/{WHEEL_FILENAME}"
IMAGE_CONTEXT_MEMBER = "artifacts/context-manifest.json"
MEDIA_IMAGE_MANIFEST = "application/vnd.oci.image.manifest.v1+json"
MEDIA_IMAGE_INDEX = "application/vnd.oci.image.index.v1+json"
MEDIA_IMAGE_CONFIG = "application/vnd.oci.image.config.v1+json"
MEDIA_IMAGE_LAYER = "application/vnd.oci.image.layer.v1.tar"
_DIR_SLOTS = (
    ("municipal_data", "artifacts/data/municipal/"),
    ("public_vectors", "artifacts/vectors/"),
)


@dataclass(frozen=True)
class SaveImage:
    """合成归档的自证凭据：路径与各 blob 摘要（独立实算）。"""

    dest: Path
    image_manifest_hex: str
    config_hex: str
    layer_hexes: tuple[str, ...]


def context_bytes(document: dict) -> bytes:
    """完整 context-manifest 字节：files 域＝entries∪五输入展开（63 件）。"""
    files: dict[str, str] = {}
    for entry in document["entries"]:
        files[entry] = _repo_digest(entry)
    for slot in ("openapi", "build_config", "oci_recipe"):
        rel = document["inputs"][slot]["path"]
        files[rel] = _repo_digest(rel)
    for slot, _prefix in _DIR_SLOTS:
        root_rel = document["inputs"][slot]["path"]
        root = REPO_ROOT / root_rel
        for node in sorted(root.rglob("*")):
            if node.is_file():
                files[f"{root_rel}/{node.relative_to(root).as_posix()}"] = _repo_digest(
                    f"{root_rel}/{node.relative_to(root).as_posix()}"
                )
    body = {
        "schema_version": 1,
        "status": "released",
        "release_manifest": str(REPO_ROOT / "deploy/municipal-release-manifest.json"),
        "files": [
            {"path": path, "sha256": digest} for path, digest in sorted(files.items())
        ],
    }
    assert len(files) == 63, f"context 域漂移：{len(files)}"
    return (json.dumps(body, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode(
        "utf-8"
    )


def _repo_digest(rel: str) -> str:
    return hashlib.sha256((REPO_ROOT / rel).read_bytes()).hexdigest()


def layer_members(document: dict, wheel_bytes: bytes, context: bytes) -> list[tuple[str, bytes]]:
    """登记面布局层：openapi＋两目录槽＋恰一 wheel＋context-manifest。"""
    members: list[tuple[str, bytes]] = [
        ("artifacts/openapi/openapi.json", (REPO_ROOT / "api-contracts/openapi.json").read_bytes()),
        (IMAGE_WHEEL_MEMBER, wheel_bytes),
        (IMAGE_CONTEXT_MEMBER, context),
    ]
    for slot, prefix in _DIR_SLOTS:
        root = REPO_ROOT / document["inputs"][slot]["path"]
        members.extend(
            (f"{prefix}{node.relative_to(root).as_posix()}", node.read_bytes())
            for node in sorted(root.rglob("*"))
            if node.is_file()
        )
    return members


def file_layer(members: list[tuple[str, bytes]]) -> list[tuple[str, bytes, str]]:
    """普通文件层事件（kind=file）。"""
    return [(name, data, "file") for name, data in members]


def _layer_tar(events) -> bytes:
    """层 tar 字节（list[(name, data, kind)]，kind=file|dir|link）。"""
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w") as tar:
        for name, data, kind in events:
            info = tarfile.TarInfo(name)
            if kind == "dir":
                info.type = tarfile.DIRTYPE
                tar.addfile(info)
            elif kind == "link":
                info.type = tarfile.SYMTYPE
                info.linkname = data if isinstance(data, str) else data.decode()
                tar.addfile(info)
            else:
                info.size = len(data)
                tar.addfile(info, io.BytesIO(data))
    return buffer.getvalue()


def save_image(
    dest: Path,
    layers: list,
    *,
    layout: str = "combined",
    omit_blobs: tuple[bytes, ...] = (),
) -> SaveImage:
    """合成 save tar：docker 兼容面＋OCI index 双面（layout="combined"）。

    layout 仅支持 "combined"（本批正形；其余合法布局由后续批扩展）。
    omit_blobs＝从外层 tar 单删的 blob 原字节（断边负例）。
    返回 SaveImage（image manifest/config/各层摘要，独立实算）。
    """
    assert layout == "combined", layout
    layer_blobs = [_layer_tar(layer) for layer in layers]
    layer_hexes = tuple(hashlib.sha256(blob).hexdigest() for blob in layer_blobs)
    config_data = json.dumps({
        "architecture": "amd64",
        "os": "linux",
        "config": {},
        "history": [{"created_by": "COPY dist /artifacts # buildkit"} for _ in layer_blobs],
        "rootfs": {
            "type": "layers",
            "diff_ids": [f"sha256:{hexdigest}" for hexdigest in layer_hexes],
        },
    }).encode("utf-8")
    config_hex = hashlib.sha256(config_data).hexdigest()
    image_manifest_data = json.dumps({
        "schemaVersion": 2,
        "mediaType": MEDIA_IMAGE_MANIFEST,
        "config": {
            "mediaType": MEDIA_IMAGE_CONFIG,
            "size": len(config_data),
            "digest": f"sha256:{config_hex}",
        },
        "layers": [
            {
                "mediaType": MEDIA_IMAGE_LAYER,
                "size": len(blob),
                "digest": f"sha256:{hexdigest}",
            }
            for blob, hexdigest in zip(layer_blobs, layer_hexes, strict=True)
        ],
    }).encode("utf-8")
    image_manifest_hex = hashlib.sha256(image_manifest_data).hexdigest()
    blobs: dict[str, bytes] = {
        "manifest.json": json.dumps([{
            "Config": f"blobs/sha256/{config_hex}",
            "RepoTags": [IMAGE_REF],
            "Layers": [f"blobs/sha256/{hexdigest}" for hexdigest in layer_hexes],
        }]).encode("utf-8"),
        "index.json": json.dumps({
            "schemaVersion": 2,
            "mediaType": MEDIA_IMAGE_INDEX,
            "manifests": [{
                "mediaType": MEDIA_IMAGE_MANIFEST,
                "size": len(image_manifest_data),
                "digest": f"sha256:{image_manifest_hex}",
            }],
        }).encode("utf-8"),
        "oci-layout": json.dumps({"imageLayoutVersion": "1.0.0"}).encode("utf-8"),
        f"blobs/sha256/{config_hex}": config_data,
        f"blobs/sha256/{image_manifest_hex}": image_manifest_data,
        **{
            f"blobs/sha256/{hexdigest}": blob
            for blob, hexdigest in zip(layer_blobs, layer_hexes, strict=True)
        },
    }
    omitted = {hashlib.sha256(data).hexdigest() for data in omit_blobs}
    with tarfile.open(dest, "w") as outer:
        for name, data in blobs.items():
            if name.removeprefix("blobs/sha256/") in omitted:
                continue
            info = tarfile.TarInfo(name)
            info.size = len(data)
            outer.addfile(info, io.BytesIO(data))
    return SaveImage(dest, image_manifest_hex, config_hex, layer_hexes)


def fake_transport(save_tar: Path, image_id: str):
    """image 判定件 docker 替身：monkeypatch（_docker_save, _docker_image_id）二件组。"""
    import importlib

    image = importlib.import_module("wp1_closure_image")

    def _save(_ref: str, destination: Path) -> str:
        shutil.copyfile(save_tar, destination)
        return ""

    def _inspect(_ref: str) -> tuple[str, str]:
        return image_id, ""

    return image, _save, _inspect
