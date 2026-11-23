"""Artifact/verification 八类事件载荷（WP1 S2b）。

输入:  events-errors-idempotency §2.4（Artifact 域八事件＋表后注）
输出:  八类事件载荷严格模型与 ARTIFACT_EVENT_NAMES 目录；verification
       证据变化事件（artifact_verification_state_changed）聚合为
       VerificationRecord、归 Artifact 域
"""

# ══════════════════════════════════════════════════════════════════
# 规格说明（WP1-b1 S2b，2026-11-23；events §2.4；EV-02）
#
# 【公开接口】9 名（TOML 登记；check_structure 双向校验）
#   载荷类名=<事件名 PascalCase>（实现定稿建议名，C-03 §7.6.3 报批）；
#   字段名/可选性逐列取 events §2.4 表。
#   ArtifactCreated：creating＋创建事实（来源/选项/类别冻结快照）。
#   ArtifactRegistered：ready＋文件身份＋content_sha256。
#   ArtifactFailed：failed＋error（信封=ErrorEnvelope）。
#   FormalAllowedChanged/DeliveryBlockChanged：资格轴两事件（布尔值/
#   原因变化时；撤回期间持续 verification_withdrawn 由状态机保证）。
#   ArtifactSuperseded：新 Descriptor.supersedes＋旧资格同事务。
#   ArtifactVerificationStateChanged：五状态迁移＋证据引用。
#   ArtifactDownloadRecorded：允许或拒绝均写审计（access_kind/outcome），
#     不证明客户端已完整收到文件（表后注）。
#
# 【行为规格】
#   R1 全模型 extra=forbid＋frozen＋strict；枚举/判别字段必填禁 default；
#      可空显式 null。
#   R2 formal_allowed=true ⇔ delivery_block_reason=null（资格耦合）。
#
# 【测试要求】tests/contracts/test_event_payloads_artifact.py（镜像件）。
# 【参照】events §2.4；evaluation §5～§6（Artifact 消费面）
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import StringConstraints, model_validator

from waterprint.contracts.error_catalog import ErrorEnvelope
from waterprint.contracts.schema_common import HashHex, Id, StrictFrozenModel

__all__ = [
    "ARTIFACT_EVENT_NAMES",
    "ArtifactCreated",
    "ArtifactDownloadRecorded",
    "ArtifactFailed",
    "ArtifactRegistered",
    "ArtifactSuperseded",
    "ArtifactVerificationStateChanged",
    "DeliveryBlockChanged",
    "FormalAllowedChanged",
]

_NonEmpty = Annotated[str, StringConstraints(min_length=1)]
_Lifecycle = Literal["creating", "ready", "failed", "superseded"]
_BlockReason = Literal[
    "preview_only",
    "source_invalid",
    "source_infeasible",
    "source_unknown",
    "source_stale",
    "dependency_unknown",
    "verification_not_run",
    "verification_pending",
    "verification_failed",
    "verification_withdrawn",
    "verification_coverage_incomplete",
    "independent_review_missing",
    "release_approval_missing",
    "artifact_stale",
    "artifact_failed",
    "content_hash_mismatch",
]

#: Artifact 域事件名目录（events §2.4）
ARTIFACT_EVENT_NAMES = (
    "artifact_created",
    "artifact_registered",
    "artifact_failed",
    "formal_allowed_changed",
    "delivery_block_changed",
    "artifact_superseded",
    "artifact_verification_state_changed",
    "artifact_download_recorded",
)


class ArtifactCreated(StrictFrozenModel):
    """artifact_created（§2.4）：Descriptor creating＋事件/outbox 同事务。"""

    project_id: Id
    artifact_id: Id
    export_run_id: Id
    lifecycle_state: Literal["creating"]
    delivery_class_at_creation: Literal["preview", "formal"]
    source_run_ids: tuple[Id, ...]
    source_result_ids: tuple[Id, ...]
    layout_revision_id: Id | None
    export_options_ref: Id
    exporter_version: _NonEmpty
    formal_allowed: bool
    delivery_block_reason: _BlockReason | None

    @model_validator(mode="after")
    def _check_eligibility(self) -> ArtifactCreated:
        if self.formal_allowed and self.delivery_block_reason is not None:
            raise ValueError("formal_allowed=true 时 delivery_block_reason=null（events §2.4）")
        if not self.formal_allowed and self.delivery_block_reason is None:
            raise ValueError("formal_allowed=false 时 delivery_block_reason 非空（events §2.4）")
        return self


class ArtifactRegistered(StrictFrozenModel):
    """artifact_registered（§2.4）：原子 rename 后 ready＋索引＋事件同事务。"""

    project_id: Id
    artifact_id: Id
    export_run_id: Id
    file_id: str
    content_sha256: HashHex
    descriptor_ref: Id
    lifecycle_state: Literal["ready"]
    formal_allowed: bool
    delivery_block_reason: _BlockReason | None

    @model_validator(mode="after")
    def _check_eligibility(self) -> ArtifactRegistered:
        if self.formal_allowed and self.delivery_block_reason is not None:
            raise ValueError("formal_allowed=true 时 delivery_block_reason=null（events §2.4）")
        if not self.formal_allowed and self.delivery_block_reason is None:
            raise ValueError("formal_allowed=false 时 delivery_block_reason 非空（events §2.4）")
        return self


class ArtifactFailed(StrictFrozenModel):
    """artifact_failed（§2.4）：failed＋错误＋事件/outbox 同事务。"""

    project_id: Id
    artifact_id: Id
    export_run_id: Id
    lifecycle_state: Literal["failed"]
    error: ErrorEnvelope
    formal_allowed: bool
    delivery_block_reason: _BlockReason


class FormalAllowedChanged(StrictFrozenModel):
    """formal_allowed_changed（§2.4）：布尔值变化时发射。"""

    project_id: Id
    artifact_id: Id
    previous_formal_allowed: bool
    formal_allowed: bool
    reason: _NonEmpty
    evaluation_ref: Id | None
    verification_snapshot_ref: Id | None


class DeliveryBlockChanged(StrictFrozenModel):
    """delivery_block_changed（§2.4）：原因变化时发射。"""

    project_id: Id
    artifact_id: Id
    previous_reason: _BlockReason | None
    delivery_block_reason: _BlockReason | None
    reason: _NonEmpty
    evaluation_ref: Id | None
    verification_snapshot_ref: Id | None


class ArtifactSuperseded(StrictFrozenModel):
    """artifact_superseded（§2.4）：新旧 Descriptor＋资格同事务。"""

    project_id: Id
    artifact_id: Id
    superseding_artifact_id: Id
    export_run_id: Id
    reason: _NonEmpty


class ArtifactVerificationStateChanged(StrictFrozenModel):
    """artifact_verification_state_changed（§2.4）：聚合=VerificationRecord。"""

    verification_record_id: str
    target_type: Literal["formula", "constraint", "condition_mapping", "standard"]
    target_id: str
    target_version: str
    from_state: Literal["not_run", "pending", "verified", "failed", "withdrawn"]
    to_state: Literal["not_run", "pending", "verified", "failed", "withdrawn"]
    evidence_ref: str | None
    actor_id: _NonEmpty
    reason: str


class ArtifactDownloadRecorded(StrictFrozenModel):
    """artifact_download_recorded（§2.4）：允许或拒绝均写审计。"""

    project_id: Id
    artifact_id: Id
    access_kind: Literal["normal_formal", "audit"]
    outcome: Literal["allowed", "denied"]
    delivery_class_at_creation: Literal["preview", "formal"]
    formal_allowed_at_download: bool
    delivery_block_reason: _BlockReason | None
    content_sha256: HashHex
    actor_id: _NonEmpty
    request_id: _NonEmpty
