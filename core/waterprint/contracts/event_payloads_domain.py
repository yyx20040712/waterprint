"""版本、Run、结果三域十类事件载荷（WP1 S2b）。

输入:  events-errors-idempotency §2.1（版本域三事件）、§2.2（Run 域五
       事件＋按 kind 完成注记）、§2.3（结果域二事件）
输出:  十类事件载荷严格模型与 DOMAIN_EVENT_NAMES 目录；载荷字段名以
       events §2 表为正典（额外字段默认拒绝、可空显式 null）
"""

# ══════════════════════════════════════════════════════════════════
# 规格说明（WP1-b1 S2b，2026-11-23；events §2.1～§2.3；EV-02）
#
# 【公开接口】11 名（TOML 登记；check_structure 双向校验）
#   载荷类名=<事件名 PascalCase>（实现定稿建议名，C-03 §7.6.3 报批）；
#   字段名/可选性逐列取 events §2 表：*_ref 为显式持久对象引用
#   （Id/引用对象），不是文件系统路径；kind 不适用或事实未知的可空
#   字段显式 null，不得靠省略形成第二种 payload 形状。
#   RunTerminal.result_ref：calculate/explore/spatial 指向该 Result
#   （ResultRef），export 必须为 null（a6 按 kind 判别）。
#   RunTerminal.error：ErrorEnvelope|None（失败终态承载，GET 仍为资源读取）。
#   RunCreated.requested_delivery_class：仅 export 适用，其余 kind 为 null。
#   CandidateEvaluationWritten.commit_kind=partial|final；is_final 标记。
#   DOMAIN_EVENT_NAMES：十事件名目录（供事件目录四向全等）。
#
# 【行为规格】
#   R1 全模型 extra=forbid＋frozen＋strict；枚举/判别字段必填禁 default。
#   R2 载荷不含密钥、完整本地路径或未脱敏云请求（结构面=封闭字段集）。
#
# 【测试要求】tests/contracts/test_event_payloads_domain.py（镜像件；
#   字段全集/显式 null/额外字段拒绝）。
# 【参照】events §2.1～§2.3；domain §8（Run 状态/kind 消费面）
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import Field, StringConstraints, model_validator

from waterprint.contracts.error_catalog import ErrorEnvelope
from waterprint.contracts.schema_common import HashHex, Id, StrictFrozenModel, Timestamp
from waterprint.contracts.source_set import ResultRef

__all__ = [
    "DOMAIN_EVENT_NAMES",
    "CandidateEvaluationWritten",
    "CaseVersionCreated",
    "DesignRevisionCreated",
    "ResultPublished",
    "RunCancellationRequested",
    "RunCreated",
    "RunProgress",
    "RunStateChanged",
    "RunTerminal",
    "SiteLayoutRevisionCreated",
]

_NonEmpty = Annotated[str, StringConstraints(min_length=1)]
_Revision = Annotated[int, Field(ge=1)]
_RunState = Literal["created", "queued", "running", "succeeded", "failed", "cancelled"]

#: 版本/Run/结果三域事件名目录（events §2.1～§2.3）
DOMAIN_EVENT_NAMES = (
    "design_revision_created",
    "case_version_created",
    "site_layout_revision_created",
    "run_created",
    "run_state_changed",
    "run_cancellation_requested",
    "run_progress",
    "run_terminal",
    "result_published",
    "candidate_evaluation_written",
)


class DesignRevisionCreated(StrictFrozenModel):
    """design_revision_created（§2.1）：CAS 后新版本＋事件/outbox 同事务。"""

    project_id: Id
    process_design_id: Id
    design_revision_id: Id
    revision: _Revision
    base_revision_id: Id | None
    process_hash: HashHex
    actor_id: _NonEmpty
    request_id: _NonEmpty


class CaseVersionCreated(StrictFrozenModel):
    """case_version_created（§2.1）：版本序号字段名=revision（a6 对齐）。"""

    project_id: Id
    case_id: Id
    case_version_id: Id
    revision: _Revision
    base_version_id: Id | None
    case_hash: HashHex
    boundary_signature: HashHex
    actor_id: _NonEmpty
    request_id: _NonEmpty


class SiteLayoutRevisionCreated(StrictFrozenModel):
    """site_layout_revision_created（§2.1）。"""

    project_id: Id
    site_layout_id: Id
    layout_revision_id: Id
    revision: _Revision
    base_revision_id: Id | None
    layout_hash: HashHex
    geometry_fingerprint: HashHex
    actor_id: _NonEmpty
    request_id: _NonEmpty


class RunCreated(StrictFrozenModel):
    """run_created（§2.2）：幂等＋Run created＋事件/outbox 同事务。"""

    project_id: Id
    run_id: Id
    kind: Literal["calculate", "explore", "spatial", "export"]
    run_fingerprint: HashHex
    input_snapshot_ref: Id
    result_source_set_ref: Id | None
    requested_delivery_class: Literal["preview", "formal"] | None
    actor_id: _NonEmpty
    request_id: _NonEmpty


class RunStateChanged(StrictFrozenModel):
    """run_state_changed（§2.2）：每次状态迁移同事务追加。"""

    project_id: Id
    run_id: Id
    from_state: _RunState
    to_state: _RunState
    reason: str
    lease_generation: Annotated[int, Field(ge=1)] | None
    actor_id: _NonEmpty
    request_id: _NonEmpty


class RunCancellationRequested(StrictFrozenModel):
    """run_cancellation_requested（§2.2）：状态仍 running。"""

    project_id: Id
    run_id: Id
    requested_by: _NonEmpty
    requested_at: Timestamp
    reason: str
    request_id: _NonEmpty


class RunProgress(StrictFrozenModel):
    """run_progress（§2.2）：M1 提交前可合并；不改状态。"""

    project_id: Id
    run_id: Id
    progress_kind: Literal["counted", "indeterminate"]
    completed_count: Annotated[int, Field(ge=0)] | None
    total_count: Annotated[int, Field(ge=1)] | None
    message_code: _NonEmpty
    progress_ref: Id | None

    @model_validator(mode="after")
    def _check_counts(self) -> RunProgress:
        if self.progress_kind == "counted":
            if self.completed_count is None or self.total_count is None:
                raise ValueError("progress_kind=counted 时计数同现（events §2.2）")
            if self.completed_count > self.total_count:
                raise ValueError("completed_count 不得大于 total_count（events §2.2）")
        elif self.completed_count is not None or self.total_count is not None:
            raise ValueError("progress_kind=indeterminate 时计数必须为 null（events §2.2）")
        return self


class RunTerminal(StrictFrozenModel):
    """run_terminal（§2.2）：按 kind 判别——export 的 result_ref 恒 null。"""

    project_id: Id
    run_id: Id
    terminal_state: Literal["succeeded", "failed", "cancelled"]
    reason: str
    result_ref: ResultRef | None
    error: ErrorEnvelope | None
    lease_generation: Annotated[int, Field(ge=1)] | None
    request_id: _NonEmpty


class ResultPublished(StrictFrozenModel):
    """result_published（§2.3）：仅 calculate/explore/spatial；export 禁止发射。"""

    project_id: Id
    run_id: Id
    result_id: Id
    result_kind: Literal["calculate", "explore", "spatial"]
    blob_ref: Id
    content_digest: HashHex
    run_fingerprint: HashHex
    shard_manifest_ref: Id | None


class CandidateEvaluationWritten(StrictFrozenModel):
    """candidate_evaluation_written（§2.3）：staging 分片短事务。"""

    project_id: Id
    run_id: Id
    result_id: Id
    shard_id: Id
    shard_index: Annotated[int, Field(ge=0)]
    shard_count: Annotated[int, Field(ge=1)]
    candidate_range: str
    content_digest: HashHex
    commit_kind: Literal["partial", "final"]
    is_final: bool
