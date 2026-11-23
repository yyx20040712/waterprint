"""result content/source set/verification snapshot 三个摘要函数（WP1 S2b）。

输入:  hashing §8.1（ResultSourceSet 前像投影——source_set._build_preimage
       单源复用）、§8.2（result_content_digest 前像）、§8.4（verification
       snapshot 前像）；result/artifact/verification 模型
输出:  compute_result_content_digest/compute_result_source_set_hash/
       compute_verification_snapshot_hash（域分离 SHA-256）
"""

# ══════════════════════════════════════════════════════════════════
# 规格说明（WP1-b1 S2b，2026-11-23；hashing §8.2/§8.4；H-R11/H-R12/R14）
#
# 【公开接口】3 名（TOML 登记；check_structure 双向校验）
#   compute_result_content_digest(value, actual_dependency_index)
#     -> DigestResult：域 result_content.<result_type>；前像
#     {schema_version:"result_content_preimage/v1", result_kind, payload}。
#     payload=不可变 Result 的工程语义内容（content 分支 dump）＋
#     actual_dependency_index 语义投影（§8.2 第 2 条：先经严格模型校验，
#     投影掉 run_id/result_id，保留 dependencies/field_dependencies/
#     unresolved_dependencies 并记录 BlobRef content_digest/schema_version）。
#     排除信封数据库 ID、Run 状态、时间、路径、worker/lease、stale、
#     ViewState、当前 formal_allowed/verification 状态（信封字段结构性
#     不入 payload）。
#   compute_result_source_set_hash(value) -> DigestResult：域
#     result_source_set.<kind>；前像复用 source_set 模块的 §8.1 投影
#     （sources 三键按 role 排序、layout_hash/condition_hash/options/
#     verification_policy/verification_snapshot_hash）。
#   compute_verification_snapshot_hash(value: NormativeClosure)
#     -> DigestResult：域 verification_snapshot；前像（§8.4）=
#     exported_field_ids＋required_constraint_refs（三键排序）＋entries
#     （按 dependency_key 排序；status 五值；evidence_content_digest=
#     原始字节 SHA-256）＋unresolved_dependencies。排除 verification
#     数据库 ID、执行/复核时间、审计事件 ID、路径与撤回事务元数据。
#     Run 前像与 ResultSourceSet 的同名字段必须由同一份闭包计算且值相等
#     （调用方接线执法，§8.4 第 2 条）。
#
# 【行为规格】
#   R1 摘要唯一入口=hash_semantic；本层无 hashlib 调用。
#   R2 数值必须已量化（EngineeringQuantity 模型面保证）。
#
# 【测试要求】tests/contracts/test_result_fingerprints.py（三摘要域分离/
#   来源内容不变性/快照排序）。
# 【参照】hashing §8；source_set §8.1 投影；artifact NormativeClosure
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

from typing import Any

from waterprint.contracts.artifact import NormativeClosure
from waterprint.contracts.canonical_json import DigestResult, HashDomain, hash_semantic
from waterprint.contracts.result import Result
from waterprint.contracts.source_set import ResultSourceSet, _build_preimage
from waterprint.contracts.verification import ActualDependencyIndex

__all__ = [
    "compute_result_content_digest",
    "compute_result_source_set_hash",
    "compute_verification_snapshot_hash",
]


def _dependency_index_projection(
    blob_digest: str, blob_schema_version: str, index: ActualDependencyIndex
) -> dict[str, Any]:
    """§8.2 第 2 条：BlobRef 摘要记录＋校验后的语义投影（去 run_id/result_id）。"""
    return {
        "blob": {"content_digest": blob_digest, "schema_version": blob_schema_version},
        "dependencies": [
            {
                "dependency_key": entry.dependency_key,
                "kind": entry.kind,
                "id": entry.id,
                "version": entry.version,
                "content_digest": entry.content_digest,
                "registry_version": entry.registry_version,
                "unit_definition_hash": entry.unit_definition_hash,
            }
            for entry in sorted(index.dependencies, key=lambda e: e.dependency_key)
        ],
        "field_dependencies": [
            {
                "field_id": field.field_id,
                "dependency_keys": list(field.dependency_keys),
            }
            for field in sorted(index.field_dependencies, key=lambda f: f.field_id)
        ],
        "unresolved_dependencies": [
            {
                "declared_id": unresolved.declared_id,
                "kind": unresolved.kind,
                "reason": unresolved.reason,
            }
            for unresolved in sorted(index.unresolved_dependencies, key=lambda u: u.declared_id)
        ],
    }


def compute_result_content_digest(
    value: Result, actual_dependency_index: ActualDependencyIndex
) -> DigestResult:
    """单 Result 内容摘要（hashing §8.2）：域 result_content.<kind>。"""
    payload: dict[str, Any] = {"content": value.content.model_dump(mode="json")}
    if value.result_type == "calculate":
        blob = value.content.actual_dependency_index  # type: ignore[union-attr]
        payload["actual_dependency_index"] = _dependency_index_projection(
            blob.content_digest, blob.schema_version, actual_dependency_index
        )
    else:
        payload["actual_dependency_index"] = None
    preimage = {
        "schema_version": "result_content_preimage/v1",
        "result_kind": value.result_type,
        "payload": payload,
    }
    return hash_semantic(HashDomain("result_content", value.result_type), preimage)


def compute_result_source_set_hash(value: ResultSourceSet) -> DigestResult:
    """来源集摘要（hashing §8.1）：域 result_source_set.<kind>。"""
    return hash_semantic(
        HashDomain("result_source_set", value.kind), _build_preimage(value)
    )


def compute_verification_snapshot_hash(value: NormativeClosure) -> DigestResult:
    """export 验证快照摘要（hashing §8.4）：域 verification_snapshot。"""
    preimage = {
        "schema_version": "verification_snapshot_preimage/v1",
        "exported_field_ids": sorted(value.exported_field_ids),
        "required_constraint_refs": [
            {"spec_key": ref.spec_key, "version": ref.version, "spec_hash": ref.spec_hash}
            for ref in sorted(
                value.required_constraint_refs,
                key=lambda r: (r.spec_key, r.version, r.spec_hash),
            )
        ],
        "entries": [
            {
                "dependency_key": entry.dependency_key,
                "kind": entry.kind,
                "id": entry.id,
                "version": entry.version,
                "content_digest": entry.content_digest,
                "status": entry.status,
                "evidence_content_digest": entry.evidence_content_digest,
            }
            for entry in sorted(value.entries, key=lambda e: e.dependency_key)
        ],
        "unresolved_dependencies": [
            {
                "declared_id": unresolved.declared_id,
                "kind": unresolved.kind,
                "reason": unresolved.reason,
            }
            for unresolved in sorted(value.unresolved_dependencies, key=lambda u: u.declared_id)
        ],
    }
    return hash_semantic(HashDomain("verification_snapshot"), preimage)
