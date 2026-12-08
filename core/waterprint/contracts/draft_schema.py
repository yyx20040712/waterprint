"""本地 Draft、恢复点、Draft 内容与 EditCommand 数据模型（WP1 S2a）。

输入:  domain-schemas §10（Draft 字段表/DraftRecoveryPoint/自动保存与
       版本创建粒度）；routing-and-draft-store §3.1（EditCommand 形状）、
       §3.4～§3.5（本地存储与双队列——D4：无服务端 Draft 端点）
输出:  Draft 可变编辑工作副本；DraftRecoveryPoint 不可变恢复快照；
       DesignDraftContent/CaseDraftContent 复用 §4/§5 结构字段（不含
       版本 ID/revision/时间/哈希）；EditCommand 命令记录
"""

# ══════════════════════════════════════════════════════════════════
# 规格说明（WP1-b1 S2a，2026-11-23；domain §10；routing §3；D4）
#
# 【公开接口】5 名（TOML 登记；check_structure 双向校验）
#   Draft：§10.1 十三字段可变工作副本（§12.4.3 可变例外）——
#     working_content 由 target_type 判别；base_version_token=最近一次
#     成功发布返回的 ETag（本地保存，服务端不签发 Draft token）。
#   DraftRecoveryPoint：§10.2 十字段不可变快照（含与 Draft 同名的
#     base_revision/base_version_id/base_hash 基线指针）。
#   DesignDraftContent/CaseDraftContent：复用 §4/§5 结构字段——不含
#     不可变版本的 ID、revision、创建时间或哈希（§10.1）。
#   EditCommand{id,kind,payload,source,occurred_at}：routing §3.1 TS
#     接口的 Python 数据模型——命令自含撤销材料（before/after 或逆
#     操作在 payload 内），id 为时间有序命令 ID（ULID 形态，非 Id/
#     UUID），payload=FrozenJsonObject（受限 JSON 深冻结），occurred_at 不参与
#     工程哈希（REQ-03.4）。
#
# 【行为规格】
#   R1 全模型 extra=forbid＋strict；Draft 用可变基座（validate_
#      assignment，§12.4.3）；恢复点/内容对象/EditCommand frozen。
#   R2 target_type 判别 working_content 分支（process_design→
#      DesignDraftContent/case→CaseDraftContent）；SiteLayout 草稿
#      扩展归 WP5（§10.1）。
#   R3 基线三元组一致性：base_revision/base_version_id 同时存在或
#      同时为 null（§10.1/§10.2）。
#   R4 edit_sequence 非负（pointermove 不递增——行为归 Store，模型
#      只承载计数）；本文件不含服务端存储/路由/IndexedDB（D4）。
#
# 【测试要求】tests/contracts/test_draft_schema.py（镜像件）。
# 【参照】domain-schemas §10/§12.4；routing-and-draft-store §3
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import Field, StringConstraints, model_validator

from waterprint.contracts.case_schema import (
    BoundaryValueBinding,
    DischargeStandardBinding,
    EvaluationMetric,
    OptimizationObjective,
    ProjectConstraint,
)
from waterprint.contracts.design_schema import (
    BoundaryDefinition,
    MethodSelection,
    ParameterValue,
    ProcessEdge,
    UnitInstance,
)
from waterprint.contracts.schema_common import (
    FrozenJsonObject,
    FrozenMapping,
    HashHex,
    Id,
    RegistryVersion,
    SchemaVersion,
    StrictFrozenModel,
    StrictMutableModel,
    Timestamp,
)

__all__ = [
    "CaseDraftContent",
    "DesignDraftContent",
    "Draft",
    "DraftRecoveryPoint",
    "EditCommand",
]

_NonEmpty = Annotated[str, StringConstraints(min_length=1)]


class DesignDraftContent(StrictFrozenModel):
    """工艺设计草稿内容（§10.1）：复用 §4 结构字段，无版本 ID/时间/哈希。"""

    schema_version: SchemaVersion
    registry_version: RegistryVersion
    instances: tuple[UnitInstance, ...]
    edges: tuple[ProcessEdge, ...]
    boundaries: tuple[BoundaryDefinition, ...]
    process_assumptions: FrozenMapping[str, ParameterValue]
    method_selections: tuple[MethodSelection, ...]


class CaseDraftContent(StrictFrozenModel):
    """案例草稿内容（§10.1）：复用 §5 结构字段，无版本 ID/时间/哈希。"""

    schema_version: SchemaVersion
    influent_bindings: tuple[BoundaryValueBinding, ...]
    effluent_bindings: tuple[BoundaryValueBinding, ...]
    discharge_standard: DischargeStandardBinding
    project_constraints: tuple[ProjectConstraint, ...]
    evaluation_metrics: tuple[EvaluationMetric, ...]
    optimization_objectives: tuple[OptimizationObjective, ...]


class Draft(StrictMutableModel):
    """本地可变编辑工作副本（§10.1）：前端本地存储，服务端不保存草稿对象。"""

    schema_version: SchemaVersion
    draft_id: Id
    project_id: Id
    target_type: Literal["process_design", "case"]
    target_id: Id
    base_revision: int | None
    base_version_id: Id | None
    base_hash: HashHex | None
    base_version_token: str | None
    working_content: DesignDraftContent | CaseDraftContent
    edit_sequence: Annotated[int, Field(ge=0)]
    created_at: Timestamp
    updated_at: Timestamp

    @model_validator(mode="after")
    def _check_content_branch(self) -> Draft:
        if self.target_type == "process_design" and not isinstance(
            self.working_content, DesignDraftContent
        ):
            raise ValueError(
                "target_type=process_design 时 working_content 必须为 DesignDraftContent"
            )
        if self.target_type == "case" and not isinstance(self.working_content, CaseDraftContent):
            raise ValueError("target_type=case 时 working_content 必须为 CaseDraftContent")
        if (self.base_revision is None) != (self.base_version_id is None):
            raise ValueError(
                "base_revision 与 base_version_id 必须同时存在或同时为 null（§10.1）"
            )
        return self


class DraftRecoveryPoint(StrictFrozenModel):
    """本地自动保存恢复点（§10.2）：不是工程版本，不改版本头。"""

    schema_version: SchemaVersion
    recovery_id: Id
    draft_id: Id
    draft_edit_sequence: Annotated[int, Field(ge=0)]
    base_revision: int | None
    base_version_id: Id | None
    base_hash: HashHex | None
    content: DesignDraftContent | CaseDraftContent
    created_at: Timestamp

    @model_validator(mode="after")
    def _check_baseline(self) -> DraftRecoveryPoint:
        if (self.base_revision is None) != (self.base_version_id is None):
            raise ValueError(
                "base_revision 与 base_version_id 必须同时存在或同时为 null（§10.2）"
            )
        return self


class EditCommand(StrictFrozenModel):
    """编辑命令记录（routing §3.1）：自含撤销材料；occurred_at 不入工程哈希。"""

    id: _NonEmpty
    kind: _NonEmpty
    payload: FrozenJsonObject  # S6-R B1（§12.4.2）：深冻结（配方②）
    source: Literal["pointer", "keyboard", "api", "candidate-apply", "restore"]
    occurred_at: Timestamp
