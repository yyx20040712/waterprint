"""reconciliation_report 与 lease_violation 载荷（WP1 S2b）。

输入:  events-errors-idempotency §2.6（系统域二事件）
输出:  ReconciliationReport/LeaseViolation 载荷模型与 SYSTEM_EVENT_NAMES
"""

# ══════════════════════════════════════════════════════════════════
# 规格说明（WP1-b1 S2b，2026-11-23；events §2.6；EV-02）
#
# 【公开接口】3 名（TOML 登记；check_structure 双向校验）
#   ReconciliationReport：启动对账批次汇总（与被归类 Run/AiTurn 的状态
#     事件同事务、最后插入）；scanned_counts 为分类计数对象。
#   LeaseViolation：迟到 worker 拒绝审计（不改变原 Run 状态）；代次
#     对照 expected/presented。
#
# 【行为规格】
#   R1 全模型 extra=forbid＋frozen＋strict；枚举必填禁 default；计数
#      非负 int。
#
# 【测试要求】tests/contracts/test_event_payloads_system.py（镜像件）。
# 【参照】events §2.6；state-machines §3/§4.2
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import Field, StringConstraints

from waterprint.contracts.schema_common import FrozenMapping, Id, StrictFrozenModel

__all__ = ["SYSTEM_EVENT_NAMES", "LeaseViolation", "ReconciliationReport"]

_NonEmpty = Annotated[str, StringConstraints(min_length=1)]

#: 系统域事件名目录（events §2.6）
SYSTEM_EVENT_NAMES = ("reconciliation_report", "lease_violation")


class ReconciliationReport(StrictFrozenModel):
    """reconciliation_report（§2.6）：对账批次汇总，不替代逐 Run 事件。"""

    report_id: str
    service_instance_id: _NonEmpty
    restart_kind: Literal["crash", "graceful"]
    # S6-R B1（§12.4.2）：对账计数映射深不可变
    scanned_counts: FrozenMapping[str, Annotated[int, Field(ge=0)]]
    reclassified_runs: tuple[Id, ...]
    interrupted_ai_turns: tuple[Id, ...]
    orphan_actions: tuple[str, ...]
    details_ref: Id | None


class LeaseViolation(StrictFrozenModel):
    """lease_violation（§2.6）：迟到写拒绝后单独审计事务。"""

    project_id: Id
    violation_id: str
    run_id: Id
    expected_lease_generation: Annotated[int, Field(ge=1)]
    presented_lease_generation: Annotated[int, Field(ge=1)]
    operation: _NonEmpty
    worker_id: _NonEmpty
    request_id: _NonEmpty
