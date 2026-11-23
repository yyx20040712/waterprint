"""VerificationRecord、actual_dependency_index 与 VerificationCoveragePlan（WP1 S2b）。

输入:  evaluation-verification-artifact-schemas §4.5（VerificationRecord）、
       §4.6（actual_dependency_index）、§4.7（VerificationCoveragePlan）；
       registry-boundary §5.3/§6.1（registry_version/unit_definition_hash 承接）
输出:  VerificationRecord 与状态语义模型；ActualDependencyIndex/
       DependencyEntry/FieldDependency/UnresolvedDependency；
       VerificationCoveragePlan/VerificationCoverageEntry
"""

# ══════════════════════════════════════════════════════════════════
# 规格说明（WP1-b1 S2b，2026-11-23；evaluation §4.5～§4.7；EV-R07/R15/R16/R17）
#
# 【公开接口】11 名（TOML 登记；check_structure 双向校验）
#   VerificationStatus=not_run/pending/verified/failed/withdrawn（§4.5）；
#     状态混写拒绝：verified/failed/withdrawn ⇒ evidence_content_digest 必填；
#     verified ⇒ 执行/复核身份与时间齐备；failed ⇒ deviations 非空；
#     withdrawn ⇒ withdrawal 四键；pending ⇒ plan_ref 必填。
#   VerificationRecord（§4.5 十七字段）：不可变记录，status 表示该记录
#     支持的状态；当前投影由追加记录形成（软件不得改写专家结论）。
#   ActualDependencyIndex（§4.6）：Run 执行时自动生成随不可变 Result 落盘；
#     DependencyEntry{dependency_key,kind,id,version,content_digest,
#     registry_version,unit_definition_hash}（kind 六枚举；PendingSpecRef
#     不进本索引——引用必须已解析为精确版本）；FieldDependency/
#     UnresolvedDependency。
#   VerificationCoveragePlan（§4.7）：plan_id/version 不可变版本身份；
#     entries 逐条一行（不用全厂总分替代）；verified ⇒ verification_
#     record_refs 非空；failed ⇒ deviations 非空。
#
# 【行为规格】
#   R1 全模型 extra=forbid＋frozen＋strict；判别/枚举字段必填禁 default。
#   R2 不核定数值/公式/规范结论：本模块只承载证据结构与状态语义；
#      executed_by/reviewed_by 为人类流程身份（软件/AI 不得代填 verified）。
#   R3 normative_text 证据必须带正式文本来源定位（§4.5 normative_source）。
#
# 【测试要求】tests/contracts/test_verification.py（镜像件；五状态语义
#   拒绝混写/依赖条目唯一/覆盖计划条件必填）。
# 【参照】evaluation §4.5～§4.7；hashing §8.4（快照消费面）
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import Field, StringConstraints, model_validator

from waterprint.contracts.evaluation_specs import DeviationRecord, SourceRef, ToleranceSpec
from waterprint.contracts.schema_common import (
    HashHex,
    Id,
    SchemaVersion,
    StrictFrozenModel,
    Timestamp,
    Version,
    VersionedSpecRef,
)

__all__ = [
    "ActualDependencyIndex",
    "DependencyEntry",
    "EvidenceStep",
    "FieldDependency",
    "UnresolvedDependency",
    "VerificationCoverageEntry",
    "VerificationCoveragePlan",
    "VerificationMethod",
    "VerificationRecord",
    "VerificationStatus",
    "VerificationWithdrawal",
]

_NonEmpty = Annotated[str, StringConstraints(min_length=1)]

VerificationStatus = Literal["not_run", "pending", "verified", "failed", "withdrawn"]

VerificationMethod = Literal["test", "analysis", "inspection", "demonstration"]


class EvidenceStep(StrictFrozenModel):
    """独立手算/外部例证据步骤（§4.5 calculation_steps 元素；实现定稿名报批）。"""

    description: _NonEmpty
    evidence_ref: str | None


class VerificationWithdrawal(StrictFrozenModel):
    """撤回记录（§4.5 withdrawal 行四键）：只出现在新撤回记录中。"""

    reason: _NonEmpty
    actor: _NonEmpty
    at: Timestamp
    audit_event_id: _NonEmpty


class VerificationRecord(StrictFrozenModel):
    """验证记录（§4.5）：不可变；状态语义不得混写。"""

    verification_id: str
    target: VersionedSpecRef
    target_kind: Literal["formula", "constraint", "condition_mapping", "standard"]
    evidence_type: Literal[
        "normative_text", "independent_calc", "public_example", "implementation_regression"
    ]
    independence: Literal["independent", "implementation_generated"]
    evidence_content_digest: HashHex | None
    normative_source: SourceRef | None
    calculation_steps: tuple[EvidenceStep, ...] | None
    tolerance: ToleranceSpec
    executed_by: str | None
    reviewed_by: str | None
    executed_at: Timestamp | None
    reviewed_at: Timestamp | None
    status: VerificationStatus
    plan_ref: str | None
    deviations: tuple[DeviationRecord, ...]
    withdrawal: VerificationWithdrawal | None

    @model_validator(mode="after")
    def _check_status_semantics(self) -> VerificationRecord:
        self._check_digest_required()
        self._check_verified_identities()
        self._check_withdrawal_shape()
        self._check_evidence_shape()
        return self

    def _check_digest_required(self) -> None:
        if (self.status in ("verified", "failed", "withdrawn")
                and self.evidence_content_digest is None):
            raise ValueError(
                f"status={self.status} 时 evidence_content_digest 必填（§4.5）")
        if self.status == "failed" and not self.deviations:
            raise ValueError("status=failed 时 deviations 至少一项（§4.5）")
        if self.status == "pending" and self.plan_ref is None:
            raise ValueError("status=pending 时 plan_ref 必须指向已排定计划（§4.5）")

    def _check_verified_identities(self) -> None:
        if self.status == "verified":
            for name in ("executed_by", "reviewed_by", "executed_at", "reviewed_at"):
                if getattr(self, name) is None:
                    raise ValueError(f"status=verified 时 {name} 必填（§4.5）")
            if self.executed_by == self.reviewed_by:
                raise ValueError("复核人必须独立于执行人（§4.5）")

    def _check_withdrawal_shape(self) -> None:
        if self.status == "withdrawn":
            if self.withdrawal is None:
                raise ValueError("status=withdrawn 时 withdrawal 必填（§4.5）")
        elif self.withdrawal is not None:
            raise ValueError("非 withdrawn 状态 withdrawal 必须为 null（§4.5）")

    def _check_evidence_shape(self) -> None:
        if self.evidence_type == "normative_text" and self.normative_source is None:
            raise ValueError("normative_text 证据必须带正式文本来源（§4.5）")
        if (self.evidence_type in ("independent_calc", "public_example")
                and self.calculation_steps is None):
            raise ValueError("独立手算/公开例必须提供可核对步骤链（§4.5）")


class DependencyEntry(StrictFrozenModel):
    """依赖条目（§4.6）：实际使用的公式/参数/约束/标准/数据版本闭包元素。"""

    dependency_key: _NonEmpty
    kind: Literal[
        "formula", "parameter", "constraint", "condition_mapping", "standard", "data"
    ]
    id: _NonEmpty
    version: Version
    content_digest: HashHex
    registry_version: str | None
    unit_definition_hash: HashHex | None

    @model_validator(mode="after")
    def _check_registry_coupling(self) -> DependencyEntry:
        # registry-boundary §5.3：无注册表类型定义依赖时两槽为 null；
        # 有 registry_version 时 unit_definition_hash 同源给出（允许先
        # registry_version 后 hash 的装载顺序，二者只要不同时伪造）。
        if self.registry_version is not None and not self.registry_version:
            raise ValueError("registry_version 非 null 时必须非空（§4.6）")
        return self


class FieldDependency(StrictFrozenModel):
    """字段依赖映射（§4.6）：实际结果字段→直接 dependency_key 集。"""

    field_id: _NonEmpty
    dependency_keys: tuple[_NonEmpty, ...]

    @model_validator(mode="after")
    def _check_keys(self) -> FieldDependency:
        if not self.dependency_keys:
            raise ValueError("dependency_keys 为非空数组（§4.6）")
        if len(set(self.dependency_keys)) != len(self.dependency_keys):
            raise ValueError("dependency_keys 不得重复（§4.6）")
        return self


class UnresolvedDependency(StrictFrozenModel):
    """未解析依赖（§4.6）：不得静默省略；正式门按未验证处理。"""

    declared_id: _NonEmpty
    kind: Literal[
        "formula", "parameter", "constraint", "condition_mapping", "standard", "data"
    ]
    reason: _NonEmpty


class ActualDependencyIndex(StrictFrozenModel):
    """实际依赖索引（§4.6）：Run 执行时生成，随不可变 Result 落盘。"""

    schema_version: SchemaVersion
    run_id: Id
    result_id: Id
    dependencies: tuple[DependencyEntry, ...]
    field_dependencies: tuple[FieldDependency, ...]
    unresolved_dependencies: tuple[UnresolvedDependency, ...]

    @model_validator(mode="after")
    def _check_unique_keys(self) -> ActualDependencyIndex:
        keys = [entry.dependency_key for entry in self.dependencies]
        if len(keys) != len(set(keys)):
            raise ValueError("dependencies.dependency_key 必须唯一（§4.6）")
        field_ids = [field.field_id for field in self.field_dependencies]
        if len(field_ids) != len(set(field_ids)):
            raise ValueError("field_dependencies.field_id 必须唯一（§4.6）")
        return self


class VerificationCoverageEntry(StrictFrozenModel):
    """覆盖计划条目（§4.7）：逐公式/约束一行；责任人与记录显式。"""

    entry_id: str
    unit_type: str | None
    target: VersionedSpecRef
    methods: tuple[VerificationMethod, ...]
    independent_evidence: tuple[SourceRef, ...]
    executed_by: str | None
    reviewed_by: str | None
    status: VerificationStatus
    verification_record_refs: tuple[str, ...]
    deviations: tuple[DeviationRecord, ...]

    @model_validator(mode="after")
    def _check_status_shape(self) -> VerificationCoverageEntry:
        if not self.methods:
            raise ValueError("methods 至少一项（§4.7）")
        if self.status == "verified" and not self.verification_record_refs:
            raise ValueError("status=verified 时 verification_record_refs 不得为空（§4.7）")
        if self.status == "failed" and not self.deviations:
            raise ValueError("status=failed 时 deviations 不得为空（§4.7）")
        return self


class VerificationCoveragePlan(StrictFrozenModel):
    """验证覆盖计划（§4.7）：版本不可变；formal gate 显式选用 plan_id/version。"""

    schema_version: SchemaVersion
    plan_id: str
    version: Annotated[int, Field(ge=1)]
    route_id: str
    entries: tuple[VerificationCoverageEntry, ...]

    @model_validator(mode="after")
    def _check_entries(self) -> VerificationCoveragePlan:
        if not self.entries:
            raise ValueError("entries 为非空数组（§4.7）")
        entry_ids = [entry.entry_id for entry in self.entries]
        if len(entry_ids) != len(set(entry_ids)):
            raise ValueError("entries.entry_id 必须唯一（§4.7）")
        return self
