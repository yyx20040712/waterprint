"""municipal 三族版本域差异面：kind 映射、本族事件载荷、Detail DTO 与受理校验钩子。

输入:  打开的读 UnitOfWork 与组件束（FamilyProbe——受理校验钩子消费）、候选
       版本投影（PreparedVersion）或行投影五值（事件/DTO 构造消费）
输出:  VersionFamily（design/case/layout 三实例：kind/路径字段/事件类型/聚合
       类型/事件载荷构造/Detail DTO 构造/受理校验钩子/CAS 前准备/接口登记旗
       标）、FAMILIES 映射与 family_aggregate；publish 编排与 router 读面唯
       一差异消费面——仲裁 UoW/条件 SQL/竞争/no-op/回执路径全族同一（不另
       造判定）
"""

# ══════════════════════════════════════════════════════════════════
# 规格说明（WP2-B3 设计 §4.3/§5 表 #6/11/15——镜像测试 V 行三族）
# 【差异收口】三族只差：kind 与路径字段名（gate/授权链寻址）、事件类型与
#   聚合类型（§2 表聚合列）、事件载荷形状（design_revision_created 九字段/
#   case_version_created 九字段〔base_version_id〕/site_layout_revision_
#   created 九字段）、Detail DTO ref 形状（DesignRevisionRef 四字段/
#   CaseVersionRef 四字段/SiteLayoutRef 三字段——不扩 ref）、受理校验差异、
#   prepare 函数与接口登记旗标（仅设计族随版本冻结接口 canonical 结构）。
# 【受理校验】输入校验先于回执查找/If-Match（§4.2.3；零回执面）：设计族=
#   注册表 R7 全量判定；case 族=按项目＋请求冻结 signature 精确查
#   boundary_catalog（未知签名→422 validation_failed，不按名称/最新设计
#   猜；相同接口可供多设计复用不偷绑）→条件连接恢复接口定义（同签名必同
#   接口字节，不符＝拒绝面报目录不一致）→逐方向核完整键/metric/unit；
#   layout 族=来源设计 ref 四字段同项目条件连接（伪造 ref→422）→来源 CAS
#   实例清单→placement 实例归属。未知签名/不完整/伪造 ref 统一
#   InputRejection→422 validation_failed。
# 【事件载荷】首版 base ID=null；payload 只按 L0 三个版本创建模型构造
#   （EventWriter 校验信封）——项目/空壳/no-op/重放/拒绝零事件。
# ══════════════════════════════════════════════════════════════════

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any, Final, cast

from waterprint.contracts.canonical_json import parse_json_strict
from waterprint.contracts.design_schema import DesignRevision
from waterprint.contracts.event_envelope import EventAggregate, EventType
from waterprint.contracts.event_payloads_domain import (
    CaseVersionCreated,
    DesignRevisionCreated,
    SiteLayoutRevisionCreated,
)
from waterprint.contracts.schema_common import (
    CaseVersionRef,
    DesignRevisionRef,
    JsonValue,
    SiteLayoutRef,
)

from waterprint_server.services.municipal_blob import BlobStore
from waterprint_server.services.municipal_registry_port import MunicipalRegistryPort
from waterprint_server.services.municipal_revision_data import (
    InputRejection,
    PreparedVersion,
    _interface_digest,
    _validate_inputs,
    prepare_case_version,
    prepare_layout_version,
    prepare_version,
    verify_case_bindings,
    verify_layout_placements,
)
from waterprint_server.services.municipal_uow import UnitOfWork
from waterprint_server.services.municipal_versions import VersionRepository
from waterprint_server.services.openapi_models import (
    CaseVersionDetail,
    DesignRevisionDetail,
    SiteLayoutRevisionDetail,
)
from waterprint_server.services.openapi_models_requests import (
    CaseVersionCreateRequest,
    SiteLayoutRevisionCreateRequest,
)

__all__ = ["FAMILIES", "FamilyProbe", "VersionFamily"]


@dataclass(frozen=True)
class FamilyProbe:
    """受理校验组件束（读事务打开面；钩子只读——零写零回执）。"""

    tx: UnitOfWork
    versions: VersionRepository
    blobs: BlobStore
    port: MunicipalRegistryPort


@dataclass(frozen=True)
class VersionFamily:
    """三族版本域差异投影（publish 编排与 router 读面按族分派）。"""

    kind: str
    field: str
    event: EventType
    aggregate_type: str
    payload: Callable[..., Any]
    detail: Callable[..., Any]
    prepare: Callable[..., PreparedVersion]
    validate: Callable[..., None]
    register_interface: bool


def _design_payload(
    *, project_id: str, aggregate_id: str, prepared: PreparedVersion, actor_id: str,
    request_id: str,
) -> DesignRevisionCreated:
    """design_revision_created 载荷（§2.1 九字段；首版 base_revision_id=null）。"""
    return DesignRevisionCreated(
        project_id=project_id, process_design_id=aggregate_id,
        design_revision_id=prepared.version_id, revision=prepared.revision,
        base_revision_id=prepared.prior_id, process_hash=prepared.domain_hash,
        actor_id=actor_id, request_id=request_id,
    )


def _case_payload(
    *, project_id: str, aggregate_id: str, prepared: PreparedVersion, actor_id: str,
    request_id: str,
) -> CaseVersionCreated:
    """case_version_created 载荷（§2.1 九字段；版本序号字段名=revision）。"""
    assert prepared.boundary_signature is not None  # case 族冻结签名（受理校验已核）
    return CaseVersionCreated(
        project_id=project_id, case_id=aggregate_id,
        case_version_id=prepared.version_id, revision=prepared.revision,
        base_version_id=prepared.prior_id, case_hash=prepared.domain_hash,
        boundary_signature=prepared.boundary_signature, actor_id=actor_id,
        request_id=request_id,
    )


def _layout_payload(
    *, project_id: str, aggregate_id: str, prepared: PreparedVersion, actor_id: str,
    request_id: str,
) -> SiteLayoutRevisionCreated:
    """site_layout_revision_created 载荷（§2.1 九字段；含冻结几何指纹）。"""
    assert prepared.geometry_fingerprint is not None  # layout 族冻结入参（参与 layout_hash）
    return SiteLayoutRevisionCreated(
        project_id=project_id, site_layout_id=aggregate_id,
        layout_revision_id=prepared.version_id, revision=prepared.revision,
        base_revision_id=prepared.prior_id, layout_hash=prepared.domain_hash,
        geometry_fingerprint=prepared.geometry_fingerprint, actor_id=actor_id,
        request_id=request_id,
    )


def _design_detail(
    snapshot_seq: int, version_id: str, aggregate_id: str, revision: int, domain_hash: str,
) -> DesignRevisionDetail:
    """#6/#7 Detail（DesignRevisionRef 四字段——process_hash 防浮动读取）。"""
    return DesignRevisionDetail(
        snapshot_seq=snapshot_seq,
        design_revision=DesignRevisionRef(
            design_revision_id=version_id, design_id=aggregate_id, revision=revision,
            process_hash=domain_hash,
        ),
    )


def _case_detail(
    snapshot_seq: int, version_id: str, aggregate_id: str, revision: int, domain_hash: str,
) -> CaseVersionDetail:
    """#11/#12 Detail（CaseVersionRef 四字段——case_hash 防浮动读取）。"""
    return CaseVersionDetail(
        snapshot_seq=snapshot_seq,
        case_version=CaseVersionRef(
            case_version_id=version_id, case_id=aggregate_id, revision=revision,
            case_hash=domain_hash,
        ),
    )


def _layout_detail(
    snapshot_seq: int, version_id: str, aggregate_id: str, revision: int, domain_hash: str,
) -> SiteLayoutRevisionDetail:
    """#15/#16 Detail（SiteLayoutRef 三字段正典——X-25；不扩 ref 为四字段）。"""
    return SiteLayoutRevisionDetail(
        snapshot_seq=snapshot_seq,
        site_layout_revision=SiteLayoutRef(
            layout_id=aggregate_id, revision=revision, layout_hash=domain_hash,
        ),
    )


def _validate_design(
    probe: FamilyProbe, project_id: str, aggregate_id: str, payload: object
) -> None:
    """设计族受理校验：注册表 R7 全量判定（未知 registry/type/错端口在此拒）。"""
    _validate_inputs(probe.port, payload=payload, design_id=aggregate_id, project_id=project_id)


def _prepare_design(  # noqa: PLR0913  # 三族统一 prepare 签名（design 适配）
    port: MunicipalRegistryPort, *, payload: object, aggregate_id: str, project_id: str,
    prior_version_id: str | None, prior_revision: int | None, actor_id: str, occurred_at: str,
) -> PreparedVersion:
    """设计族候选准备（端口为注册校验唯一入口——R7 判定不在本件重写）。"""
    return prepare_version(
        port, payload=payload, design_id=aggregate_id, project_id=project_id,
        prior_version_id=prior_version_id, prior_revision=prior_revision,
        actor_id=actor_id, occurred_at=occurred_at,
    )


def _prepare_case(  # noqa: PLR0913  # 三族统一 prepare 签名（case 适配；零端口依赖）
    port: MunicipalRegistryPort, *, payload: object, aggregate_id: str, project_id: str,
    prior_version_id: str | None, prior_revision: int | None, actor_id: str, occurred_at: str,
) -> PreparedVersion:
    """case 族候选准备（数值自验单位/量纲——不消费注册 policy）。"""
    _ = port  # case 族无注册依赖（签名目录精确查在受理校验钩子）
    return prepare_case_version(
        payload=payload, case_id=aggregate_id, project_id=project_id,
        prior_version_id=prior_version_id, prior_revision=prior_revision,
        actor_id=actor_id, occurred_at=occurred_at,
    )


def _prepare_layout(  # noqa: PLR0913  # 三族统一 prepare 签名（layout 适配；零端口依赖）
    port: MunicipalRegistryPort, *, payload: object, aggregate_id: str, project_id: str,
    prior_version_id: str | None, prior_revision: int | None, actor_id: str, occurred_at: str,
) -> PreparedVersion:
    """layout 族候选准备（冻结几何指纹参与 layout_hash——零空间计算）。"""
    _ = port  # layout 族无注册依赖（来源四字段核在受理校验钩子）
    return prepare_layout_version(
        payload=payload, layout_id=aggregate_id, project_id=project_id,
        prior_version_id=prior_version_id, prior_revision=prior_revision,
        actor_id=actor_id, occurred_at=occurred_at,
    )


def _validate_case(
    probe: FamilyProbe, project_id: str, aggregate_id: str, payload: object
) -> None:
    """case 族受理校验：目录精确查→条件连接恢复定义→逐方向完整键/metric/unit。"""
    request = cast(CaseVersionCreateRequest, payload)
    signature = request.boundary_signature
    digest = probe.versions.boundary_interface_digest(
        probe.tx, project_id=project_id, signature=signature
    )
    if digest is None:
        raise InputRejection(
            "boundary_signature 在本项目边界目录中无确切记录（不按名称/最新设计猜）",
            "boundary_signature",
        )
    source = probe.versions.design_version_by_signature(
        probe.tx, project_id=project_id, signature=signature
    )
    if source is None:  # pragma: no cover  # 目录行必来自已提交设计版本（损坏面）
        raise InputRejection("边界签名无同项目已提交来源版本（目录/版本不一致）",
                             "boundary_signature")
    cas_bytes = probe.versions.committed_bytes(probe.tx, probe.blobs, source)
    boundaries = _design_of(probe.port, cas_bytes).boundaries
    if _interface_digest(boundaries) != digest:
        raise InputRejection("边界签名接口字节与目录登记不符（同签名必同接口）",
                             "boundary_signature")
    verify_case_bindings(
        boundaries=boundaries, influent=request.influent_bindings,
        effluent=request.effluent_bindings,
    )
    _ = aggregate_id  # 签名目录按项目作用域（case 复用不偷绑单一设计）


def _validate_layout(
    probe: FamilyProbe, project_id: str, aggregate_id: str, payload: object
) -> None:
    """layout 族受理校验：来源 ref 四字段同项目核→来源 CAS 实例→归属。"""
    request = cast(SiteLayoutRevisionCreateRequest, payload)
    ref = request.based_on_design_revision
    source = probe.versions.source_design_row(
        probe.tx, project_id=project_id, design_revision_id=ref.design_revision_id,
        design_id=ref.design_id, revision=ref.revision, process_hash=ref.process_hash,
    )
    if source is None:
        raise InputRejection(
            "based_on_design_revision 四字段与本项目已提交设计版本不符（伪造来源）",
            "based_on_design_revision",
        )
    cas_bytes = probe.versions.committed_bytes(probe.tx, probe.blobs, source)
    verify_layout_placements(
        instances=_design_of(probe.port, cas_bytes).instances,
        placements=request.placements,
    )
    _ = aggregate_id  # 来源核验按 ref 四字段定位（不以布局聚合体替代）


DESIGN_FAMILY: Final[VersionFamily] = VersionFamily(
    kind="ProcessDesign", field="design_id", event=EventType.DESIGN_REVISION_CREATED,
    aggregate_type="DesignRevision", payload=_design_payload, detail=_design_detail,
    prepare=_prepare_design, validate=_validate_design, register_interface=True,
)
CASE_FAMILY: Final[VersionFamily] = VersionFamily(
    kind="Case", field="case_id", event=EventType.CASE_VERSION_CREATED,
    aggregate_type="CaseVersion", payload=_case_payload, detail=_case_detail,
    prepare=_prepare_case, validate=_validate_case, register_interface=False,
)
LAYOUT_FAMILY: Final[VersionFamily] = VersionFamily(
    kind="SiteLayout", field="layout_id", event=EventType.SITE_LAYOUT_REVISION_CREATED,
    aggregate_type="SiteLayout", payload=_layout_payload, detail=_layout_detail,
    prepare=_prepare_layout, validate=_validate_layout, register_interface=False,
)

FAMILIES: Final[dict[str, VersionFamily]] = {
    family.kind: family for family in (DESIGN_FAMILY, CASE_FAMILY, LAYOUT_FAMILY)
}


def family_aggregate(family: VersionFamily, aggregate_id: str) -> EventAggregate:
    """本族聚合引用（type=§2 聚合名——事件信封校验面）。"""
    return EventAggregate(type=cast(Any, family.aggregate_type), id=aggregate_id)


def _design_of(port: MunicipalRegistryPort, cas_bytes: bytes) -> DesignRevision:
    """已提交设计版本 CAS 字节→终稿模型（授权面已核验完整性后调用）。

    经端口 construct_design 单源重建（list→tuple 归一取注册包私有单源——
    不在 server 重写规则）；只做 L0 严格构造，注册判定不在本入口。
    """
    return port.construct_design(cast(Mapping[str, JsonValue], parse_json_strict(cas_bytes)))
