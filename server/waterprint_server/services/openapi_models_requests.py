"""OpenAPI 呈现层命令请求体：五主对象的创建与发布、AI 会话/轮次/审批决定（WP1-b1 S4b）。

输入:  api-contract §4.2（请求 Schema 工作名列）；L0 领域模型的字段定义
       （design_schema／case_schema／site_layout／ai_schema）；ai-contracts §4
       （批准/拒绝）
输出:  10 个请求体模型（#17 直接用 L0 RunCreateRequest，不在本件）
"""

# ══════════════════════════════════════════════════════════════════
# 规格说明（WP1-b1 S4b，2026-11-24；api-contract §4.2；AC-5；
# 主控裁定 C-14 Q1/Q2）
#
# 【公开接口】10 名（TOML 登记；check_structure 双向校验）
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
#      不新造 Run 请求模型；kind 选项对象的登记/上传途径归 WP2 移交项。
#   R5 本模块不是路由面：不挂路由、不 import fastapi。
#
# 【测试要求】core/tests/server_contracts/test_openapi_models_requests.py
#   （server uv 显式执行）。
# 【参照】api-contract §4.2；domain-schemas §3～§5；ai-contracts §4；C-14
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

from typing import Annotated, Literal

from waterprint.contracts.ai_schema import AiObjectRef, AiSession, AiTurn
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
from waterprint.contracts.schema_common import (
    DesignRevisionRef,
    FrozenMapping,
    HashHex,
    Id,
    RegistryVersion,
    StrictFrozenModel,
)
from waterprint.contracts.site_layout import CoordinateBasis, Placement, SiteLayout

__all__ = [
    "AiSessionCreateRequest",
    "AiTurnCreateRequest",
    "ApprovalDecisionRequest",
    "CaseCreateRequest",
    "CaseVersionCreateRequest",
    "DesignRevisionCreateRequest",
    "ProcessDesignCreateRequest",
    "ProjectCreateRequest",
    "SiteLayoutCreateRequest",
    "SiteLayoutRevisionCreateRequest",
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
