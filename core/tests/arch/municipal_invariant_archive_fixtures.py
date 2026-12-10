"""两态不变量测试的归档正形工厂：artifacts 布局层事件、context 63 件、
   三种合法布局的合成 save tar（classic／OCI 直连／OCI 嵌套＋证明）与
   descriptor 图变异钩子、fake save/inspect 传输替身。

输入:  受控清单副本（仓内真实输入字节）＋tmp_path
输出:  完整合成镜像归档（descriptor 链自洽：config rootfs diff_ids＝解压层
       tar 字节实算、docker manifest.json 与 OCI 主镜像同一 config/层向量、
       index 声明目标原字节摘要）与可注入的传输替身
"""

# ══════════════════════════════════════════════════════════════════
# 规格（WP1-b1 S5 整改第二波批 2 扩展；设计 §5「支持三种合法布局作正控」）：
# 非收集助手，消费面＝test_municipal_artifact_states.py 与
# test_municipal_archive_invariants.py，importlib 路径装载。
#
# 【合法布局】layout="classic"（无 index/oci-layout——期望 Id＝config blob
#   原字节哈希）、"oci-direct"（外 index→主镜像＋docker manifest）、
#   "combined"（外 index→嵌套 index〔主镜像＋BuildKit 证明〕＋docker
#   manifest——真品形态）。层 blob＝gzip 压缩层 tar（真品 mediaType 形态）。
#
# 【变异钩子】（负例构造——单变量断边）：config_mutate／primary_mutate／
#   attestation_mutate（返回 None＝整个删除证明）/nested_mutate（子 index
#   descriptor 列表，含多主构造）/index_mutate／manifest_mutate（声明事后
#   篡改）/extra_blobs（孤 blob 或被 nested_mutate 引用的第二主镜像）/
#   extra_members（同名非文件头）/omit_names（单删外层成员——断边负例）。
#   钩子先于序列化应用，descriptor 摘要/尺寸随之重算——声明失配负例用
#   index_mutate/manifest_mutate 在序列化后再改声明。
#
# 【期望值纪律】image id＝外 index 所指目标原字节 SHA-256（独立实算，不从
#   被测实现取得）。夹具绝不向仓内写文件。
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

import gzip
import hashlib
import io
import json
import shutil
import tarfile
from dataclasses import dataclass, field
from pathlib import Path

from municipal_invariant_manifest_fixtures import REPO_ROOT, WHEEL_FILENAME

IMAGE_REF = "waterprint-municipal-contracts:wp1"
IMAGE_WHEEL_MEMBER = f"artifacts/wheel/{WHEEL_FILENAME}"
IMAGE_CONTEXT_MEMBER = "artifacts/context-manifest.json"
MEDIA_IMAGE_MANIFEST = "application/vnd.oci.image.manifest.v1+json"
MEDIA_IMAGE_INDEX = "application/vnd.oci.image.index.v1+json"
MEDIA_IMAGE_CONFIG = "application/vnd.oci.image.config.v1+json"
MEDIA_LAYER_GZIP = "application/vnd.oci.image.layer.v1.tar+gzip"
MEDIA_ATTESTATION = "application/vnd.in-toto+json"
MEDIA_EMPTY_CONFIG = "application/vnd.oci.empty.v1+json"
_EMPTY_BLOB_DIGEST = "sha256:44136fa355b3678a1146ad16f7e8649e94fb4fc21fe77e8310c060f61caaff8a"
_EMPTY_BLOB_NAME = f"blobs/sha256/{_EMPTY_BLOB_DIGEST.removeprefix('sha256:')}"
_DIR_SLOTS = (
    ("municipal_data", "artifacts/data/municipal/"),
    ("public_vectors", "artifacts/vectors/"),
)


@dataclass(frozen=True)
class SaveImage:
    """合成归档的自证凭据：路径与各 blob 摘要（独立实算）。"""

    dest: Path
    image_manifest_hex: str            # 期望 Id＝外 index 所指目标原字节哈希
    config_hex: str
    layer_hexes: tuple[str, ...]
    primary_manifest_hex: str = ""
    attestation_manifest_hex: str = ""
    nested_index_hex: str = ""
    extra: dict[str, str] = field(default_factory=dict)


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
    return (json.dumps(body, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode()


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


_HOOK_NAMES = (
    "config_mutate", "primary_mutate", "attestation_mutate",
    "nested_mutate", "index_mutate", "manifest_mutate",
)


@dataclass(frozen=True)
class ImageOptions:
    """布局与外层成员变异选项（钩子经 **hooks 注入 save_image）。"""

    layout: str = "combined"
    omit_names: tuple[str, ...] = ()
    omit_blobs: tuple[bytes, ...] = ()
    extra_blobs: dict[str, bytes] | None = None
    extra_members: tuple[tuple[str, str], ...] = ()


def _build_descriptors(
    layer_blobs: list[bytes], layer_hexes: tuple[str, ...], layout: str, **hooks,
) -> tuple[dict[str, bytes], str, str, str]:
    """按布局构建 blob 集与期望 Id；返回（blobs, expected_id, primary_hex, att_hex）。"""
    config_mutate = hooks.get("config_mutate")
    primary_mutate = hooks.get("primary_mutate")
    config: dict = {
        "architecture": "amd64",
        "os": "linux",
        "config": {},
        "history": [{"created_by": "COPY dist /artifacts # buildkit"} for _ in layer_blobs],
        "rootfs": {
            "type": "layers",
            "diff_ids": [
                "sha256:" + hashlib.sha256(gzip.decompress(blob)).hexdigest()
                for blob in layer_blobs
            ],
        },
    }
    if config_mutate is not None:
        config = config_mutate(config)
    config_data = json.dumps(config).encode()
    config_hex = hashlib.sha256(config_data).hexdigest()
    primary: dict = {
        "schemaVersion": 2,
        "mediaType": MEDIA_IMAGE_MANIFEST,
        "config": {
            "mediaType": MEDIA_IMAGE_CONFIG,
            "size": len(config_data),
            "digest": f"sha256:{config_hex}",
        },
        "layers": [
            {"mediaType": MEDIA_LAYER_GZIP, "size": len(blob), "digest": f"sha256:{hexdigest}"}
            for blob, hexdigest in zip(layer_blobs, layer_hexes, strict=True)
        ],
    }
    if primary_mutate is not None:
        primary = primary_mutate(primary)
    primary_data = json.dumps(primary).encode()
    primary_hex = hashlib.sha256(primary_data).hexdigest()
    blobs: dict[str, bytes] = {
        "manifest.json": json.dumps([{
            "Config": f"blobs/sha256/{config_hex}",
            "RepoTags": [IMAGE_REF],
            "Layers": [f"blobs/sha256/{hexdigest}" for hexdigest in layer_hexes],
        }]).encode(),
        f"blobs/sha256/{config_hex}": config_data,
        f"blobs/sha256/{primary_hex}": primary_data,
    }
    expected_id = config_hex
    if layout == "classic":
        return blobs, expected_id, primary_hex, ""
    attestation_hex, attestation_data = _build_attestation(
        layout, primary_hex, primary_data, hooks.get("attestation_mutate")
    )
    children = [{
        "mediaType": MEDIA_IMAGE_MANIFEST,
        "size": len(primary_data),
        "digest": f"sha256:{primary_hex}",
        "platform": {"architecture": "amd64", "os": "linux"},
    }]
    if attestation_data:
        blobs[f"blobs/sha256/{attestation_hex}"] = attestation_data
        blobs.setdefault(_EMPTY_BLOB_NAME, b"{}")  # 空 config/payload 共用（真品形态）
        children.append({
            "mediaType": MEDIA_IMAGE_MANIFEST,
            "size": len(attestation_data),
            "digest": f"sha256:{attestation_hex}",
            "annotations": {
                "vnd.docker.reference.type": "attestation-manifest",
                "vnd.docker.reference.digest": f"sha256:{primary_hex}",
            },
        })
    if nested_mutate := hooks.get("nested_mutate"):
        children = nested_mutate(children)
    if layout == "combined":
        nested_data = json.dumps({
            "schemaVersion": 2, "mediaType": MEDIA_IMAGE_INDEX, "manifests": children,
        }).encode()
        nested_hex = hashlib.sha256(nested_data).hexdigest()
        blobs[f"blobs/sha256/{nested_hex}"] = nested_data
        blobs["index.json"] = json.dumps({
            "schemaVersion": 2,
            "mediaType": MEDIA_IMAGE_INDEX,
            "manifests": [{
                "mediaType": MEDIA_IMAGE_INDEX,
                "size": len(nested_data),
                "digest": f"sha256:{nested_hex}",
            }],
        }).encode()
        blobs["oci-layout"] = json.dumps({"imageLayoutVersion": "1.0.0"}).encode()
        return blobs, nested_hex, primary_hex, attestation_hex
    blobs["index.json"] = json.dumps({  # oci-direct：外 index 直连主镜像
        "schemaVersion": 2,
        "mediaType": MEDIA_IMAGE_INDEX,
        "manifests": [{
            "mediaType": MEDIA_IMAGE_MANIFEST,
            "size": len(primary_data),
            "digest": f"sha256:{primary_hex}",
        }],
    }).encode()
    blobs["oci-layout"] = json.dumps({"imageLayoutVersion": "1.0.0"}).encode()
    return blobs, primary_hex, primary_hex, attestation_hex


def _build_attestation(layout: str, primary_hex: str, primary_data: bytes, mutate):
    """BuildKit 证明体（只属于 combined；mutate=None 删除证明）。返回（hex, 字节）。"""
    attestation: dict | None = {
        "schemaVersion": 2,
        "mediaType": MEDIA_IMAGE_MANIFEST,
        "artifactType": "application/vnd.in-toto+json",
        "config": {
            "mediaType": MEDIA_EMPTY_CONFIG,
            "size": 2,
            "digest": _EMPTY_BLOB_DIGEST,
            "data": "e30=",
        },
        "layers": [{
            "mediaType": MEDIA_ATTESTATION,
            "size": 2,
            "digest": _EMPTY_BLOB_DIGEST,
        }],
        "subject": {
            "mediaType": MEDIA_IMAGE_MANIFEST,
            "size": len(primary_data),
            "digest": f"sha256:{primary_hex}",
        },
    }
    if layout != "combined":
        attestation = None
    elif mutate is not None:
        attestation = mutate(attestation)
    if attestation is None:
        return "", b""
    data = json.dumps(attestation).encode()
    return hashlib.sha256(data).hexdigest(), data


def _write_outer(dest: Path, blobs: dict[str, bytes], options: ImageOptions) -> None:
    """外层 tar 落盘（omit_names/omit_blobs/extra_members 变异在此生效）。"""
    omitted = {hashlib.sha256(data).hexdigest() for data in options.omit_blobs}
    with tarfile.open(dest, "w") as outer:
        for name, data in blobs.items():
            if name in options.omit_names or name.removeprefix("blobs/sha256/") in omitted:
                continue
            info = tarfile.TarInfo(name)
            info.size = len(data)
            outer.addfile(info, io.BytesIO(data))
        for name, kind in options.extra_members:  # 同名非文件头/重名头（无字节）
            info = tarfile.TarInfo(name)
            if kind == "dir":
                info.type = tarfile.DIRTYPE
            outer.addfile(info)


def save_image(
    dest: Path,
    layers: list,
    options: ImageOptions | None = None,
    **hooks,
) -> SaveImage:
    """合成 save tar（三种合法布局＋图变异钩子；单变量断边只动一处）。

    layout="classic"（无 OCI 证据）/"oci-direct"（外 index→主镜像）/
    "combined"（外 index→嵌套 index＝主镜像＋BuildKit 证明）。钩子经
    **hooks 注入（config_mutate／primary_mutate／attestation_mutate／
    nested_mutate／index_mutate／manifest_mutate，语义见规格头）。返回
    SaveImage（期望 Id/各部件摘要独立实算）。
    """
    options = options or ImageOptions()
    layout = options.layout
    assert layout in {"classic", "oci-direct", "combined"}, layout
    assert not (set(hooks) - set(_HOOK_NAMES)), sorted(set(hooks) - set(_HOOK_NAMES))
    # mtime=0 固定 gzip 头：层摘要跨构造恒等（同测多次 save_image 时
    # 跨秒即漂移——2026-12-10 CI 偶发红根因，重名/omit 变异落空）。
    layer_blobs = [gzip.compress(_layer_tar(layer), mtime=0) for layer in layers]
    layer_hexes = tuple(hashlib.sha256(blob).hexdigest() for blob in layer_blobs)
    blobs, expected_id, primary_hex, attestation_hex = _build_descriptors(
        layer_blobs, layer_hexes, layout, **hooks
    )
    blobs.update(
        {f"blobs/sha256/{hexdigest}": blob
         for blob, hexdigest in zip(layer_blobs, layer_hexes, strict=True)}
    )
    blobs.update(dict(options.extra_blobs or {}))
    if index_mutate := hooks.get("index_mutate"):
        blobs["index.json"] = json.dumps(index_mutate(json.loads(blobs["index.json"]))).encode()
    if manifest_mutate := hooks.get("manifest_mutate"):
        descriptors = json.loads(blobs["manifest.json"])
        blobs["manifest.json"] = json.dumps(manifest_mutate(descriptors)).encode()
    _write_outer(dest, blobs, options)
    config_name = json.loads(blobs["manifest.json"])[0]["Config"]
    config_hex = hashlib.sha256(blobs[config_name]).hexdigest()
    return SaveImage(
        dest=dest,
        image_manifest_hex=expected_id,
        config_hex=config_hex,
        layer_hexes=layer_hexes,
        primary_manifest_hex=primary_hex,
        attestation_manifest_hex=attestation_hex,
        nested_index_hex=expected_id if layout == "combined" else "",
        extra={"layout": layout},
    )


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
