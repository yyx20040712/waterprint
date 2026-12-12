"""municipal 版本数据准备：三族二阶段构造、工程前像摘要与编辑内容字节。

输入:  已装载的注册端口（MunicipalRegistryPort——设计族）、受理读的真实前版
       信息（prior_version_id/prior_revision——下一修订号由此连续）、严格校
       验后的 #6/#11/#15 请求模型、服务器侧身份（聚合 ID/project_id/actor_id/
       时刻）；case 族边界接口定义与绑定、layout 族来源设计实例清单（受理段
       核验面传入——纯函数不触 SQL/CAS）
输出:  InputRejection（受理段输入拒绝投影）；verify_case_bindings/
       verify_layout_placements（纯完整键/实例归属核验）；PreparedVersion
       （不可变候选版本投影：edit_bytes/edit_digest/domain_hash/
       boundary_signature/interface_digest/geometry_fingerprint/cas_bytes/
       blob_digest/token/created_at——终稿模型不外泄）；prepare_version/
       prepare_case_version/prepare_layout_version（纯准备——零 SQL、零 CAS
       触达；写面归 versions/publish）
"""

# ══════════════════════════════════════════════════════════════════
# 规格说明（WP2-B3 设计 §4.3——镜像测试 V 行三族发布）
# 【edit_bytes】已严格校验的创建请求完整可编辑内容的 L0 canonical JSON：
#   恰为各请求模型的客户端冻结字段（设计六字段；case 七字段含冻结
#   boundary_signature；layout 四字段含冻结 geometry_fingerprint 与来源
#   引用），排除服务端后赋 ID/序号/时间/自摘要字段；edit_digest＝
#   hash_evidence_bytes(edit_bytes)，复用/无变化判定只比它（不以
#   request_fingerprint 或工程摘要替代——键/基线参与指纹，label 等被工程
#   前像排除，两者都吞不掉用户保存）。
# 【二阶段构造】自摘要字段是前像排除项：阶段一以占位摘要构造受验内容投影
#   （设计族经 port.validate_design——R7 判定次序；case/layout 族按 L0
#   严格模型直接构造）；工程根摘要只按 L0 build_process_preimage /
#   build_case_preimage / build_layout_preimage /
#   build_boundary_signature_preimage → hash_semantic 计算；阶段二以真实
#   摘要重新构造并复核终稿（前像对自摘要字段重算必须全等——终稿复核，不
#   符即内部不变量破坏 fail closed）。中态（占位摘要）不用于 If-Match、
#   诊断或任何引用，不出本模块。
# 【候选身份】version_id＝服务器 UUIDv4；token＝DQUOTE+uuid4().hex+DQUOTE
#   （与 version_id 两次独立生成——设计 §4.3 ETag）；revision＝受理读前版
#   序号连续 +1（首版 1、prior NULL）；数值只采已解析 policy（经端口
#   resolved_policy 唯一入口）——本件不凭空填 WP3 pending 系数。
# 【冻结签名/来源】case 族 boundary_signature 为客户端冻结入参（原样保留，
#   目录精确查在受理校验钩子——不按名称/最新设计猜）；layout 族
#   based_on_design_revision 四字段与 geometry_fingerprint 为冻结入参——
#   geometry_fingerprint 参与 layout_hash（前像第三行），不从
#   GeometryProjection 计算/核实任何空间结果。设计族随版本冻结已验证接口
#   的 canonical 结构摘要 interface_digest（#11 目录登记/损坏隔离面）。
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
from waterprint.contracts.case_schema import BoundaryValueBinding, CaseVersion
from waterprint.contracts.derived_preimages import build_boundary_signature_preimage
from waterprint.contracts.design_schema import BoundaryDefinition, DesignRevision, UnitInstance
from waterprint.contracts.preimages_context import build_layout_preimage
from waterprint.contracts.preimages_design import build_case_preimage, build_process_preimage
from waterprint.contracts.schema_common import FrozenMapping, JsonValue
from waterprint.contracts.site_layout import Placement, SiteLayout

from waterprint_server.services.municipal_registry_port import MunicipalRegistryPort
from waterprint_server.services.openapi_models_requests import (
    CaseVersionCreateRequest,
    SiteLayoutRevisionCreateRequest,
)

__all__ = [
    "InputRejection",
    "PreparedVersion",
    "prepare_case_version",
    "prepare_layout_version",
    "prepare_version",
    "verify_case_bindings",
    "verify_layout_placements",
]

# 输入有效性占位身份（§4.2.3 受理段校验专用；canonical UUIDv4/Timestamp 文法
# ——与装载中态同理：只进判定、不外泄不引用）
_STAGING_ID = "00000000-0000-4000-8000-000000000000"
_STAGING_TIME = "2026-12-12T00:00:00.000000Z"

# 装载中态占位摘要（前像排除本字段——registry/municipal.py _STAGING_HASH 同款；
# 占位值不入任何摘要、不出本模块）
_STAGING_HASH = "0" * 64
_PROCESS_DOMAIN = HashDomain("process_hash")
_BOUNDARY_DOMAIN = HashDomain("boundary_signature")
_CASE_DOMAIN = HashDomain("case_hash")
_LAYOUT_DOMAIN = HashDomain("layout_hash")
_DOMAIN_SCHEMA_VERSION = "1.0.0"  # L0 领域模型登记值（municipal_projects 同款）


@dataclass(frozen=True)
class InputRejection(Exception):  # noqa: N818  # 422 域态非程序缺陷（CursorRejected 先例）
    """受理段输入拒绝投影（publish 翻译为 422 validation_failed；零回执面）。

    Exception 子类（受理校验钩子 raise——publish 单点 except 翻译）；frozen
    投影字段 message/field 只进信封（不携带请求载荷）。
    """

    message: str
    field: str


@dataclass(frozen=True)
class PreparedVersion:
    """候选版本投影（写面消费；终稿模型不外泄中态）。

    version_id/revision/prior_id/created_at 候选身份（提交前由条件守卫仲
    裁）；edit_bytes/edit_digest 无变化与复用判定面；domain_hash＝本族工程
    根摘要（design=process_hash、case=case_hash、layout=layout_hash）；
    boundary_signature（设计族自算/case 族冻结冻结入参/layout 族 None）与
    interface_digest（仅设计族——随版本冻结接口 canonical 摘要）、
    source_design_version_id/geometry_fingerprint（仅 layout 族冻结来源与
    几何指纹）为类型化列投影；cas_bytes/blob_digest/byte_length 物理 CAS
    面；token 强 ETag（UNIQUE，碰撞不得提交为另一版）。
    """

    version_id: str
    revision: int
    prior_id: str | None
    created_at: str
    edit_bytes: bytes
    edit_digest: str
    domain_hash: str
    boundary_signature: str | None
    interface_digest: str | None
    source_design_version_id: str | None
    geometry_fingerprint: str | None
    cas_bytes: bytes
    blob_digest: str
    byte_length: int
    token: str


def _editable_payload(payload: object) -> dict[str, JsonValue]:
    """请求模型→可编辑内容投影（客户端冻结字段原样；服务端字段不在此列）。"""
    dumped = payload.model_dump(mode="json")  # type: ignore[attr-defined]
    if not isinstance(dumped, dict):  # pragma: no cover  # 单根请求模型恒 dict
        raise ValueError("版本请求模型投影必须是对象")
    return cast(dict[str, JsonValue], dict(dumped))


def _staged_design_payload(  # noqa: PLR0913  # 占位身份补全（受理段与候选两用）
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
    后的候选终稿复核仍归 prepare_version。模块内私有面（publish 受理段消
    费）；零回执面（Schema 类拒绝）。
    """
    port.validate_design(_staged_design_payload(payload, design_id, project_id, revision=1,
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
    """设计族：从获验显式输入准备候选版本（受理读真实前版与下一修订号；纯函数）。

    阶段一占位构造经注册表全量校验（未知 registry/type、重复实例、错端口
    在此拒绝）；阶段二以真实工程摘要重建并复核终稿。返回值只含终稿投影。
    """
    _ = actor_id  # 归属由写面 versions 行承载（前像/CAS 不含 actor）
    editable = _editable_payload(payload)
    version_id = str(uuid.uuid4())
    revision = 1 if prior_revision is None else prior_revision + 1
    staged_payload = _staged_design_payload(payload, design_id, project_id, revision=revision,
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
    _verify_design_final(project_id, final, process_hash, boundary_signature)
    cas_bytes = canonicalize_json(final.model_dump(mode="json"))
    edit_bytes = canonicalize_json(editable)
    return _prepared(
        version_id=version_id, revision=revision, prior_id=prior_version_id,
        occurred_at=occurred_at, edit_bytes=edit_bytes, domain_hash=process_hash,
        boundary_signature=boundary_signature,
        interface_digest=_interface_digest(final.boundaries),
        cas_bytes=cas_bytes,
    )


def prepare_case_version(  # noqa: PLR0913  # §4.3 冻结签名（case 族七域参）
    *,
    payload: object,
    case_id: str,
    project_id: str,
    prior_version_id: str | None,
    prior_revision: int | None,
    actor_id: str,
    occurred_at: str,
) -> PreparedVersion:
    """case 族：冻结签名＋绑定/标准/约束/评价意图→case_hash 候选（纯函数）。

    boundary_signature 为客户端冻结入参（原样保留进终稿与 versions 列——
    目录精确查/完整键核验在受理校验钩子，不在本件）；阶段一以占位 case_hash
    构造 CaseVersion 受验投影，阶段二以真实 case_hash 复核终稿。
    """
    _ = actor_id  # 归属由写面 versions 行承载（前像/CAS 不含 actor）
    request = cast(CaseVersionCreateRequest, payload)
    editable = _editable_payload(payload)
    version_id = str(uuid.uuid4())
    revision = 1 if prior_revision is None else prior_revision + 1
    staged = CaseVersion(
        schema_version=_DOMAIN_SCHEMA_VERSION,
        case_version_id=version_id,
        case_id=case_id,
        project_id=project_id,
        revision=revision,
        created_at=occurred_at,
        case_hash=_STAGING_HASH,
        boundary_signature=request.boundary_signature,
        influent_bindings=request.influent_bindings,
        effluent_bindings=request.effluent_bindings,
        discharge_standard=request.discharge_standard,
        project_constraints=request.project_constraints,
        evaluation_metrics=request.evaluation_metrics,
        optimization_objectives=request.optimization_objectives,
    )
    case_hash = hash_semantic(_CASE_DOMAIN, build_case_preimage(staged)).value
    final = staged.model_copy(update={"case_hash": case_hash})
    if hash_semantic(_CASE_DOMAIN, build_case_preimage(final)).value != case_hash:
        raise RuntimeError("终稿复核不符：case_hash 重算漂移（二阶段构造破坏）")
    if final.project_id != project_id or final.case_id != case_id:
        raise RuntimeError("终稿复核不符：归属与受理目标不一致（二阶段构造破坏）")
    cas_bytes = canonicalize_json(final.model_dump(mode="json"))
    return _prepared(
        version_id=version_id, revision=revision, prior_id=prior_version_id,
        occurred_at=occurred_at, edit_bytes=canonicalize_json(editable),
        domain_hash=case_hash, boundary_signature=final.boundary_signature,
        interface_digest=None, cas_bytes=cas_bytes,
    )


def prepare_layout_version(  # noqa: PLR0913  # §4.3 冻结签名（layout 族八域参）
    *,
    payload: object,
    layout_id: str,
    project_id: str,
    prior_version_id: str | None,
    prior_revision: int | None,
    actor_id: str,
    occurred_at: str,
) -> PreparedVersion:
    """layout 族：来源设计 ref 四字段＋冻结几何指纹→layout_hash 候选（纯函数）。

    based_on_design_revision 四字段与 geometry_fingerprint 为冻结入参（原样
    保留进终稿与 versions 类型化列——同项目四字段核/实例归属核验在受理校验
    钩子）；geometry_fingerprint 参与 layout_hash（L0 前像第三行），不从
    GeometryProjection 计算/核实任何空间结果。阶段一占位 layout_hash、阶段
    二真实复核。
    """
    _ = actor_id  # 归属由写面 versions 行承载（前像/CAS 不含 actor）
    request = cast(SiteLayoutRevisionCreateRequest, payload)
    editable = _editable_payload(payload)
    version_id = str(uuid.uuid4())
    revision = 1 if prior_revision is None else prior_revision + 1
    staged = SiteLayout(
        schema_version=_DOMAIN_SCHEMA_VERSION,
        layout_id=layout_id,
        project_id=project_id,
        revision=revision,
        layout_hash=_STAGING_HASH,
        based_on_design_revision=request.based_on_design_revision,
        geometry_fingerprint=request.geometry_fingerprint,
        coordinate_basis=request.coordinate_basis,
        placements=request.placements,
        created_at=occurred_at,
    )
    layout_hash = hash_semantic(_LAYOUT_DOMAIN, build_layout_preimage(staged)).value
    final = staged.model_copy(update={"layout_hash": layout_hash})
    if hash_semantic(_LAYOUT_DOMAIN, build_layout_preimage(final)).value != layout_hash:
        raise RuntimeError("终稿复核不符：layout_hash 重算漂移（二阶段构造破坏）")
    if final.project_id != project_id or final.layout_id != layout_id:
        raise RuntimeError("终稿复核不符：归属与受理目标不一致（二阶段构造破坏）")
    cas_bytes = canonicalize_json(final.model_dump(mode="json"))
    return _prepared(
        version_id=version_id, revision=revision, prior_id=prior_version_id,
        occurred_at=occurred_at, edit_bytes=canonicalize_json(editable),
        domain_hash=layout_hash, boundary_signature=None,
        interface_digest=None, cas_bytes=cas_bytes,
        source_design_version_id=final.based_on_design_revision.design_revision_id,
        geometry_fingerprint=final.geometry_fingerprint,
    )


def verify_case_bindings(  # 逐方向核完整键/metric/unit（§4.3 #11）
    *, boundaries: tuple[BoundaryDefinition, ...],
    influent: tuple[BoundaryValueBinding, ...], effluent: tuple[BoundaryValueBinding, ...],
) -> None:
    """case 绑定完整键核验（纯函数；不符即 InputRejection——零回执面）。

    逐方向（influent/effluent）：每个已冻结接口定义恰有一个同 boundary_key
    绑定、绑定无目录外键；每个绑定 values 键集恰等该接口 required_metrics
    的 metric_key 集（完整键），且各值单位与指标单位一致（unit）。
    """
    for direction, bindings in (("influent", influent), ("effluent", effluent)):
        definitions = {b.boundary_key: b for b in boundaries if b.direction == direction}
        seen: set[str] = set()
        for index, binding in enumerate(bindings):
            key = binding.boundary_key
            field = f"{direction}_bindings/{index}"
            if key not in definitions:
                raise InputRejection(
                    f"绑定 {key!r} 不在该方向已冻结接口定义中（不按名称猜）", field
                )
            if key in seen:
                raise InputRejection(f"绑定 {key!r} 在该方向重复", field)
            seen.add(key)
            definition = definitions[key]
            expected = {metric.metric_key for metric in definition.required_metrics}
            if set(binding.values) != expected:
                raise InputRejection(
                    f"绑定 {key!r} 的 values 键集与接口完整键不符（缺或多余指标）",
                    f"{field}/values",
                )
            for metric in definition.required_metrics:
                if binding.values[metric.metric_key].unit != metric.unit:
                    raise InputRejection(
                        f"绑定 {key!r} 指标 {metric.metric_key!r} 单位与接口不符",
                        f"{field}/values/{metric.metric_key}/unit",
                    )
        missing = sorted(set(definitions) - seen)
        if missing:
            raise InputRejection(
                f"方向 {direction} 缺少接口定义的绑定：{'、'.join(missing)}",
                f"{direction}_bindings",
            )


def verify_layout_placements(
    *, instances: tuple[UnitInstance, ...], placements: FrozenMapping[str, Placement],
) -> None:
    """placement 实例归属核验（纯函数；不符即 InputRejection——零回执面）。

    placements 键（instance_id）必须全部属于来源设计版本的实例清单——布局
    定位不发明实例；键集与清单的差集逐键报（field=placements/<key>）。
    """
    known = {instance.instance_id for instance in instances}
    for key in placements:
        if key not in known:
            raise InputRejection(
                f"placement 实例 {key!r} 不在来源设计版本实例清单中（归属不符）",
                f"placements/{key}",
            )


# ── 内部（占位恒量与投影出口）────────────────────────────────────


def _prepared(  # noqa: PLR0913  # 候选投影出口（三族共用单一构造点）
    *, version_id: str, revision: int, prior_id: str | None, occurred_at: str,
    edit_bytes: bytes, domain_hash: str, boundary_signature: str | None,
    interface_digest: str | None, cas_bytes: bytes, source_design_version_id: str | None = None,
    geometry_fingerprint: str | None = None,
) -> PreparedVersion:
    """终稿投影封装（edit_digest/blob_digest/token 在此唯一签发/计算）。"""
    return PreparedVersion(
        version_id=version_id,
        revision=revision,
        prior_id=prior_id,
        created_at=occurred_at,
        edit_bytes=edit_bytes,
        edit_digest=hash_evidence_bytes(edit_bytes),
        domain_hash=domain_hash,
        boundary_signature=boundary_signature,
        interface_digest=interface_digest,
        source_design_version_id=source_design_version_id,
        geometry_fingerprint=geometry_fingerprint,
        cas_bytes=cas_bytes,
        blob_digest=hash_evidence_bytes(cas_bytes),
        byte_length=len(cas_bytes),
        token=f'"{uuid.uuid4().hex}"',
    )


def _interface_digest(boundaries: tuple[BoundaryDefinition, ...]) -> str:
    """边界接口 canonical 结构摘要（同签名必同接口——boundary_signature 前像同源）。"""
    return hash_evidence_bytes(
        canonicalize_json([boundary.model_dump(mode="json") for boundary in boundaries])
    )


def _verify_design_final(
    project_id: str, final: DesignRevision, process_hash: str, boundary_signature: str
) -> None:
    """设计族终稿复核（阶段二）：归属/自摘要与重算前像必须全等（不符即内部不变量破坏）。"""
    if final.project_id != project_id:
        raise RuntimeError("终稿复核不符：project_id 与受理目标不一致（二阶段构造破坏）")
    if hash_semantic(_PROCESS_DOMAIN, build_process_preimage(final)).value != process_hash:
        raise RuntimeError("终稿复核不符：process_hash 重算漂移（二阶段构造破坏）")
    if (
        hash_semantic(_BOUNDARY_DOMAIN, build_boundary_signature_preimage(final.boundaries)).value
        != boundary_signature
    ):
        raise RuntimeError("终稿复核不符：boundary_signature 重算漂移（二阶段构造破坏）")
