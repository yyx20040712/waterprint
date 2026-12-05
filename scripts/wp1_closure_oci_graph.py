"""closure image 子命令判定规则核：外层物理账本的内容寻址引用图判定（B4）。

输入:  OuterLedger（外 tar 物理账本：blob 原字节、成员类型、重名、
       manifest.json/index.json 原字节、oci-layout 在场标记——由适配层按头
       读取，本件不做 tar I/O、无 Docker 调用）
输出:  DescriptorProof（已证标识/配置/有序层 blob 名与摘要向量，或带边定位
       的命中）——docker_export 消费命中，image_reconcile 只读同一证明；
       classic/diff_ids/docker 交叉与字节助手在 wp1_closure_oci_binding
       （收尾波拆件，依赖方向本件 → binding → common 单向无环）
"""

# ══════════════════════════════════════════════════════════════════
# 规格（WP1-b1 S5 整改第二波批 2，2026-12-04；S5 收尾波 2026-12-05；设计
#   §3.4「声明引用指向唯一实物，不用摘要字符串冒充实物」）：领域核，纯标
#   准库（hashlib/json/gzip）。
#
# 【外层】引用目标必须恰一普通成员——重名覆盖即拒；JSON 严格解析（重复键/
#   非有限值拒，基座 _load_json）。协议成员（index.json/oci-layout）的存在
#   性与类型证据保留在账本（member_kinds＋原字节）：目录形 index.json 不能
#   被投影成「不存在」，任一 index/layout 证据在场即禁 classic 回退；
#   oci-layout 原字节须严格解析为 imageLayoutVersion=1.0.0 的对象。
#
# 【角色/基数】（收尾波）config 边逐边验证角色 mediaType（主 config 与证明
#   config 都须属配置媒体集——layer 媒体不能伪装 config）；BuildKit 证明
#   payload 恰一（in-toto 证明基数）；带 vnd.docker.reference.type 角色
#   标记的证明描述符，其 vnd.docker.reference.digest 须等于主镜像摘要
#   （annotation 绑定与 manifest subject 绑定独立同核）。
#
# 【docker manifest.json】恰一镜像记录；Config 与有序非空 Layers 类型有效。
#   内容寻址引用按 sha256:<64hex>／blobs/sha256/<hex> 解析，验原字节 SHA；
#   OCI descriptor 另验合法 mediaType、非布尔非负整数 size＝实测长度。
#
# 【OCI 路径（有 index 或布局证据必走；坏 index 不回退 classic）】外
#   index manifests 恰一；先验目标 blob 实存/大小/摘要/声明类型，通过才有
#   候选 Id。目标可为直接 image manifest 或合法嵌套 index；按 mediaType 与
#   形状遍历全部引用边（防环：已验节点复用；深度/节点上限；每边声明仍逐
#   边核验；annotations 非对象＝形状命中不逃逸）。恰一主镜像；BuildKit
#   证明描述符（annotations vnd.docker.reference.type=attestation-manifest，
#   或自带 subject 的 manifest 体）验证 manifest/config/payload 引用与字
#   节，subject 与 annotation 绑定主镜像摘要，payload 恰一 in-toto——伪
#   证明/缺 payload/多 payload/多主/未支持形状拒。协议元数据
#   index.json/manifest.json/oci-layout 与目录头不算孤 blob，其余外 blob
#   须授权图可达。
#
# 【cross-check／classic／字节助手】（收尾波拆至 wp1_closure_oci_binding，
#   职责与规格随件迁移）：验出主镜像 config 与层摘要向量（含顺序）须等于
#   docker manifest.json 同一组实物；rootfs/diff_ids 对应实际解压后层 tar
#   字节（gzip 魔数判定解压，解压失败＝有定位命中不逃逸）；classic 路径期
#   望 Id＝唯一 Config 原字节哈希、绑定全靠 diff_ids。
#
# 【classic 路径（真无 OCI 证据）】期望 Id＝唯一 Config 原字节哈希；
#   Config/Layers 目标均唯一实存；内容寻址名实算相符（非内容寻址层名不
#   充当哈希，绑定全靠 diff_ids＝实际有序层）。index 存在但坏＝有定位
#   fail，不回退。
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

import sys
from dataclasses import dataclass, field
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from wp1_closure_oci_binding import (  # noqa: E402
    content_addressed,
    cross_check_docker,
    safe_json,
    sha_hex,
    verify_classic,
    verify_diff_ids,
)

__all__ = ["OuterLedger", "DescriptorProof", "verify_save_graph"]

_MEDIA_INDEX = frozenset({
    "application/vnd.oci.image.index.v1+json",
    "application/vnd.docker.distribution.manifest.list.v2+json",
})
_MEDIA_MANIFEST = frozenset({
    "application/vnd.oci.image.manifest.v1+json",
    "application/vnd.docker.distribution.manifest.v2+json",
})
_MEDIA_CONFIG = frozenset({
    "application/vnd.oci.image.config.v1+json",
    "application/vnd.docker.container.image.v1+json",
    "application/vnd.oci.empty.v1+json",  # OCI 1.1 artifact/证明 manifest 的空 config
})
_MEDIA_LAYER = frozenset({
    "application/vnd.oci.image.layer.v1.tar",
    "application/vnd.oci.image.layer.v1.tar+gzip",
    "application/vnd.docker.image.rootfs.diff.tar.gzip",
})
_MEDIA_PAYLOAD = frozenset({"application/vnd.in-toto+json"})
_SUPPORTED_MEDIA = _MEDIA_INDEX | _MEDIA_MANIFEST | _MEDIA_CONFIG | _MEDIA_LAYER | _MEDIA_PAYLOAD
_ATTESTATION_ROLE = "attestation-manifest"
_PROTOCOL_MEMBERS = frozenset({"index.json", "manifest.json", "oci-layout"})
_MAX_NODES = 32
_MAX_DEPTH = 4


@dataclass(frozen=True)
class OuterLedger:
    """外 tar 物理账本（适配层按头读取；重数/类型保留——协议成员的存在性
    与类型证据随 member_kinds 携带，原字节随 *_raw）。"""

    blobs: dict[str, bytes]
    member_kinds: dict[str, str]
    duplicates: tuple[str, ...]
    manifest_raw: bytes
    index_raw: bytes | None
    oci_layout: bool                     # oci-layout 物理成员在场（任意头类型）
    oci_layout_raw: bytes | None = None  # oci-layout 普通文件原字节（严格解析用）


@dataclass(frozen=True)
class DescriptorProof:
    """引用图判定结果：证得的标识/配置/有序层，或带边定位的命中。"""

    expected_id: str = ""
    config: dict = field(default_factory=dict)
    config_hex: str = ""
    layer_blob_names: tuple[str, ...] = ()
    layer_hexes: tuple[str, ...] = ()
    hits: tuple[str, ...] = ()

    @property
    def proven(self) -> bool:
        """完整图通过（零命中且标识证得）——否则绝不用字符串冒充实物。"""
        return not self.hits and bool(self.expected_id)


def _blob_name(hexdigest: str) -> str:
    return f"blobs/sha256/{hexdigest}"


def content_addressed(name: object) -> str | None:
    """blobs/sha256/<64hex> 形态 → hex；否则 None。"""
    if not isinstance(name, str) or not name.startswith("blobs/sha256/"):
        return None
    hexdigest = name.removeprefix("blobs/sha256/")
    if len(hexam := hexdigest) == 64 and all(char in "0123456789abcdef" for char in hexam):
        return hexdigest
    return None


def _descriptor_hits(
    descriptor: object, ledger: OuterLedger, edge: str,
) -> tuple[list[str], str, bytes]:
    """OCI descriptor 声明核验：mediaType/digest/size/目标实存与字节。"""
    hits: list[str] = []
    if not isinstance(descriptor, dict):
        return [f"{edge} descriptor 须为对象：{type(descriptor).__name__}"], "", b""
    media = descriptor.get("mediaType")
    digest = descriptor.get("digest")
    size = descriptor.get("size")
    if media not in _SUPPORTED_MEDIA:
        hits.append(f"{edge} 未支持 mediaType：{media!r}")
    hexdigest = (
        digest.removeprefix("sha256:")
        if isinstance(digest, str) and digest.startswith("sha256:") else ""
    )
    if not hexdigest or content_addressed(_blob_name(hexdigest)) is None:
        hits.append(f"{edge} digest 须 sha256:<64小写hex>：{digest!r}")
        return hits, "", b""
    if isinstance(size, bool) or not isinstance(size, int) or size < 0:
        hits.append(f"{edge} size 须非布尔非负整数：{size!r}")
    target = _blob_name(hexdigest)
    raw = ledger.blobs.get(target)
    if raw is None:
        hits.append(f"{edge} 目标 blob 不在场（断边）：{target}")
        return hits, target, b""
    if len(raw) != size:
        hits.append(f"{edge} size 与实测不符：声明={size} 实测={len(raw)}（{target}）")
    if sha_hex(raw) != hexdigest:
        hits.append(f"{edge} 目标原字节 SHA 与声明不符：声明={hexdigest} 实算={sha_hex(raw)}")
    return hits, target, raw


def _walk_oci(
    ledger: OuterLedger, hits: list[str],
) -> tuple[dict, str, tuple[str, ...], str]:
    """OCI 图遍历：返回（主镜像 config 解析, config blob 名, 层 blob 名向量, 外 index 目标名）。"""
    index, reason = safe_json(ledger.index_raw)
    if index is None:
        hits.append(f"index.json 不可解析（{reason}）——不回退 classic")
        return {}, "", (), ""
    manifests = index.get("manifests") if isinstance(index, dict) else None
    if not isinstance(manifests, list) or len(manifests) != 1:
        shown = len(manifests) if isinstance(manifests, list) else type(manifests).__name__
        hits.append(f"外 index manifests 须恰一：实际 {shown}")
        return {}, "", (), ""
    edge_hits, target, target_raw = _descriptor_hits(manifests[0], ledger, "外 index manifests[0]")
    hits.extend(edge_hits)
    if not target:
        return {}, "", (), ""
    nodes: dict[str, dict] = {}
    primaries: list[str] = []
    attestations: list[str] = []
    attestation_refs: dict[str, object] = {}
    reachable = {target, *_PROTOCOL_MEMBERS}
    queue: list[tuple[str, bytes, object, str, int]] = [
        (target, target_raw, manifests[0].get("mediaType"), "", 0),
    ]
    while queue:
        name, raw, media, role, depth = queue.pop(0)
        if name in nodes:
            continue  # 已验证节点复用（每条边的声明在入队前已核验）
        if depth > _MAX_DEPTH or len(nodes) > _MAX_NODES:
            hits.append(f"OCI 图超限（深度 {_MAX_DEPTH}／节点 {_MAX_NODES}）：{name}")
            return {}, "", (), ""
        if media in _MEDIA_INDEX:
            node, node_reason = safe_json(raw)
            if node is None or not isinstance(node, dict):
                hits.append(f"{name} index 不可解析或非对象（{node_reason}）")
                return {}, "", (), ""
            nodes[name] = node
            children = node.get("manifests")
            if not isinstance(children, list) or not children:
                hits.append(f"{name} index manifests 须非空数组：{type(children).__name__}")
                return {}, "", (), ""
            for position, child in enumerate(children):
                child_edge = f"{name} manifests[{position}]"
                child_hits, child_target, child_raw = _descriptor_hits(child, ledger, child_edge)
                hits.extend(child_hits)
                if not child_target:
                    return {}, "", (), ""
                reachable.add(child_target)
                annotations = child.get("annotations")
                if not isinstance(annotations, dict):
                    if annotations is not None:  # 非对象（数组等）＝形状命中，不逃逸
                        hits.append(
                            f"{child_edge} annotations 须为对象：{type(annotations).__name__}"
                        )
                    annotations = {}
                child_role = str(annotations.get("vnd.docker.reference.type") or "")
                if child_role == _ATTESTATION_ROLE:
                    attestation_refs[child_target] = annotations.get(
                        "vnd.docker.reference.digest")
                queue.append((child_target, child_raw, child.get("mediaType"), child_role, depth + 1))
            continue
        if media not in _MEDIA_MANIFEST:
            hits.append(f"{name} mediaType 非镜像/索引声明：{media!r}（未支持形状）")
            return {}, "", (), ""
        node, node_reason = safe_json(raw)
        if node is None or not isinstance(node, dict):
            hits.append(f"{name} image manifest 不可解析（{node_reason}）")
            return {}, "", (), ""
        nodes[name] = node
        if role == _ATTESTATION_ROLE or isinstance(node.get("subject"), dict):
            attestations.append(name)  # 证明体：角色标记或自带 subject
        else:
            primaries.append(name)
    if len(primaries) != 1:
        hits.append(f"OCI 图须恰一主镜像：实际 {len(primaries)}（{primaries}）")
        return {}, "", (), ""
    return _verify_primary(ledger, hits, nodes, primaries[0], attestations, attestation_refs, reachable, target)


def _verify_primary(
    ledger: OuterLedger, hits: list[str], nodes: dict[str, dict], primary: str,
    attestations: list[str], attestation_refs: dict[str, object],
    reachable: set[str], target: str,
) -> tuple[dict, str, tuple[str, ...], str]:
    """主镜像核验：config 角色/层向量、证明绑定与基数、孤 blob、diff_ids、docker 交叉。"""
    manifest = nodes[primary]
    reachable |= {primary}
    config_edge = f"主镜像 {primary} config"
    config_descriptor = manifest.get("config")
    config_media = config_descriptor.get("mediaType") if isinstance(config_descriptor, dict) else None
    config_hits, config_name, config_raw = _descriptor_hits(config_descriptor, ledger, config_edge)
    hits.extend(config_hits)
    if config_media is not None and config_media not in _MEDIA_CONFIG:
        hits.append(
            f"{config_edge} 角色 mediaType 非配置（layer 媒体不能伪装 config）：{config_media!r}"
        )
    layers = manifest.get("layers")
    if not isinstance(layers, list) or not layers:
        hits.append(f"主镜像 {primary} layers 须非空数组：{type(layers).__name__}")
        layers = []
    layer_names: list[str] = []
    for position, descriptor in enumerate(layers):
        edge = f"主镜像 {primary} layers[{position}]"
        edge_hits, name, _raw = _descriptor_hits(descriptor, ledger, edge)
        hits.extend(edge_hits)
        if name and descriptor.get("mediaType") not in _MEDIA_LAYER:
            hits.append(f"{edge} 非普通层 mediaType：{descriptor.get('mediaType')!r}")
        if name:
            reachable.add(name)
        layer_names.append(name)
    if config_name:
        reachable.add(config_name)
    for attestation in attestations:
        _verify_attestation(ledger, hits, nodes, attestation, primary, attestation_refs, reachable)
    reachable |= {name for name, kind in ledger.member_kinds.items() if kind != "file"}
    orphans = sorted(set(ledger.blobs) - reachable)
    hits.extend(f"外 blob 不在授权图可达集（孤 blob）：{name}" for name in orphans)
    if config_name and layer_names and all(layer_names):
        config, parse_reason = safe_json(ledger.blobs.get(config_name))
        if config is None or not isinstance(config, dict):
            hits.append(f"config {config_name} 不可解析或非对象（{parse_reason}）")
            return {}, "", (), ""
        cross_check_docker(ledger, hits, config_name, tuple(layer_names))
        verify_diff_ids(ledger, hits, config, tuple(layer_names))
        return config, config_name, tuple(layer_names), target
    return {}, "", (), ""


def _verify_attestation(
    ledger: OuterLedger, hits: list[str], nodes: dict[str, dict],
    attestation: str, primary: str, attestation_refs: dict[str, object],
    reachable: set[str],
) -> None:
    """BuildKit 证明核验：subject 与 annotation 双绑定主镜像、config 角色、恰一 in-toto payload。"""
    node = nodes.get(attestation)
    if node is None:
        raw_reason = ""
        node, raw_reason = safe_json(ledger.blobs.get(attestation))
        if node is None or not isinstance(node, dict):
            hits.append(f"证明 {attestation} 不可解析（{raw_reason}）")
            return
        nodes[attestation] = node
    subject = node.get("subject")
    primary_hex = content_addressed(primary)
    if not isinstance(subject, dict) or subject.get("digest") != f"sha256:{primary_hex}":
        hits.append(
            f"证明 {attestation} subject 绑定主镜像不符（伪证明）：{subject!r} ≠ 主镜像 {primary_hex}"
        )
    if attestation in attestation_refs:  # 带角色标记的证明描述符：annotation 绑定独立同核
        declared = attestation_refs[attestation]
        if declared != f"sha256:{primary_hex}":
            hits.append(
                f"证明 {attestation} annotation reference.digest 与主镜像摘要不符（绑定错镜像）："
                f"{declared!r} ≠ sha256:{primary_hex}"
            )
    config_edge = f"证明 {attestation} config"
    att_config = node.get("config")
    att_media = att_config.get("mediaType") if isinstance(att_config, dict) else None
    config_hits, config_name, _raw = _descriptor_hits(att_config, ledger, config_edge)
    hits.extend(config_hits)
    if att_media is not None and att_media not in _MEDIA_CONFIG:
        hits.append(
            f"{config_edge} 角色 mediaType 非配置（不能伪装 config）：{att_media!r}"
        )
    if config_name:
        reachable.add(config_name)
    payloads = node.get("layers")
    if not isinstance(payloads, list) or not payloads:
        hits.append(f"证明 {attestation} 缺证明 payload（layers 须非空）")
        return
    if len(payloads) != 1:
        hits.append(f"证明 {attestation} payload 须恰一（in-toto 证明基数）：实际 {len(payloads)}")
    for position, descriptor in enumerate(payloads):
        edge = f"证明 {attestation} payload[{position}]"
        edge_hits, payload_name, _raw = _descriptor_hits(descriptor, ledger, edge)
        hits.extend(edge_hits)
        if payload_name and descriptor.get("mediaType") not in _MEDIA_PAYLOAD:
            hits.append(f"{edge} 非 in-toto payload：{descriptor.get('mediaType')!r}")
        if payload_name:
            reachable.add(payload_name)


def _protocol_member_hits(ledger: OuterLedger, hits: list[str]) -> bool:
    """协议成员存在性/类型证据核（目录形 index.json 不能被投影成「不存在」）。

    任一 index/layout 证据在场即禁 classic 回退；oci-layout 原字节须严格
    解析为 imageLayoutVersion=1.0.0 的对象。返回 True＝已判死（不进任何
    分支）。
    """
    index_kind = ledger.member_kinds.get("index.json")
    if index_kind is not None and index_kind != "file":
        hits.append(
            f"index.json 在场但为{index_kind}头（目录形不能投影成不存在）——不回退 classic"
        )
        return True
    if ledger.oci_layout and ledger.oci_layout_raw is None:
        hits.append("oci-layout 在场但为非普通文件头（原字节不可取）——不回退 classic")
        return True
    if ledger.oci_layout_raw is not None:
        layout, reason = safe_json(ledger.oci_layout_raw)
        if not isinstance(layout, dict) or layout.get("imageLayoutVersion") != "1.0.0":
            hits.append(
                f"oci-layout 须严格解析为 imageLayoutVersion=1.0.0 的对象（{reason or layout!r}）"
            )
            return True
    if ledger.oci_layout and ledger.index_raw is None:
        hits.append("有 oci-layout 却缺 index.json——不回退 classic")
        return True
    return False


def verify_save_graph(ledger: OuterLedger) -> DescriptorProof:
    """外层物理账本 → 已证标识/配置/有序层，或带边定位的命中（B4）。"""
    hits = [f"外层重名（禁止覆盖）：{name}" for name in sorted(set(ledger.duplicates))]
    if _protocol_member_hits(ledger, hits):
        return DescriptorProof(hits=tuple(hits))
    if ledger.index_raw is None and not ledger.oci_layout:
        config, config_hex, layers = verify_classic(ledger, hits)
        return DescriptorProof(
            expected_id=config_hex, config=config, config_hex=config_hex,
            layer_blob_names=layers,
            layer_hexes=tuple(content_addressed(name) or "" for name in layers),
            hits=tuple(hits),
        )
    config, config_name, layer_names, target = _walk_oci(ledger, hits)
    if config and target and not hits:
        return DescriptorProof(
            expected_id=sha_hex(ledger.blobs[target]),
            config=config,
            config_hex=content_addressed(config_name) or sha_hex(ledger.blobs.get(config_name, b"")),
            layer_blob_names=layer_names,
            layer_hexes=tuple(content_addressed(name) or "" for name in layer_names),
        )
    return DescriptorProof(hits=tuple(hits))
