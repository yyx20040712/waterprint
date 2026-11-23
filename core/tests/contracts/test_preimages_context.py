"""WP1 preimages_context 契约测试：layout/condition/evaluation/view 前像。

覆盖:  hashing §5.1（layout/condition 行）、§5.2（evaluation 按 kind）、
       §5.3（view_hash）；HASH 域（H03～H09 向量对拍＋条件原序 H24/H25）。
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from waterprint.contracts.condition_plan import (
    BaseCondition,
    ConditionPlan,
    DesignSpaceRef,
    NMinusOneCondition,
)
from waterprint.contracts.engineering_quantity import EngineeringQuantity
from waterprint.contracts.preimages_context import (
    CalculateEvaluationContext,
    ExploreEvaluationContext,
    ExportEvaluationContext,
    SpatialEvaluationContext,
    TerminalEvaluationSemantics,
    ViewPagination,
    ViewSampling,
    VisualizationProjectionInput,
    build_condition_preimage,
    build_evaluation_preimage,
    build_layout_preimage,
    build_view_preimage,
)
from waterprint.contracts.run_options import (
    BlobRef,
    CalculateOptions,
    DependencyVersionRef,
    DeterministicSeedPolicy,
    ExploreBudget,
    ExploreOptions,
    ExportOptions,
    ExportOptionSet,
    SnapshotConditionPlanRef,
    SpatialOptions,
)
from waterprint.contracts.schema_common import (
    DesignRevisionRef,
    SiteLayoutRef,
    VersionedSpecRef,
)
from waterprint.contracts.site_layout import CoordinateBasis, Point2, SiteLayout
from waterprint.contracts.view_state import FilterState

VECTOR_FILE = Path(__file__).parent / "vectors" / "hashing_v1.json"
TS = "2026-01-01T00:00:00.000000Z"
LAYOUT_ID = "88888888-8888-4888-8888-888888888888"
PROJECT = "33333333-3333-4333-8333-333333333333"
def digest(n):
    return f"{n:064x}"


def _load(model, payload):
    return model.model_validate_json(json.dumps(payload, ensure_ascii=False))


def _vectors():
    return json.loads(VECTOR_FILE.read_text(encoding="utf-8"))


def _vector(vid):
    return next(v for v in _vectors()["semantic_hash_vectors"] if v["id"] == vid)


def _spec_ref(key, n):
    return {"spec_key": key, "version": "1.0.0", "spec_hash": digest(n)}


def _dep_ref(dtype, key, n):
    return {"dependency_type": dtype, "key": key, "version": "1.0.0", "content_digest": digest(n)}


def _layout() -> SiteLayout:
    return _load(SiteLayout, {
        "schema_version": "1.0.0", "layout_id": LAYOUT_ID, "project_id": PROJECT,
        "revision": 1, "layout_hash": digest(0x55),
        "based_on_design_revision": {
            "design_revision_id": "11111111-1111-4111-8111-111111111111",
            "design_id": "22222222-2222-4222-8222-222222222222",
            "revision": 1, "process_hash": digest(0x11)},
        "geometry_fingerprint": digest(0x66),
        "coordinate_basis": {
            "kind": "local_engineering", "length_unit": "m",
            "origin": {"x": {"value": "1000", "scale": 3, "unit": "m", "dimension": "length"},
                       "y": {"value": "2000", "scale": 3, "unit": "m", "dimension": "length"}},
            "crs": None, "axis_convention": "east-north-up", "georeferencing_ref": None},
        "placements": {}, "created_at": TS})


def _terminal() -> dict:
    return {
        "engine": _dep_ref("engine", "engine.core", 2),
        "formula_specs": [_spec_ref("formula.a2o.volume", 0x41)],
        "parameter_specs": [_spec_ref("parameter.a2o.mlss", 0x42)],
        "constraint_specs": [_spec_ref("constraint.effluent.bod", 0x43)],
        "condition_mapping_specs": [_spec_ref("condition_mapping.a2o.nminus1", 0x44)],
        "data_packages": [_dep_ref("data", "gb18918-2002", 2)],
        "metric_evaluation_definitions": [_spec_ref("metric.energy.per_kwh", 0x45)],
    }


def _calc_context():
    return _load(CalculateEvaluationContext, {
        "schema_version": "evaluation_hash_preimage/v1", "kind": "calculate",
        "options": {"schema_version": "1.0.0", "kind": "calculate",
                    "condition_plan_ref": {"condition_hash": digest(0x71)},
                    "deterministic_seed_policy": {"mode": "fixed", "seed": 7}},
        "semantics": _terminal(),
        "calculation_algorithm": _dep_ref("algorithm", "calc.assemble", 2)})


def _explore_context():
    return _load(ExploreEvaluationContext, {
        "schema_version": "evaluation_hash_preimage/v1", "kind": "explore",
        "options": {"schema_version": "1.0.0", "kind": "explore",
                    "design_space_ref": {"design_space_id": "aaaaaaa1-aaaa-4aaa-8aaa-aaaaaaaaaaa1",
                                         "revision": 1, "design_space_hash": digest(0x61)},
                    "budget": {"max_candidates": 100, "max_final_evaluations": 10},
                    "mode": "search",
                    "search_algorithm": _dep_ref("algorithm", "search.grid", 2),
                    "deterministic_seed_policy": {"mode": "input_hash_derived", "seed": None}},
        "terminal_evaluation": _terminal()})


def _spatial_context():
    return _load(SpatialEvaluationContext, {
        "schema_version": "evaluation_hash_preimage/v1", "kind": "spatial",
        "options": {"schema_version": "1.0.0", "kind": "spatial",
                    "layout_ref": {"layout_id": LAYOUT_ID, "revision": 1, "layout_hash": digest(0x55)},
                    "projection_rule_set": _spec_ref("projection.municipal", 0x51),
                    "checks": ["geometry_projection"]},
        "spatial_algorithms": [_dep_ref("algorithm", "spatial.project", 2)],
        "geometry_projection_definitions": [_spec_ref("projection.tank.outline", 0x54)],
        "data_packages": [_dep_ref("data", "gb18918-2002", 2)]})


def _export_context():
    return _load(ExportEvaluationContext, {
        "schema_version": "evaluation_hash_preimage/v1", "kind": "export",
        "options": {"schema_version": "1.0.0", "kind": "export",
                    "exporter": _dep_ref("exporter", "exporter.dxf", 2),
                    "option_set": {"format": "dxf", "delivery_class_at_creation": "formal",
                                   "renderer": _dep_ref("exporter", "renderer.dxf", 0x52),
                                   "template_ref": None},
                    "verification_policy_ref": {"content_digest": digest(0x53), "schema_version": "1.0.0"}},
        "renderer": _dep_ref("exporter", "renderer.dxf", 0x52),
        "export_policy": _dep_ref("export_policy", "policy.formal", 0x56)})


def _view_input():
    return _load(VisualizationProjectionInput, {
        "schema_version": "view_hash_preimage/v1",
        "run_fingerprint": digest(0x81), "result_content_digest": digest(0x82),
        "projection_version": "1.0.0", "axes": ["cost", "energy"],
        "filters": [], "fixed_context": {},
        "pagination": {"cursor": None, "limit": 100},
        "sampling": {"strategy": "deterministic", "seed": 3}})


def test_layout_preimage_matches_h03() -> None:
    vector = _vector("H03")
    assert build_layout_preimage(_layout()) == vector["input"]


def test_condition_preimage_matches_h04_and_keeps_order() -> None:
    plan = _load(ConditionPlan, {
        "schema_version": "1.0.0", "conditions": [
            {"condition_key": "design", "entry_type": "base", "flow_case": "design"},
            {"condition_key": "avg", "entry_type": "base", "flow_case": "avg"}]})
    assert build_condition_preimage(plan) == _vector("H04")["input"]


def test_h24_order_and_h25_lexical_trap() -> None:
    """H24：异序同集合摘要不同；H25：k=11 声明序不被字典序重排。"""
    vectors = _vectors()["semantic_hash_vectors"]
    h24 = next(v for v in vectors if v["id"] == "H24")
    h24c = next(v for v in vectors if v["id"] == "H24-COUNTEREXAMPLE")
    h25 = next(v for v in vectors if v["id"] == "H25")
    assert h24["expected_sha256"] != h24c["expected_sha256"]
    keys = [c["condition_key"] for c in h25["input"]["conditions"]]
    assert keys == ["design", "avg"] + [f"n_minus_1:{i}" for i in range(1, 12)]
    assert keys != sorted(keys)  # n_minus_1:10 的字典序陷阱（R6-02）


@pytest.mark.parametrize("vid,context", [
    ("H05", _calc_context), ("H06", _explore_context),
    ("H07", _spatial_context), ("H08", _export_context),
])
def test_evaluation_preimages_match_vectors(vid, context) -> None:
    assert build_evaluation_preimage(context()) == _vector(vid)["input"]


def test_evaluation_preimage_search_execution_excluded_from_calculate() -> None:
    preimage = build_evaluation_preimage(_calc_context())
    assert "search_execution" not in preimage["semantics"]
    explore = build_evaluation_preimage(_explore_context())
    assert set(explore["semantics"]) == {"terminal_evaluation", "search_execution"}


def test_view_preimage_matches_h09_and_excludes_presentation() -> None:
    assert build_view_preimage(_view_input()) == _vector("H09")["input"]
    dumped = json.dumps(build_view_preimage(_view_input()))
    assert "theme" not in dumped and "canvas" not in dumped  # 显示态不入缓存键


def test_view_filters_use_full_quantity_shape() -> None:
    view = _view_input().model_copy(update={"filters": [
        _load(FilterState, {"filter_key": "cost_max",
                            "value": {"value": None, "scale": 3, "unit": "m", "dimension": "length"},
                            "enabled": True})]})
    preimage = build_view_preimage(view)
    assert preimage["filters"][0]["value"]["value"] is None
    assert preimage["filters"][0]["value"]["scale"] == 3  # unknown 保留四字段（a6）
