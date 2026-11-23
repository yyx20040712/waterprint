"""EventEnvelope、EventAggregate、分页与 SSE itemSchema 判别联合（WP1 S2b）。

输入:  events-errors-idempotency §2（三十事件目录与聚合）、§3（EventEnvelope
       与序号）、§4.1（SSE 帧：data=完整 EventEnvelope）、§4.3（event-log
       拉取回放分页）
输出:  EventType 三十事件静态枚举；EventAggregate；EventPayload 三十载荷
       判别联合；EventEnvelope（payload 按 type 判别，额外字段拒绝）；
       EventEnvelopePage（snapshot_seq＋items）；EVENT_MERGEABILITY
"""

# ══════════════════════════════════════════════════════════════════
# 规格说明（WP1-b1 S2b，2026-11-23；events §2～§4；EV-03/04；X-18/X-21）
#
# 【公开接口】6 名（TOML 登记；check_structure 双向校验）
#   EventType：§2 三十事件静态枚举（不运行时动态注册）。
#   EventAggregate{type,id}：type 为 §2 聚合名（十二值），id 为显式聚合 ID。
#   EventPayload：三十载荷判别联合——判别键是信封 type（载荷自身无 type
#     字段，字段集=events §2 表）；SSE itemSchema=data 即完整 EventEnvelope
#     （§4.1：id=seq、event=type），不建第二私有信封（AiEvent 复用本信封）。
#   EventEnvelope{seq,type,schema_version,aggregate,payload,occurred_at}：
#     seq>=1 全局事件序号兼消费者去重 ID，不复用；occurred_at 仅审计，
#     不参与工程哈希也不用于排序去重；payload 类型必须与 type 全等
#     （错配拒绝）；不增加与 seq 重复的 event_id（§3.1）。
#   EventEnvelopePage{snapshot_seq,items}：event-log 拉取回放分页响应；
#     snapshot_seq 是该事件页的一致读水位，不是业务读模型快照的替代
#     承载（§4.3）；分页 limit 不改变持久事件 seq 与顺序。
#   EVENT_MERGEABILITY：§1/§2 可合并标记（G1/M1/M2/M3）——只有提交前
#     形式可合并（G1=不可合并保证）。
#
# 【行为规格】
#   R1 全模型 extra=forbid＋frozen＋strict；type 判别必填禁 default；
#      可空字段显式 null。
#   R2 联合判别：pydantic smart union 解析载荷＋after 校验载荷类与 type
#      一一对应；未知类型（枚举外）拒绝。
#   R3 本模块不理解事务/序号分配/outbox（WP2）；纯静态目录与信封。
#
# 【测试要求】tests/contracts/test_event_envelope.py（三十事件往返抽样、
#   目录四向全等、未知类型/额外字段/载荷错配拒绝、分页形状）。
# 【参照】events §2～§4；test-plan §2.5.1
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

from enum import StrEnum
from typing import Annotated, Literal

from pydantic import BeforeValidator, Field, StringConstraints, model_validator

from waterprint.contracts.event_payloads_ai import (
    AI_EVENT_NAMES,
    AiApprovalRequested,
    AiApprovalResolved,
    AiRunLinked,
    AiTerminal,
    AiTextDelta,
    AiToolCallDelta,
    AiToolExecuted,
    AiTurnCreated,
    AiTurnStateChanged,
    AiUsage,
)
from waterprint.contracts.event_payloads_artifact import (
    ARTIFACT_EVENT_NAMES,
    ArtifactCreated,
    ArtifactDownloadRecorded,
    ArtifactFailed,
    ArtifactRegistered,
    ArtifactSuperseded,
    ArtifactVerificationStateChanged,
    DeliveryBlockChanged,
    FormalAllowedChanged,
)
from waterprint.contracts.event_payloads_domain import (
    DOMAIN_EVENT_NAMES,
    CandidateEvaluationWritten,
    CaseVersionCreated,
    DesignRevisionCreated,
    ResultPublished,
    RunCancellationRequested,
    RunCreated,
    RunProgress,
    RunStateChanged,
    RunTerminal,
    SiteLayoutRevisionCreated,
)
from waterprint.contracts.event_payloads_system import (
    SYSTEM_EVENT_NAMES,
    LeaseViolation,
    ReconciliationReport,
)
from waterprint.contracts.schema_common import SchemaVersion, StrictFrozenModel, Timestamp

__all__ = [
    "EVENT_MERGEABILITY",
    "EventAggregate",
    "EventEnvelope",
    "EventEnvelopePage",
    "EventPayload",
    "EventType",
]

_NonEmpty = Annotated[str, StringConstraints(min_length=1)]


class EventType(StrEnum):
    """事件类型静态枚举（events §2 三十事件；snake_case，不动态注册）。"""

    DESIGN_REVISION_CREATED = "design_revision_created"
    CASE_VERSION_CREATED = "case_version_created"
    SITE_LAYOUT_REVISION_CREATED = "site_layout_revision_created"
    RUN_CREATED = "run_created"
    RUN_STATE_CHANGED = "run_state_changed"
    RUN_CANCELLATION_REQUESTED = "run_cancellation_requested"
    RUN_PROGRESS = "run_progress"
    RUN_TERMINAL = "run_terminal"
    RESULT_PUBLISHED = "result_published"
    CANDIDATE_EVALUATION_WRITTEN = "candidate_evaluation_written"
    ARTIFACT_CREATED = "artifact_created"
    ARTIFACT_REGISTERED = "artifact_registered"
    ARTIFACT_FAILED = "artifact_failed"
    FORMAL_ALLOWED_CHANGED = "formal_allowed_changed"
    DELIVERY_BLOCK_CHANGED = "delivery_block_changed"
    ARTIFACT_SUPERSEDED = "artifact_superseded"
    ARTIFACT_VERIFICATION_STATE_CHANGED = "artifact_verification_state_changed"
    ARTIFACT_DOWNLOAD_RECORDED = "artifact_download_recorded"
    AI_TURN_CREATED = "ai_turn_created"
    AI_TURN_STATE_CHANGED = "ai_turn_state_changed"
    AI_TERMINAL = "ai_terminal"
    AI_TEXT_DELTA = "ai_text_delta"
    AI_TOOL_CALL_DELTA = "ai_tool_call_delta"
    AI_USAGE = "ai_usage"
    AI_APPROVAL_REQUESTED = "ai_approval_requested"
    AI_APPROVAL_RESOLVED = "ai_approval_resolved"
    AI_TOOL_EXECUTED = "ai_tool_executed"
    AI_RUN_LINKED = "ai_run_linked"
    RECONCILIATION_REPORT = "reconciliation_report"
    LEASE_VIOLATION = "lease_violation"


#: 载荷模型 ↔ 事件类型（判别校验唯一真源）
PAYLOAD_MODEL_BY_EVENT_TYPE: dict[str, type[StrictFrozenModel]] = {
    EventType.DESIGN_REVISION_CREATED.value: DesignRevisionCreated,
    EventType.CASE_VERSION_CREATED.value: CaseVersionCreated,
    EventType.SITE_LAYOUT_REVISION_CREATED.value: SiteLayoutRevisionCreated,
    EventType.RUN_CREATED.value: RunCreated,
    EventType.RUN_STATE_CHANGED.value: RunStateChanged,
    EventType.RUN_CANCELLATION_REQUESTED.value: RunCancellationRequested,
    EventType.RUN_PROGRESS.value: RunProgress,
    EventType.RUN_TERMINAL.value: RunTerminal,
    EventType.RESULT_PUBLISHED.value: ResultPublished,
    EventType.CANDIDATE_EVALUATION_WRITTEN.value: CandidateEvaluationWritten,
    EventType.ARTIFACT_CREATED.value: ArtifactCreated,
    EventType.ARTIFACT_REGISTERED.value: ArtifactRegistered,
    EventType.ARTIFACT_FAILED.value: ArtifactFailed,
    EventType.FORMAL_ALLOWED_CHANGED.value: FormalAllowedChanged,
    EventType.DELIVERY_BLOCK_CHANGED.value: DeliveryBlockChanged,
    EventType.ARTIFACT_SUPERSEDED.value: ArtifactSuperseded,
    EventType.ARTIFACT_VERIFICATION_STATE_CHANGED.value: ArtifactVerificationStateChanged,
    EventType.ARTIFACT_DOWNLOAD_RECORDED.value: ArtifactDownloadRecorded,
    EventType.AI_TURN_CREATED.value: AiTurnCreated,
    EventType.AI_TURN_STATE_CHANGED.value: AiTurnStateChanged,
    EventType.AI_TERMINAL.value: AiTerminal,
    EventType.AI_TEXT_DELTA.value: AiTextDelta,
    EventType.AI_TOOL_CALL_DELTA.value: AiToolCallDelta,
    EventType.AI_USAGE.value: AiUsage,
    EventType.AI_APPROVAL_REQUESTED.value: AiApprovalRequested,
    EventType.AI_APPROVAL_RESOLVED.value: AiApprovalResolved,
    EventType.AI_TOOL_EXECUTED.value: AiToolExecuted,
    EventType.AI_RUN_LINKED.value: AiRunLinked,
    EventType.RECONCILIATION_REPORT.value: ReconciliationReport,
    EventType.LEASE_VIOLATION.value: LeaseViolation,
}

#: 三十载荷判别联合（SSE itemSchema=data 即完整 EventEnvelope）
EventPayload = (
    DesignRevisionCreated
    | CaseVersionCreated
    | SiteLayoutRevisionCreated
    | RunCreated
    | RunStateChanged
    | RunCancellationRequested
    | RunProgress
    | RunTerminal
    | ResultPublished
    | CandidateEvaluationWritten
    | ArtifactCreated
    | ArtifactRegistered
    | ArtifactFailed
    | FormalAllowedChanged
    | DeliveryBlockChanged
    | ArtifactSuperseded
    | ArtifactVerificationStateChanged
    | ArtifactDownloadRecorded
    | AiTurnCreated
    | AiTurnStateChanged
    | AiTerminal
    | AiTextDelta
    | AiToolCallDelta
    | AiUsage
    | AiApprovalRequested
    | AiApprovalResolved
    | AiToolExecuted
    | AiRunLinked
    | ReconciliationReport
    | LeaseViolation
)

#: 可合并标记（events §1/§2）：G1=不可合并；M1/M2/M3 仅提交前形式
EVENT_MERGEABILITY: dict[str, Literal["G1", "M1", "M2", "M3"]] = {
    EventType.RUN_PROGRESS.value: "M1",
    EventType.AI_TEXT_DELTA.value: "M2",
    EventType.AI_TOOL_CALL_DELTA.value: "M3",
}


def _default_mergeability(event_name: object) -> Literal["G1"]:
    return "G1"


for _name in (*DOMAIN_EVENT_NAMES, *ARTIFACT_EVENT_NAMES, *AI_EVENT_NAMES, *SYSTEM_EVENT_NAMES):
    EVENT_MERGEABILITY.setdefault(_name, _default_mergeability(_name))

#: 事件类型 → 聚合类型名（§2 表聚合列）
EVENT_AGGREGATE_TYPE: dict[str, str] = {
    EventType.DESIGN_REVISION_CREATED.value: "DesignRevision",
    EventType.CASE_VERSION_CREATED.value: "CaseVersion",
    EventType.SITE_LAYOUT_REVISION_CREATED.value: "SiteLayout",
    EventType.RUN_CREATED.value: "Run",
    EventType.RUN_STATE_CHANGED.value: "Run",
    EventType.RUN_CANCELLATION_REQUESTED.value: "Run",
    EventType.RUN_PROGRESS.value: "Run",
    EventType.RUN_TERMINAL.value: "Run",
    EventType.RESULT_PUBLISHED.value: "Result",
    EventType.CANDIDATE_EVALUATION_WRITTEN.value: "CandidateShard",
    EventType.ARTIFACT_CREATED.value: "Artifact",
    EventType.ARTIFACT_REGISTERED.value: "Artifact",
    EventType.ARTIFACT_FAILED.value: "Artifact",
    EventType.FORMAL_ALLOWED_CHANGED.value: "Artifact",
    EventType.DELIVERY_BLOCK_CHANGED.value: "Artifact",
    EventType.ARTIFACT_SUPERSEDED.value: "Artifact",
    EventType.ARTIFACT_VERIFICATION_STATE_CHANGED.value: "VerificationRecord",
    EventType.ARTIFACT_DOWNLOAD_RECORDED.value: "Artifact",
    EventType.AI_TURN_CREATED.value: "AiTurn",
    EventType.AI_TURN_STATE_CHANGED.value: "AiTurn",
    EventType.AI_TERMINAL.value: "AiTurn",
    EventType.AI_TEXT_DELTA.value: "AiTurn",
    EventType.AI_TOOL_CALL_DELTA.value: "AiTurn",
    EventType.AI_USAGE.value: "AiTurn",
    EventType.AI_APPROVAL_REQUESTED.value: "AiApproval",
    EventType.AI_APPROVAL_RESOLVED.value: "AiApproval",
    EventType.AI_TOOL_EXECUTED.value: "AiApproval",
    EventType.AI_RUN_LINKED.value: "AiRunLink",
    EventType.RECONCILIATION_REPORT.value: "ReconciliationReport",
    EventType.LEASE_VIOLATION.value: "Run",
}

_AggregateType = Literal[
    "DesignRevision",
    "CaseVersion",
    "SiteLayout",
    "Run",
    "Result",
    "CandidateShard",
    "Artifact",
    "VerificationRecord",
    "AiTurn",
    "AiApproval",
    "AiRunLink",
    "ReconciliationReport",
]


class EventAggregate(StrictFrozenModel):
    """聚合引用（events §3.1）：type=§2 聚合名，id=显式聚合 ID。"""

    type: _AggregateType
    id: _NonEmpty


def _event_type_from_wire(value: object) -> object:
    """wire 字符串事件名 → 枚举成员（未登记名精确匹配失败即拒绝）。"""
    return EventType(value) if isinstance(value, str) else value


class EventEnvelope(StrictFrozenModel):
    """事件信封（events §3.1）：seq/type/schema_version/aggregate/payload/occurred_at。"""

    seq: Annotated[int, Field(ge=1)]
    type: Annotated[EventType, BeforeValidator(_event_type_from_wire)]
    schema_version: SchemaVersion
    aggregate: EventAggregate
    payload: EventPayload
    occurred_at: Timestamp

    @model_validator(mode="after")
    def _check_payload_matches_type(self) -> EventEnvelope:
        expected = PAYLOAD_MODEL_BY_EVENT_TYPE[self.type.value]
        if type(self.payload) is not expected:
            raise ValueError(
                f"type={self.type.value} 的 payload 必须为 {expected.__name__}"
                f"（实际 {type(self.payload).__name__}）（events §3.1）"
            )
        if self.aggregate.type != EVENT_AGGREGATE_TYPE[self.type.value]:
            raise ValueError(
                f"type={self.type.value} 的 aggregate.type 必须为 "
                f"{EVENT_AGGREGATE_TYPE[self.type.value]!r}（events §2）"
            )
        return self


class EventEnvelopePage(StrictFrozenModel):
    """event-log 分页响应（events §4.3）：snapshot_seq=该事件页一致读水位。"""

    snapshot_seq: Annotated[int, Field(ge=0)]
    items: tuple[EventEnvelope, ...]
