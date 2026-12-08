"""ResultRef、ResultSourceSet、SourceRepository Protocol 与三色防环（WP1 S2a）。

输入:  hashing §8.1（ResultSourceSet 字段表/ResultRef/SourceResultRef）、
       §8.3（校验时点、错误与三色防环算法）、§12.1（正典签名）；
       domain §8.1 末（role 枚举登记：calculate/spatial）
输出:  ResultRef/SourceResultRef/ResultSourceSet 严格模型；
       SourceRepository Protocol；validate_result_source_set 显式来源
       校验与三色防环＋布局/工况/选项一致性＋资源上限；两个 verify_*
       一致性函数；SourceSetValidationError 领域异常
"""

# ══════════════════════════════════════════════════════════════════
# 规格说明（WP1-b1 S2a，2026-11-23；hashing §8.1/§8.3/§12.1；S6-R B2/M2
#   整改 2026-12-08：冻结对象重算＋一致性核验＋资源上限）
#
# 【公开接口】8 名（TOML 登记；check_structure 双向校验）
#   ResultRef{run_id,result_id,run_fingerprint,result_content_digest}：
#     §8.1 单源定义；ID 仅显式解析，两摘要防漂移。
#   SourceResultRef{role,…}：role+ResultRef；role 限 calculate/spatial
#     （未登记值=source_role_invalid）。
#   ResultSourceSet：§8.1 十一字段表（kind 判别、options 互斥、
#     verification_policy=BlobRef、layout_hash 与 layout_ref 一致等）。
#   SourceRepository Protocol：all_run_source_edges()/get_explicit_result()/
#     get_layout_snapshot()/get_condition_plan_snapshot()——WP1 测试用内存
#     fake（implementation-plan §6.1）；记录值 _SourceResultRecord 携带冻结
#     对象（RunSemanticContext/Result/已解析 ActualDependencyIndex），摘要
#     由验证器重算复核（S6-R B2，不再声明自证）。
#   validate_result_source_set(candidate_run_id,value,repository)：§8.3
#     伪代码逐条——显式存在/同项目/succeeded+不可变/重算相等/自引用拒/
#     三色 DFS 防环/一致性核验/来源图上限；返回规范化前像 JsonObject。
#   verify_layout_and_condition_hashes(source_set,repository)：§8.3:616
#     ——布局/工况冻结快照一致＋与 role=calculate 来源 Run 冻结快照
#     condition_hash 相等（spatial §3.3 相互匹配；owner_run_id 仅解析身份，
#     跨 Run 复用同内容 ConditionPlan 允许）；不符抛 source_layout_mismatch/
#     source_condition_mismatch。
#   verify_option_and_verification_policy_consistency(source_set)：§8.3:617
#     ——策略引用一致＋spatial_options 内引用与顶层 refs 一致；不符抛
#     source_options_mismatch。
#   SourceSetValidationError：code/message/path（hashing §12.1 异常族）。
#
# 【行为规格】
#   R1 全模型 extra=forbid＋frozen＋strict；kind/role 判别必填禁 default；
#      禁止 latest/current 选择器字段（封闭字段集保证，§8.3 no selector）。
#   R2 错误码=error_catalog 已登记 source_* 族（§8.3 表）；防环三色语义
#      （visiting/done）不得改变，可用显式栈。
#   R3 指纹/内容摘要=验证器经记录冻结对象重算（S6-R B2）：函数体内懒
#      import run_fingerprint.compute_run_fingerprint 与 result_fingerprints.
#      compute_result_content_digest（破环：run_fingerprint→run_schema→本
#      模块、result_fingerprints→本模块；flows 先例 #34 口径）。
#   R7 记录 kind 一致（S6-R2 B 整改 2026-12-08；domain §9「result_type 与
#      Run.kind 一致」）：run_context.kind≠result_payload.result_type 拒
#      source_result_run_mismatch（最小内联于 _verify_source_record）。
#   R4 深不可变容器：sources/dependencies 等 tuple 化。
#   R5 交叉检查共享 helper 双调用（S6-R §4.3）：耦合类检查在
#      ResultSourceSet.model_validator（模型层约束保留——本模型被 Run/
#      RunCreateRequest/GeometryProjection/ArtifactDescriptor 嵌套消费，
#      撤模型检查会让非法组合经嵌套装载漏入）与 validate_result_source_set
#      （防 model_construct/内部构造旁路）两处同源核验；模型层错误以
#      SourceSetValidationError 稳定码携带（非 ValueError 子类→pydantic
#      原样传播，直接与嵌套公开装载路径均得稳定码；审核四轮探针在案）。
#   R6 来源图资源上限（S6-R M2；H-O04）：唯一节点（run_id）>10,000 或边
#      总数>50,000 拒 canonical_resource_limit（422）。
#
# 【测试要求】tests/contracts/test_source_set.py（镜像件；来源环/自引用/
#   隐式 latest/role 重复负夹具——SOURCE 域 S01～S06 Schema 面）＋一致性/
#   上限反例矩阵（先红后绿，红证 wp1/s6/rework/raw/08）。
# 【参照】hashing §8.1/§8.3/§12.1；domain §8.1 末；spatial §3.3
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import TYPE_CHECKING, Final, Literal, NoReturn, Protocol

from pydantic import model_validator

from waterprint.contracts.run_options import BlobRef, ExportOptions, SpatialOptions
from waterprint.contracts.schema_common import (
    ConditionPlanRef,
    HashHex,
    Id,
    SiteLayoutRef,
    StrictFrozenModel,
)

if TYPE_CHECKING:  # 类型面（运行期经 _rebuild_record_types 延迟重建；模块级
    # 环：result→spatial_schema→本模块、run_fingerprint→run_schema→本模块）
    from waterprint.contracts.result import Result
    from waterprint.contracts.run_fingerprint import RunSemanticContext
    from waterprint.contracts.verification import ActualDependencyIndex

__all__ = [
    "ResultRef",
    "ResultSourceSet",
    "SourceRepository",
    "SourceResultRef",
    "SourceSetValidationError",
    "validate_result_source_set",
    "verify_layout_and_condition_hashes",
    "verify_option_and_verification_policy_consistency",
]

_ROLES = ("calculate", "spatial")  # domain §8.1 末登记枚举（Schema 侧正典）
# 三色标记（hashing §8.3 伪代码 color 语义）：visiting=1、done=2
_VISITING: Final[int] = 1
_DONE: Final[int] = 2
# 来源图资源上限（H-O04 已批准容量；S6-R M2）
_NODE_LIMIT: Final[int] = 10_000
_EDGE_LIMIT: Final[int] = 50_000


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
    """仓库侧显式来源记录（私有；S6-R §0.2.2 类型化载荷）。

    摘要不再声明自证：验证器以冻结对象重算（R3）；一致性三键 result_payload.
    run_id==result_run_id==source.run_id 两级执法；calculate 必须携带已解析
    ActualDependencyIndex（Result 内只有 BlobRef——H11 先例）；其他 result_
    type 空态=None＋索引投影按 §8.2 适用面跳过。
    """

    project_id: Id
    result_run_id: Id
    run_succeeded: bool
    result_immutable: bool
    run_context: RunSemanticContext
    result_payload: Result
    resolved_dependency_index: ActualDependencyIndex | None

    @model_validator(mode="after")
    def _check_record_keys(self) -> _SourceResultRecord:
        if self.result_payload.run_id != self.result_run_id:
            raise ValueError("result_payload.run_id 必须等于 result_run_id（一致性三键）")
        if self.result_payload.result_type == "calculate" and (
            self.resolved_dependency_index is None
        ):
            raise ValueError("calculate 必须携带已解析 ActualDependencyIndex（hashing §8.2）")
        return self


def _rebuild_record_types() -> None:
    """运行期注入延迟类型（懒 import 破环，flows 先例 #34 口径）。"""
    from waterprint.contracts.result import Result  # noqa: PLC0415  # 破环
    from waterprint.contracts.run_fingerprint import RunSemanticContext  # noqa: PLC0415
    from waterprint.contracts.verification import ActualDependencyIndex  # noqa: PLC0415

    _SourceResultRecord.model_rebuild(_types_namespace={
        "Result": Result,
        "RunSemanticContext": RunSemanticContext,
        "ActualDependencyIndex": ActualDependencyIndex,
    })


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

    def get_layout_snapshot(self, ref: SiteLayoutRef) -> dict[str, str] | None:
        """按冻结布局引用取仓库快照 {layout_hash}；不存在返回 None。"""
        ...

    def get_condition_plan_snapshot(self, ref: ConditionPlanRef) -> dict[str, str] | None:
        """按冻结工况引用取仓库快照 {condition_hash}；不存在返回 None。"""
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
        _check_cross_consistency(self)
        return self


def _reject(code: str, path: str, message: str) -> NoReturn:
    """稳定码拒绝（hashing §8.3 表）：SourceSetValidationError 单点。"""
    raise SourceSetValidationError(code, message, path)


def _check_layout_coupling(value: ResultSourceSet) -> None:
    """①layout_hash≡layout_ref.layout_hash 耦合（S6-R §4.3，稳定码携带）。"""
    if value.layout_ref is None:
        if value.layout_hash is not None:
            _reject("source_layout_mismatch", "/layout_hash",
                    "layout_ref=null 时 layout_hash 必须为 null（hashing §8.1）")
        return
    if value.layout_hash != value.layout_ref.layout_hash:
        _reject("source_layout_mismatch", "/layout_hash",
                "layout_hash 必须与 layout_ref 冻结的 layout_hash 一致（hashing §8.1）")


def _check_kind_options(value: ResultSourceSet, roles: Sequence[str]) -> None:
    """②kind↔options 判别耦合＋快照空态（③策略引用一致附此，S6-R §4.3）。"""
    if value.kind == "spatial":
        if value.spatial_options is None:
            _reject("source_options_mismatch", "/spatial_options",
                    "kind=spatial 时 spatial_options 必填（hashing §8.1）")
        if value.export_options is not None:
            _reject("source_options_mismatch", "/export_options",
                    "kind=spatial 时 export_options 必须为 null（hashing §8.1）")
        if value.verification_snapshot_hash is not None:
            _reject("source_options_mismatch", "/verification_snapshot_hash",
                    "kind=spatial 时 verification_snapshot_hash 必须为 null（hashing §8.1）")
        if "calculate" not in roles:
            raise ValueError(
                "kind=spatial 的来源链必须含 role=calculate（domain §8.1/spatial §3.3）")
    else:
        if value.export_options is None:
            _reject("source_options_mismatch", "/export_options",
                    "kind=export 时 export_options 必填（hashing §8.1）")
        if value.spatial_options is not None:
            _reject("source_options_mismatch", "/spatial_options",
                    "kind=export 时 spatial_options 必须为 null（hashing §8.1）")
        if value.verification_snapshot_hash is None:
            _reject("source_options_mismatch", "/verification_snapshot_hash",
                    "kind=export 时 verification_snapshot_hash 必填（hashing §8.1）")
        if "spatial" not in roles:
            raise ValueError(
                "kind=export 的来源链必须含 role=spatial（domain §8.1/spatial §3.3）")
    if value.export_options is not None and (
        value.export_options.verification_policy_ref != value.verification_policy
    ):
        _reject("source_options_mismatch", "/verification_policy",
                "ExportOptions.verification_policy_ref 必须与 verification_policy 一致（§8.1）")


def _check_cross_consistency(value: ResultSourceSet) -> None:
    """交叉检查共享 helper（S6-R §4.3；R5 模型层＋函数级双调用）。

    ①layout 耦合＋②kind↔options＋③策略引用一致同源核验；repository 相关
    核验（冻结快照/来源 Run 冻结值）仍留验证器函数。
    """
    roles = [source.role for source in value.sources]
    if not value.sources:
        raise ValueError("sources 不得为空（hashing §8.3）")
    if len(set(roles)) != len(roles):
        raise ValueError("sources.role 在同一来源集内必须唯一（hashing §8.1）")
    _check_layout_coupling(value)
    _check_kind_options(value, roles)


def _verify_source_record(
    source: SourceResultRef, record: _SourceResultRecord, value: ResultSourceSet
) -> None:
    """单来源记录校验（§8.3:591-600 逐行；摘要=冻结对象重算，R3）。"""
    path = f"/sources/{source.role}"
    if record.project_id != value.project_id:
        raise SourceSetValidationError("source_project_mismatch",
                                       f"来源项目不符：{record.project_id}", path)
    if record.result_run_id != source.run_id:
        raise SourceSetValidationError("source_result_run_mismatch",
                                       f"Result 不属于指定 Run：{source.result_id}", path)
    if record.run_context.kind != record.result_payload.result_type:
        raise SourceSetValidationError("source_result_run_mismatch",
                                       f"Run kind 与 result_type 不一致（domain §9）："
                                       f"{record.run_context.kind}≠{record.result_payload.result_type}",
                                       path)
    if not record.run_succeeded or not record.result_immutable:
        raise SourceSetValidationError("source_result_run_mismatch",
                                       "来源 Run 未 succeeded 或 Result 未提交为不可变", path)
    from waterprint.contracts.result_fingerprints import (  # noqa: PLC0415  # 破环
        compute_result_content_digest,
    )
    from waterprint.contracts.run_fingerprint import (  # noqa: PLC0415  # 破环
        compute_run_fingerprint,
    )

    if compute_run_fingerprint(record.run_context).value != source.run_fingerprint:
        raise SourceSetValidationError("source_fingerprint_mismatch",
                                       f"来源 run_fingerprint 与冻结快照重算不符：{source.run_id}",
                                       path)
    index = record.resolved_dependency_index
    if record.result_payload.result_type == "calculate":
        assert index is not None  # 记录构造校验保证（hashing §8.2）
        digest = compute_result_content_digest(record.result_payload, index)
    else:
        # 非 calculate：解析索引按 §8.2 适用面不入前像（None 投影跳过）
        digest = compute_result_content_digest(record.result_payload, index)  # type: ignore[arg-type]
    if digest.value != source.result_content_digest:
        raise SourceSetValidationError("source_content_digest_mismatch",
                                       f"来源内容摘要与冻结对象重算不符：{source.result_id}", path)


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
            raise SourceSetValidationError("source_self_reference",
                                           f"来源 run_id 等于候选 Run：{source.run_id}",
                                           f"/sources/{source.role}")
        record = repository.get_explicit_result(source.run_id, source.result_id)
        if record is None:
            raise SourceSetValidationError("source_result_run_mismatch",
                                           f"显式来源不存在：run={source.run_id} "
                                           f"result={source.result_id}",
                                           f"/sources/{source.role}")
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


def _dump_or_none(value: SpatialOptions | ExportOptions | None) -> object:
    """前像 options 槽投影（null 槽显式保留，domain §12.1.1）。"""
    return None if value is None else value.model_dump(mode="json")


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
        "spatial_options": _dump_or_none(value.spatial_options),
        "export_options": _dump_or_none(value.export_options),
        "verification_policy": value.verification_policy.model_dump(mode="json"),
        "verification_snapshot_hash": value.verification_snapshot_hash,
    }
    return preimage


def verify_layout_and_condition_hashes(
    value: ResultSourceSet, repository: SourceRepository
) -> None:
    """布局/工况一致性（hashing §8.3:616；spatial §3.3 相互匹配；S6-R §4.4）。

    ②layout_hash 与仓库冻结 layout 快照一致；③condition_plan_ref 解析的
    condition_hash 与仓库冻结工况快照一致；④与 sources[role=calculate] 的
    Run 冻结快照（run_context.slots.condition_hash，calculate 矩阵必填槽）
    相等；⑤Run 冻结快照含 layout_hash 槽（RunFingerprintSlots 实际字段在
    案）且两侧均非 null 时相等。①（顶层 layout_ref 与 spatial_options.
    layout_ref 三字段全等）经 verify_option_and_verification_policy_
    consistency 的 options 引用检查承载（单实现；两函数由 validate_result_
    source_set 恒同调，检查序列完整）。不符抛 source_layout_mismatch/
    source_condition_mismatch。
    """
    if value.layout_ref is not None:
        snapshot = repository.get_layout_snapshot(value.layout_ref)
        if snapshot is None or snapshot["layout_hash"] != value.layout_ref.layout_hash:
            _reject("source_layout_mismatch", "/layout_ref",
                    f"布局冻结快照缺失或不符：{value.layout_ref.layout_id}")
    if value.condition_plan_ref is None:
        return
    plan = repository.get_condition_plan_snapshot(value.condition_plan_ref)
    if plan is None or plan["condition_hash"] != value.condition_plan_ref.condition_hash:
        _reject("source_condition_mismatch", "/condition_plan_ref", "工况计划冻结快照缺失或不符")
    for source in value.sources:
        if source.role != "calculate":
            continue
        record = repository.get_explicit_result(source.run_id, source.result_id)
        if record is None:
            _reject("source_condition_mismatch", "/sources/calculate",
                    f"role=calculate 来源记录缺失：{source.run_id}")
        if (record.run_context.slots.condition_hash
                != value.condition_plan_ref.condition_hash):
            _reject("source_condition_mismatch", "/condition_plan_ref",
                    "工况必须与 calculate 来源 Run 冻结快照 condition_hash 相等（spatial §3.3）")
        if None not in (value.layout_hash, record.run_context.slots.layout_hash) and (
            record.run_context.slots.layout_hash != value.layout_hash
        ):
            _reject("source_layout_mismatch", "/layout_hash",
                    "布局须与 role=calculate 来源 Run 冻结快照 layout_hash 槽相等（§4.4⑤）")


def verify_option_and_verification_policy_consistency(value: ResultSourceSet) -> None:
    """选项/验证策略一致性（hashing §8.3:617；S6-R §4.5）：不符抛
    source_options_mismatch。③迁移项＋spatial_options 内引用与顶层 refs
    一致（layout_ref 三字段全等）；耦合类经 _check_cross_consistency 同源
    helper 再核（防 model_construct/内部构造旁路）；校验器不进 schema，
    OpenAPI dump 零漂不受影响。"""
    _check_cross_consistency(value)
    if value.spatial_options is not None and value.layout_ref is not None and (
        value.spatial_options.layout_ref != value.layout_ref
    ):
        _reject("source_options_mismatch", "/spatial_options/layout_ref",
                "spatial_options.layout_ref 必须与顶层 layout_ref 三字段全等（§8.1/spatial §3.3）")


def validate_result_source_set(
    candidate_run_id: str, value: ResultSourceSet, repository: SourceRepository
) -> dict[str, object]:
    """显式来源校验＋三色防环＋一致性＋上限（hashing §8.3）；返回前像对象。

    canonical 化与 result_source_set_hash 摘要归 S2b compute_result_
    source_set_hash；入口先延迟重建记录模型类型（TYPE_CHECKING 延迟面）。
    """
    _rebuild_record_types()
    overlay = _verify_explicit_sources(candidate_run_id, value, repository)
    nodes = len(overlay)
    edges = sum(len(parents) for parents in overlay.values())
    if nodes > _NODE_LIMIT or edges > _EDGE_LIMIT:
        _reject("canonical_resource_limit", "",
                f"来源图资源越限：节点 {nodes}/{_NODE_LIMIT}，边 {edges}/{_EDGE_LIMIT}（H-O04）")
    _verify_no_cycles(candidate_run_id, overlay)
    verify_layout_and_condition_hashes(value, repository)
    verify_option_and_verification_policy_consistency(value)
    return _build_preimage(value)
