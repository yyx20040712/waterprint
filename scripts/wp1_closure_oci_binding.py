"""closure image 子命令判定规则核：内容寻址实物绑定与字节/严格解析助手（B4）。

输入:  OuterLedger（外 tar 物理账本，自 wp1_closure_oci_graph 传入——本件
       不做 tar I/O、无 Docker 调用）
输出:  classic 分支期望标识/配置/有序层、diff_ids 绑定与 docker manifest
       交叉命中（追加到调用方 hits）；字节助手供引用图遍历同源取数
"""

# ══════════════════════════════════════════════════════════════════
# 规格（WP1-b1 S5 收尾波创建，2026-12-05；设计 §3.4；自
#   wp1_closure_oci_graph 按职责拆出——行数预算只以拆分满足，先登记后建：
#   引用图遍历/角色/基数/协议成员门留 oci_graph，实物绑定与字节助手落本
#   件；依赖方向 oci_graph → 本件 → common 单向无环）。领域核，纯标准库
#   （hashlib/gzip）。
#
# 【字节助手】sha_hex＝原字节 SHA-256 十六进制（全链单一实算点）；
#   content_addressed＝blobs/sha256/<64小写hex> 形态识别（否则 None）；
#   safe_json＝严格解析（重复键/非有限值拒，基座 _load_json），返回
#   （解析值, 失败原因）；层 tar 字节按 gzip 魔数判定解压（私有）。
#
# 【diff_ids 绑定】config rootfs 须 type=layers；diff_ids 数量恰等层向量；
#   按序对应实际解压层 tar 字节实算（不是拿 diff_id 与压缩 blob 摘直接
#   比）；gzip 解码失败族（OSError 含 BadGzipFile／EOFError／zlib.error——
#   第四波 F5：只转预期类型，不捕获所有异常）＝有定位命中（含 diff_ids[i]、
#   原层名与稳定词 gzip；不因 descriptor 已有命中而跳过——截断样本同时有
#   摘要不符与 F5 专属定位，仅报摘要错不满足 F5）；断边 blob 跳过（断边已
#   由引用核命中）。classic/OCI 共享本核；无压缩合法路径不变。
#
# 【docker manifest.json 交叉】恰一 descriptor；Config 与有序 Layers 须等
#   于验出主镜像同一组实物（错集合/同集合换序/顶替即拒）。
#
# 【classic 路径（真无 OCI 证据；是否可走由 oci_graph 协议成员门裁决）】
#   manifest.json 恰一 descriptor、Config 非空字符串、Layers 有序非空字符
#   串；Config/Layers 目标唯一实存、内容寻址名实算相符（非内容寻址层名不
#   充当哈希，绑定全靠 diff_ids＝实际有序层）；期望 Id＝唯一 Config 原字
#   节哈希。
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

import gzip
import hashlib
import sys
import zlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from wp1_closure_common import _load_json, _reason  # noqa: E402

__all__ = [
    "sha_hex",
    "content_addressed",
    "safe_json",
    "verify_classic",
    "verify_diff_ids",
    "cross_check_docker",
]


def sha_hex(data: bytes) -> str:
    """原字节 SHA-256 十六进制（全链单一实算点）。"""
    return hashlib.sha256(data).hexdigest()


def content_addressed(name: object) -> str | None:
    """blobs/sha256/<64hex> 形态 → hex；否则 None。"""
    if not isinstance(name, str) or not name.startswith("blobs/sha256/"):
        return None
    hexdigest = name.removeprefix("blobs/sha256/")
    if len(hexam := hexdigest) == 64 and all(char in "0123456789abcdef" for char in hexam):
        return hexdigest
    return None


def safe_json(raw: bytes | None) -> tuple[object, str]:
    """严格解析；返回（解析值, 失败原因）。"""
    if raw is None:
        return None, "字节不在场"
    try:
        return _load_json(raw), ""
    except ValueError as exc:
        return None, str(exc)[:160]


def _uncompressed_layer(data: bytes) -> bytes:
    """层 blob 的实际层 tar 字节（gzip 魔数判定解压；其余按无压缩）。"""
    return gzip.decompress(data) if data[:2] == b"\x1f\x8b" else data


def verify_diff_ids(
    ledger, hits: list[str], config: object, layer_names: tuple[str, ...],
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
        try:
            actual = sha_hex(_uncompressed_layer(raw))
        except (OSError, EOFError, zlib.error) as exc:
            # F5 gzip 解码失败族＝有定位命中（含 diff_ids[i]、原层名、稳定词
            # gzip；不崩溃、不冒充空层，也不吞其他已获得的独立原因）
            hits.append(
                f"diff_ids[{position}] 层 tar 字节不可解压（gzip 解码失败，{name}）：{_reason(exc)}"
            )
            continue
        if declared != f"sha256:{actual}":
            hits.append(
                f"diff_ids[{position}] 与实际层 tar 字节不符（{name}）："
                f"声明={declared!r} 实算=sha256:{actual}"
            )


def cross_check_docker(
    ledger, hits: list[str], config_name: str, layer_names: tuple[str, ...],
) -> None:
    """验出主镜像与 docker manifest.json 同一组实物（错集合/换序/顶替即拒）。"""
    docker, reason = safe_json(ledger.manifest_raw)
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


def verify_classic(ledger, hits: list[str]) -> tuple[dict, str, tuple[str, ...]]:
    """classic 路径：唯一 Config 原字节哈希＝期望 Id；绑定全靠 diff_ids。"""
    docker, reason = safe_json(ledger.manifest_raw)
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
    config, parse_reason = safe_json(config_raw)
    if config is None or not isinstance(config, dict):
        hits.append(f"config {config_name} 不可解析或非对象（{parse_reason}）")
        return {}, "", ()
    for name in references:
        hexdigest = content_addressed(name)
        if hexdigest is not None and name in ledger.blobs \
                and sha_hex(ledger.blobs[name]) != hexdigest:
            hits.append(
                f"内容寻址名与原字节不符：{name} 声明={hexdigest} 实算={sha_hex(ledger.blobs[name])}"
            )
    verify_diff_ids(ledger, hits, config, tuple(layers))
    return config, sha_hex(config_raw or b""), tuple(layers)
