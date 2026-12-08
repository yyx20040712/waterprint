"""WP1 source_set 一致性与上限契约测试（S6-R 阶段③ B2/M2＋二轮 B 跨 kind）。

覆盖:  hashing §8.3:616-617 两 verify 函数、稳定码族、§8.3:598-599 重算、
       H-O04 上限边界、spatial §3.3 相互匹配、domain §9 result_type=Run.kind；
       耦合类反例×三条公开装载路径（R5）。拆件与红证指针归
       wp1/s6/rework/executor-evidence.md（raw/08 红→raw/09 绿；二轮 raw/r2-*）。
"""

from __future__ import annotations

import json
import uuid

import pytest

from waterprint.contracts.result_fingerprints import compute_result_content_digest
from waterprint.contracts.run_fingerprint import (
    RunSemanticContext,
    compute_run_fingerprint,
)
from waterprint.contracts.run_schema import RunCreateRequest, RunFingerprintSlots
from waterprint.contracts.source_set import (
    ResultSourceSet,
    SourceSetValidationError,
    validate_result_source_set,
)
from waterprint.contracts.spatial_schema import GeometryProjection
from waterprint.contracts.verification import (
    ActualDependencyIndex,
    DependencyEntry,
)

_D = "ab" * 32
_ALT = "cd" * 32
_SRC_RUN = "bbbbbbb1-bbbb-4bbb-8bbb-bbbbbbbbbbb1"
_SRC_RESULT = "bbbbbbb2-bbbb-4bbb-8bbb-bbbbbbbbbbb2"
_OWNER_RUN = "bbbbbbb3-bbbb-4bbb-8bbb-bbbbbbbbbbb3"
_LAYOUT_ID = "88888888-8888-4888-8888-888888888881"
_PROJECT = "33333333-3333-4333-8333-333333333333"
_CONDITION = "ee" * 32  # 冻结上下文 condition_hash 槽＝本值（④正控基准）


def _id() -> str:
    return str(uuid.uuid4())


def _digest() -> str:
    return _D


def _load(model: object, payload: object) -> object:
    return model.model_validate_json(json.dumps(payload, ensure_ascii=False))  # type: ignore[attr-defined]


# ── 冻结对象单例（S6-R §0.2.2 类型化载荷夹具）────────────────────────────
_SHARED: dict[str, object] = {}


def _slots(**over: str) -> RunFingerprintSlots:
    base = {
        "schema_version": "run_fingerprint_preimage/v1",
        "kind": "calculate",
        "process_hash": _digest(),
        "design_space_hash": None,
        "case_hash": _digest(),
        "layout_hash": None,
        "condition_hash": _CONDITION,
        "evaluation_hash": _digest(),
        "result_source_set_hash": None,
        "comparison_semantics_hash": None,
        "verification_snapshot_hash": None,
        "view_hash": None,
    }
    return RunFingerprintSlots.model_validate_json(json.dumps({**base, **over}))


def _shared_context() -> RunSemanticContext:
    if "context" not in _SHARED:
        _SHARED["context"] = RunSemanticContext(
            schema_version="run_fingerprint_preimage/v1",
            kind="calculate",
            slots=_slots(),
        )
    return _SHARED["context"]  # type: ignore[no-any-return]


def _shared_payload():
    from waterprint.contracts.result import Result

    if "payload" not in _SHARED:
        _SHARED["payload"] = _load(Result, {
            "result_id": _SRC_RESULT, "run_id": _SRC_RUN,
            "result_type": "calculate", "schema_version": "1.0.0",
            "content_digest": _digest(),
            "content": {
                "schema_version": "1.0.0", "engineering_status": "feasible",
                "instance_observations": [], "warnings": [],
                "actual_dependency_index": {
                    "content_digest": _digest(), "schema_version": "1.0.0"},
            },
            "created_at": "2026-01-02T00:00:00.000000Z",
        })
    return _SHARED["payload"]


def _shared_index() -> ActualDependencyIndex:
    if "index" not in _SHARED:
        _SHARED["index"] = ActualDependencyIndex(
            schema_version="1.0.0", run_id=_SRC_RUN, result_id=_SRC_RESULT,
            dependencies=(
                DependencyEntry(
                    dependency_key="formula/f1.volume", kind="formula",
                    id="formula.f1.volume", version="1.0.0",
                    content_digest=_digest(), registry_version=None,
                    unit_definition_hash=None),
            ),
            field_dependencies=(), unresolved_dependencies=(),
        )
    return _SHARED["index"]  # type: ignore[no-any-return]


class _Record:
    """duck 夹具：两摘要属性＝冻结对象重算期望值（§8.3:598-599 声明恰等）。"""

    def __init__(
        self,
        *,
        project_id: str = _PROJECT,
        run_succeeded: bool = True,
        result_immutable: bool = True,
        context: RunSemanticContext | None = None,
        payload: object | None = None,
    ) -> None:
        self.project_id = project_id
        self.result_run_id = _SRC_RUN
        self.run_succeeded = run_succeeded
        self.result_immutable = result_immutable
        self.run_context = context if context is not None else _shared_context()
        self.result_payload = payload if payload is not None else _shared_payload()
        self.resolved_dependency_index = _shared_index()
        self.run_fingerprint = compute_run_fingerprint(self.run_context).value
        self.result_content_digest = compute_result_content_digest(
            self.result_payload, self.resolved_dependency_index
        ).value


class _FakeRepository:
    """内存 fake（§6.1）：记录集/快照/边可注入；共享夹具单源（§4.1 两快照
    方法同步；旧 test_source_set.py 经夹具单点复用先例 import）。"""

    def __init__(
        self,
        records: dict[tuple[str, str], object],
        edges: dict[str, list[str]] | None = None,
        *,
        layout_snapshot: dict[str, str] | None = None,
        condition_snapshot: dict[str, str] | None = None,
    ) -> None:
        self._records = records
        self._edges = edges or {}
        self._layout_snapshot = layout_snapshot
        self._condition_snapshot = condition_snapshot

    def all_run_source_edges(self) -> dict[str, list[str]]:
        return self._edges

    def get_explicit_result(self, run_id: str, result_id: str):
        return self._records.get((run_id, result_id))

    def get_layout_snapshot(self, ref) -> dict[str, str] | None:
        return self._layout_snapshot

    def get_condition_plan_snapshot(self, ref) -> dict[str, str] | None:
        return self._condition_snapshot


def _lie_context() -> RunSemanticContext:
    return RunSemanticContext(
        schema_version="run_fingerprint_preimage/v1",
        kind="calculate",
        slots=_slots(evaluation_hash=_ALT),
    )


def _lie_payload():
    varied = _shared_payload().content.model_copy(
        update={"engineering_status": "infeasible"}
    )
    return _shared_payload().model_copy(update={"content": varied})


def _layout_ref(layout_id: str = _LAYOUT_ID, digest: str = _D) -> dict[str, object]:
    return {"layout_id": layout_id, "revision": 1, "layout_hash": digest}


def _spatial_options_payload(layout: dict[str, object]) -> dict[str, object]:
    return {
        "schema_version": "1.0.0", "kind": "spatial", "layout_ref": layout,
        "projection_rule_set": {
            "spec_key": "projection.municipal", "version": "1.0.0",
            "spec_hash": _digest()},
        "checks": ["geometry_projection"],
    }


def _set_payload(**over: object) -> dict[str, object]:
    layout = _layout_ref()
    payload: dict[str, object] = {
        "schema_version": "result_source_set_preimage/v1",
        "kind": "spatial",
        "project_id": _PROJECT,
        "sources": [{
            "role": "calculate", "run_id": _SRC_RUN, "result_id": _SRC_RESULT,
            "run_fingerprint": compute_run_fingerprint(_shared_context()).value,
            "result_content_digest": compute_result_content_digest(
                _shared_payload(), _shared_index()).value,
        }],
        "layout_ref": layout,
        "layout_hash": layout["layout_hash"],
        "condition_plan_ref": {"owner_run_id": _OWNER_RUN, "condition_hash": _CONDITION},
        "spatial_options": _spatial_options_payload(layout),
        "export_options": None,
        "verification_policy": {"content_digest": _digest(), "schema_version": "1.0.0"},
        "verification_snapshot_hash": None,
    }
    payload.update(over)
    return payload


def _matched_set() -> ResultSourceSet:
    """正控：声明＝冻结对象重算，快照与引用恰等。"""
    return _load(ResultSourceSet, _set_payload())


def _matched_repo(value: ResultSourceSet, **kwargs: object) -> _FakeRepository:
    return _FakeRepository(
        {(_SRC_RUN, _SRC_RESULT): _Record()},
        layout_snapshot={"layout_hash": value.layout_ref.layout_hash},
        condition_snapshot={"condition_hash": value.condition_plan_ref.condition_hash},
        **kwargs,  # type: ignore[arg-type]
    )


def _run_create_payload(source_set: dict[str, object]) -> dict[str, object]:
    return {  # RunCreateRequest 嵌套路径（spatial 必需 site_layout，§8.2）
        "schema_version": "1.0.0", "kind": "spatial",
        "input_snapshot": {
            "schema_version": "1.0.0", "design_revision": None,
            "design_space": None, "case_version": None, "condition_plan": None,
            "site_layout": _layout_ref(), "dependencies": [],
            "kind_options_ref": {"content_digest": _digest(), "schema_version": "1.0.0"},
        },
        "result_source_set": source_set,
    }


_PROJECTION_SHELL = {
    "schema_version": "1.0.0",
    "projection_rule_set": {
        "spec_key": "projection.municipal", "version": "1.0.0", "spec_hash": _digest()},
    "units": {"length_unit": "m", "angle_unit": "deg"},
    "coordinate_basis": {
        "kind": "local_engineering", "length_unit": "m",
        "origin": {"x": "1000", "y": "2000"}, "crs": None,
        "axis_convention": "wp-axis/east-north-up@1.0.0", "georeferencing_ref": None,
    },
    "instances": [],
    "geometry_fingerprint": _digest(),
}


def _projection_payload(source_set: dict[str, object]) -> dict[str, object]:
    """GeometryProjection 嵌套路径（spatial §2 单源）。"""
    return {**_PROJECTION_SHELL, "source_set": source_set}


@pytest.mark.parametrize(
    "mutate,code",
    [
        (
            lambda p: p.update(
                {"layout_hash": _ALT,
                 "spatial_options": _spatial_options_payload(_layout_ref())}
            ),
            "source_layout_mismatch",
        ),
        (
            lambda p: p.update(
                {"export_options": {
                    "schema_version": "1.0.0", "kind": "export",
                    "exporter": {"dependency_type": "exporter", "key": "e",
                                 "version": "1.0.0", "content_digest": _digest()},
                    "option_set": {"format": "ifc4",
                                   "delivery_class_at_creation": "preview",
                                   "renderer": None, "template_ref": None},
                    "verification_policy_ref": {
                        "content_digest": _digest(), "schema_version": "1.0.0"}},
                 "verification_snapshot_hash": _digest()}
            ),
            "source_options_mismatch",
        ),
    ],
    ids=["layout-hash-coupling", "kind-options-coupling"],
)
def test_coupling_stable_code_via_three_public_load_paths(mutate, code: str) -> None:
    bad = _set_payload()
    mutate(bad)
    with pytest.raises(SourceSetValidationError) as exc_direct:
        _load(ResultSourceSet, bad)
    assert exc_direct.value.code == code
    with pytest.raises(SourceSetValidationError) as exc_run:
        _load(RunCreateRequest, _run_create_payload(bad))
    assert exc_run.value.code == code
    with pytest.raises(SourceSetValidationError) as exc_proj:
        _load(GeometryProjection, _projection_payload(bad))
    assert exc_proj.value.code == code


# 注记（§4.4⑤）：layout_hash 槽在 calculate 矩阵强制 null（run_schema
# §8.4）——⑤防御性保留、公开面不可达，不设反例（不伪造 franken 记录）。
def test_dual_layout_refs_rejected_by_option_consistency() -> None:
    """预审 B2 双布局反例：spatial_options.layout_ref 与顶层完全相反被拒。"""
    bad = _set_payload(
        spatial_options=_spatial_options_payload(_layout_ref("88888888-8888-4888-8888-888888888882", _ALT)),
    )
    value = _load(ResultSourceSet, bad)
    with pytest.raises(SourceSetValidationError) as excinfo:
        validate_result_source_set("run-candidate", value, _matched_repo(value))
    assert excinfo.value.code == "source_options_mismatch"


def test_layout_snapshot_mismatch_rejected() -> None:
    value = _matched_set()
    repo = _FakeRepository(
        {(_SRC_RUN, _SRC_RESULT): _Record()},
        layout_snapshot={"layout_hash": _ALT},
        condition_snapshot={"condition_hash": _CONDITION},
    )
    with pytest.raises(SourceSetValidationError) as excinfo:
        validate_result_source_set("run-candidate", value, repo)
    assert excinfo.value.code == "source_layout_mismatch"


def test_layout_snapshot_missing_rejected() -> None:
    value = _matched_set()
    repo = _FakeRepository(
        {(_SRC_RUN, _SRC_RESULT): _Record()},
        condition_snapshot={"condition_hash": _CONDITION},
    )
    with pytest.raises(SourceSetValidationError) as excinfo:
        validate_result_source_set("run-candidate", value, repo)
    assert excinfo.value.code == "source_layout_mismatch"


def test_condition_snapshot_mismatch_rejected() -> None:
    value = _matched_set()
    repo = _FakeRepository(
        {(_SRC_RUN, _SRC_RESULT): _Record()},
        layout_snapshot={"layout_hash": _D},
        condition_snapshot={"condition_hash": _ALT},  # 快照与引用不符（③）
    )
    with pytest.raises(SourceSetValidationError) as excinfo:
        validate_result_source_set("run-candidate", value, repo)
    assert excinfo.value.code == "source_condition_mismatch"


def test_condition_real_but_differs_from_calculate_run_snapshot() -> None:
    """工况内容真实（快照与引用一致）但与 calculate 来源 Run 冻结快照不符
    （§4.4④；spatial §3.3 相互匹配闭合）。"""
    payload = _set_payload()
    payload["condition_plan_ref"] = {
        "owner_run_id": _OWNER_RUN, "condition_hash": _ALT,
    }
    value = _load(ResultSourceSet, payload)
    repo = _FakeRepository(
        {(_SRC_RUN, _SRC_RESULT): _Record()},
        layout_snapshot={"layout_hash": _D},
        condition_snapshot={"condition_hash": _ALT},  # 真实存在且与引用一致
    )
    with pytest.raises(SourceSetValidationError) as excinfo:
        validate_result_source_set("run-candidate", value, repo)
    assert excinfo.value.code == "source_condition_mismatch"


def _big_edges(edge_count: int, node_count: int) -> dict[str, list[str]]:
    edges = {f"run-{i:05d}": [] for i in range(node_count)}
    keys = list(edges)
    for i in range(edge_count):
        edges[keys[i % node_count]].append(f"dep-{i:06d}")
    return edges


def _big_repo(value: ResultSourceSet, edges: dict[str, list[str]]) -> _FakeRepository:
    return _FakeRepository(
        {(_SRC_RUN, _SRC_RESULT): _Record()},
        layout_snapshot={"layout_hash": value.layout_ref.layout_hash},
        condition_snapshot={"condition_hash": value.condition_plan_ref.condition_hash},
        edges=edges,
    )


@pytest.mark.parametrize("source_nodes,over_limit", [(9999, False), (10000, True)])
def test_source_graph_node_limit_boundary(source_nodes: int, over_limit: bool) -> None:
    """节点边界：N 来源图节点＋候选＝N+1；10,000 收/10,001 拒。"""
    value = _matched_set()
    repo = _big_repo(value, _big_edges(source_nodes, source_nodes))
    if over_limit:
        with pytest.raises(SourceSetValidationError) as excinfo:
            validate_result_source_set("run-candidate", value, repo)
        assert excinfo.value.code == "canonical_resource_limit"
    else:
        preimage = validate_result_source_set("run-candidate", value, repo)
        assert preimage["kind"] == "spatial"


@pytest.mark.parametrize(
    "edge_count,over_limit", [(49999, False), (50000, False), (50001, True)]
)
def test_source_graph_edge_limit_boundary(edge_count: int, over_limit: bool) -> None:
    """边边界：9,999 节点分摊 E 边＋来源 1 条＝E+1；50,000/50,001 分界。
    节点数固定 10,000（上限内），隔离边维度。"""
    value = _matched_set()
    repo = _big_repo(value, _big_edges(edge_count - 1, 9999))
    if over_limit:
        with pytest.raises(SourceSetValidationError) as excinfo:
            validate_result_source_set("run-candidate", value, repo)
        assert excinfo.value.code == "canonical_resource_limit"
    else:
        preimage = validate_result_source_set("run-candidate", value, repo)
        assert preimage["kind"] == "spatial"


# ── 正控与 §8.3:598-599 重算（声明＝冻结对象重算才放行）──────────────────
def test_consistent_source_set_passes_and_preimage_matches() -> None:
    value = _matched_set()
    preimage = validate_result_source_set("run-candidate", value, _matched_repo(value))
    assert preimage["kind"] == "spatial"
    assert preimage["layout_hash"] == value.layout_ref.layout_hash
    assert preimage["condition_hash"] == value.condition_plan_ref.condition_hash
    assert preimage["sources"] == [{
        "role": "calculate",
        "run_fingerprint": compute_run_fingerprint(_shared_context()).value,
        "result_content_digest": compute_result_content_digest(
            _shared_payload(), _shared_index()).value,
    }]


def test_tampered_frozen_objects_fail_recompute() -> None:
    """换冻结上下文→重算指纹不符（旧件同语义 nodeid 并行承载）。"""
    value = _matched_set()
    record = _Record(context=RunSemanticContext(
        schema_version="run_fingerprint_preimage/v1", kind="calculate",
        slots=_slots(evaluation_hash=_ALT),
    ))
    repo = _FakeRepository(
        {(_SRC_RUN, _SRC_RESULT): record},
        layout_snapshot={"layout_hash": _D},
        condition_snapshot={"condition_hash": _CONDITION},
    )
    with pytest.raises(SourceSetValidationError) as excinfo:
        validate_result_source_set("run-candidate", value, repo)
    assert excinfo.value.code == "source_fingerprint_mismatch"


def _result_of(result_type: str) -> object:
    """跨 kind 反例载荷：explore 内容面经 test_result 夹具单点复用。"""
    from tests.contracts.test_result import _explore_payload
    from waterprint.contracts.result import Result

    content = _shared_payload().content.model_dump(mode="json") if result_type == "calculate" else _explore_payload()
    return _load(Result, {
        "result_id": _SRC_RESULT, "run_id": _SRC_RUN, "result_type": result_type,
        "schema_version": "1.0.0", "content_digest": _digest(), "content": content,
        "created_at": "2026-01-02T00:00:00.000000Z",
    })


def test_cross_kind_record_rejected_both_directions() -> None:
    """domain §9「result_type 与 Run.kind 一致」：记录两键互不一致即拒
    （二轮 B；声明＝同记录重算，指纹/摘要检查不先行短路）。"""
    from tests.contracts.test_run_fingerprint import _context as _fingerprint_context

    for ctx_kind, payload_kind in (("calculate", "explore"), ("explore", "calculate")):
        record = _Record(  # 条件槽对齐：隔离跨 kind 单因（tests E501 豁免）
            context=_fingerprint_context(ctx_kind, condition_hash=_CONDITION), payload=_result_of(payload_kind))
        source = {
            "role": "calculate", "run_id": _SRC_RUN, "result_id": _SRC_RESULT,
            "run_fingerprint": record.run_fingerprint,
            "result_content_digest": record.result_content_digest,
        }
        value = _load(ResultSourceSet, _set_payload(sources=[source]))
        repo = _FakeRepository(
            {(_SRC_RUN, _SRC_RESULT): record},
            layout_snapshot={"layout_hash": value.layout_ref.layout_hash},
            condition_snapshot={"condition_hash": value.condition_plan_ref.condition_hash},
        )
        with pytest.raises(SourceSetValidationError) as excinfo:
            validate_result_source_set("run-candidate", value, repo)
        assert excinfo.value.code == "source_result_run_mismatch"
