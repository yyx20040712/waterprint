"""AiTurn、Approval、Artifact、verification 静态迁移表（WP1 S2b）。

输入:  state-machines §5.1（AiTurn A01～A08）、§5.2（Approval P01～P05）、
       §5.3（Artifact F01～F08 生命周期与资格分轴）、§5.4（verification
       V01～V06）
输出:  四机静态迁移表与纯迁移校验函数；LifecycleTransitionRejected
       （Approval 拒绝码=approval_expired/approval_context_stale）
"""

# ══════════════════════════════════════════════════════════════════
# 规格说明（WP1-b1 S2b，2026-11-23；state-machines §5～§6；SM-06～17）
#
# 【公开接口】14 名（TOML 登记；check_structure 双向校验）
#   四机迁移 ID StrEnum：AiTurnTransitionId（A01～A08）、
#     ApprovalTransitionId（P01～P05）、ArtifactTransitionId（F01～F08）、
#     VerificationTransitionId（V01～V06）。
#   四张静态表：AI_TURN_TRANSITIONS/APPROVAL_TRANSITIONS/
#     ARTIFACT_LIFECYCLE_TRANSITIONS（F01～F04 生命周期轴）/
#     ARTIFACT_QUALIFICATION_TRANSITIONS（F05～F08 资格轴：from/to 以
#     (formal_allowed, block_reason 变化) 表达，F08 状态不变）/
#     VERIFICATION_TRANSITIONS。
#   plan_<机>_transition(transition_id,current_state,...)：纯决策——
#     起点/守卫不符即 LifecycleTransitionRejected（Approval 使用
#     error_catalog 登记码 approval_expired/approval_context_stale，
#     其余机 code="state_conflict" 属本地决策码不入 HTTP 目录），
#     拒绝零事件计划。
#   AiTurn 非迁移增量（text/tool_call/usage）不在表中（§5.1 末条）。
#   P02 事件计划含 ai_approval_resolved＋ai_tool_executed；Run 创建
#     场景另发 run_created/ai_run_linked（业务事件按工具条件，表内
#     记录主事件序）。
#
# 【行为规格】
#   R1 不含调度/事务/文件/下载执法——纯静态表与决策（WP2/WP5/WP7 实装）。
#   R2 终态补集：各机状态全集×目标全集的未登记组合均拒绝。
#   R3 Artifact 资格轴与生命周期轴分列（SM-01 三轴独立；F05～F07 守卫
#      ready/superseded 两态（C-20 两态口径）、F08 仅 ready）。
#   R4 公开状态集与迁移表值集一致（S6-R m 整改 2026-12-08）：Verification
#      公开别名 withdrawn 拼写更正（原 withdrawed 系笔误，迁移表/事件面
#      本就 withdrawn）；一致性由镜像测试双向断言锁定。
#
# 【测试要求】tests/contracts/test_lifecycle_state_machines.py（A/P/F/V
#   编号组＋非法补集逐组合展开；A-T13 取消隔离的决策表面）。
# 【参照】state-machines §5/§8.2～§8.5；events §2.4～§2.5
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import Literal

__all__ = [
    "AI_TURN_TRANSITIONS",
    "APPROVAL_TRANSITIONS",
    "ARTIFACT_LIFECYCLE_TRANSITIONS",
    "ARTIFACT_QUALIFICATION_TRANSITIONS",
    "VERIFICATION_TRANSITIONS",
    "AiTurnTransitionId",
    "ApprovalTransitionId",
    "ArtifactTransitionId",
    "LifecycleTransitionRejected",
    "VerificationTransitionId",
    "plan_ai_turn_transition",
    "plan_approval_transition",
    "plan_artifact_transition",
    "plan_verification_transition",
]

AiTurnState = Literal[
    "created", "streaming", "completed", "cancelled", "failed", "interrupted"
]
ApprovalState = Literal["pending", "approved", "rejected", "expired", "context_stale"]
ArtifactLifecycleState = Literal["creating", "ready", "failed", "superseded"]
VerificationState = Literal["not_run", "pending", "verified", "failed", "withdrawn"]

_AI_TURN_TERMINAL = ("completed", "cancelled", "failed", "interrupted")
_APPROVAL_TERMINAL = ("approved", "rejected", "expired", "context_stale")
_ARTIFACT_TERMINAL = ("failed", "superseded")
_VERIFICATION_TERMINAL: tuple[str, ...] = ()  # verification 无绝对终态（withdrawn 可经 V06 恢复）


class LifecycleTransitionRejected(Exception):  # noqa: N818
    """生命周期非法迁移（state-machines §8）：code＋零事件计划。

    Approval 的 code 取 error_catalog 登记码（approval_expired/
    approval_context_stale）；其余机为本地决策码 state_conflict
    （纯决策面，不映射 HTTP——运行期映射归 WP2/WP7）。
    名称不带 Error 后缀：本类承载"纯决策拒绝"而非运行错误
    （区分 state-machines §0.1 二分；N818 豁免同 ports.InvalidConnection 先例）。
    """

    def __init__(self, code: str, message: str) -> None:
        super().__init__(f"[{code}] {message}")
        self.code = code
        self.message = message


class AiTurnTransitionId(StrEnum):
    A01 = "A01"
    A02 = "A02"
    A03 = "A03"
    A04 = "A04"
    A05 = "A05"
    A06 = "A06"
    A07 = "A07"
    A08 = "A08"


class ApprovalTransitionId(StrEnum):
    P01 = "P01"
    P02 = "P02"
    P03 = "P03"
    P04 = "P04"
    P05 = "P05"


class ArtifactTransitionId(StrEnum):
    F01 = "F01"
    F02 = "F02"
    F03 = "F03"
    F04 = "F04"
    F05 = "F05"
    F06 = "F06"
    F07 = "F07"
    F08 = "F08"


class VerificationTransitionId(StrEnum):
    V01 = "V01"
    V02 = "V02"
    V03 = "V03"
    V04 = "V04"
    V05 = "V05"
    V06 = "V06"


@dataclass(frozen=True)
class LifecycleTransition:
    """静态迁移行：起点集/终点/按序事件/守卫说明。"""

    transition_id: str
    from_states: tuple[str, ...]
    to_state: str
    events: tuple[str, ...]
    guards: str


@dataclass(frozen=True)
class LifecyclePlan:
    """纯迁移决策输出：目标态＋按序事件计划。"""

    transition: LifecycleTransition
    from_state: str
    to_state: str
    events: tuple[str, ...]


AI_TURN_TRANSITIONS: dict[str, LifecycleTransition] = {
    row.transition_id: row
    for row in (
        LifecycleTransition(
            "A01", (), "created", ("ai_turn_created",),
            "会话/隐私/cloud_blocked 检查通过；幂等有效"),
        LifecycleTransition(
            "A02", ("created",), "streaming", ("ai_turn_state_changed",),
            "dispatch token 原子消费；未取消/重启"),
        LifecycleTransition(
            "A03", ("created",), "cancelled",
            ("ai_turn_state_changed", "ai_terminal"), "流前取消；token 失效"),
        LifecycleTransition(
            "A04", ("created",), "failed",
            ("ai_turn_state_changed", "ai_terminal"), "本地启动失败（分类且不可进入流）"),
        LifecycleTransition(
            "A05", ("streaming",), "completed",
            ("ai_turn_state_changed", "ai_terminal"),
            "Provider 正常完成（有最终用量时先发 ai_usage）"),
        LifecycleTransition(
            "A06", ("streaming",), "cancelled",
            ("ai_turn_state_changed", "ai_terminal"), "增量中取消；提交后迟到增量忽略"),
        LifecycleTransition(
            "A07", ("streaming",), "failed",
            ("ai_turn_state_changed", "ai_terminal"),
            "分类 Provider/工具/Harness 错误（重试预算耗尽或不可重试）"),
        LifecycleTransition(
            "A08", ("created", "streaming"), "interrupted",
            ("ai_turn_state_changed", "ai_terminal", "reconciliation_report"),
            "重启对账；作废旧活动令牌，零云重试"),
    )
}

APPROVAL_TRANSITIONS: dict[str, LifecycleTransition] = {
    row.transition_id: row
    for row in (
        LifecycleTransition(
            "P01", (), "pending", ("ai_approval_requested",),
            "无副作用 preview；参数 hash/上下文/diff/风险/过期/幂等键齐全"),
        LifecycleTransition(
            "P02", ("pending",), "approved",
            ("ai_approval_resolved", "ai_tool_executed"),
            "批准＋业务副作用同事务；Run 场景另发 run_created/ai_run_linked"),
        LifecycleTransition(
            "P03", ("pending",), "rejected", ("ai_approval_resolved",),
            "用户拒绝；不执行工具"),
        LifecycleTransition(
            "P04", ("pending",), "expired", ("ai_approval_resolved",),
            "到期扫描或解决时校验"),
        LifecycleTransition(
            "P05", ("pending",), "context_stale", ("ai_approval_resolved",),
            "上下文变化/所属 Turn 终态/同基线竞争"),
    )
}

ARTIFACT_LIFECYCLE_TRANSITIONS: dict[str, LifecycleTransition] = {
    row.transition_id: row
    for row in (
        LifecycleTransition(
            "F01", (), "creating", ("artifact_created",),
            "export Run 租约有效；创建时 formal 门通过（preview 只建 preview 类别）"),
        LifecycleTransition(
            "F02", ("creating",), "ready", ("artifact_registered",),
            "flush/fsync/原子 rename 后注册；内容 hash 匹配"),
        LifecycleTransition(
            "F03", ("creating",), "failed", ("artifact_failed",),
            "I/O/注册事务/注册门失败；未公开 ready"),
        LifecycleTransition(
            "F04", ("ready",), "superseded", ("artifact_superseded",),
            "新 Artifact 显式 supersedes；旧仍 ready"),
    )
}

#: 资格轴（F05～F08）：from/to 为资格描述（非 lifecycle 态）
ARTIFACT_QUALIFICATION_TRANSITIONS: dict[str, LifecycleTransition] = {
    row.transition_id: row
    for row in (
        LifecycleTransition(
            "F05", ("formal_allowed=true",), "formal_allowed=false",
            ("formal_allowed_changed", "delivery_block_changed"),
            "验证撤回/来源策略重评失败；lifecycle 为 ready 或 superseded；"
            "撤回另发 artifact_verification_state_changed"),
        LifecycleTransition(
            "F06", ("formal_allowed=false",), "formal_allowed=false",
            ("delivery_block_changed",),
            "阻断原因变化但资格仍不满足；不得清空仍存在的阻断"),
        LifecycleTransition(
            "F07", ("formal_allowed=false",), "formal_allowed=true",
            ("formal_allowed_changed", "delivery_block_changed"),
            "验证恢复且全部正式门重评通过（block→null）；preview 不得原地升级"),
        LifecycleTransition(
            "F08", ("ready",), "ready", ("artifact_download_recorded",),
            "普通/审计下载：状态不变；普通 formal 下载执行第三次门，"
            "withdrawn/superseded 仅审计路径"),
    )
}

VERIFICATION_TRANSITIONS: dict[str, LifecycleTransition] = {
    row.transition_id: row
    for row in (
        LifecycleTransition(
            "V01", ("not_run",), "pending", ("artifact_verification_state_changed",),
            "验证工作排期（已建覆盖条目与责任人）"),
        LifecycleTransition(
            "V02", ("pending",), "verified", ("artifact_verification_state_changed",),
            "独立证据通过且专家复核（身份完整）"),
        LifecycleTransition(
            "V03", ("pending",), "failed", ("artifact_verification_state_changed",),
            "验证/复核未通过；失败证据与偏差已记录"),
        LifecycleTransition(
            "V04", ("verified",), "withdrawn", ("artifact_verification_state_changed",),
            "正式撤回（同事务触发受影响 Artifact 资格事件）"),
        LifecycleTransition(
            "V05", ("failed",), "pending", ("artifact_verification_state_changed",),
            "新的验证工作排期（新 VerificationRecord）"),
        LifecycleTransition(
            "V06", ("withdrawn",), "pending", ("artifact_verification_state_changed",),
            "撤回后重新验证排期（撤回历史保留）"),
    )
}


def _plan(
    table: dict[str, LifecycleTransition],
    terminal_states: tuple[str, ...],
    transition_id: str,
    current_state: str,
    *,
    rejection_code: str = "state_conflict",
) -> LifecyclePlan:
    row = table.get(transition_id)
    if row is None:
        raise LifecycleTransitionRejected(rejection_code, f"未知迁移：{transition_id}")
    if not row.from_states:
        # 创建迁移（A01/P01/F01）：从 ∅ 创建，无当前态可校验
        return LifecyclePlan(
            transition=row, from_state=current_state,
            to_state=row.to_state, events=row.events)
    if terminal_states and current_state in terminal_states:
        raise LifecycleTransitionRejected(
            rejection_code, f"终态 {current_state} 不接受迁移 {transition_id}"
        )
    if current_state not in row.from_states:
        raise LifecycleTransitionRejected(
            rejection_code,
            f"{transition_id} 的起点不含 {current_state}（合法起点 {row.from_states}）",
        )
    return LifecyclePlan(
        transition=row, from_state=current_state,
        to_state=row.to_state, events=row.events)


def plan_ai_turn_transition(
    transition_id: AiTurnTransitionId | str, current_state: AiTurnState
) -> LifecyclePlan:
    """AiTurn 纯迁移校验（§5.1）。"""
    return _plan(AI_TURN_TRANSITIONS, _AI_TURN_TERMINAL, str(transition_id), current_state)


def plan_approval_transition(
    transition_id: ApprovalTransitionId | str,
    current_state: ApprovalState,
    *,
    guard: Literal["user", "expiry", "context"] | None = None,
) -> LifecyclePlan:
    """Approval 纯迁移校验（§5.2）：守卫失败用登记错误码拒绝。

    guard=expiry：P04 之外的迁移在到期事实下拒绝（approval_expired）；
    guard=context：P05 之外不满足上下文一致性时拒绝（approval_context_stale）。
    """
    code_by_guard = {"expiry": "approval_expired", "context": "approval_context_stale"}
    if guard is not None and str(transition_id) != {"expiry": "P04", "context": "P05"}[guard]:
        raise LifecycleTransitionRejected(
            code_by_guard[guard],
            f"guard={guard} 下只允许 { {'expiry': 'P04', 'context': 'P05'}[guard] }，"
            f"实际 {transition_id}",
        )
    return _plan(APPROVAL_TRANSITIONS, _APPROVAL_TERMINAL, str(transition_id), current_state)


def plan_artifact_transition(
    transition_id: ArtifactTransitionId | str, current_state: ArtifactLifecycleState
) -> LifecyclePlan:
    """Artifact 纯迁移校验（§5.3）：F01～F04 生命周期轴＋F05～F08 资格轴。

    资格轴以 lifecycle 态作守卫：F05～F07 作用于 ready 与 superseded
    （a6 撤回覆盖两态）；F08 仅 ready（superseded 只走审计路径仍由
    lifecycle 独立限制，事件仍记录下载审计）。
    """
    key = str(transition_id)
    row = ARTIFACT_QUALIFICATION_TRANSITIONS.get(key)
    if row is not None:
        guard_states = ("ready",) if key == "F08" else ("ready", "superseded")
        if current_state not in guard_states:
            raise LifecycleTransitionRejected(
                "state_conflict",
                f"{key} 的资格轴守卫 lifecycle∈{guard_states}，实际 {current_state}",
            )
        return LifecyclePlan(
            transition=row, from_state=current_state,
            to_state=current_state, events=row.events)
    return _plan(
        ARTIFACT_LIFECYCLE_TRANSITIONS, _ARTIFACT_TERMINAL, key, current_state
    )


def plan_verification_transition(
    transition_id: VerificationTransitionId | str, current_state: VerificationState
) -> LifecyclePlan:
    """verification 纯迁移校验（§5.4）：无绝对终态，起点封闭集执法。"""
    return _plan(
        VERIFICATION_TRANSITIONS, _VERIFICATION_TERMINAL,
        str(transition_id), current_state)
