"""ArtifactDescriptor、NormativeClosure、预览与资格更新命令模型（WP1 S2b）。

输入:  evaluation-verification-artifact-schemas §5（ArtifactDescriptor 逐字段）、
       §5.1（DeliveryBlockReason/PreviewMarker）、§6（交付门与撤回行为——
       本波不实现 formal gate）；hashing §8.4（verification snapshot 消费面）
输出:  ArtifactDescriptor/NormativeClosure/VerificationSnapshotEntry/
       DeliveryBlockReason/PreviewMarker/RetentionPolicyRef/
       ArtifactEligibilityUpdate（资格更新命令模型）
"""

# ══════════════════════════════════════════════════════════════════
# 规格说明（WP1-b1 S2b，2026-11-23；evaluation §5～§6；EV-R08/R09/R11）
#
# 【公开接口】7 名（TOML 登记；check_structure 双向校验）
#   ArtifactDescriptor（§5 廿一字段）：创建事实与当前资格分列——文件字节、
#     content_sha256、来源、export_options、delivery_class_at_creation、
#     supersedes 创建后不可变（frozen 模型结构性保证）；formal_allowed/
#     delivery_block_reason/stale 是按显式当前上下文重评的字段。
#   NormativeClosure：actual_dependency_index_ref/exported_field_ids/
#     required_constraint_refs/coverage_plan_ref/verification_record_refs/
#     verification_snapshot_hash＋entries/unresolved_dependencies（hashing
#     §8.4 快照前像输入；同一份闭包供 run_fingerprint 与 ResultSourceSet
#     同值计算）。
#   VerificationSnapshotEntry：§8.4 entries 行（dependency_key/kind/id/
#     version/content_digest/status/evidence_content_digest）。
#   DeliveryBlockReason：§5.1 十六枚举（枚举扩展走契约变更程序）。
#   PreviewMarker{machine_code,limitations_ref,unverified_dependencies_ref}：
#     machine_code 固定 internal_research_preview。
#   RetentionPolicyRef：保留策略引用最小形状（具体策略 WP5 定）。
#   ArtifactEligibilityUpdate：资格更新命令模型（§5 建议）——只接受
#     formal_allowed/delivery_block_reason/stale 与审计上下文，无文件/
#     来源/创建类别参数（前端不能直接写 formal_allowed）。
#
# 【行为规格】
#   R1 全模型 extra=forbid＋frozen＋strict；lifecycle_state/delivery_class
#      判别必填禁 default；preview 类别必带 PreviewMarker 且 formal_allowed
#      =false（§6.3 第 1 条）；formal_allowed=true ⇔ delivery_block_reason
#      为 null；lifecycle=failed ⇒ error 非 null。
#   R2 不实现 formal gate：三时点判定归 WP5；本模型只承载输入字段。
#   R3 content_sha256（文件字节）与 run_fingerprint（Run 工程语义）分列，
#     互不派生（§5 表）。
#
# 【测试要求】tests/contracts/test_artifact.py（镜像件；字段全集/条件一致/
#   资格更新命令窄面）。
# 【参照】evaluation §5～§6；hashing §8.4；state-machines §5.3
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import StringConstraints, model_validator

from waterprint.contracts.error_catalog import ErrorEnvelope
from waterprint.contracts.run_options import BlobRef, ExportOptions
from waterprint.contracts.schema_common import (
    HashHex,
    Id,
    SchemaVersion,
    StrictFrozenModel,
    Version,
    VersionedSpecRef,
)
from waterprint.contracts.source_set import ResultSourceSet
from waterprint.contracts.verification import (
    UnresolvedDependency,
    VerificationStatus,
)

__all__ = [
    "ArtifactDescriptor",
    "ArtifactEligibilityUpdate",
    "DeliveryBlockReason",
    "NormativeClosure",
    "PreviewMarker",
    "RetentionPolicyRef",
    "VerificationSnapshotEntry",
]

_NonEmpty = Annotated[str, StringConstraints(min_length=1)]

DeliveryBlockReason = Literal[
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


class RetentionPolicyRef(StrictFrozenModel):
    """保留策略引用（§5 表；具体策略 WP5 定，撤回不得静默删除历史文件）。"""

    retention_policy_id: _NonEmpty
    version: Version


class VerificationSnapshotEntry(StrictFrozenModel):
    """验证快照条目（hashing §8.4 entries 行）：证据摘要为原始字节 SHA-256。"""

    dependency_key: _NonEmpty
    kind: Literal[
        "formula", "parameter", "constraint", "condition_mapping", "standard", "data"
    ]
    id: _NonEmpty
    version: Version
    content_digest: HashHex
    status: VerificationStatus
    evidence_content_digest: HashHex | None


class NormativeClosure(StrictFrozenModel):
    """规范闭包（§5 建议＋§8.4 前像输入）：只覆盖实际导出字段与必需约束。"""

    actual_dependency_index_ref: BlobRef
    exported_field_ids: tuple[_NonEmpty, ...]
    required_constraint_refs: tuple[VersionedSpecRef, ...]
    coverage_plan_ref: _NonEmpty
    verification_record_refs: tuple[str, ...]
    verification_snapshot_hash: HashHex
    entries: tuple[VerificationSnapshotEntry, ...]
    unresolved_dependencies: tuple[UnresolvedDependency, ...]

    @model_validator(mode="after")
    def _check_shape(self) -> NormativeClosure:
        if not self.exported_field_ids:
            raise ValueError("exported_field_ids 为非空数组（§5）")
        if len(set(self.exported_field_ids)) != len(self.exported_field_ids):
            raise ValueError("exported_field_ids 必须唯一（§5）")
        entry_keys = [entry.dependency_key for entry in self.entries]
        if len(entry_keys) != len(set(entry_keys)):
            raise ValueError("entries.dependency_key 必须唯一（hashing §8.4）")
        return self


class PreviewMarker(StrictFrozenModel):
    """机器可读预览标识（§5.1）：四重标识的机器面；UI/文件细节归 WP5。"""

    machine_code: Literal["internal_research_preview"]
    limitations_ref: _NonEmpty
    unverified_dependencies_ref: _NonEmpty


class ArtifactDescriptor(StrictFrozenModel):
    """产物描述符（§5）：创建事实冻结；当前资格字段按显式上下文重评。"""

    schema_version: SchemaVersion
    lifecycle_state: Literal["creating", "ready", "failed", "superseded"]
    artifact_id: Id
    file_id: str
    export_run_id: Id
    artifact_type: str
    file_format: str
    source_set: ResultSourceSet
    export_options: ExportOptions
    exporter_version: str
    content_sha256: HashHex
    run_fingerprint: HashHex
    normative_closure: NormativeClosure
    delivery_class_at_creation: Literal["preview", "formal"]
    formal_allowed: bool
    delivery_block_reason: DeliveryBlockReason | None
    stale: bool
    error: ErrorEnvelope | None
    preview: PreviewMarker | None
    retention: RetentionPolicyRef
    supersedes: str | None

    @model_validator(mode="after")
    def _check_eligibility_coupling(self) -> ArtifactDescriptor:
        if self.formal_allowed and self.delivery_block_reason is not None:
            raise ValueError("formal_allowed=true 时 delivery_block_reason 必须为 null（§5）")
        if not self.formal_allowed and self.delivery_block_reason is None:
            raise ValueError("formal_allowed=false 时 delivery_block_reason 非空（§5）")
        if self.delivery_class_at_creation == "preview":
            if self.preview is None:
                raise ValueError("preview 产物必带 PreviewMarker（§5）")
            if self.formal_allowed:
                raise ValueError("preview 类别不允许普通正式下载资格（§6.3）")
        elif self.preview is not None:
            raise ValueError("formal 产物 preview 必须为 null（§5）")
        if self.lifecycle_state == "failed":
            if self.error is None:
                raise ValueError("lifecycle_state=failed 时 error 必填（§5）")
        elif self.lifecycle_state == "ready" and self.error is not None:
            raise ValueError("lifecycle_state=ready 时 error 必须为 null（§5）")
        if self.source_set.kind != "export":
            raise ValueError("source_set.kind 必须为 export（§5 冻结来源）")
        if self.export_options.verification_policy_ref != self.source_set.verification_policy:
            raise ValueError(
                "export_options.verification_policy_ref 与 source_set.verification_policy "
                "须一致（§5）"
            )
        return self


class ArtifactEligibilityUpdate(StrictFrozenModel):
    """资格更新命令（§5 建议；实现定稿名报批）：窄面命令，不含创建事实参数。"""

    artifact_id: Id
    formal_allowed: bool
    delivery_block_reason: DeliveryBlockReason | None
    stale: bool
    reason: _NonEmpty
    evaluation_ref: str | None
    verification_snapshot_ref: str | None
    actor_id: _NonEmpty

    @model_validator(mode="after")
    def _check_coupling(self) -> ArtifactEligibilityUpdate:
        if self.formal_allowed and self.delivery_block_reason is not None:
            raise ValueError("formal_allowed=true 时 delivery_block_reason 必须为 null（§5）")
        if not self.formal_allowed and self.delivery_block_reason is None:
            raise ValueError("formal_allowed=false 时 delivery_block_reason 非空（§5）")
        return self
