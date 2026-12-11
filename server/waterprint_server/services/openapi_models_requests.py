"""OpenAPI 呈现层命令请求体：五主对象的创建与发布、AI 会话/轮次/审批决定、
选项登记与设置只写（WP1-b1 S4b；WP2-b2 扩展——ADR-041）。

输入:  api-contract §4.2（请求 Schema 工作名列）；L0 领域模型的字段定义
       （design_schema／case_schema／site_layout／ai_schema／run_options）；
       ai-contracts §4（批准/拒绝）；WP2-b2 设计 §1（判别联合请求根）
输出:  14 个请求体模型与联合、判别联合的 schema 组装面（#17 直接用 L0
       RunCreateRequest，不在本件）
"""

# ══════════════════════════════════════════════════════════════════
# 规格说明（WP1-b1 S4b，2026-11-24；api-contract §4.2；AC-5；
# 主控裁定 C-14 Q1/Q2；WP2-b2 §1 扩展 2026-12-10——ADR-041）
#
# 【公开接口】14 名（TOML 登记；check_structure 双向校验）
#   创建：ProjectCreateRequest{label_zh}、ProcessDesignCreateRequest{label_zh}、
#     CaseCreateRequest{label_zh}、SiteLayoutCreateRequest{}（空对象）、
#     AiSessionCreateRequest{project_id}。
#   发布：DesignRevisionCreateRequest{registry_version, instances, edges,
#     boundaries, process_assumptions, method_selections}；
#     CaseVersionCreateRequest{boundary_signature, influent_bindings,
#     effluent_bindings, discharge_standard, project_constraints,
#     evaluation_metrics, optimization_objectives}；
#     SiteLayoutRevisionCreateRequest{based_on_design_revision,
#     geometry_fingerprint, coordinate_basis, placements}。
#   AI：AiTurnCreateRequest{user_text, consent_receipt_id,
#     turn_confirmation_receipt_id, context_snapshot}；
#     ApprovalDecisionRequest{decision, reason}。
#   选项登记（WP2-b2 §1）：RegisterRunOptionsRequest＝L0 四 kind 分支的
#     判别联合本身（kind 判别；不包 options 包装对象）。
#   设置只写（WP2-b2 §1）：SetSettingsKey{action, api_key}、
#     ClearSettingsKey{action}、SettingsWriteRequest＝两分支 action 判别联合。
#
# 【行为规格】
#   R1 基座＝L0 StrictFrozenModel（extra=forbid＋strict＋frozen）；全部字段必填
#      ——可空不等于可省略（L0 口径），判别字段禁 default。
#   R2 请求体只携客户端可得字段：ID、时间、哈希、版本号与清单由服务端赋值，
#      不进请求体（C-14 Q2）。
#   R3 复用字段：类型与约束取自 L0 同名字段定义，不重声明——L0 公开别名
#      （Id／HashHex／RegistryVersion）直接引用，其余以公开类型静态拼写＋L0
#      FieldInfo 作元数据；空对象请求体即 L0 无聚合属性的表达。
#   R4 Run 创建（#17）直接声明 L0 RunCreateRequest（C-14 Q1＝方案 A）：本件
#      不新造 Run 请求模型；#37 选项登记（WP2-b2）复用 L0 RunKindOptions 的
#      四分支模型组判别联合——不重写 L0 联合、不新增 options schema。
#   R5 设置只写（WP2-b2 §1）：严格 action 联合，两具名分支额外字段拒绝；
#      api_key 必填 writeOnly+format password（minLength 1／maxLength 4096，
#      拒空白与控制字符、不悄悄修剪）；clear 分支不得携 api_key；写回执为
#      RuntimeSettingsDetail 脱敏投影，从不回显请求。
#   R6 判别联合 schema 组装面（WP2-b2）：request_unions（清单序去重的联合根）
#      与 request_union_schema（oneOf＋discriminator，mapping 键取成员判别字段
#      单值 Literal）由 openapi_schema 消费——本件拥有联合定义，组装逻辑同址，
#      避免 openapi_schema 破行数预算新拆件（同目录拆件先例的职责归属变体）。
#   R7 本模块不是路由面：不挂路由、不 import fastapi。
#
# 【测试要求】core/tests/server_contracts/test_openapi_models_requests.py 与
#   test_wp2_b2_contract.py（server uv 显式执行）。
# 【参照】api-contract §4.2；domain-schemas §3～§5；ai-contracts §4；C-14；
#   ADR-041（WP2-b2 设计 §1）
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

from collections.abc import Sequence
from typing import Annotated, Any, Final, Literal, get_args, get_type_hints

from pydantic import Field, StringConstraints
from waterprint.contracts.ai_schema import AiObjectRef, AiSession, AiTurn
from waterprint.contracts.canonical_json import MAX_OBJECT_KEYS
from waterprint.contracts.case_schema import (
    BoundaryValueBinding,
    Case,
    CaseVersion,
    DischargeStandardBinding,
    EvaluationMetric,
    OptimizationObjective,
    ProjectConstraint,
)
from waterprint.contracts.design_schema import (
    BoundaryDefinition,
    DesignRevision,
    MethodSelection,
    ParameterValue,
    ProcessDesign,
    ProcessEdge,
    Project,
    UnitInstance,
)
from waterprint.contracts.run_options import (
    CalculateOptions,
    ExploreOptions,
    ExportOptions,
    SpatialOptions,
)
from waterprint.contracts.schema_common import (
    DesignRevisionRef,
    FrozenMapping,
    HashHex,
    Id,
    RegistryVersion,
    StrictFrozenModel,
)
from waterprint.contracts.site_layout import CoordinateBasis, Placement, SiteLayout

from waterprint_server.services.openapi_catalog_common import (
    DeclaredOperation,
    OpenapiContractError,
    RequestUnionSpec,
)

__all__ = [
    "AiSessionCreateRequest",
    "AiTurnCreateRequest",
    "ApprovalDecisionRequest",
    "CaseCreateRequest",
    "CaseVersionCreateRequest",
    "ClearSettingsKey",
    "DesignRevisionCreateRequest",
    "ProcessDesignCreateRequest",
    "ProjectCreateRequest",
    "RegisterRunOptionsRequest",
    "SetSettingsKey",
    "SettingsWriteRequest",
    "SiteLayoutCreateRequest",
    "SiteLayoutRevisionCreateRequest",
    "request_union_schema",
    "request_unions",
]

# L0 字段定义表——复用字段：类型与约束取自 L0 字段定义，不重声明
_Project = Project.model_fields
_ProcessDesign = ProcessDesign.model_fields
_Case = Case.model_fields
_DesignRevision = DesignRevision.model_fields
_CaseVersion = CaseVersion.model_fields
_SiteLayout = SiteLayout.model_fields
_AiSession = AiSession.model_fields
_AiTurn = AiTurn.model_fields


class ProjectCreateRequest(StrictFrozenModel):
    """创建项目请求体（api-contract #1）：ID、时间与资源清单由服务端赋值。"""

    label_zh: Annotated[str, _Project["label_zh"]]


class ProcessDesignCreateRequest(StrictFrozenModel):
    """创建工艺设计请求体（api-contract #4）：ID、时间与版本清单由服务端赋值。"""

    label_zh: Annotated[str, _ProcessDesign["label_zh"]]


class DesignRevisionCreateRequest(StrictFrozenModel):
    """发布工艺版本请求体（api-contract #6）：内容字段取 DesignRevision。

    design_revision_id／revision／created_at／process_hash／boundary_signature
    由服务端形成，不进请求体。
    """

    registry_version: RegistryVersion
    instances: Annotated[tuple[UnitInstance, ...], _DesignRevision["instances"]]
    edges: Annotated[tuple[ProcessEdge, ...], _DesignRevision["edges"]]
    boundaries: Annotated[tuple[BoundaryDefinition, ...], _DesignRevision["boundaries"]]
    process_assumptions: Annotated[
        FrozenMapping[str, ParameterValue], _DesignRevision["process_assumptions"]
    ]
    method_selections: Annotated[tuple[MethodSelection, ...], _DesignRevision["method_selections"]]


class CaseCreateRequest(StrictFrozenModel):
    """创建案例请求体（api-contract #9）：ID、时间与版本清单由服务端赋值。"""

    label_zh: Annotated[str, _Case["label_zh"]]


class CaseVersionCreateRequest(StrictFrozenModel):
    """发布案例版本请求体（api-contract #11）。

    客户端携带 boundary_signature（不符即明确拒绝）；case_hash、
    case_version_id／revision／created_at 由服务端形成。
    """

    boundary_signature: HashHex
    influent_bindings: Annotated[
        tuple[BoundaryValueBinding, ...], _CaseVersion["influent_bindings"]
    ]
    effluent_bindings: Annotated[
        tuple[BoundaryValueBinding, ...], _CaseVersion["effluent_bindings"]
    ]
    discharge_standard: Annotated[DischargeStandardBinding, _CaseVersion["discharge_standard"]]
    project_constraints: Annotated[
        tuple[ProjectConstraint, ...], _CaseVersion["project_constraints"]
    ]
    evaluation_metrics: Annotated[tuple[EvaluationMetric, ...], _CaseVersion["evaluation_metrics"]]
    optimization_objectives: Annotated[
        tuple[OptimizationObjective, ...], _CaseVersion["optimization_objectives"]
    ]


class SiteLayoutCreateRequest(StrictFrozenModel):
    """创建厂区布局请求体（api-contract #14）：空对象——L0 SiteLayout 无聚合属性。"""


class SiteLayoutRevisionCreateRequest(StrictFrozenModel):
    """发布厂区布局版本请求体（api-contract #15）。

    layout_id／revision／layout_hash／created_at 由服务端形成，不进请求体。
    """

    based_on_design_revision: Annotated[
        DesignRevisionRef, _SiteLayout["based_on_design_revision"]
    ]
    geometry_fingerprint: HashHex
    coordinate_basis: Annotated[CoordinateBasis, _SiteLayout["coordinate_basis"]]
    placements: Annotated[FrozenMapping[Id, Placement], _SiteLayout["placements"]]


class AiSessionCreateRequest(StrictFrozenModel):
    """创建 AI 会话请求体（api-contract #29）：session_id 与时间由服务端赋值。"""

    project_id: Id


class AiTurnCreateRequest(StrictFrozenModel):
    """发起 AiTurn 请求体（api-contract #31）。

    取 AiTurn 的客户端可得字段；provider／model／origin／context_hash／
    status 与时间由服务端形成。
    """

    user_text: Annotated[str, _AiTurn["user_text"]]
    consent_receipt_id: Id
    turn_confirmation_receipt_id: Id | None
    context_snapshot: Annotated[list[AiObjectRef], _AiTurn["context_snapshot"]]


class ApprovalDecisionRequest(StrictFrozenModel):
    """审批决定请求体（api-contract #34；ai-contracts §4：用户批准或拒绝）。"""

    decision: Literal["approve", "reject"]
    reason: str | None


# ── WP2-b2（ADR-041）：选项登记判别联合与设置只写联合 ─────────────────

#: api_key 拒空白与控制字符（不悄悄修剪成另一个 key——WP2-b2 §1）
_NoWhitespaceOrControl = Annotated[str, StringConstraints(pattern=r"^\S+$")]


class SetSettingsKey(StrictFrozenModel):
    """设置 API 密钥命令分支（WP2-b2 §1）：writeOnly 秘密，从不回显。

    api_key 必填：minLength 1／maxLength 4096，拒空白与控制字符；
    OpenAPI 声明面带 writeOnly+format password（秘密不入日志/持久缓存）。
    """

    action: Literal["set_api_key"]
    api_key: Annotated[
        _NoWhitespaceOrControl,
        # 字节/长度边界 4096＝canonical_json.MAX_OBJECT_KEYS 同值（H-O04 上限家族；
        # 设计 §1 引用，主控裁决 2026-12-11 真源化——数值字面量出代码面）
        StringConstraints(min_length=1, max_length=MAX_OBJECT_KEYS),
        Field(json_schema_extra={"writeOnly": True, "format": "password"}),
    ]


class ClearSettingsKey(StrictFrozenModel):
    """清除 API 密钥命令分支（WP2-b2 §1）：不得携 api_key。"""

    action: Literal["clear_api_key"]


#: 设置只写命令请求体＝严格 action 判别联合本身（额外字段拒绝）
SettingsWriteRequest: Final[RequestUnionSpec] = RequestUnionSpec(
    name="SettingsWriteRequest",
    discriminator="action",
    members=(SetSettingsKey, ClearSettingsKey),
)

#: Run kind 选项登记请求体＝L0 四 kind 分支的判别联合本身（WP2-b2 §1：
#: 命名根引用 L0 RunKindOptions 的四个分支模型，不包 options 包装对象、
#: 不重写 L0 联合；首批受支持 (kind, schema_version)＝四 kind 各 1.0.0）
RegisterRunOptionsRequest: Final[RequestUnionSpec] = RequestUnionSpec(
    name="RegisterRunOptionsRequest",
    discriminator="kind",
    members=(CalculateOptions, ExploreOptions, SpatialOptions, ExportOptions),
)


# ── 判别联合的 OpenAPI schema 组装面（openapi_schema 消费；本件拥有联合
#    定义，组装逻辑同址——避免 openapi_schema 破行数预算新拆件）──────────


def request_unions(
    operations: Sequence[DeclaredOperation],
) -> tuple[RequestUnionSpec, ...]:
    """清单中登记的判别联合请求根（按清单序去重）。"""
    return tuple(dict.fromkeys(
        operation.request_model for operation in operations
        if isinstance(operation.request_model, RequestUnionSpec)
    ))


def request_union_schema(union: RequestUnionSpec, ref_prefix: str) -> dict[str, Any]:
    """判别联合根 schema：oneOf 成员引用＋discriminator（propertyName＋mapping）。

    mapping 键取各成员判别字段的单值 Literal；非单值 Literal 即失败
    （判别联合成员的判别字段必填禁 default——WP2-b2 §1）。
    """
    mapping: dict[str, str] = {}
    member_refs: list[dict[str, str]] = []
    for member in union.members:
        annotation = get_type_hints(member)[union.discriminator]
        values = get_args(annotation)
        if len(values) != 1:
            raise OpenapiContractError(
                f"{union.name}：成员 {member.__name__} 判别字段须为单值 Literal"
            )
        ref = f"{ref_prefix}{member.__name__}"
        mapping[values[0]] = ref
        member_refs.append({"$ref": ref})
    return {
        "oneOf": member_refs,
        "discriminator": {"propertyName": union.discriminator, "mapping": mapping},
    }
