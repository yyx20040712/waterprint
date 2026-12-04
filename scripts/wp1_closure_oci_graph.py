"""closure image 子命令判定规则核：外层物理账本的内容寻址引用图判定（B4）。

输入:  OuterLedger（外 tar 物理账本：blob 原字节、成员类型、重名、
       manifest.json/index.json 原字节、oci-layout 在场标记——由适配层按头
       读取，本件不做 tar I/O、无 Docker 调用）
输出:  DescriptorProof（已证标识/配置/有序层 blob 名与摘要向量，或带边定位
       的命中）——docker_export 消费命中，image_reconcile 只读同一证明
"""

# ══════════════════════════════════════════════════════════════════
# 规格（WP1-b1 S5 整改第二波批 2，2026-12-04；设计 §3.4「声明引用指向唯一
#   实物，不用摘要字符串冒充实物」）：领域核，纯标准库（hashlib/json/gzip）。
#
# 【外层】引用目标必须恰一普通成员——重名覆盖即拒；JSON 严格解析（重复键/
#   非有限值拒，基座 _load_json）。
#
# 【docker manifest.json】恰一镜像记录；Config 与有序非空 Layers 类型有效。
#   内容寻址引用按 sha256:<64hex>／blobs/sha256/<hex> 解析，验原字节 SHA；
#   OCI descriptor 另验合法 mediaType、非布尔非负整数 size＝实测长度。
#
# 【OCI 路径（有 index 或布局证据必走；坏 index 不回退 classic）】外
#   index manifests 恰一；先验目标 blob 实存/大小/摘要/声明类型，通过才有
#   候选 Id。目标可为直接 image manifest 或合法嵌套 index；按 mediaType 与
#   形状遍历全部引用边（防环：已验节点复用；深度/节点上限；每边声明仍逐
#   边核验）。恰一主镜像；BuildKit 证明描述符（annotations
#   vnd.docker.reference.type=attestation-manifest，或自带 subject 的
#   manifest 体）验证 manifest/config/payload 引用与字节，subject 绑定主镜
#   像摘要，payload 恰一 in-toto——伪证明/缺 payload/多主/未支持形状拒。
#   协议元数据 index.json/manifest.json/oci-layout 与目录头不算孤 blob，
#   其余外 blob 须授权图可达。
#
# 【cross-check】验出主镜像 config 与层摘要向量（含顺序）须等于 docker
#   manifest.json 同一组实物；rootfs/diff_ids 对应实际解压后层 tar 字节
#   （gzip 魔数判定解压；不是拿 diff_id 与压缩 blob 摘要直接比）。
#
# 【classic 路径（真无 OCI 证据）】期望 Id＝唯一 Config 原字节哈希；
#   Config/Layers 目标均唯一实存；内容寻址名实算相符（非内容寻址层名不
#   充当哈希，绑定全靠 diff_ids＝实际有序层）。index 存在但坏＝有定位
#   fail，不回退。
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

import gzip
import hashlib
import sys
from dataclasses import dataclass, field
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from wp1_closure_common import _load_json  # noqa: E402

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
    """外 tar 物理账本（适配层按头读取；重数/类型保留）。"""

    blobs: dict[str, bytes]
    member_kinds: dict[str, str]
    duplicates: tuple[str, ...]
    manifest_raw: bytes
    index_raw: bytes | None
    oci_layout: bool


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


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _blob_name(hexdigest: str) -> str:
    return f"blobs/sha256/{hexdigest}"


def _content_addressed(name: object) -> str | None:
    """blobs/sha256/<64hex> 形态 → hex；否则 None。"""
    if not isinstance(name, str) or not name.startswith("blobs/sha256/"):
        return None
    hexdigest = name.removeprefix("blobs/sha256/")
    if len(hexam := hexdigest) == 64 and all(char in "0123456789abcdef" for char in hexam):
        return hexdigest
    return None


def _uncompressed_layer(data: bytes) -> bytes:
    """层 blob 的实际层 tar 字节（gzip 魔数判定解压；其余按无压缩）。"""
    return gzip.decompress(data) if data[:2] == b"\x1f\x8b" else data


def _safe_json(raw: bytes | None) -> tuple[object, str]:
    """严格解析；返回（解析值, 失败原因）。"""
    if raw is None:
        return None, "字节不在场"
    try:
        return _load_json(raw), ""
    except ValueError as exc:
        return None, str(exc)[:160]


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
    if not hexdigest or _content_addressed(_blob_name(hexdigest)) is None:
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
    if _sha(raw) != hexdigest:
        hits.append(f"{edge} 目标原字节 SHA 与声明不符：声明={hexdigest} 实算={_sha(raw)}")
    return hits, target, raw


def _walk_oci(
    ledger: OuterLedger, hits: list[str],
) -> tuple[dict, str, tuple[str, ...], str]:
    """OCI 图遍历：返回（主镜像 config 解析, config blob 名, 层 blob 名向量, 外 index 目标名）。"""
    index, reason = _safe_json(ledger.index_raw)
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
            node, node_reason = _safe_json(raw)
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
                child_role = ((child.get("annotations") or {}).get("vnd.docker.reference.type") or "")
                queue.append((child_target, child_raw, child.get("mediaType"), child_role, depth + 1))
            continue
        if media not in _MEDIA_MANIFEST:
            hits.append(f"{name} mediaType 非镜像/索引声明：{media!r}（未支持形状）")
            return {}, "", (), ""
        node, node_reason = _safe_json(raw)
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
    return _verify_primary(ledger, hits, nodes, primaries[0], attestations, reachable, target)


def _verify_primary(
    ledger: OuterLedger, hits: list[str], nodes: dict[str, dict], primary: str,
    attestations: list[str], reachable: set[str], target: str,
) -> tuple[dict, str, tuple[str, ...], str]:
    """主镜像核验：config/层向量、证明绑定与 payload、孤 blob、diff_ids、docker 交叉。"""
    manifest = nodes[primary]
    reachable |= {primary}
    config_edge = f"主镜像 {primary} config"
    config_hits, config_name, config_raw = _descriptor_hits(manifest.get("config"), ledger, config_edge)
    hits.extend(config_hits)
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
        _verify_attestation(ledger, hits, nodes, attestation, primary, reachable)
    reachable |= {name for name, kind in ledger.member_kinds.items() if kind != "file"}
    orphans = sorted(set(ledger.blobs) - reachable)
    hits.extend(f"外 blob 不在授权图可达集（孤 blob）：{name}" for name in orphans)
    if config_name and layer_names and all(layer_names):
        config, parse_reason = _safe_json(ledger.blobs.get(config_name))
        if config is None or not isinstance(config, dict):
            hits.append(f"config {config_name} 不可解析或非对象（{parse_reason}）")
            return {}, "", (), ""
        _cross_check_docker(ledger, hits, config_name, tuple(layer_names))
        _verify_diff_ids(ledger, hits, config, tuple(layer_names))
        return config, config_name, tuple(layer_names), target
    return {}, "", (), ""


def _verify_attestation(
    ledger: OuterLedger, hits: list[str], nodes: dict[str, dict],
    attestation: str, primary: str, reachable: set[str],
) -> None:
    """BuildKit 证明核验：subject 绑定主镜像、config 与恰一 in-toto payload。"""
    node = nodes.get(attestation)
    if node is None:
        raw_reason = ""
        node, raw_reason = _safe_json(ledger.blobs.get(attestation))
        if node is None or not isinstance(node, dict):
            hits.append(f"证明 {attestation} 不可解析（{raw_reason}）")
            return
        nodes[attestation] = node
    subject = node.get("subject")
    primary_hex = _content_addressed(primary)
    if not isinstance(subject, dict) or subject.get("digest") != f"sha256:{primary_hex}":
        hits.append(
            f"证明 {attestation} subject 绑定主镜像不符（伪证明）：{subject!r} ≠ 主镜像 {primary_hex}"
        )
    config_edge = f"证明 {attestation} config"
    config_hits, config_name, _raw = _descriptor_hits(node.get("config"), ledger, config_edge)
    hits.extend(config_hits)
    if config_name:
        reachable.add(config_name)
    payloads = node.get("layers")
    if not isinstance(payloads, list) or not payloads:
        hits.append(f"证明 {attestation} 缺证明 payload（layers 须非空）")
        return
    for position, descriptor in enumerate(payloads):
        edge = f"证明 {attestation} payload[{position}]"
        edge_hits, payload_name, _raw = _descriptor_hits(descriptor, ledger, edge)
        hits.extend(edge_hits)
        if payload_name and descriptor.get("mediaType") not in _MEDIA_PAYLOAD:
            hits.append(f"{edge} 非 in-toto payload：{descriptor.get('mediaType')!r}")
        if payload_name:
            reachable.add(payload_name)


def _cross_check_docker(
    ledger: OuterLedger, hits: list[str], config_name: str, layer_names: tuple[str, ...],
) -> None:
    """验出主镜像与 docker manifest.json 同一组实物（错集合/换序/顶替即拒）。"""
    docker, reason = _safe_json(ledger.manifest_raw)
    if docker is None or not isinstance(docker, list) or len(docker) != 1:
        shown = len(docker) if isinstance(docker, list) else type(docker).__name__
        hits.append(f"manifest.json 须恰一 descriptor（{reason or shown}）")
        return
    record = docker[0] if isinstance(docker[0], dict) else {}
    if record.get("Config") != config_name:
        hits.append(
            "docker manifest.json Config 与验出主镜像 config 非同一实物："
            f"{record.get('Config')!r} ≠ {config_name!r}"
        )
    if record.get("Layers") != list(layer_names):
        hits.append(
            "docker manifest.json Layers 与验出层摘要向量不符（错集合/同集合换序/顶替）："
            f"{record.get('Layers')!r} ≠ {list(layer_names)!r}"
        )


def _verify_diff_ids(
    ledger: OuterLedger, hits: list[str], config: object, layer_names: tuple[str, ...],
) -> None:
    """rootfs/diff_ids ↔ 实际解压层 tar 字节（按序）。"""
    rootfs = config.get("rootfs") if isinstance(config, dict) else None
    if not isinstance(rootfs, dict) or rootfs.get("type") != "layers":
        hits.append(f"config rootfs 须 type=layers 对象：{rootfs!r}")
        return
    diff_ids = rootfs.get("diff_ids")
    if not isinstance(diff_ids, list) or len(diff_ids) != len(layer_names):
        shown = len(diff_ids) if isinstance(diff_ids, list) else type(diff_ids).__name__
        hits.append(f"diff_ids 数量须等于层向量 {len(layer_names)}：实际 {shown}")
        return
    for position, (name, declared) in enumerate(zip(layer_names, diff_ids, strict=True)):
        raw = ledger.blobs.get(name)
        if raw is None:
            continue  # 断边已由描述符/引用核验命中
        actual = _sha(_uncompressed_layer(raw))
        if declared != f"sha256:{actual}":
            hits.append(
                f"diff_ids[{position}] 与实际层 tar 字节不符（{name}）："
                f"声明={declared!r} 实算=sha256:{actual}"
            )


def _verify_classic(ledger: OuterLedger, hits: list[str]) -> tuple[dict, str, tuple[str, ...]]:
    """classic 路径：唯一 Config 原字节哈希＝期望 Id；绑定全靠 diff_ids。"""
    docker, reason = _safe_json(ledger.manifest_raw)
    if docker is None or not isinstance(docker, list) or len(docker) != 1:
        shown = len(docker) if isinstance(docker, list) else type(docker).__name__
        hits.append(f"manifest.json 须恰一 descriptor（{reason or shown}）")
        return {}, "", ()
    record = docker[0] if isinstance(docker[0], dict) else {}
    config_name = record.get("Config")
    layers = record.get("Layers")
    if not isinstance(config_name, str) or not config_name:
        hits.append(f"manifest.json Config 须为非空字符串：{config_name!r}")
        return {}, "", ()
    if not isinstance(layers, list) or not layers or not all(
        isinstance(name, str) and name for name in layers
    ):
        hits.append(f"manifest.json Layers 须有序非空字符串数组：{layers!r}")
        return {}, "", ()
    references = [config_name, *layers]
    for name in references:
        if name not in ledger.blobs:
            hits.append(f"引用目标不在场（断边）：{name}")
    if len(set(references)) != len(references):
        hits.append("引用目标重名（禁止覆盖）")
    config_raw = ledger.blobs.get(config_name)
    config, parse_reason = _safe_json(config_raw)
    if config is None or not isinstance(config, dict):
        hits.append(f"config {config_name} 不可解析或非对象（{parse_reason}）")
        return {}, "", ()
    for name in references:
        hexdigest = _content_addressed(name)
        if hexdigest is not None and name in ledger.blobs and _sha(ledger.blobs[name]) != hexdigest:
            hits.append(
                f"内容寻址名与原字节不符：{name} 声明={hexdigest} 实算={_sha(ledger.blobs[name])}"
            )
    _verify_diff_ids(ledger, hits, config, tuple(layers))
    return config, _sha(config_raw or b""), tuple(layers)


def verify_save_graph(ledger: OuterLedger) -> DescriptorProof:
    """外层物理账本 → 已证标识/配置/有序层，或带边定位的命中（B4）。"""
    hits = [f"外层重名（禁止覆盖）：{name}" for name in sorted(set(ledger.duplicates))]
    if ledger.oci_layout and ledger.index_raw is None:
        hits.append("有 oci-layout 却缺 index.json——不回退 classic")
        return DescriptorProof(hits=tuple(hits))
    if ledger.index_raw is None and not ledger.oci_layout:
        config, config_hex, layers = _verify_classic(ledger, hits)
        return DescriptorProof(
            expected_id=config_hex, config=config, config_hex=config_hex,
            layer_blob_names=layers,
            layer_hexes=tuple(_content_addressed(name) or "" for name in layers),
            hits=tuple(hits),
        )
    config, config_name, layer_names, target = _walk_oci(ledger, hits)
    if config and target and not hits:
        return DescriptorProof(
            expected_id=_sha(ledger.blobs[target]),
            config=config,
            config_hex=_content_addressed(config_name) or _sha(ledger.blobs.get(config_name, b"")),
            layer_blob_names=layer_names,
            layer_hexes=tuple(_content_addressed(name) or "" for name in layer_names),
        )
    return DescriptorProof(hits=tuple(hits))
