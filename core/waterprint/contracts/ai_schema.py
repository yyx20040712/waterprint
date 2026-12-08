"""AiSession、AiTurn、AiObjectRef、AiRunLink 与 ValidatedToolCall（WP1 S2b）。

输入:  ai-contracts §0.2（字段通用规则/本域无连续工程数值槽位）、§1.1
       （AiObjectRef）、§1.2（AiSession）、§1.3（AiTurn）、§1.6（AiRunLink）、
       §3.1（ValidatedToolCall 承接面）；X-17/X-18
输出:  AiObjectRef/AiSession/AiTurn/AiRunLink/ValidatedToolCall 严格模型；
       StructuredError=ErrorEnvelope 别名
"""

# ══════════════════════════════════════════════════════════════════
# 规格说明（WP1-b1 S2b，2026-11-23；ai §0.2/§1.1～§1.6；X-17/X-18）
#
# 【公开接口】6 名（TOML 登记；check_structure 双向校验）
#   AiObjectRef{object_kind,object_id,content_hash}：十类受控枚举
#     （运行时拒绝未登记种类）；审批基线引用必须携带 content_hash
#     （耦合校验归 ApprovalContextVersion）。
#   AiSession：可变聚合（§12.4.3 同族控制记录——bindings 可本地更新）；
#     不保存密钥、完整项目文本或 Provider 原始响应。
#   AiTurn：可变控制记录（§1.3 十六字段）——status 六值；context_hash
#     是 Provider 请求上下文摘要（ai_context 域，非审批基线）；
#     failed/interrupted ⇒ error 非 null；终态 ⇒ ended_at 非 null；
#     created 态 started_at/ended_at 为 null。
#   AiRunLink{link_id,ai_turn_id,run_id,approval_id}：frozen；无独立状态，
#     不合并 AiTurn 与 Run 生命周期（link_id 是事件 ai_run_link_id 来源）。
#   ValidatedToolCall{tool_call_id,tool_name,tool_schema_version,parameters}：
#     hashing §12.1 实现建议类型名——完整拼接并经 §3.1 白名单严格校验后
#     的工具调用；parameters 递归拒绝裸 float（本域计数走严格 int）。
#   StructuredError=ErrorEnvelope 别名（ai §0.2 第 2 条五字段全集）；
#     AiEvent 不设第二类型（＝EventEnvelope 在 AI 域的实例，ai §1.4）。
#
# 【行为规格】
#   R1 全模型 extra=forbid＋strict；可变面=AiSession/AiTurn
#      （validate_assignment），值对象 frozen。
#   R2 本域无连续工程数值槽位：token/轮次计数为非负 int（§0.2 第 6 条），
#      不采用 EngineeringQuantity。
#   R3 密钥/本地路径/未脱敏云内容不入模型（结构面由字段封闭集保证）。
#
# 【测试要求】tests/contracts/test_ai_schema.py（镜像件；状态/时间耦合/
#   参数裸 float 拒绝/往返）。
# 【参照】ai §0～§1；events §2.5（AI 事件消费面）
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import StringConstraints, model_validator

from waterprint.contracts.error_catalog import ErrorEnvelope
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
    "AiObjectRef",
    "AiRunLink",
    "AiSession",
    "AiTurn",
    "StructuredError",
    "ValidatedToolCall",
]

_NonEmpty = Annotated[str, StringConstraints(min_length=1)]
_AiTurnStatus = Literal[
    "created", "streaming", "completed", "cancelled", "failed", "interrupted"
]
_TERMINAL_STATUSES = ("completed", "cancelled", "failed", "interrupted")

#: StructuredError（ai §0.2 第 2 条）：字段全集=ErrorEnvelope 五字段，同对象。
StructuredError = ErrorEnvelope


class AiObjectRef(StrictFrozenModel):
    """AI 上下文引用（ai §1.1）：不携带对象全文；未登记种类拒绝。"""

    object_kind: Literal[
        "project",
        "process_design",
        "design_revision",
        "case",
        "case_version",
        "run",
        "result",
        "site_layout",
        "site_layout_revision",
        "artifact",
    ]
    object_id: Id
    content_hash: HashHex | None


class AiSession(StrictMutableModel):
    """AI 会话聚合（ai §1.2）：绑定可更新，不追溯修改既有 Turn/审批。"""

    schema_version: SchemaVersion
    session_id: Id
    project_id: Id
    created_at: Timestamp
    bindings: list[AiObjectRef]


class AiTurn(StrictMutableModel):
    """AI 轮次控制记录（ai §1.3）：不是 Run；文本/usage 审计真源是有序事件。"""

    schema_version: SchemaVersion
    turn_id: Id
    session_id: Id
    status: _AiTurnStatus
    user_text: str
    context_snapshot: list[AiObjectRef]
    context_hash: HashHex
    provider: str
    origin: str
    model: str
    consent_receipt_id: Id
    turn_confirmation_receipt_id: Id | None
    created_at: Timestamp
    started_at: Timestamp | None
    ended_at: Timestamp | None
    error: StructuredError | None

    @model_validator(mode="after")
    def _check_status_coupling(self) -> AiTurn:
        if (self.status == "created"
                and (self.started_at is not None or self.ended_at is not None)):
            raise ValueError("status=created 时 started_at/ended_at 必须为 null（ai §1.3）")
        if self.status in _TERMINAL_STATUSES and self.ended_at is None:
            raise ValueError("终态 Turn 的 ended_at 必填（ai §1.3）")
        if self.status not in _TERMINAL_STATUSES and self.ended_at is not None:
            raise ValueError("非终态 Turn 的 ended_at 必须为 null（ai §1.3）")
        if self.status in ("failed", "interrupted"):
            if self.error is None:
                raise ValueError("failed/interrupted 的 error 必填分类错误（ai §1.3）")
        elif self.error is not None:
            raise ValueError("completed/cancelled 不以伪错误替代状态（ai §1.3）")
        if self.started_at is not None and self.started_at < self.created_at:
            raise ValueError("started_at 不得早于 created_at（ai §1.3）")
        return self


class AiRunLink(StrictFrozenModel):
    """Turn→Run 创建链接（ai §1.6）：link_id 显式主键；无独立状态。"""

    link_id: Id
    ai_turn_id: Id
    run_id: Id
    approval_id: Id


def _reject_float_parameters(value: object, path: str = "/parameters") -> None:
    """参数对象递归拒绝裸 float（hashing §5.7 第 2 条；ai §0.2 第 6 条）。"""
    if isinstance(value, bool) or value is None:
        return
    if isinstance(value, float):
        raise ValueError(f"工具参数数值只允许严格整数或显式十进制文本：{path}")
    if isinstance(value, (list, tuple)):
        for index, item in enumerate(value):
            _reject_float_parameters(item, f"{path}/{index}")
    elif isinstance(value, dict):
        for key, item in value.items():
            _reject_float_parameters(item, f"{path}/{key}")


class ValidatedToolCall(StrictFrozenModel):
    """已校验工具调用（hashing §12.1 实现建议类型名；ai §3.1 承接面）。

    parameters 是完整拼接并经白名单严格校验后的规范化参数对象；
    tool_call_id/分片 index 是请求与拼接身份，不入 ai_params 前像
    （排除归 derived_preimages.build_ai_params_preimage）。
    """

    tool_call_id: _NonEmpty
    tool_name: _NonEmpty
    tool_schema_version: SchemaVersion
    # S6-R B1（§12.4.2）：值域深冻结（配方②）
    parameters: FrozenMapping[str, FrozenJsonValue]

    @model_validator(mode="after")
    def _check_parameters(self) -> ValidatedToolCall:
        _reject_float_parameters(self.parameters)
        return self
