"""WP1 条件映射 n−1 摘要链契约测试：EV-CM-N1-01 可执行部分（S4a2，C-13 第 3 条）。

覆盖:  evaluation §4.3.2.1（n−1 选择器只改运行参数、不改安装规模）、§4.3.2.2
       （content_hash、evaluation_hash 与 actual_dependency_index 承接）、§4.3.2.3
       （EV-CM-N1-01 独立向量）；hashing §5.2（condition_mapping_specs 三键投影）、
       §5.9（versioned_spec.condition_mapping 前像）；test-plan §6 REQ-07.2。
期望来源: 向量的「手工固定输入」与「独立期望」取自 evaluation §4.3.2.3 表；两条
       映射的 content_hash 由 tools/gen_expected.py 独立生成（系统 python3 -I：手写
       前像＋stdlib 序列化＋外部 sha256sum，域标签前置一个 NUL），不取自产品代码；
       用例内再对外部 sha256sum 复核一次。
not_run: 「运行参数 3→2」的求值归 WP3；本件只执行摘要链与结构不变量。
"""

from __future__ import annotations

import json
import subprocess

import pytest

from waterprint.contracts.canonical_json import HashDomain, hash_semantic
from waterprint.contracts.derived_preimages import build_versioned_spec_preimage
from waterprint.contracts.design_schema import DesignRevision
from waterprint.contracts.evaluation_specs import (
    ConditionMappingSpec,
    NMinusOneConditionSelector,
    ParameterSpec,
)
from waterprint.contracts.preimages_context import (
    CalculateEvaluationContext,
    ExploreEvaluationContext,
    build_evaluation_preimage,
)
from waterprint.contracts.schema_common import VersionedSpecRef
from waterprint.contracts.verification import ActualDependencyIndex

VERSION = "1.0.0"
POOL_INSTANCE = "44444444-4444-4444-8444-444444444444"
PROJECT_ID = "33333333-3333-4333-8333-333333333333"
TS = "2026-11-24T00:00:00.000000Z"
N_ACTIVE = "parameter.n_active"
N_ACTIVE_HASH = "cd" * 32  # 目标参数规格摘要：本向量只验证映射规格的摘要链，此值是前像输入数据
BASE_KEY = "condition_mapping.pool.n_active.base"
NMO_KEY = "condition_mapping.pool.n_active.n_minus_1"
DOMAIN_LABEL = "waterprint/versioned_spec.condition_mapping/jcs-rfc8785+sha256/v1"
BASE_CONTENT_HASH = "3672b7ae1d07a35520000333ec35d558fbdee6024f2d8e0b02b53c5afa9bdb12"
NMO_CONTENT_HASH = "03e36ea0334e1f93a70622704cda5a43d04613db44e66864e033b550443f847c"
VOLUME = {"value": "5000", "scale": 3, "unit": "m3", "dimension": "volume"}
SOURCE = {
    "source_type": "independent_calc", "source_id": "ev-cm-n1-01",
    "document_version": None, "locator": "evaluation-4.3.2.3", "page": None,
    "evidence_ref": None,
}
APPLICABILITY = {
    "condition_keys": [], "unit_types": ["pool"], "process_scope": [], "scale_range": None,
}
TARGET = {"spec_key": N_ACTIVE, "version": VERSION, "spec_hash": N_ACTIVE_HASH}
# 手写期望前像（hashing §5.9：包络 {schema_version, kind, spec}；spec 排除 content_hash 自身）
NMO_PREIMAGE = {
    "schema_version": "versioned_spec_preimage/v1", "kind": "condition_mapping",
    "spec": {
        "schema_version": VERSION, "spec_key": NMO_KEY, "version": VERSION,
        "selector": {"kind": "n_minus_1", "instance_set": {
            "kind": "explicit_instances", "instance_ids": [POOL_INSTANCE], "unit_type": None}},
        "target_parameter": TARGET,
        "expression": {"kind": "constant", "parameter": None, "value": 2,
                       "operator": None, "operands": None},
        "unit": None, "quantity_policy_ref": None, "source_ref": SOURCE,
        "applicability": APPLICABILITY,
    },
}


def _load(model, payload):
    return model.model_validate_json(json.dumps(payload, ensure_ascii=False))


def _mapping(spec_key, selector, constant, content_hash) -> ConditionMappingSpec:
    """映射规格夹具：目标 n_active、常量表达式；selector 与常量随基线/n−1 而异。"""
    return _load(ConditionMappingSpec, {
        "schema_version": VERSION, "spec_key": spec_key, "version": VERSION,
        "selector": selector, "target_parameter": TARGET,
        "expression": {"kind": "constant", "parameter": None, "value": constant,
                       "operator": None, "operands": None},
        "unit": None, "quantity_policy_ref": None, "source_ref": SOURCE,
        "applicability": APPLICABILITY, "content_hash": content_hash,
    })


def _base() -> ConditionMappingSpec:
    return _mapping(BASE_KEY, {"kind": "base", "flow_case": "design"}, 3, BASE_CONTENT_HASH)


def _n_minus_one() -> ConditionMappingSpec:
    selector = {"kind": "n_minus_1", "instance_set": {
        "kind": "explicit_instances", "instance_ids": [POOL_INSTANCE], "unit_type": None}}
    return _mapping(NMO_KEY, selector, 2, NMO_CONTENT_HASH)


def _ref(spec: ConditionMappingSpec) -> VersionedSpecRef:
    """§4.3.2.2 第 1 条：以 VersionedSpecRef 引用映射，spec_hash=content_hash。"""
    return VersionedSpecRef(spec_key=spec.spec_key, version=spec.version,
                            spec_hash=spec.content_hash)


def _n_active() -> ParameterSpec:
    return _load(ParameterSpec, {
        "spec_key": N_ACTIVE, "version": VERSION, "spec_hash": N_ACTIVE_HASH,
        "data_type": "int", "unit": None, "value_range": None, "default": None,
        "role": "input", "explorable": False, "discrete_values": None,
        "sources": [SOURCE], "missing_policy": "error",
    })


def _revision() -> DesignRevision:
    """冻结 DesignRevision：pool 实例安装数 3、一组非空 dimensions。"""
    return _load(DesignRevision, {
        "schema_version": VERSION, "design_revision_id": POOL_INSTANCE,
        "design_id": PROJECT_ID, "project_id": PROJECT_ID, "revision": 1, "created_at": TS,
        "process_hash": "ab" * 32, "registry_version": "municipal-structure-1.0",
        "instances": [{
            "instance_id": POOL_INSTANCE, "unit_type": "pool",
            "registry_version": "municipal-structure-1.0", "label_zh": "池",
            "parameters": {},
            "installation": {"counts": {"pool": 3}, "dimensions": {"volume": VOLUME}},
        }],
        "edges": [], "boundaries": [], "boundary_signature": "ab" * 32,
        "process_assumptions": {}, "method_selections": [],
    })


def _terminal() -> dict:
    dependency = {"version": VERSION, "content_digest": "ab" * 32}
    # 声明序故意逆序（n−1 在前）：前像投影须按 spec_key/version/spec_hash 排序（§4.3.2.2 第 1 条）
    refs = [ref.model_dump() for ref in (_ref(_n_minus_one()), _ref(_base()))]
    return {
        "engine": dependency | {"dependency_type": "engine", "key": "engine.core"},
        "formula_specs": [], "parameter_specs": [], "constraint_specs": [],
        "condition_mapping_specs": refs, "data_packages": [],
        "metric_evaluation_definitions": [],
    }


def _calculate_context() -> CalculateEvaluationContext:
    return _load(CalculateEvaluationContext, {
        "schema_version": "evaluation_hash_preimage/v1", "kind": "calculate",
        "options": {"schema_version": VERSION, "kind": "calculate",
                    "condition_plan_ref": {"condition_hash": "ab" * 32},
                    "deterministic_seed_policy": {"mode": "fixed", "seed": 7}},
        "semantics": _terminal(),
        "calculation_algorithm": {"dependency_type": "algorithm", "key": "calc.assemble",
                                  "version": VERSION, "content_digest": "ab" * 32},
    })


def _explore_context() -> ExploreEvaluationContext:
    return _load(ExploreEvaluationContext, {
        "schema_version": "evaluation_hash_preimage/v1", "kind": "explore",
        "options": {"schema_version": VERSION, "kind": "explore",
                    "design_space_ref": {"design_space_id": PROJECT_ID, "revision": 1,
                                         "design_space_hash": "ab" * 32},
                    "budget": {"max_candidates": 10, "max_final_evaluations": 2},
                    "mode": "search",
                    "search_algorithm": {"dependency_type": "algorithm", "key": "search.grid",
                                         "version": VERSION, "content_digest": "ab" * 32},
                    "deterministic_seed_policy": {"mode": "input_hash_derived", "seed": None}},
        "terminal_evaluation": _terminal(),
    })


def _index() -> ActualDependencyIndex:
    """实际依赖索引：实际选中并求值的 n−1 映射形成同一 VersionedSpecRef（§4.3.2.2 第 2 条）。"""
    ref = _ref(_n_minus_one())
    return _load(ActualDependencyIndex, {
        "schema_version": VERSION, "run_id": PROJECT_ID, "result_id": POOL_INSTANCE,
        "dependencies": [{"dependency_key": ref.spec_key, "kind": "condition_mapping",
                          "id": ref.spec_key, "version": ref.version,
                          "content_digest": ref.spec_hash, "registry_version": None,
                          "unit_definition_hash": None}],
        "field_dependencies": [{"field_id": "n_active", "dependency_keys": [ref.spec_key]}],
        "unresolved_dependencies": [],
    })


def _sha256sum(data: bytes) -> str:
    result = subprocess.run(["sha256sum"], input=data, capture_output=True, check=True)
    return result.stdout.decode("ascii").split()[0]


def test_ev_cm_n1_01_content_hash_is_the_versioned_spec_digest() -> None:
    """ConditionMappingSpec.content_hash＝versioned_spec.condition_mapping 域摘要（hashing §5.9）。"""
    nmo = _n_minus_one()
    preimage = build_versioned_spec_preimage(nmo)
    assert preimage == NMO_PREIMAGE  # 产品前像＝手写前像；content_hash 自身不入
    assert "content_hash" not in preimage["spec"]
    payload = DOMAIN_LABEL.encode("ascii") + b"\0" + json.dumps(
        NMO_PREIMAGE, sort_keys=True, separators=(",", ":")).encode("utf-8")
    assert _sha256sum(payload) == NMO_CONTENT_HASH  # 独立复核
    domain = HashDomain("versioned_spec", "condition_mapping")
    digest = hash_semantic(domain, preimage)
    assert digest.value == nmo.content_hash == NMO_CONTENT_HASH
    assert digest.domain_label == DOMAIN_LABEL
    base = _base()
    base_digest = hash_semantic(domain, build_versioned_spec_preimage(base)).value
    assert base_digest == base.content_hash == BASE_CONTENT_HASH
    assert base.content_hash != nmo.content_hash  # 常量 3→2 任一纳入字段变化即新摘要


def test_ev_cm_n1_01_evaluation_preimage_carries_the_versioned_spec_ref() -> None:
    """evaluation_hash 前像的 condition_mapping_specs 含映射的三键投影（calculate 与 explore）。"""
    expected = [
        {"spec_key": BASE_KEY, "version": VERSION, "spec_hash": BASE_CONTENT_HASH},
        {"spec_key": NMO_KEY, "version": VERSION, "spec_hash": NMO_CONTENT_HASH},
    ]  # 按 spec_key/version/spec_hash 排序；不另设 content_hash 投影键
    calculate = build_evaluation_preimage(_calculate_context())
    assert calculate["semantics"]["condition_mapping_specs"] == expected
    explore = build_evaluation_preimage(_explore_context())
    assert explore["semantics"]["terminal_evaluation"]["condition_mapping_specs"] == expected


def test_ev_cm_n1_01_dependency_entry_carries_the_same_digest() -> None:
    """DependencyEntry：kind=condition_mapping，content_digest=spec_hash=content_hash。"""
    index = _index()
    entry = index.dependencies[0]
    assert entry.kind == "condition_mapping"
    assert entry.content_digest == _ref(_n_minus_one()).spec_hash == _n_minus_one().content_hash
    assert (entry.id, entry.version, entry.dependency_key) == (NMO_KEY, VERSION, NMO_KEY)
    assert index.field_dependencies[0].dependency_keys == (NMO_KEY,)
    assert index.unresolved_dependencies == ()


def test_ev_cm_n1_01_installation_scale_untouched_by_n_minus_one() -> None:
    """n−1 前后 InstallationScale 深比较相等，不生成新 DesignRevision（§4.3.2.1）。

    WP1 可执行部分＝结构不变量：映射只指向运行参数规格（选择器与表达式树没有
    安装规模槽），InstallationScale 深不可变，构造前像与依赖索引前后 DesignRevision
    深比较相等且仍是同一对象。
    """
    revision = _revision()
    installation = revision.instances[0].installation
    assert installation.model_dump(mode="json") == {  # 夹具固定：安装数 3 与非空 dimensions
        "counts": {"pool": 3}, "dimensions": {"volume": VOLUME},
    }
    base, nmo = _base(), _n_minus_one()
    assert base.expression.value == 3 == installation.counts["pool"]  # 基线映射＝安装数
    assert nmo.expression.value == 2  # n−1：3→2（求值本身归 WP3）
    assert isinstance(nmo.selector, NMinusOneConditionSelector)
    assert nmo.selector.instance_set.instance_ids == (POOL_INSTANCE,)  # 选中该 pool 实例
    assert nmo.target_parameter.spec_key == N_ACTIVE == _n_active().spec_key  # 目标是运行参数
    assert _n_active().data_type == "int"
    assert "installation" not in ConditionMappingSpec.model_fields  # 映射规格无安装规模槽
    with pytest.raises(TypeError):
        installation.counts["pool"] = 2  # type: ignore[index]
    with pytest.raises(TypeError):
        installation.dimensions["volume"] = None  # type: ignore[index]
    with pytest.raises(Exception):
        revision.instances[0].installation = installation  # type: ignore[misc]
    frozen = revision.model_dump(mode="json")
    build_evaluation_preimage(_calculate_context())
    build_versioned_spec_preimage(nmo)
    _index()
    assert revision.model_dump(mode="json") == frozen  # 前后深比较相等、同一对象
    assert revision.instances[0].installation == installation
