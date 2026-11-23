"""Run R01～R12 静态迁移表与纯迁移校验（WP1 S2b）。

输入:  state-machines §1.1（状态定义）、§1.2（完整迁移表 R01～R12＋补充
       规则）、§1.3（非迁移命令）、§4.2（租约与迟到写入）
输出:  RunTransitionId/RUN_TRANSITIONS 静态表；plan_run_transition 纯
       迁移校验（目标态＋按序事件计划；kind 判别 R06）；RunTransitionRejected
       （run_state_conflict/run_lease_conflict，零事件计划）
"""

# ══════════════════════════════════════════════════════════════════
# 规格说明（WP1-b1 S2b，2026-11-23；state-machines §1/§4.2；SM-02/16）
#
# 【公开接口】5 名（TOML 登记；check_structure 双向校验）
#   RunTransitionId：R01～R12 StrEnum（契约编号）。
#   RUN_TRANSITIONS：静态迁移表（FrozenMapping 语义的 dict 快照）——
#     每项 RunTransition{transition_id,from_states,to_state,lease_mode,
#     events}；events 为同事务插入顺序。
#   plan_run_transition(transition_id,current_state,*,kind=None,
#     presented_lease_generation=None,stored_lease_generation=None)
#     -> RunTransitionPlan：纯决策——from_states 不含当前态、终态起点、
#     或租约形态不符时拒绝；拒绝零事件计划（events=()）。
#   R06 按 kind 判别（a6）：calculate/explore/spatial 事件序=
#     result_published→run_state_changed→run_terminal；export 零
#     result_published（守卫=所需 Artifact 全部 ready，本层只表达事件序）。
#   RunTransitionRejected：code∈{run_state_conflict,run_lease_conflict}
#     （error_catalog 已登记码；R12/R11/R10 reconciliation_report 为批次
#     汇总事件随终态事件同事务）。
#
# 【行为规格】
#   R1 不含调度/事务/outbox/条件更新——纯静态表与决策函数（WP2 实装）。
#   R2 lease_mode：none=不携带租约；new=R04 原子创建租约（presented
#      代次必须为 None，创建代次由租约事务给）；current=当前租约写入
#      （presented 必须等于 stored 且非 None，否则 run_lease_conflict）；
#      expired=R09 以过期代次 CAS（presented==stored，不授予写权）。
#   R3 任意终态到另一状态的迁移非法；跳过中间状态的迁移由 from_states
#      封闭集拒绝（R12 表：created/queued/running→succeeded 等不在表）。
#
# 【测试要求】tests/contracts/test_run_state_machine.py（R-T01～T18 决策
#   表＋状态×目标非法补集逐组合展开）。
# 【参照】state-machines §1/§4.2；events §2.2（事件名）
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from typing import Literal, NoReturn

__all__ = [
    "RUN_TRANSITIONS",
    "RunTransitionId",
    "RunTransitionPlan",
    "RunTransitionRejected",
    "plan_run_transition",
]

RunState = Literal["created", "queued", "running", "succeeded", "failed", "cancelled"]
_TERMINAL_STATES = ("succeeded", "failed", "cancelled")
_LeaseMode = Literal["none", "new", "current", "expired"]


class RunTransitionId(StrEnum):
    """Run 迁移编号（state-machines §1.2 表 R01～R12）。"""

    R01 = "R01"
    R02 = "R02"
    R03 = "R03"
    R04 = "R04"
    R05 = "R05"
    R06 = "R06"
    R07 = "R07"
    R08 = "R08"
    R09 = "R09"
    R10 = "R10"
    R11 = "R11"
    R12 = "R12"


class RunTransitionRejected(Exception):  # noqa: N818
    """非法迁移/租约不符（state-machines §1.2）：稳定 code，零事件计划。

    名称不带 Error 后缀：本类承载"纯决策拒绝"而非运行错误
    （state-machines §0.1 二分；N818 豁免同 ports.InvalidConnection 先例）。
    """

    def __init__(self, code: str, message: str) -> None:
        super().__init__(f"[{code}] {message}")
        self.code = code
        self.message = message


@dataclass(frozen=True)
class RunTransition:
    """静态迁移行（§1.2 表）：起点集/终点/租约形态/按序事件。"""

    transition_id: RunTransitionId
    from_states: tuple[RunState, ...]
    to_state: RunState
    lease_mode: _LeaseMode
    events: tuple[str, ...]
    description: str


#: R06 成功迁移按 kind 判别的事件序（a6 处置；export 零 result_published）
_R06_EVENTS_BY_KIND: dict[str, tuple[str, ...]] = {
    "calculate": ("result_published", "run_state_changed", "run_terminal"),
    "explore": ("result_published", "run_state_changed", "run_terminal"),
    "spatial": ("result_published", "run_state_changed", "run_terminal"),
    "export": ("run_state_changed", "run_terminal"),
}


# 六元参数即静态表列（编号/起点/终点/租约/事件/守卫），拆参无收益
def _row(  # noqa: PLR0913, PLR0917
    transition_id: RunTransitionId,
    from_states: tuple[RunState, ...],
    to_state: RunState,
    lease_mode: _LeaseMode,
    events: tuple[str, ...],
    description: str,
) -> tuple[str, RunTransition]:
    return transition_id.value, RunTransition(
        transition_id=transition_id,
        from_states=from_states,
        to_state=to_state,
        lease_mode=lease_mode,
        events=events,
        description=description,
    )


#: Run 静态迁移表（§1.2；只读快照，创建后不再变更）
RUN_TRANSITIONS: dict[str, RunTransition] = dict(
    [
        _row(
            RunTransitionId.R01, (), "created", "none", ("run_created",),
            "用户/系统/获批 AI 工具创建（幂等+创建事务；AI 场景另有 ai_run_linked）",
        ),
        _row(
            RunTransitionId.R02, ("created",), "queued", "none",
            ("run_state_changed",), "调度器登记排队（dispatch token 未消费）",
        ),
        _row(
            RunTransitionId.R03, ("created",), "cancelled", "none",
            ("run_state_changed", "run_terminal"), "调度前取消（条件更新命中 created）",
        ),
        _row(
            RunTransitionId.R04, ("queued",), "running", "new",
            ("run_state_changed",), "worker 获取任务（原子创建当前租约）",
        ),
        _row(
            RunTransitionId.R05, ("queued",), "cancelled", "none",
            ("run_state_changed", "run_terminal"), "排队中取消（删除排队项）",
        ),
        _row(
            RunTransitionId.R06, ("running",), "succeeded", "current",
            (), "当前 worker 完成（事件序按 kind 判别，见 plan_run_transition）",
        ),
        _row(
            RunTransitionId.R07, ("running",), "failed", "current",
            ("run_state_changed", "run_terminal"), "运行错误（RunFailure；无评价改写）",
        ),
        _row(
            RunTransitionId.R08, ("running",), "cancelled", "current",
            ("run_state_changed", "run_terminal"), "取消中断点确认（cancel_requested 已提交）",
        ),
        _row(
            RunTransitionId.R09, ("running",), "failed", "expired",
            ("run_state_changed", "run_terminal"),
            "租约不可恢复过期（RunFailure.code=run_lease_lost；过期代次 CAS）",
        ),
        _row(
            RunTransitionId.R10, ("created", "queued", "running"), "failed", "none",
            ("run_state_changed", "run_terminal", "reconciliation_report"),
            "崩溃/强杀启动对账（run_interrupted_by_restart；作废旧租约）",
        ),
        _row(
            RunTransitionId.R11, ("created", "queued"), "cancelled", "none",
            ("run_state_changed", "run_terminal", "reconciliation_report"),
            "graceful 停机（尚未获得有效租约）",
        ),
        _row(
            RunTransitionId.R12, ("running",), "cancelled", "current",
            ("run_state_changed", "run_terminal", "reconciliation_report"),
            "graceful 停机且 worker 期限内到达中断点",
        ),
    ]
)


@dataclass(frozen=True)
class RunTransitionPlan:
    """纯迁移决策输出（§8 决策表对象）：目标态＋按序事件计划。"""

    transition: RunTransition
    from_state: RunState
    to_state: RunState
    events: tuple[str, ...] = field(default=())


def _lease_mismatch(presented: int | None, stored: int | None) -> bool:
    """租约形态不符（§4.2）：presented 须非空且等于 stored。"""
    return presented is None or presented != stored


def _check_lease(key: str, transition: RunTransition,
                 presented: int | None, stored: int | None) -> None:
    """租约形态执法（§1.2『是否携带租约』列）：new=创建、current=当期、expired=CAS。"""
    mode = transition.lease_mode
    if mode == "new":
        if presented is not None:
            raise RunTransitionRejected(
                "run_lease_conflict", f"{key} 创建新租约（presented 代次必须为 null）")
    elif (mode in ("current", "expired")
            and _lease_mismatch(presented, stored)):
        raise RunTransitionRejected(
            "run_lease_conflict",
            f"{key} 须{ '当前租约写入' if mode == 'current' else '过期代次 CAS' }"
            "（presented 必须等于 stored 且非 null）")


# 契约决策面参数组（迁移/状态/kind/双租约代次），语义不可再拆
def plan_run_transition(
    transition_id: RunTransitionId | str,
    current_state: RunState,
    *,
    kind: Literal["calculate", "explore", "spatial", "export"] | None = None,
    presented_lease_generation: int | None = None,
    stored_lease_generation: int | None = None,
) -> RunTransitionPlan:
    """Run 纯迁移校验（state-machines §1.2）：合法返回计划，非法抛稳定码。

    租约参数：presented=worker 写入携带的代次；stored=数据库当前代次。
    """

    def reject(code: str, message: str) -> NoReturn:
        raise RunTransitionRejected(code, message)

    key = (
        transition_id.value
        if isinstance(transition_id, RunTransitionId)
        else RunTransitionId(transition_id).value
    )
    transition = RUN_TRANSITIONS.get(key)
    if transition is None:
        reject("run_state_conflict", f"未知迁移：{key}")
    if transition.from_states and current_state in _TERMINAL_STATES:
        reject(
            "run_state_conflict",
            f"终态 {current_state} 不接受迁移 {key}（覆盖终态非法）",
        )
    if (transition.from_states
            and current_state not in transition.from_states):
        reject(
            "run_state_conflict",
            f"{key} 的起点不含 {current_state}（合法起点 {transition.from_states}）",
        )
    _check_lease(key, transition, presented_lease_generation, stored_lease_generation)
    if transition.transition_id is RunTransitionId.R06:
        if kind is None:
            reject("run_state_conflict", "R06 需要 kind 判别事件序（a6 处置）")
        events = _R06_EVENTS_BY_KIND[str(kind)]
    else:
        events = transition.events
    return RunTransitionPlan(
        transition=transition,
        from_state=current_state,
        to_state=transition.to_state,
        events=events,
    )
