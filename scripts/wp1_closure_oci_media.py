"""closure image 子命令判定规则核：OCI descriptor 单边核验与媒体角色常量（B4/F4）。

输入:  OCI descriptor 对象＋外层物理账本（blob 字节表 duck 类型——本件不遍
       历图、不做 tar I/O、无 Docker 调用）
输出:  DescriptorCheck＝单边核验结果（命中/目标 blob 名/原字节/已验媒体字符
       串/支持集判定）——图核 wp1_closure_oci_graph 只消费已验媒体做角色判
       断；媒体角色常量供图核同源取数
"""

# ══════════════════════════════════════════════════════════════════
# 规格（WP1-b1 S5 第四波创建，2026-12-05；design §4.2 F4；自
#   wp1_closure_oci_graph 按职责拆出——行数预算只以拆分满足，先登记后建：
#   descriptor 单边核验与媒体角色常量落本件，图遍历/角色/基数/证明绑定/
#   协议成员门留图核；依赖方向 oci_graph → 本件 → oci_binding → common
#   单向无环）。领域核，纯标准库（dataclasses）。
#
# 【F4 媒体类型先验】mediaType 先验为字符串才可作角色输入：非字符串报所
#   在边/字段/JSON 类型，不进任何集合运算或队列（DescriptorCheck.media
#   ＝None）；digest/size/目标字节等独立检查不受媒体字段影响仍做——媒体
#   非法的边不作有效关系，也不回退 classic。下游（外 index 入队、嵌套子
#   边、主/证明 config、主 layers、证明 payload）只消费已验值，禁止再从
#   原始 JSON 取值做集合运算。
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

from dataclasses import dataclass
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from wp1_closure_oci_binding import content_addressed, sha_hex  # noqa: E402

__all__ = [
    "ATTESTATION_ROLE",
    "DescriptorCheck",
    "MEDIA_CONFIG",
    "MEDIA_INDEX",
    "MEDIA_LAYER",
    "MEDIA_MANIFEST",
    "MEDIA_PAYLOAD",
    "SUPPORTED_MEDIA",
    "descriptor_hits",
]

MEDIA_INDEX = frozenset({
    "application/vnd.oci.image.index.v1+json",
    "application/vnd.docker.distribution.manifest.list.v2+json",
})
MEDIA_MANIFEST = frozenset({
    "application/vnd.oci.image.manifest.v1+json",
    "application/vnd.docker.distribution.manifest.v2+json",
})
MEDIA_CONFIG = frozenset({
    "application/vnd.oci.image.config.v1+json",
    "application/vnd.docker.container.image.v1+json",
    "application/vnd.oci.empty.v1+json",  # OCI 1.1 artifact/证明 manifest 的空 config
})
MEDIA_LAYER = frozenset({
    "application/vnd.oci.image.layer.v1.tar",
    "application/vnd.oci.image.layer.v1.tar+gzip",
    "application/vnd.docker.image.rootfs.diff.tar.gzip",
})
MEDIA_PAYLOAD = frozenset({"application/vnd.in-toto+json"})
SUPPORTED_MEDIA = MEDIA_INDEX | MEDIA_MANIFEST | MEDIA_CONFIG | MEDIA_LAYER | MEDIA_PAYLOAD
ATTESTATION_ROLE = "attestation-manifest"


@dataclass(frozen=True)
class DescriptorCheck:
    """OCI descriptor 单边核验结果（F4 媒体类型先验；语义见规格头）。

    media＝已验证的媒体字符串（非字符串/缺席＝None——下游角色判断只消费
    本值，禁止再从原始 JSON 取值做集合运算）；media_supported＝已验字符串
    且属支持集。digest/size/目标字节等独立检查不受媒体字段影响（安全可做
    的独立检查仍做；媒体非法的边不作有效关系，也不回退 classic）。
    """

    hits: tuple[str, ...]
    target: str
    raw: bytes
    media: str | None
    media_supported: bool

    def role_supported(self, roles: frozenset[str]) -> bool:
        """该边可否作 roles 角色的合法输入（已验字符串且属角色集）。"""
        return self.media is not None and self.media in roles


def _blob_name(hexdigest: str) -> str:
    return f"blobs/sha256/{hexdigest}"


def descriptor_hits(descriptor: object, ledger, edge: str) -> DescriptorCheck:
    """OCI descriptor 声明核验：mediaType 字符串先验/digest/size/目标实存与字节。

    ledger＝外层物理账本（wp1_closure_oci_graph.OuterLedger 形态；鸭子类型
    注入——本件不反向 import 图核，避免环）。
    """
    if not isinstance(descriptor, dict):
        return DescriptorCheck(
            (f"{edge} descriptor 须为对象：{type(descriptor).__name__}",), "", b"", None, False)
    media = descriptor.get("mediaType")
    digest = descriptor.get("digest")
    size = descriptor.get("size")
    hits: list[str] = []
    media_verified: str | None = None
    media_supported = False
    if isinstance(media, str):
        media_verified = media
        if media in SUPPORTED_MEDIA:
            media_supported = True
        else:
            hits.append(f"{edge} 未支持 mediaType：{media!r}")
    else:  # F4：非字符串不可作角色输入——报所在边、字段与 JSON 类型
        hits.append(f"{edge} mediaType 须为字符串（不可作角色输入）：实测 {type(media).__name__}")
    hexdigest = (
        digest.removeprefix("sha256:")
        if isinstance(digest, str) and digest.startswith("sha256:") else ""
    )
    if not hexdigest or content_addressed(_blob_name(hexdigest)) is None:
        hits.append(f"{edge} digest 须 sha256:<64小写hex>：{digest!r}")
        return DescriptorCheck(tuple(hits), "", b"", media_verified, media_supported)
    if isinstance(size, bool) or not isinstance(size, int) or size < 0:
        hits.append(f"{edge} size 须非布尔非负整数：{size!r}")
    target = _blob_name(hexdigest)
    raw = ledger.blobs.get(target)
    if raw is None:
        hits.append(f"{edge} 目标 blob 不在场（断边）：{target}")
        return DescriptorCheck(tuple(hits), target, b"", media_verified, media_supported)
    if len(raw) != size:
        hits.append(f"{edge} size 与实测不符：声明={size} 实测={len(raw)}（{target}）")
    if sha_hex(raw) != hexdigest:
        hits.append(f"{edge} 目标原字节 SHA 与声明不符：声明={hexdigest} 实算={sha_hex(raw)}")
    return DescriptorCheck(tuple(hits), target, raw, media_verified, media_supported)
