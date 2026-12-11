"""OpenAPI 呈现层读模型包装：Detail／Page／Summary／Content 与版本握手（WP1-b1 S4b）。

输入:  api-contract §4.2（响应包装名——呈现层命名权归 api-contract 自持）、
       §4.3（一致读模型与 snapshot_seq 顶层规则）；L0 领域模型（design_schema／
       case_schema／run_schema／result／candidate_evaluation／artifact／
       ai_schema／ai_approval）；openapi_catalog_common（API_VERSION）
输出:  SnapshotSeq 与 36 个呈现层包装模型——/api/v2 读面 components 的 pydantic 单源
"""

# ══════════════════════════════════════════════════════════════════
# 规格说明（WP1-b1 S4b，2026-11-24；api-contract §4.2/§4.3；AC-4/AC-5；
# 主控裁定 C-14 Q2～Q4；WP2-b2 增设置读模型 2026-12-10——ADR-041）
#
# 【公开接口】37 名（TOML 登记；check_structure 双向校验）
#   SnapshotSeq：integer ≥ 0——一致读水位（api-contract §4.3 第 1 条）。
#   Project 域 7：ProjectDetail（另含 project_snapshot_index）、
#     ProjectSummary、ProjectSummaryPage、ProjectSnapshotIndex 与三个
#     *IndexItem（§4.3 表的版本头清单项）。
#   ProcessDesign 域 5：ProcessDesignDetail／Summary／SummaryPage、
#     DesignRevisionDetail（元数据＝L0 引用型）、DesignRevisionContent。
#   Case 域 5：CaseDetail／Summary／SummaryPage、CaseVersionDetail
#     （元数据＝L0 引用型）、CaseVersionContent。
#   SiteLayout 域 2：SiteLayoutDetail、SiteLayoutRevisionDetail。
#   Run 域 5：RunDetail／Summary／SummaryPage、ResultDetail、
#     CandidateEvaluationPage（元素为 L0 模型）。
#   Artifact 域 3：ArtifactDetail／Summary／SummaryPage。
#   AI 域 7：AiSessionDetail（另含 turn_ids）／Summary／SummaryPage、
#     AiTurnDetail、ApprovalRequestDetail、ApprovalResult、AiRunLinkPage。
#   Settings 域 1（WP2-b2 §1）：RuntimeSettingsDetail——全局部署/本机设置
#     脱敏状态投影（键全集封闭；后两键只描述本设置槽，不宣称 Provider
#     可连/有余额）。
#   ApiMeta 1：版本握手。EventEnvelopePage 不自建，清单直接引用 L0 模型。
#
# 【行为规格】
#   R1 基座＝L0 StrictFrozenModel（extra=forbid＋frozen＋strict）；包装不平铺——
#      顶层 snapshot_seq，内层整体引用或投影 L0 模型，不重抄 L0 字段。
#   R2 投影（Summary）：只取 L0 模型已有同名字段；类型与约束取自 L0 字段定义——
#      L0 公开别名（Id／Timestamp／HashHex）直接引用；其余以公开类型静态拼写、
#      L0 FieldInfo 作元数据；L0 私有类型字段（内联 Literal、私有联合）取 L0
#      注解本体，静态面为 Any（逐行标注定向忽略）。
#   R3 snapshot_seq 顶层规则（api-contract §4.3）：Detail／Page／Content 与
#      ApprovalResult 必带；ApiMeta 不带（握手面非业务读模型——C-14 Q3）；
#      binary／SSE／请求体不带；内层领域模型不新增该字段。
#   R4 ProjectDetail 模型校验：顶层 snapshot_seq 与索引内 snapshot_seq 相等
#      （§4.3 第 3 条——两处须出自同一读事务）。
#   R5 ResultDetail（C-14 Q4）：result_type 必填三值 Literal（复用 L0 result
#      模块的内联定义，禁 default）＋result 三型联合；模型校验断言两者分支
#      一致（镜像 L0 Result 的分支校验）。
#   R6 ApprovalResult（C-14 Q2/Q3）：status／execution_result／execution_error
#      取 L0 ApprovalRequest 同名字段定义。
#   R7 ApiMeta：api_version＝API_VERSION 常量（契约版本单一来源；WP2-b2
#      裁决 3.0.0，Literal 联动）；data_version 为运行期数据版本串。
#   R8 RuntimeSettingsDetail（WP2-b2 §1）：键全集封闭必填——snapshot_seq
#      （呈现层水位）、has_api_key:boolean、source:'none'|'os_keyring'|
#      'deployment_secret'|'private_file'、completeness:'missing'|'configured'；
#      空槽＝false/none/missing，已配置＝true/实际源/configured；只读注入亦可为
#      已配置；不持久化密钥、不回显请求（#39 与 #38 同一模型）。
#   R9 本模块不是路由面：不挂路由、不 import fastapi；只被声明清单引用。
#
# 【测试要求】core/tests/server_contracts/test_openapi_models.py 与
#   test_wp2_b2_contract.py（server uv 显式执行）。
# 【参照】api-contract §4.2/§4.3；implementation-plan §5.1；C-14；ADR-041
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

from typing import Annotated, Final, Literal, get_type_hints

from pydantic import BaseModel, Field, model_validator
from waterprint.contracts.ai_approval import ApprovalRequest
from waterprint.contracts.ai_schema import AiRunLink, AiSession, AiTurn, StructuredError
from waterprint.contracts.artifact import ArtifactDescriptor
from waterprint.contracts.candidate_evaluation import CandidateEvaluation
from waterprint.contracts.case_schema import Case, CaseVersion
from waterprint.contracts.design_schema import DesignRevision, ProcessDesign, Project
from waterprint.contracts.result import CalculateResult, ExploreResult, Result, SpatialResult
from waterprint.contracts.run_schema import Run
from waterprint.contracts.schema_common import (
    CaseVersionRef,
    Cursor,
    DesignRevisionRef,
    FrozenMapping,
    HashHex,
    Id,
    JsonValue,
    SiteLayoutRef,
    StrictFrozenModel,
    Timestamp,
)

from waterprint_server.services.openapi_catalog_common import API_VERSION

__all__ = [
    "AiRunLinkPage",
    "AiSessionDetail",
    "AiSessionSummary",
    "AiSessionSummaryPage",
    "AiTurnDetail",
    "ApiMeta",
    "ApprovalRequestDetail",
    "ApprovalResult",
    "ArtifactDetail",
    "ArtifactSummary",
    "ArtifactSummaryPage",
    "CandidateEvaluationPage",
    "CaseDetail",
    "CaseIndexItem",
    "CaseSummary",
    "CaseSummaryPage",
    "CaseVersionContent",
    "CaseVersionDetail",
    "DesignRevisionContent",
    "DesignRevisionDetail",
    "ProcessDesignDetail",
    "ProcessDesignIndexItem",
    "ProcessDesignSummary",
    "ProcessDesignSummaryPage",
    "ProjectDetail",
    "ProjectSnapshotIndex",
    "ProjectSummary",
    "ProjectSummaryPage",
    "ResultDetail",
    "RunDetail",
    "RunSummary",
    "RunSummaryPage",
    "RuntimeSettingsDetail",
    "SiteLayoutDetail",
    "SiteLayoutIndexItem",
    "SiteLayoutRevisionDetail",
    "SnapshotSeq",
]

#: 一致读水位（api-contract §4.3 第 1 条：integer ≥ 0）
SnapshotSeq = Annotated[int, Field(ge=0)]

# L0 字段定义表——投影复用：类型与约束取自 L0 字段定义，不重声明
_Project = Project.model_fields
_ProcessDesign = ProcessDesign.model_fields
_Case = Case.model_fields
_Run = Run.model_fields
_Artifact = ArtifactDescriptor.model_fields
_AiSession = AiSession.model_fields
_Approval = ApprovalRequest.model_fields
# L0 类内联 Literal 与私有联合（无公开别名）——经 get_type_hints 复用注解本体，
# 不在本文件重抄；类体引用处静态面为 Any（逐行标注定向忽略 valid-type）。
_ResultType: Final = get_type_hints(Result)["result_type"]
_ResultContent: Final = get_type_hints(Result)["content"]
_RunKind: Final = get_type_hints(Run)["kind"]
_RunMode: Final = get_type_hints(Run)["mode"]
_RunStatus: Final = get_type_hints(Run)["status"]
_ArtifactLifecycleState: Final = get_type_hints(ArtifactDescriptor)["lifecycle_state"]
_ArtifactDeliveryClass: Final = get_type_hints(ArtifactDescriptor)["delivery_class_at_creation"]
_ApprovalStatus: Final = get_type_hints(ApprovalRequest)["status"]
#: result_type → content 分支（与 L0 Result 分支校验同一映射；三型均为 L0 公开名）
_ResultBranch: Final[dict[str, type[BaseModel]]] = {
    "calculate": CalculateResult,
    "explore": ExploreResult,
    "spatial": SpatialResult,
}


class ProcessDesignIndexItem(StrictFrozenModel):
    """ProcessDesign 版本头清单项（api-contract §4.3 表）。"""

    process_design_id: Id
    current_revision_id: Id | None


class CaseIndexItem(StrictFrozenModel):
    """Case 版本头清单项（api-contract §4.3 表）。"""

    case_id: Id
    current_version_id: Id | None


class SiteLayoutIndexItem(StrictFrozenModel):
    """SiteLayout 版本头清单项（api-contract §4.3 表）。"""

    site_layout_id: Id
    current_revision_id: Id | None


class ProjectSnapshotIndex(StrictFrozenModel):
    """项目级一致快照索引（api-contract §4.3 第 3 条）。"""

    snapshot_seq: SnapshotSeq
    process_designs: list[ProcessDesignIndexItem]
    cases: list[CaseIndexItem]
    site_layouts: list[SiteLayoutIndexItem]


class ProjectDetail(StrictFrozenModel):
    """项目详情：一致读水位＋Project 与项目级快照索引（api-contract #3）。"""

    snapshot_seq: SnapshotSeq
    project: Project
    project_snapshot_index: ProjectSnapshotIndex

    @model_validator(mode="after")
    def _check_snapshot_seq(self) -> ProjectDetail:
        if self.project_snapshot_index.snapshot_seq != self.snapshot_seq:
            raise ValueError("索引内 snapshot_seq 必须与顶层相等（api-contract §4.3 第 3 条）")
        return self


class ProjectSummary(StrictFrozenModel):
    """项目列表项：Project 投影（api-contract #2）。"""

    project_id: Id
    label_zh: Annotated[str, _Project["label_zh"]]
    created_at: Timestamp
    updated_at: Timestamp


class ProjectSummaryPage(StrictFrozenModel):
    """项目列表页：cursor 分页外壳（api-contract #2）。"""

    snapshot_seq: SnapshotSeq
    items: list[ProjectSummary]
    next_cursor: Cursor | None


class ProcessDesignDetail(StrictFrozenModel):
    """设计详情：一致读水位＋ProcessDesign（api-contract #4）。"""

    snapshot_seq: SnapshotSeq
    process_design: ProcessDesign


class ProcessDesignSummary(StrictFrozenModel):
    """设计列表项：ProcessDesign 投影（api-contract #5）。"""

    design_id: Id
    project_id: Id
    label_zh: Annotated[str, _ProcessDesign["label_zh"]]
    head_revision: Annotated[int | None, _ProcessDesign["head_revision"]]
    created_at: Timestamp
    updated_at: Timestamp


class ProcessDesignSummaryPage(StrictFrozenModel):
    """设计列表页：cursor 分页外壳（api-contract #5）。"""

    snapshot_seq: SnapshotSeq
    items: list[ProcessDesignSummary]
    next_cursor: Cursor | None


class DesignRevisionDetail(StrictFrozenModel):
    """不可变工艺版本的元数据：一致读水位＋L0 引用（api-contract #7）。"""

    snapshot_seq: SnapshotSeq
    design_revision: DesignRevisionRef


class DesignRevisionContent(StrictFrozenModel):
    """不可变工艺版本的 JSON 本体（CAS；api-contract #8）。"""

    snapshot_seq: SnapshotSeq
    content: DesignRevision


class CaseDetail(StrictFrozenModel):
    """案例详情：一致读水位＋Case（api-contract #9）。"""

    snapshot_seq: SnapshotSeq
    case: Case


class CaseSummary(StrictFrozenModel):
    """案例列表项：Case 投影（api-contract #10）。"""

    case_id: Id
    project_id: Id
    label_zh: Annotated[str, _Case["label_zh"]]
    head_revision: Annotated[int | None, _Case["head_revision"]]
    created_at: Timestamp
    updated_at: Timestamp


class CaseSummaryPage(StrictFrozenModel):
    """案例列表页：cursor 分页外壳（api-contract #10）。"""

    snapshot_seq: SnapshotSeq
    items: list[CaseSummary]
    next_cursor: Cursor | None


class CaseVersionDetail(StrictFrozenModel):
    """不可变案例版本的元数据：一致读水位＋L0 引用（api-contract #12）。"""

    snapshot_seq: SnapshotSeq
    case_version: CaseVersionRef


class CaseVersionContent(StrictFrozenModel):
    """不可变案例版本的 JSON 本体（CAS；api-contract #13）。"""

    snapshot_seq: SnapshotSeq
    content: CaseVersion


class SiteLayoutDetail(StrictFrozenModel):
    """厂区布局详情：已创建未发布时 head 为 null（api-contract #14；C-14 Q2）。"""

    snapshot_seq: SnapshotSeq
    site_layout_id: Id
    project_id: Id
    head: SiteLayoutRef | None


class SiteLayoutRevisionDetail(StrictFrozenModel):
    """厂区布局不可变版本的元数据：一致读水位＋L0 引用（api-contract #16）。"""

    snapshot_seq: SnapshotSeq
    site_layout_revision: SiteLayoutRef


class RunDetail(StrictFrozenModel):
    """Run 详情：一致读水位＋Run 控制记录（api-contract #17/#19/#20）。"""

    snapshot_seq: SnapshotSeq
    run: Run


class RunSummary(StrictFrozenModel):
    """Run 列表项：Run 投影（api-contract #18）。"""

    run_id: Id
    project_id: Id
    kind: _RunKind  # type: ignore[valid-type]
    mode: _RunMode  # type: ignore[valid-type]
    status: _RunStatus  # type: ignore[valid-type]
    run_fingerprint: HashHex
    created_at: Timestamp
    finished_at: Timestamp | None


class RunSummaryPage(StrictFrozenModel):
    """Run 列表页：cursor 分页外壳（api-contract #18）。"""

    snapshot_seq: SnapshotSeq
    items: list[RunSummary]
    next_cursor: Cursor | None


class ResultDetail(StrictFrozenModel):
    """Result 读取：一致读水位＋判别字段＋三型联合（api-contract #21）。"""

    snapshot_seq: SnapshotSeq
    result_type: _ResultType  # type: ignore[valid-type]
    result: _ResultContent  # type: ignore[valid-type]

    @model_validator(mode="after")
    def _check_branch(self) -> ResultDetail:
        if not isinstance(self.result, _ResultBranch[self.result_type]):
            raise ValueError(
                f"result_type={self.result_type} 与 result 的分支不一致（api-contract #21）"
            )
        return self


class CandidateEvaluationPage(StrictFrozenModel):
    """explore 候选分页：comparison set 语义（api-contract #22）。"""

    snapshot_seq: SnapshotSeq
    items: list[CandidateEvaluation]
    next_cursor: Cursor | None


class ArtifactDetail(StrictFrozenModel):
    """产物读取：一致读水位＋ArtifactDescriptor（api-contract #24）。"""

    snapshot_seq: SnapshotSeq
    artifact: ArtifactDescriptor


class ArtifactSummary(StrictFrozenModel):
    """交付物列表项：ArtifactDescriptor 投影（api-contract #23）。"""

    artifact_id: Id
    export_run_id: Id
    artifact_type: Annotated[str, _Artifact["artifact_type"]]
    file_format: Annotated[str, _Artifact["file_format"]]
    lifecycle_state: _ArtifactLifecycleState  # type: ignore[valid-type]
    delivery_class_at_creation: _ArtifactDeliveryClass  # type: ignore[valid-type]
    formal_allowed: Annotated[bool, _Artifact["formal_allowed"]]
    stale: Annotated[bool, _Artifact["stale"]]


class ArtifactSummaryPage(StrictFrozenModel):
    """交付物列表页：cursor 分页外壳（api-contract #23）。"""

    snapshot_seq: SnapshotSeq
    items: list[ArtifactSummary]
    next_cursor: Cursor | None


class AiSessionDetail(StrictFrozenModel):
    """AI 会话详情：一致读水位＋AiSession 与 turns 索引（api-contract #30）。"""

    snapshot_seq: SnapshotSeq
    session: AiSession
    turn_ids: list[Id]


class AiSessionSummary(StrictFrozenModel):
    """AI 会话列表项：AiSession 投影（api-contract #30）。"""

    session_id: Id
    project_id: Id
    created_at: Timestamp


class AiSessionSummaryPage(StrictFrozenModel):
    """AI 会话列表页：cursor 分页外壳（api-contract #30）。"""

    snapshot_seq: SnapshotSeq
    items: list[AiSessionSummary]
    next_cursor: Cursor | None


class AiTurnDetail(StrictFrozenModel):
    """AI 轮次详情：一致读水位＋AiTurn（api-contract #31）。"""

    snapshot_seq: SnapshotSeq
    turn: AiTurn


class ApprovalRequestDetail(StrictFrozenModel):
    """审批票据读取：一致读水位＋ApprovalRequest（api-contract #33）。"""

    snapshot_seq: SnapshotSeq
    approval_request: ApprovalRequest


class ApprovalResult(StrictFrozenModel):
    """审批决定结果（api-contract #34；C-14 Q2 提案字段集）。"""

    snapshot_seq: SnapshotSeq
    approval_id: Id
    status: _ApprovalStatus  # type: ignore[valid-type]
    execution_result: Annotated[FrozenMapping[str, JsonValue] | None, _Approval["execution_result"]]
    execution_error: Annotated[StructuredError | None, _Approval["execution_error"]]


class AiRunLinkPage(StrictFrozenModel):
    """AiRunLink 查询页（api-contract #35）。"""

    snapshot_seq: SnapshotSeq
    items: list[AiRunLink]
    next_cursor: Cursor | None


class RuntimeSettingsDetail(StrictFrozenModel):
    """全局部署/本机设置脱敏状态投影（WP2-b2 §1；#38 读／#39 写回执同一模型）。

    键全集封闭必填；has_api_key／source／completeness 只描述本设置槽，
    不宣称 Provider 可连或有余额；空槽＝false/none/missing，已配置＝
    true/实际源/configured；只读注入亦可为已配置。不持久化、不回显密钥。
    """

    snapshot_seq: SnapshotSeq
    has_api_key: bool
    source: Literal["none", "os_keyring", "deployment_secret", "private_file"]
    completeness: Literal["missing", "configured"]


class ApiMeta(StrictFrozenModel):
    """API/data 版本握手（api-contract #36；REQ-14.3）。"""

    api_version: Literal[API_VERSION]  # type: ignore[valid-type]
    data_version: str
