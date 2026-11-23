"""compute_run_fingerprint 与 compute_comparison_semantics_hash（WP1 S2b）。

输入:  hashing §6.1（十二槽前像与四 kind null 矩阵）、§6.2（禁入字段）、
       §6.3（幂等键分离）、§7（comparison_semantics_hash 前像）；
       run_schema.RunFingerprintSlots（S2a 十二槽 kind 矩阵执法）
输出:  RunSemanticContext/TerminalEvaluationContext 上下文模型；
       compute_run_fingerprint/compute_comparison_semantics_hash
"""

# ══════════════════════════════════════════════════════════════════
# 规格说明（WP1-b1 S2b，2026-11-23；hashing §6～§7；H-R07/H-R09/H-R10）
#
# 【公开接口】4 名（TOML 登记；check_structure 双向校验）
#   RunSemanticContext{schema_version,kind,slots}：slots=RunFingerprintSlots
#     （复用 S2a 十二槽 kind null 矩阵执法——不适用槽显式 null、view_hash
#     恒 null、kind 与 slots.kind 一致）。
#   compute_run_fingerprint(context) -> DigestResult：域 run_fingerprint.
#     <kind>；前像=十二键全槽对象（§6.1 表逐键）；终态复核比对 value，
#     不一致报 run_fingerprint_mismatch（执法归 WP2 终态服务）。
#   TerminalEvaluationContext{schema_version,terminal_evaluation}：
#     共同终评语义上下文（§7 前像根）。
#   compute_comparison_semantics_hash(context) -> DigestResult：域
#     comparison_semantics_hash；前像只绑定共同终评语义（引擎/公式/
#     参数/约束/工况映射/数据包/指标定义），排除搜索算法、预算、采样
#     顺序/种子、偏好权重、视图与导出选项。
#
# 【行为规格】
#   R1 禁入（§6.2）：数据库 run/result/project/version ID、时间戳、路径、
#      随机请求/幂等 ID、worker/lease、状态迁移、ViewState、项目显示名、
#      当前 verification/formal_allowed 状态——经类型化槽对象结构性排除。
#   R2 幂等键不参与任何工程哈希（§6.3 分离契约）。
#   R3 相同 fingerprint 表示同一契约版本下执行语义等价，不自动授权
#      复用 Result（缓存策略归 WP2）。
#
# 【测试要求】tests/contracts/test_run_fingerprint.py（四 kind 十二槽
#   null 矩阵＋F02 同基准不同 DesignSpace 反例＋易变字段不变）。
# 【参照】hashing §6～§7；domain §8.4
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

from typing import Literal

from pydantic import model_validator

from waterprint.contracts.canonical_json import DigestResult, HashDomain, hash_semantic
from waterprint.contracts.preimages_context import TerminalEvaluationSemantics
from waterprint.contracts.run_schema import RunFingerprintSlots
from waterprint.contracts.schema_common import StrictFrozenModel, VersionedSpecRef

__all__ = [
    "RunSemanticContext",
    "TerminalEvaluationContext",
    "compute_comparison_semantics_hash",
    "compute_run_fingerprint",
]


class RunSemanticContext(StrictFrozenModel):
    """run_fingerprint 上下文（hashing §12.1 签名正典名）。"""

    schema_version: Literal["run_fingerprint_preimage/v1"]
    kind: Literal["calculate", "explore", "spatial", "export"]
    slots: RunFingerprintSlots

    @model_validator(mode="after")
    def _check_kind(self) -> RunSemanticContext:
        if self.slots.kind != self.kind:
            raise ValueError("slots.kind 必须与上下文 kind 相同（hashing §6.1）")
        return self


class TerminalEvaluationContext(StrictFrozenModel):
    """共同终评语义上下文（hashing §7 前像根）。"""

    schema_version: Literal["comparison_semantics_preimage/v1"]
    terminal_evaluation: TerminalEvaluationSemantics


def compute_run_fingerprint(context: RunSemanticContext) -> DigestResult:
    """十二槽前像 → run_fingerprint.<kind> 域摘要（hashing §6.1）。"""
    preimage = context.slots.model_dump(mode="json")
    return hash_semantic(HashDomain("run_fingerprint", context.kind), preimage)


def _spec_sort_key(ref: VersionedSpecRef) -> tuple[str, str, str]:
    return (ref.spec_key, ref.version, ref.spec_hash)


def _ref_projection(ref: VersionedSpecRef) -> dict[str, str]:
    return {"spec_key": ref.spec_key, "version": ref.version, "spec_hash": ref.spec_hash}


def compute_comparison_semantics_hash(context: TerminalEvaluationContext) -> DigestResult:
    """共同终评语义前像 → comparison_semantics_hash 域摘要（hashing §7）。"""
    semantics = context.terminal_evaluation
    preimage = {
        "schema_version": "comparison_semantics_preimage/v1",
        "terminal_evaluation": {
            "engine": semantics.engine.model_dump(mode="json"),
            "formula_specs": [
                _ref_projection(r)
                for r in sorted(semantics.formula_specs, key=_spec_sort_key)
            ],
            "parameter_specs": [
                _ref_projection(r)
                for r in sorted(semantics.parameter_specs, key=_spec_sort_key)
            ],
            "constraint_specs": [
                _ref_projection(r)
                for r in sorted(semantics.constraint_specs, key=_spec_sort_key)
            ],
            "condition_mapping_specs": [
                {"spec_key": r.spec_key, "version": r.version, "spec_hash": r.spec_hash}
                for r in sorted(
                    semantics.condition_mapping_specs,
                    key=lambda r: (r.spec_key, r.version, r.spec_hash),
                )
            ],
            "data_packages": [
                ref.model_dump(mode="json")
                for ref in sorted(
                    semantics.data_packages,
                    key=lambda r: (r.key, r.version, r.content_digest),
                )
            ],
            "metric_evaluation_definitions": [
                {"spec_key": r.spec_key, "version": r.version, "spec_hash": r.spec_hash}
                for r in sorted(
                    semantics.metric_evaluation_definitions,
                    key=lambda r: (r.spec_key, r.version, r.spec_hash),
                )
            ],
        },
    }
    return hash_semantic(HashDomain("comparison_semantics_hash"), preimage)
