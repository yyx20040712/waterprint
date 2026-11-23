"""ResultRef、ResultSourceSet、SourceRepository Protocol 与三色防环（WP1 S2a）。

输入:  hashing §8.1（ResultSourceSet 字段表/ResultRef/SourceResultRef）、
       §8.3（校验时点、错误与三色防环算法）、§12.1（正典签名）；
       domain §8.1 末（role 枚举登记：calculate/spatial）
输出:  ResultRef/SourceResultRef/ResultSourceSet 严格模型；
       SourceRepository Protocol；validate_result_source_set 显式来源
       校验与三色防环；SourceSetValidationError 领域异常
"""

# ══════════════════════════════════════════════════════════════════
# 规格说明（WP1-b1 S2a，2026-11-23；hashing §8.1/§8.3/§12.1）
#
# 【公开接口】6 名（TOML 登记；check_structure 双向校验）
#   ResultRef{run_id,result_id,run_fingerprint,result_content_digest}：
#     hashing §8.1 单源定义；ID 仅显式解析，两个摘要防漂移。
#   SourceResultRef{role,run_id,result_id,run_fingerprint,
#     result_content_digest}：role+ResultRef；role 限 domain §8.1 末
#     登记枚举 calculate/spatial（未登记值=source_role_invalid）。
#   ResultSourceSet：§8.1 十一字段表（kind=spatial/export 判别、
#     spatial_options/export_options 互斥、verification_policy=
#     BlobRef、layout_hash 与 layout_ref 冻结值一致等交叉校验）。
#   SourceRepository Protocol：all_run_source_edges()/get_explicit_
#     result()——WP1 测试用内存 fake（implementation-plan §6.1）；
#     记录值 _SourceResultRecord 由仓库侧保证已按冻结快照重算
#     （recompute_run_fingerprint/recompute_result_content_digest 归
#     S2b run_fingerprint/result_fingerprints，本批经记录值承载）。
#   validate_result_source_set(candidate_run_id,value,repository)：
#     §8.3 伪代码逐条——显式存在/同项目/Run succeeded+Result 不可变/
#     指纹与内容摘要相等/自引用拒绝/三色 DFS 防环；返回规范化前像
#     JsonObject（canonical 化与摘要归 S2b compute_result_source_set_
#     hash）。
#   SourceSetValidationError：code/message/path（hashing §12.1 异常族）。
#
# 【行为规格】
#   R1 全模型 extra=forbid＋frozen＋strict；kind/role 判别必填禁
#      default；禁止 latest/current 选择器字段（结构面由封闭字段集
#      保证，§8.3 require no selector）。
#   R2 错误码=error_catalog 已登记 source_* 族（§8.3 表）；防环三色
#      语义（visiting/done）不得改变，可用显式栈。
#   R3 指纹/内容摘要复核经仓库记录值承载（S2b 落地重算函数后由
#      仓库实现接线，接口零改）。
#   R4 深不可变容器：sources/dependencies 等 tuple 化。
#
# 【测试要求】tests/contracts/test_source_set.py（镜像件；含来源环/
#   自引用/隐式 latest/role 重复负夹具——SOURCE 域 S01～S06 的 Schema 面）。
# 【参照】hashing §8.1/§8.3/§12.1；domain §8.1 末；spatial §3.3
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Final, Literal, Protocol

from pydantic import model_validator

from waterprint.contracts.run_options import BlobRef, ExportOptions, SpatialOptions
from waterprint.contracts.schema_common import (
    ConditionPlanRef,
    HashHex,
    Id,
    SiteLayoutRef,
    StrictFrozenModel,
)

__all__ = [
    "ResultRef",
    "ResultSourceSet",
    "SourceRepository",
    "SourceResultRef",
    "SourceSetValidationError",
    "validate_result_source_set",
]

_ROLES = ("calculate", "spatial")  # domain §8.1 末登记枚举（Schema 侧正典）
# 三色标记（hashing §8.3 伪代码 color 语义）：visiting=1、done=2
_VISITING: Final[int] = 1
_DONE: Final[int] = 2


class SourceSetValidationError(Exception):
    """来源集校验拒绝（hashing §12.1）：code/message/path。"""

    def __init__(self, code: str, message: str, path: str = "") -> None:
        super().__init__(f"[{code}] path={path!r} {message}")
        self.code = code
        self.message = message
        self.path = path


class ResultRef(StrictFrozenModel):
    """单个 Result 显式引用（hashing §8.1）：四键单源定义。"""

    run_id: Id
    result_id: Id
    run_fingerprint: HashHex
    result_content_digest: HashHex


class SourceResultRef(StrictFrozenModel):
    """带角色的来源引用（hashing §8.1）：role 唯一语义，不以数组位置暗示。"""

    role: Literal["calculate", "spatial"]
    run_id: Id
    result_id: Id
    run_fingerprint: HashHex
    result_content_digest: HashHex


class _SourceResultRecord(StrictFrozenModel):
    """仓库侧显式来源记录（私有）：字段值由仓库保证按冻结快照重算。"""

    project_id: Id
    result_run_id: Id
    run_succeeded: bool
    result_immutable: bool
    run_fingerprint: HashHex
    result_content_digest: HashHex


class SourceRepository(Protocol):
    """显式来源仓库接口（hashing §8.3；WP1 测试用内存 fake）。"""

    def all_run_source_edges(self) -> Mapping[str, Sequence[str]]:
        """全图 run_id → 其来源 run_id 列表（防环遍历输入）。"""
        ...

    def get_explicit_result(
        self, run_id: str, result_id: str
    ) -> _SourceResultRecord | None:
        """按显式 ID 取已提交不可变 Result 记录；不存在返回 None。"""
        ...


class ResultSourceSet(StrictFrozenModel):
    """显式冻结来源集（hashing §8.1 十一字段表）。"""

    schema_version: Literal["result_source_set_preimage/v1"]
    kind: Literal["spatial", "export"]
    project_id: Id
    sources: tuple[SourceResultRef, ...]
    layout_ref: SiteLayoutRef | None
    layout_hash: HashHex | None
    condition_plan_ref: ConditionPlanRef | None
    spatial_options: SpatialOptions | None
    export_options: ExportOptions | None
    verification_policy: BlobRef
    verification_snapshot_hash: HashHex | None

    @model_validator(mode="after")
    def _check_cross_fields(self) -> ResultSourceSet:
        roles = [source.role for source in self.sources]
        if not self.sources:
            raise ValueError("sources 不得为空（hashing §8.3）")
        if len(set(roles)) != len(roles):
            raise ValueError("sources.role 在同一来源集内必须唯一（hashing §8.1）")
        self._check_layout_coupling()
        self._check_kind_options(roles)
        if self.export_options is not None and (
            self.export_options.verification_policy_ref != self.verification_policy
        ):
            raise ValueError(
                "ExportOptions.verification_policy_ref 必须与 verification_policy 指向同一对象"
                "（hashing §8.1）"
            )
        return self

    def _check_layout_coupling(self) -> None:
        if self.layout_ref is not None:
            if self.layout_hash != self.layout_ref.layout_hash:
                raise ValueError(
                    "layout_hash 必须与 layout_ref 冻结的 layout_hash 一致（hashing §8.1）"
                )
        elif self.layout_hash is not None:
            raise ValueError("layout_ref=null 时 layout_hash 必须为 null（hashing §8.1）")

    def _check_kind_options(self, roles: Sequence[str]) -> None:
        if self.kind == "spatial":
            if self.spatial_options is None:
                raise ValueError("kind=spatial 时 spatial_options 必填（hashing §8.1）")
            if self.export_options is not None:
                raise ValueError("kind=spatial 时 export_options 必须为 null（hashing §8.1）")
            if self.verification_snapshot_hash is not None:
                raise ValueError(
                    "kind=spatial 时 verification_snapshot_hash 必须为 null（hashing §8.1）"
                )
            if "calculate" not in roles:
                raise ValueError(
                    "kind=spatial 的来源链必须含 role=calculate（domain §8.1/spatial §3.3）"
                )
        else:
            if self.export_options is None:
                raise ValueError("kind=export 时 export_options 必填（hashing §8.1）")
            if self.spatial_options is not None:
                raise ValueError("kind=export 时 spatial_options 必须为 null（hashing §8.1）")
            if self.verification_snapshot_hash is None:
                raise ValueError(
                    "kind=export 时 verification_snapshot_hash 必填（hashing §8.1）"
                )
            if "spatial" not in roles:
                raise ValueError(
                    "kind=export 的来源链必须含 role=spatial（domain §8.1/spatial §3.3）"
                )


def _verify_source_record(
    source: SourceResultRef, record: _SourceResultRecord, value: ResultSourceSet
) -> None:
    """单来源记录校验（§8.3：存在性经调用方 None 判定后逐条）。"""
    if record.project_id != value.project_id:
        raise SourceSetValidationError(
            "source_project_mismatch",
            f"来源项目不符：{record.project_id} ≠ {value.project_id}",
            f"/sources/{source.role}",
        )
    if record.result_run_id != source.run_id:
        raise SourceSetValidationError(
            "source_result_run_mismatch",
            f"Result 不属于指定 Run：{source.result_id}",
            f"/sources/{source.role}",
        )
    if not record.run_succeeded or not record.result_immutable:
        raise SourceSetValidationError(
            "source_result_run_mismatch",
            "来源 Run 未 succeeded 或 Result 未提交为不可变",
            f"/sources/{source.role}",
        )
    if record.run_fingerprint != source.run_fingerprint:
        raise SourceSetValidationError(
            "source_fingerprint_mismatch",
            f"来源 run_fingerprint 不符：{source.run_id}",
            f"/sources/{source.role}",
        )
    if record.result_content_digest != source.result_content_digest:
        raise SourceSetValidationError(
            "source_content_digest_mismatch",
            f"来源 result_content_digest 不符：{source.result_id}",
            f"/sources/{source.role}",
        )


def _verify_explicit_sources(
    candidate_run_id: str, value: ResultSourceSet, repository: SourceRepository
) -> dict[str, list[str]]:
    """逐来源显式校验（§8.3 前半）：返回叠加候选出边的来源图 overlay。"""
    overlay: dict[str, list[str]] = {
        run_id: list(parents) for run_id, parents in repository.all_run_source_edges().items()
    }
    overlay.setdefault(candidate_run_id, [])
    for source in sorted(value.sources, key=lambda item: item.role):
        if source.run_id == candidate_run_id:
            raise SourceSetValidationError(
                "source_self_reference",
                f"来源 run_id 等于候选 Run：{source.run_id}",
                f"/sources/{source.role}",
            )
        record = repository.get_explicit_result(source.run_id, source.result_id)
        if record is None:
            raise SourceSetValidationError(
                "source_result_run_mismatch",
                f"显式来源不存在：run={source.run_id} result={source.result_id}",
                f"/sources/{source.role}",
            )
        _verify_source_record(source, record, value)
        overlay.setdefault(candidate_run_id, []).append(source.run_id)
    return overlay


def _verify_no_cycles(candidate_run_id: str, overlay: dict[str, list[str]]) -> None:
    """三色 DFS 防环（§8.3 后半；显式栈实现，visiting/done 语义不变）。"""
    color: dict[str, int] = {}
    stack: list[tuple[str, bool]] = [(candidate_run_id, False)]
    path: list[str] = []
    while stack:
        run_id, leaving = stack.pop()
        if leaving:
            color[run_id] = _DONE
            if path and path[-1] == run_id:
                path.pop()
            continue
        state = color.get(run_id, 0)
        if state == _VISITING:
            raise SourceSetValidationError(
                "source_cycle", f"来源环：{' -> '.join([*path, run_id])}"
            )
        if state == _DONE:
            continue
        color[run_id] = _VISITING
        path.append(run_id)
        stack.append((run_id, True))
        for parent_id in sorted(overlay.get(run_id, [])):
            if parent_id == candidate_run_id:
                raise SourceSetValidationError(
                    "source_cycle", f"来源环：{' -> '.join([*path, parent_id])}"
                )
            # 白/灰父节点都入栈：灰节点再弹出即成环（§8.3 visit 语义）；
            # 只跳过已完成（黑）节点。
            if color.get(parent_id, 0) != _DONE:
                stack.append((parent_id, False))


def _build_preimage(value: ResultSourceSet) -> dict[str, object]:
    """§8.1"是否进入前像"列的规范化投影对象（摘要归 S2b）。"""
    preimage: dict[str, object] = {
        "schema_version": value.schema_version,
        "kind": value.kind,
        "sources": [
            {
                "role": source.role,
                "run_fingerprint": source.run_fingerprint,
                "result_content_digest": source.result_content_digest,
            }
            for source in sorted(value.sources, key=lambda item: item.role)
        ],
        "layout_hash": value.layout_hash,
        "condition_hash": (
            value.condition_plan_ref.condition_hash
            if value.condition_plan_ref is not None
            else None
        ),
        "spatial_options": (
            value.spatial_options.model_dump(mode="json")
            if value.spatial_options is not None
            else None
        ),
        "export_options": (
            value.export_options.model_dump(mode="json")
            if value.export_options is not None
            else None
        ),
        "verification_policy": value.verification_policy.model_dump(mode="json"),
        "verification_snapshot_hash": value.verification_snapshot_hash,
    }
    return preimage


def validate_result_source_set(
    candidate_run_id: str, value: ResultSourceSet, repository: SourceRepository
) -> dict[str, object]:
    """显式来源校验＋三色防环（hashing §8.3）；返回规范化前像对象。

    canonical 化与 result_source_set_hash 摘要归 S2b compute_result_
    source_set_hash；本函数只做 §8.3 列举的结构/存在性/一致性/防环判定。
    """
    overlay = _verify_explicit_sources(candidate_run_id, value, repository)
    _verify_no_cycles(candidate_run_id, overlay)
    return _build_preimage(value)
