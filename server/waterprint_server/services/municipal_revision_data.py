"""municipal 版本数据准备：二阶段构造、工程前像摘要与编辑内容字节（W3 设计族）。

输入:  已装载的注册端口（MunicipalRegistryPort）、受理读的真实前版信息
       （prior_version_id/prior_revision——下一修订号由此连续）、严格校验后
       的 #6 请求模型、服务器侧身份（design_id/project_id/actor_id/时刻）
输出:  PreparedVersion（不可变候选版本投影：edit_bytes/edit_digest/domain_hash/
       boundary_signature/cas_bytes/blob_digest/token/终稿模型）；
       prepare_version（纯准备——零 SQL、零 CAS 触达；写面归 versions/publish）
"""

# ══════════════════════════════════════════════════════════════════
# 规格说明（WP2-B3 设计 §4.3——镜像测试 V::publish_design_revision）
# 【edit_bytes】已严格校验的创建请求完整可编辑内容的 L0 canonical JSON：
#   恰为请求六字段（registry_version/instances/edges/boundaries/
#   process_assumptions/method_selections——客户端冻结的来源引用与标签原样
#   保留），排除服务端后赋 ID/序号/时间/自摘要字段；edit_digest＝
#   hash_evidence_bytes(edit_bytes)，复用/无变化判定只比它（不以
#   request_fingerprint 或工程摘要替代——键/基线参与指纹，label 等被工程
#   前像排除，两者都吞不掉用户保存）。
# 【二阶段构造】自摘要字段是前像排除项：阶段一以注册表占位摘要构造受验内容
#   投影（port.validate_design——R7 判定次序：重复实例→模型形状→注册类型/
#   端口）；工程根摘要只按 L0 build_process_preimage /
#   build_boundary_signature_preimage → hash_semantic 计算；阶段二以真实
#   摘要重新严格构造并复核终稿（两前像对自摘要字段重算必须全等——终稿
#   复核，不符即内部不变量破坏 fail closed）。中态（占位摘要）不用于
#   If-Match、诊断或任何引用，不出本模块。
# 【候选身份】version_id＝服务器 UUIDv4；token＝DQUOTE+uuid4().hex+DQUOTE
#   （与 version_id 两次独立生成——设计 §4.3 ETag）；revision＝受理读前版
#   序号连续 +1（首版 1、prior NULL）；数值只采已解析 policy（经端口
#   resolved_policy 唯一入口）——本件不凭空填 WP3 pending 系数。
# 【CAS 地址】整条不可变模型 model_dump(mode="json")→canonicalize_json→
#   hash_evidence_bytes 才是物理 CAS 地址（cas_bytes 即发布字节）。
# ══════════════════════════════════════════════════════════════════

import uuid
from dataclasses import dataclass
from typing import cast

from waterprint.contracts.canonical_json import (
    HashDomain,
    canonicalize_json,
    hash_evidence_bytes,
    hash_semantic,
)
from waterprint.contracts.derived_preimages import build_boundary_signature_preimage
from waterprint.contracts.design_schema import DesignRevision
from waterprint.contracts.preimages_design import build_process_preimage
from waterprint.contracts.schema_common import JsonValue

from waterprint_server.services.municipal_registry_port import MunicipalRegistryPort

__all__ = ["PreparedVersion", "prepare_version"]

# 输入有效性占位身份（§4.2.3 受理段校验专用；canonical UUIDv4/Timestamp 文法
# ——与装载中态同理：只进判定、不外泄不引用）
_STAGING_ID = "00000000-0000-4000-8000-000000000000"
_STAGING_TIME = "2026-12-12T00:00:00.000000Z"

# 装载中态占位摘要（前像排除本字段——registry/municipal.py _STAGING_HASH 同款；
# 占位值不入任何摘要、不出本模块）
_STAGING_HASH = "0" * 64
_PROCESS_DOMAIN = HashDomain("process_hash")
_BOUNDARY_DOMAIN = HashDomain("boundary_signature")
_DOMAIN_SCHEMA_VERSION = "1.0.0"  # L0 领域模型登记值（municipal_projects 同款）


@dataclass(frozen=True)
class PreparedVersion:
    """候选版本投影（写面消费；终稿模型不外泄中态）。

    version_id/revision/prior_id 候选身份（提交前由条件守卫仲裁）；
    edit_bytes/edit_digest 无变化与复用判定面；domain_hash＝process_hash、
    boundary_signature 工程根摘要；cas_bytes/blob_digest/byte_length 物理
    CAS 面；token 强 ETag（UNIQUE，碰撞不得提交为另一版）。
    """

    version_id: str
    revision: int
    prior_id: str | None
    edit_bytes: bytes
    edit_digest: str
    domain_hash: str
    boundary_signature: str
    cas_bytes: bytes
    blob_digest: str
    byte_length: int
    token: str
    model: DesignRevision


def _editable_payload(payload: object) -> dict[str, JsonValue]:
    """请求模型→可编辑内容投影（六字段原样；服务端字段不在此列）。"""
    dumped = payload.model_dump(mode="json")  # type: ignore[attr-defined]
    if not isinstance(dumped, dict):  # pragma: no cover  # 单根请求模型恒 dict
        raise ValueError("版本请求模型投影必须是对象")
    return cast(dict[str, JsonValue], dict(dumped))


def _staged_payload(  # noqa: PLR0913  # 占位身份补全（受理段与候选两用）
    payload: object, design_id: str, project_id: str, *, revision: int,
    occurred_at: str, version_id: str = _STAGING_ID,
) -> dict[str, JsonValue]:
    """占位身份补全（装载中态同理：自摘要字段占位、终稿重建前不外泄）。"""
    return {
        **_editable_payload(payload),
        "schema_version": _DOMAIN_SCHEMA_VERSION,
        "design_revision_id": version_id,
        "design_id": design_id,
        "project_id": project_id,
        "revision": revision,
        "created_at": occurred_at,
        "process_hash": _STAGING_HASH,
        "boundary_signature": _STAGING_HASH,
    }


def _validate_inputs(
    port: MunicipalRegistryPort, *, payload: object, design_id: str, project_id: str
) -> None:
    """受理段输入有效性（§4.2.3：输入校验先于回执查找/If-Match 判定）。

    注册版本绑定与 R7 全量判定（未知 registry/type、重复实例、错端口在此
    拒绝）；占位身份只进本判定（与装载中态同理，不外泄不引用）；输入有效
    后的候选终稿复核仍归 prepare_version。模块内私有面（publish 受理段消费）；
    零回执面（Schema 类拒绝）。
    """
    port.validate_design(_staged_payload(payload, design_id, project_id, revision=1,
                                         occurred_at=_STAGING_TIME))


def prepare_version(  # noqa: PLR0913  # §4.3 冻结签名（端口＋受理读前版＋四域参）
    port: MunicipalRegistryPort,
    *,
    payload: object,
    design_id: str,
    project_id: str,
    prior_version_id: str | None,
    prior_revision: int | None,
    actor_id: str,
    occurred_at: str,
) -> PreparedVersion:
    """从获验显式输入准备候选版本（受理读真实前版与下一修订号；纯函数）。

    阶段一占位构造经注册表全量校验（未知 registry/type、重复实例、错端口
    在此拒绝）；阶段二以真实工程摘要重建并复核终稿。返回值只含终稿。
    """
    editable = _editable_payload(payload)
    version_id = str(uuid.uuid4())
    revision = 1 if prior_revision is None else prior_revision + 1
    staged_payload = _staged_payload(payload, design_id, project_id, revision=revision,
                                     occurred_at=occurred_at, version_id=version_id)
    staged = port.validate_design(staged_payload)
    process_hash = hash_semantic(_PROCESS_DOMAIN, build_process_preimage(staged)).value
    boundary_signature = hash_semantic(
        _BOUNDARY_DOMAIN, build_boundary_signature_preimage(staged.boundaries)
    ).value
    final_payload: dict[str, JsonValue] = {
        **staged_payload,
        "process_hash": process_hash,
        "boundary_signature": boundary_signature,
    }
    final = port.construct_design(final_payload)
    _verify_final(project_id, final, process_hash, boundary_signature)
    cas_bytes = canonicalize_json(final.model_dump(mode="json"))
    edit_bytes = canonicalize_json(editable)
    return PreparedVersion(
        version_id=version_id,
        revision=revision,
        prior_id=prior_version_id,
        edit_bytes=edit_bytes,
        edit_digest=hash_evidence_bytes(edit_bytes),
        domain_hash=process_hash,
        boundary_signature=boundary_signature,
        cas_bytes=cas_bytes,
        blob_digest=hash_evidence_bytes(cas_bytes),
        byte_length=len(cas_bytes),
        token=f'"{uuid.uuid4().hex}"',
        model=final,
    )


def _verify_final(
    project_id: str, final: DesignRevision, process_hash: str, boundary_signature: str
) -> None:
    """终稿复核（阶段二）：归属/自摘要与重算前像必须全等（不符即内部不变量破坏）。"""
    if final.project_id != project_id:
        raise RuntimeError("终稿复核不符：project_id 与受理目标不一致（二阶段构造破坏）")
    if hash_semantic(_PROCESS_DOMAIN, build_process_preimage(final)).value != process_hash:
        raise RuntimeError("终稿复核不符：process_hash 重算漂移（二阶段构造破坏）")
    if (
        hash_semantic(_BOUNDARY_DOMAIN, build_boundary_signature_preimage(final.boundaries)).value
        != boundary_signature
    ):
        raise RuntimeError("终稿复核不符：boundary_signature 重算漂移（二阶段构造破坏）")
