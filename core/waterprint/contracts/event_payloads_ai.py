"""AI 十类事件载荷（WP1 S2b）。

输入:  events-errors-idempotency §2.5（AI 域十事件表＋AI 侧补充约束）、
       ai-contracts §1.4（AiEvent=统一信封实例；正典载荷字段）
输出:  十类事件载荷严格模型与 AI_EVENT_NAMES 目录；AiEvent 复用统一
       EventEnvelope（不另建第二信封）
"""

# ══════════════════════════════════════════════════════════════════
# 规格说明（WP1-b1 S2b，2026-11-23；events §2.5；ai §1.4；X-18）
#
# 【公开接口】11 名（TOML 登记；check_structure 双向校验）
#   载荷类名=<事件名 PascalCase>（实现定稿建议名，C-03 §7.6.3 报批）；
#   正典载荷字段=events §2.5 表（ai §1.4 只加补充约束，不改字段名）。
#   AiTextDelta/AiToolCallDelta：M2/M3 提交前可合并（按原顺序拼接相邻
#     未提交分片）；分片本身不具备执行权限。
#   AiUsage：usage 为结构化用量对象（token 计数 int，缺失不补零）；
#     is_final 标记最终值先于或伴随 ai_terminal。
#   AiTerminal：terminal_state 为 AiTurn 四终态之一；error 可选
#     StructuredError；不可合并。
#   AiApprovalRequested：与 pending ApprovalRequest 同事务持久化；
#     context_version=ApprovalContextVersion（审批基线对象随载荷冻结）；
#     risk=ApprovalRisk。
#   AiApprovalResolved：approved 不单独证明执行成功（a6 §4.1 判别）。
#   AiRunLinked：ai_run_link_id 与 aggregate.id 均取 AiRunLink.link_id。
#
# 【行为规格】
#   R1 全模型 extra=forbid＋frozen＋strict；枚举/判别字段必填禁 default。
#   R2 载荷只存脱敏摘要，不含密钥/本地路径/未脱敏云请求。
#
# 【测试要求】tests/contracts/test_event_payloads_ai.py（镜像件；字段
#   全集/合并标记/显式 null）。
# 【参照】events §2.5；ai §1.4/§1.5
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import Field, StringConstraints

from waterprint.contracts.ai_approval import ApprovalContextVersion, ApprovalRisk
from waterprint.contracts.ai_schema import StructuredError
from waterprint.contracts.schema_common import (
    FrozenMapping,
    HashHex,
    Id,
    SchemaVersion,
    StrictFrozenModel,
    Timestamp,
)

__all__ = [
    "AI_EVENT_NAMES",
    "AiApprovalRequested",
    "AiApprovalResolved",
    "AiRunLinked",
    "AiTerminal",
    "AiTextDelta",
    "AiToolCallDelta",
    "AiToolExecuted",
    "AiTurnCreated",
    "AiTurnStateChanged",
    "AiUsage",
]

_NonEmpty = Annotated[str, StringConstraints(min_length=1)]
_TurnState = Literal[
    "created", "streaming", "completed", "cancelled", "failed", "interrupted"
]
_TurnTerminalState = Literal["completed", "cancelled", "failed", "interrupted"]
_ApprovalState = Literal["pending", "approved", "rejected", "expired", "context_stale"]

#: AI 域事件名目录（events §2.5）
AI_EVENT_NAMES = (
    "ai_turn_created",
    "ai_turn_state_changed",
    "ai_terminal",
    "ai_text_delta",
    "ai_tool_call_delta",
    "ai_usage",
    "ai_approval_requested",
    "ai_approval_resolved",
    "ai_tool_executed",
    "ai_run_linked",
)


class AiTurnCreated(StrictFrozenModel):
    """ai_turn_created（§2.5）：Turn+dispatch token+事件/outbox 同事务。"""

    project_id: Id
    ai_session_id: Id
    ai_turn_id: Id
    provider: str
    model: str
    privacy_snapshot_ref: Id
    actor_id: _NonEmpty
    request_id: _NonEmpty


class AiTurnStateChanged(StrictFrozenModel):
    """ai_turn_state_changed（§2.5）：每次 Turn 状态迁移同事务。"""

    project_id: Id
    ai_session_id: Id
    ai_turn_id: Id
    from_state: _TurnState
    to_state: _TurnState
    reason: str
    request_id: _NonEmpty


class AiTerminal(StrictFrozenModel):
    """ai_terminal（§2.5）：Turn 终态＋事件/outbox 同事务；不可合并。"""

    project_id: Id
    ai_session_id: Id
    ai_turn_id: Id
    terminal_state: _TurnTerminalState
    reason: str
    final_message_ref: Id | None
    usage_ref: Id | None
    error: StructuredError | None


class AiTextDelta(StrictFrozenModel):
    """ai_text_delta（§2.5）：M2 合并保持产生顺序；不写入工程 Result。"""

    project_id: Id
    ai_session_id: Id
    ai_turn_id: Id
    delta_id: str
    delta_index: Annotated[int, Field(ge=0)]
    text: str


class AiToolCallDelta(StrictFrozenModel):
    """ai_tool_call_delta（§2.5）：M3 按原顺序拼接参数分片；分片无执行权限。"""

    project_id: Id
    ai_session_id: Id
    ai_turn_id: Id
    tool_call_id: str
    delta_id: str
    delta_index: Annotated[int, Field(ge=0)]
    tool_name: _NonEmpty
    arguments_delta: str


class AiUsage(StrictFrozenModel):
    """ai_usage（§2.5）：usage 计费审计不得只留最后值。"""

    project_id: Id
    ai_session_id: Id
    ai_turn_id: Id
    usage_id: str
    # S6-R B1（§12.4.2）：计费映射深不可变
    usage: FrozenMapping[str, Annotated[int, Field(ge=0)]]
    is_final: bool


class AiApprovalRequested(StrictFrozenModel):
    """ai_approval_requested（§2.5）：pending Approval＋事件/outbox 同事务。"""

    project_id: Id
    approval_id: Id
    ai_session_id: Id
    ai_turn_id: Id
    tool_call_id: str
    tool_name: _NonEmpty
    tool_schema_version: SchemaVersion
    normalized_params_hash: HashHex
    context_version: ApprovalContextVersion
    diff_ref: Id | None
    risk: ApprovalRisk
    expires_at: Timestamp
    idempotency_key: _NonEmpty


class AiApprovalResolved(StrictFrozenModel):
    """ai_approval_resolved（§2.5）：终态解析＋（成功时）业务副作用同事务。"""

    project_id: Id
    approval_id: Id
    ai_turn_id: Id
    from_state: _ApprovalState
    to_state: _ApprovalState
    actor_id: _NonEmpty
    resolution_reason: str
    result_ref: Id | None
    request_id: _NonEmpty


class AiToolExecuted(StrictFrozenModel):
    """ai_tool_executed（§2.5）：与批准的业务副作用同事务；只存脱敏摘要。"""

    project_id: Id
    approval_id: Id
    ai_turn_id: Id
    tool_call_id: str
    tool_name: _NonEmpty
    tool_result_ref: Id
    request_id: _NonEmpty


class AiRunLinked(StrictFrozenModel):
    """ai_run_linked（§2.5）：ai_run_link_id 与 aggregate.id 均取 link_id。"""

    project_id: Id
    ai_run_link_id: Id
    ai_turn_id: Id
    run_id: Id
    approval_id: Id
