"""Run、RunInputSnapshot、RunLease、十二指纹槽与 RunFailure（WP1 S2a）。

输入:  domain-schemas §8（Run 字段表/RunInputSnapshot/RunLease/§8.4 十二
       槽与 kind 适用性/§8.5 RunFailure）；evaluation §460 与 api #17
       （RunCreateRequest 消费面）
输出:  Run 可变控制记录（冻结子对象）；RunInputSnapshot/RunLease/
       RunFingerprintSlots/RunFailure 严格模型；RunCreateRequest
"""

# ══════════════════════════════════════════════════════════════════
# 规格说明（WP1-b1 S2a，2026-11-23；domain §8；X-02/X-21）
#
# 【公开接口】6 名（TOML 登记；check_structure 双向校验）
#   Run：§8.1 廿一字段——kind/输入快照/来源集/指纹槽/幂等键创建后
#     不可变（frozen 子对象承载），控制字段（status/lease/result_id/
#     时间戳/error/取消三元组）随状态机更新（§12.4.3 可变例外，
#     StrictMutableModel）。kind/mode/status 判别必填禁 default。
#   RunInputSnapshot：§8.2 八字段（含 kind_options_ref: BlobRef——
#     解析为 §8.2.1 对应判别分支的校验归服务面）。
#   RunLease：§8.3 五字段（fencing 序号；expires_at 晚于 acquired_at）。
#   RunFingerprintSlots：§8.4 十二槽全键必填（view_hash 恒 null 槽，
#     非 null 拒绝；不适用槽显式 null）＋ kind 适用性矩阵交叉校验。
#   RunFailure：§8.5＝ErrorEnvelope 全字段＋occurred_at（frozen）；
#     不携带 engineering_status。
#   RunCreateRequest：{schema_version,kind,input_snapshot,
#     result_source_set}（domain §8.1/§8.2＋evaluation §460＋api #17
#     推导；幂等键走请求头不入体）——落位本文件（原计划表挂
#     run_options；source_set→run_options 硬依赖会成环 import，
#     主控追认 2026-11-23）。
#
# 【行为规格】
#   R1 全模型 extra=forbid＋strict；frozen 面=快照/租约/指纹槽/
#      RunFailure；Run 用可变基座（validate_assignment）。
#   R2 RunFingerprintSlots kind 矩阵（§8.4 表）：calculate ⇒
#      process/case/condition 必需、design_space/layout/rss/comparison/
#      verification null；explore ⇒ +design_space/comparison 必需、
#      layout/rss/verification null；spatial ⇒ layout/rss 必需、
#      process/design_space/case/condition/comparison/verification
#      null；export ⇒ layout 依赖布局时必需（否则 null）、rss/
#      verification 必需、process/design_space/case/condition/
#      comparison null；四 kind evaluation_hash 均必需、view_hash
#      恒 null。
#   R3 Run 交叉校验（§8.1/§8.2）：kind=calculate/explore ⇒
#      result_source_set=null、design_revision/case_version/
#      condition_plan 非 null、mode=null（explore 除外）；explore ⇒
#      design_space 非 null、mode∈search/scan；spatial ⇒
#      result_source_set 非 null 且 kind=spatial、site_layout 非
#      null；export ⇒ result_source_set 非 null 且 kind=export。
#      run_fingerprint 复核归终态服务（§8.1），不在 load 面。
#   R4 lease 过期处理归状态机（§8.3）；本文件只校验时间序。
#
# 【测试要求】tests/contracts/test_run_schema.py（镜像件；kind 矩阵
#   真值表/快照冻结/view_hash 恒 null 拒绝非 null）。
# 【参照】domain-schemas §8/§12.4；hashing §6.1；evaluation §4.4 表
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import Field, model_validator

from waterprint.contracts.condition_plan import ConditionPlan, DesignSpaceRef
from waterprint.contracts.error_catalog import ErrorEnvelope
from waterprint.contracts.run_options import BlobRef, DependencyVersionRef
from waterprint.contracts.schema_common import (
    CaseVersionRef,
    DesignRevisionRef,
    HashHex,
    Id,
    SchemaVersion,
    SiteLayoutRef,
    StrictFrozenModel,
    StrictMutableModel,
    Timestamp,
)
from waterprint.contracts.source_set import ResultSourceSet

__all__ = [
    "Run",
    "RunCreateRequest",
    "RunFailure",
    "RunFingerprintSlots",
    "RunInputSnapshot",
    "RunLease",
]

_Kind = Literal["calculate", "explore", "spatial", "export"]
_SlotRequirement = dict[str, tuple[tuple[str, bool | None], ...]]


class RunInputSnapshot(StrictFrozenModel):
    """完整冻结输入快照（§8.2）：worker 只能读此快照。"""

    schema_version: SchemaVersion
    design_revision: DesignRevisionRef | None
    design_space: DesignSpaceRef | None
    case_version: CaseVersionRef | None
    condition_plan: ConditionPlan | None
    site_layout: SiteLayoutRef | None
    dependencies: tuple[DependencyVersionRef, ...]
    kind_options_ref: BlobRef


class RunLease(StrictFrozenModel):
    """运行租约（§8.3）：fencing 序号拒绝旧 worker。"""

    lease_id: Id
    lease_generation: Annotated[int, Field(ge=1)]
    worker_id: Annotated[str, Field(min_length=1)]
    acquired_at: Timestamp
    expires_at: Timestamp

    @model_validator(mode="after")
    def _check_expiry(self) -> RunLease:
        if self.expires_at <= self.acquired_at:
            raise ValueError("expires_at 必须晚于 acquired_at（§8.3）")
        return self


class RunFingerprintSlots(StrictFrozenModel):
    """十二指纹槽（§8.4）：前像键集单源=hashing §6.1，本表为 Run 呈现。"""

    schema_version: Literal["run_fingerprint_preimage/v1"]
    kind: _Kind
    process_hash: HashHex | None
    design_space_hash: HashHex | None
    case_hash: HashHex | None
    layout_hash: HashHex | None
    condition_hash: HashHex | None
    evaluation_hash: HashHex
    result_source_set_hash: HashHex | None
    comparison_semantics_hash: HashHex | None
    verification_snapshot_hash: HashHex | None
    view_hash: None

    @model_validator(mode="after")
    def _check_kind_matrix(self) -> RunFingerprintSlots:
        matrix: _SlotRequirement = {
            "calculate": (
                ("process_hash", True), ("design_space_hash", False),
                ("case_hash", True), ("layout_hash", False),
                ("condition_hash", True), ("result_source_set_hash", False),
                ("comparison_semantics_hash", False),
                ("verification_snapshot_hash", False),
            ),
            "explore": (
                ("process_hash", True), ("design_space_hash", True),
                ("case_hash", True), ("layout_hash", False),
                ("condition_hash", True), ("result_source_set_hash", False),
                ("comparison_semantics_hash", True),
                ("verification_snapshot_hash", False),
            ),
            "spatial": (
                ("process_hash", False), ("design_space_hash", False),
                ("case_hash", False), ("layout_hash", True),
                ("condition_hash", False), ("result_source_set_hash", True),
                ("comparison_semantics_hash", False),
                ("verification_snapshot_hash", False),
            ),
            "export": (
                ("process_hash", False), ("design_space_hash", False),
                ("case_hash", False), ("layout_hash", None),  # 依赖布局时必需
                ("condition_hash", False), ("result_source_set_hash", True),
                ("comparison_semantics_hash", False),
                ("verification_snapshot_hash", True),
            ),
        }
        for slot, required in matrix[self.kind]:
            value = getattr(self, slot)
            if required is True and value is None:
                raise ValueError(f"kind={self.kind} 时 {slot} 必需（不得为 null，§8.4）")
            if required is False and value is not None:
                raise ValueError(f"kind={self.kind} 时 {slot} 必须为 null（§8.4）")
        return self


class RunFailure(ErrorEnvelope):
    """Run 终态失败持久形态（§8.5）：ErrorEnvelope 全字段＋occurred_at。"""

    occurred_at: Timestamp


class Run(StrictMutableModel):
    """Run 控制记录（§8.1）：冻结子对象创建后不可变；控制字段随状态机更新。"""

    schema_version: SchemaVersion
    run_id: Id
    project_id: Id
    kind: _Kind
    mode: Literal["search", "scan"] | None
    status: Literal["created", "queued", "running", "succeeded", "failed", "cancelled"]
    input_snapshot: RunInputSnapshot
    result_source_set: ResultSourceSet | None
    fingerprint_slots: RunFingerprintSlots
    run_fingerprint: HashHex
    idempotency_key: Annotated[str, Field(min_length=1)]
    lease: RunLease | None
    result_id: Id | None
    created_at: Timestamp
    queued_at: Timestamp | None
    started_at: Timestamp | None
    finished_at: Timestamp | None
    error: RunFailure | None
    cancel_requested_at: Timestamp | None
    cancel_requested_by: str | None
    cancel_reason: str | None

    @model_validator(mode="after")
    def _check_kind_consistency(self) -> Run:
        if self.fingerprint_slots.kind != self.kind:
            raise ValueError("fingerprint_slots.kind 必须与 Run.kind 相同（§8.4）")
        _check_snapshot_for_kind(self.kind, self.input_snapshot)
        if self.kind in ("calculate", "explore"):
            if self.result_source_set is not None:
                raise ValueError(f"kind={self.kind} 时 result_source_set 必须为 null（§8.1）")
            if self.kind == "explore":
                if self.mode is None:
                    raise ValueError("kind=explore 时 mode 必填 search/scan（§8.1）")
            elif self.mode is not None:
                raise ValueError("kind=calculate 时 mode 必须为 null（§8.1）")
        else:
            _check_source_set_for_kind(self.kind, self.result_source_set)
            if self.mode is not None:
                raise ValueError(f"kind={self.kind} 时 mode 必须为 null（§8.1）")
        return self


def _check_snapshot_for_kind(kind: str, snapshot: RunInputSnapshot) -> None:
    """§8.2 快照按 kind 的必需性（calculate/explore 三件套＋explore 空间）。"""
    if kind in ("calculate", "explore"):
        for field_name in ("design_revision", "case_version", "condition_plan"):
            if getattr(snapshot, field_name) is None:
                raise ValueError(f"kind={kind} 时 input_snapshot.{field_name} 必需（§8.2）")
        if kind == "explore" and snapshot.design_space is None:
            raise ValueError("kind=explore 时 input_snapshot.design_space 必需（§8.2）")
    elif kind == "spatial" and snapshot.site_layout is None:
        raise ValueError("kind=spatial 时 input_snapshot.site_layout 必需（§8.2）")


def _check_source_set_for_kind(
    kind: str, source_set: ResultSourceSet | None
) -> None:
    """§8.1 来源集按 kind 的必需性与一致性。"""
    if source_set is None:
        raise ValueError(f"kind={kind} 时 result_source_set 必需（§8.1）")
    if source_set.kind != kind:
        raise ValueError("result_source_set.kind 必须与 kind 一致（§8.1）")


class RunCreateRequest(StrictFrozenModel):
    """Run 创建请求（domain §8.1/§8.2＋evaluation §460＋api #17 推导）。

    幂等键经请求头携带（api #17），不入请求体；服务端由本请求冻结
    input_snapshot 与 result_source_set 并计算 run_fingerprint。
    """

    schema_version: SchemaVersion
    kind: _Kind
    input_snapshot: RunInputSnapshot
    result_source_set: ResultSourceSet | None

    @model_validator(mode="after")
    def _check_kind_consistency(self) -> RunCreateRequest:
        _check_snapshot_for_kind(self.kind, self.input_snapshot)
        if self.kind in ("calculate", "explore"):
            if self.result_source_set is not None:
                raise ValueError(f"kind={self.kind} 时 result_source_set 必须为 null（§8.1）")
        else:
            _check_source_set_for_kind(self.kind, self.result_source_set)
        return self
