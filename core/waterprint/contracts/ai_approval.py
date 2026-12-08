"""ApprovalRequest、上下文版本、diff、风险与持久执行回执（WP1 S2b）。

输入:  ai-contracts §1.5（AiApproval/ApprovalRequest/ApprovalContextVersion/
       ApprovalDiff/DiffOperation/ApprovalRisk）、§4（审批契约——事务不变量
       的模型承载面）
输出:  ApprovalContextVersion/ApprovalDiff/DiffOperation/ApprovalRisk/
       ApprovalRequest 严格模型（持久执行回执=execution_result/
       execution_error/executed_at 三字段，无独立回执模型）
"""

# ══════════════════════════════════════════════════════════════════
# 规格说明（WP1-b1 S2b，2026-11-23；ai §1.5/§4；AI-C-07/C-08）
#
# 【公开接口】5 名（TOML 登记；check_structure 双向校验）
#   ApprovalContextVersion{refs,operation_context,approval_context_hash}：
#     独立审批基线对象（a6 R5-09）——refs 非空且每项 content_hash 必填、
#     (object_kind,object_id) 唯一（重复拒绝）；operation_context 固定
#     三键 project_id/tool_name/tool_schema_version（extra=forbid）；
#     approval_context_hash 走 hashing approval_context 域（构造器=
#     derived_preimages.build_approval_context_preimage），不复用
#     AiTurn.context_hash。
#   ApprovalDiff{format_version,operations}/DiffOperation{op,target_kind,
#     target_id,field_path,before,after}：无副作用领域 preview 计算的变更。
#   ApprovalRisk{level,reasons,side_effect_summary}：本地策略生成，
#     不采用模型自评。
#   ApprovalRequest（§1.5 十九字段）：五状态；expires_at 晚于 created_at；
#     pending ⇒ resolved_at/executed_at/execution_result/execution_error
#     全 null；回执互斥——execution_result 与 execution_error 至多一个
#     非 null，且仅有回执时 executed_at 非 null（§4.2 第 1 条）。
#
# 【行为规格】
#   R1 全模型 extra=forbid＋strict；可变面=ApprovalRequest（状态与回执
#      随审批流程更新）；值对象 frozen。
#   R2 normalized_params_hash/幂等键/run_fingerprint/approval_context_hash
#      四者互不派生互不替代（§4.2 第 4 条；结构面=分列字段）。
#   R3 修订类操作必填 diff；Run 创建/取消等无字段 diff 操作可为 null。
#
# 【测试要求】tests/contracts/test_ai_approval.py（镜像件；基线引用完备/
#   回执互斥/过期时序）。
# 【参照】ai §1.5/§4；hashing §4.1（approval_context 域）
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import StringConstraints, model_validator

from waterprint.contracts.ai_schema import AiObjectRef, StructuredError
from waterprint.contracts.schema_common import (
    FrozenJsonValue,
    FrozenMapping,
    HashHex,
    Id,
    SchemaVersion,
    StrictFrozenModel,
    StrictMutableModel,
    Timestamp,
)

__all__ = [
    "ApprovalContextVersion",
    "ApprovalDiff",
    "ApprovalRequest",
    "ApprovalRisk",
    "DiffOperation",
]

_NonEmpty = Annotated[str, StringConstraints(min_length=1)]
_ApprovalStatus = Literal["pending", "approved", "rejected", "expired", "context_stale"]


class OperationContext(StrictFrozenModel):
    """审批操作上下文（ai §1.5）：本版固定三键，extra=forbid。"""

    project_id: Id
    tool_name: _NonEmpty
    tool_schema_version: SchemaVersion


class ApprovalContextVersion(StrictFrozenModel):
    """审批基线（ai §1.5 a6）：refs＋操作上下文的独立版本对象。"""

    refs: tuple[AiObjectRef, ...]
    operation_context: OperationContext
    approval_context_hash: HashHex

    @model_validator(mode="after")
    def _check_refs(self) -> ApprovalContextVersion:
        if not self.refs:
            raise ValueError("refs 不得为空（ai §1.5）")
        keys = [(ref.object_kind, ref.object_id) for ref in self.refs]
        if len(keys) != len(set(keys)):
            raise ValueError("refs 重复 (object_kind,object_id) 直接拒绝（ai §1.5）")
        for ref in self.refs:
            if ref.content_hash is None:
                raise ValueError("审批基线 refs 每项必须显式携带 content_hash（ai §1.5）")
        return self


class DiffOperation(StrictFrozenModel):
    """diff 操作（ai §1.5）：field_path 是 JSON Pointer，非文件系统路径。"""

    op: Literal["create", "update", "delete"]
    target_kind: _NonEmpty
    target_id: _NonEmpty
    field_path: str | None
    # S6-R B1（§12.4.2）：深冻结（配方②），序列化复原普通 list/dict
    before: FrozenJsonValue | None
    after: FrozenJsonValue | None


class ApprovalDiff(StrictFrozenModel):
    """结构化变更预览（ai §1.5）：可为空数组但须在参数摘要说明原因。"""

    format_version: SchemaVersion
    operations: tuple[DiffOperation, ...]


class ApprovalRisk(StrictFrozenModel):
    """审批风险说明（ai §1.5）：等级由静态工具策略与实际参数计算。"""

    level: Literal["low", "medium", "high"]
    reasons: tuple[str, ...]
    side_effect_summary: _NonEmpty


class ApprovalRequest(StrictMutableModel):
    """审批票据（ai §1.5）：ApprovalRequest 是 AiApproval 聚合的唯一持久载体。"""

    schema_version: SchemaVersion
    approval_id: Id
    session_id: Id
    turn_id: Id
    tool_call_id: str
    tool_name: _NonEmpty
    tool_schema_version: SchemaVersion
    normalized_params_hash: HashHex
    context_version: ApprovalContextVersion
    diff: ApprovalDiff | None
    parameter_summary: FrozenMapping[str, FrozenJsonValue]  # S6-R B1：值域深冻结
    risk: ApprovalRisk
    created_at: Timestamp
    expires_at: Timestamp
    status: _ApprovalStatus
    idempotency_key: _NonEmpty
    resolved_at: Timestamp | None
    executed_at: Timestamp | None
    execution_result: FrozenMapping[str, FrozenJsonValue] | None  # S6-R B1：值域深冻结
    execution_error: StructuredError | None

    @model_validator(mode="after")
    def _check_receipt_invariants(self) -> ApprovalRequest:
        if self.expires_at <= self.created_at:
            raise ValueError("expires_at 必须晚于 created_at（ai §1.5）")
        if self.execution_result is not None and self.execution_error is not None:
            raise ValueError("execution_result 与 execution_error 至多一个非 null（ai §4.2）")
        has_receipt = self.execution_result is not None or self.execution_error is not None
        if has_receipt and self.executed_at is None:
            raise ValueError("仅有回执时 executed_at 非 null（ai §4.2）")
        if not has_receipt and self.executed_at is not None:
            raise ValueError("无回执时 executed_at 必须为 null（ai §4.2）")
        if self.status == "pending":
            if (
                self.resolved_at is not None
                or has_receipt
                or self.executed_at is not None
            ):
                raise ValueError("pending 时解析/回执字段全 null（ai §1.5）")
        elif self.resolved_at is None:
            raise ValueError("非 pending 状态 resolved_at 必填（ai §1.5）")
        if self.tool_name != self.context_version.operation_context.tool_name:
            raise ValueError(
                "operation_context.tool_name 必须与 ApprovalRequest 工具一致（ai §1.5）"
            )
        if (
            self.tool_schema_version
            != self.context_version.operation_context.tool_schema_version
        ):
            raise ValueError(
                "operation_context.tool_schema_version 必须与本票据一致（ai §1.5）"
            )
        return self
