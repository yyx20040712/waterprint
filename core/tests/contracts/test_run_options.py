"""WP1 run_options 契约测试：四 kind 严格选项与共用值对象。

覆盖:  domain-schemas §8.2.1（DS-O09 关闭后的最小严格模型）；
       hashing §5.2（evaluation 语义槽消费面）。
"""

from __future__ import annotations

import json
import uuid

import pytest
from pydantic import TypeAdapter

from waterprint.contracts.run_options import (
    BlobRef,
    CalculateOptions,
    DependencyVersionRef,
    DeterministicSeedPolicy,
    ExploreBudget,
    ExploreOptions,
    ExportOptions,
    ExportOptionSet,
    RunKindOptions,
    SnapshotConditionPlanRef,
    SpatialOptions,
)
from waterprint.contracts.schema_common import SiteLayoutRef, VersionedSpecRef


def _load(model: object, payload: object) -> object:
    """外部 JSON 装载路径（domain §12.2）：经 JSON 文本装载（数组→tuple 语义）。"""
    return model.model_validate_json(json.dumps(payload, ensure_ascii=False))  # type: ignore[attr-defined]



def _id() -> str:
    return str(uuid.uuid4())


def _digest() -> str:
    return "ab" * 32


def _dep(dependency_type: str = "algorithm") -> dict[str, object]:
    return {
        "dependency_type": dependency_type,
        "key": f"{dependency_type}.main",
        "version": "1.0.0",
        "content_digest": _digest(),
    }


def _calculate_payload() -> dict[str, object]:
    return {
        "schema_version": "1.0.0",
        "kind": "calculate",
        "condition_plan_ref": {"condition_hash": _digest()},
        "deterministic_seed_policy": {"mode": "input_hash_derived", "seed": None},
    }


def _explore_payload() -> dict[str, object]:
    return {
        "schema_version": "1.0.0",
        "kind": "explore",
        "design_space_ref": {
            "design_space_id": _id(),
            "revision": 1,
            "design_space_hash": _digest(),
        },
        "budget": {"max_candidates": 200, "max_final_evaluations": 20},
        "mode": "search",
        "search_algorithm": _dep("algorithm"),
        "deterministic_seed_policy": {"mode": "fixed", "seed": 42},
    }


def _spatial_payload() -> dict[str, object]:
    return {
        "schema_version": "1.0.0",
        "kind": "spatial",
        "layout_ref": {
            "layout_id": _id(),
            "revision": 2,
            "layout_hash": _digest(),
        },
        "projection_rule_set": {
            "spec_key": "projection.municipal",
            "version": "1.0.0",
            "spec_hash": _digest(),
        },
        "checks": ["geometry_projection", "instance_identity"],
    }


def _export_payload() -> dict[str, object]:
    return {
        "schema_version": "1.0.0",
        "kind": "export",
        "exporter": _dep("exporter"),
        "option_set": {
            "format": "ifc4",
            "delivery_class_at_creation": "formal",
            "renderer": None,
            "template_ref": None,
        },
        "verification_policy_ref": {
            "content_digest": _digest(),
            "schema_version": "1.0.0",
        },
    }


# ── 共用严格值对象 ───────────────────────────────────────────────────────
def test_blob_ref_and_dependency_ref_fields() -> None:
    blob = BlobRef(content_digest=_digest(), schema_version="1.0.0")
    assert set(blob.model_dump(mode="json")) == {"content_digest", "schema_version"}
    assert _load(DependencyVersionRef, _dep("engine")).key == "engine.main"
    with pytest.raises(Exception):  # dependency_type 封闭枚举
        _load(DependencyVersionRef, {**_dep(), "dependency_type": "cloud"})
    assert SnapshotConditionPlanRef(condition_hash=_digest()).condition_hash == _digest()


def test_seed_policy_branches() -> None:
    fixed = DeterministicSeedPolicy(mode="fixed", seed=7)
    derived = DeterministicSeedPolicy(mode="input_hash_derived", seed=None)
    assert (fixed.seed, derived.seed) == (7, None)
    with pytest.raises(Exception):
        _load(DeterministicSeedPolicy, {"mode": "fixed", "seed": None})
    with pytest.raises(Exception):
        _load(DeterministicSeedPolicy,
            {"mode": "input_hash_derived", "seed": 1}
        )
    with pytest.raises(Exception):  # 非负
        _load(DeterministicSeedPolicy, {"mode": "fixed", "seed": -1})


def test_budget_bounds() -> None:
    assert ExploreBudget(max_candidates=10, max_final_evaluations=10).max_candidates == 10
    with pytest.raises(Exception):
        ExploreBudget(max_candidates=10, max_final_evaluations=11)
    with pytest.raises(Exception):
        ExploreBudget(max_candidates=0, max_final_evaluations=0)


# ── 四分支判别 ───────────────────────────────────────────────────────────
@pytest.mark.parametrize(
    ("payload", "expected"),
    [
        (_calculate_payload(), CalculateOptions),
        (_explore_payload(), ExploreOptions),
        (_spatial_payload(), SpatialOptions),
        (_export_payload(), ExportOptions),
    ],
)
def test_kind_options_discrimination(
    payload: dict[str, object], expected: type
) -> None:
    adapter = TypeAdapter(RunKindOptions)
    options = adapter.validate_json(json.dumps(payload))
    assert isinstance(options, expected)
    again = adapter.validate_json(adapter.dump_json(options))
    assert again == options


def test_cross_kind_and_unknown_key_rejected() -> None:
    adapter = TypeAdapter(RunKindOptions)
    with pytest.raises(Exception):  # calculate 载荷标 explore 拒绝
        adapter.validate_python(
            {**_calculate_payload(), "kind": "explore", **{
                key: value
                for key, value in _explore_payload().items()
                if key != "kind"
            }}
        )
    with pytest.raises(Exception):  # 未登记 kind 拒绝
        adapter.validate_python({**_calculate_payload(), "kind": "compare"})
    with pytest.raises(Exception):  # extra=forbid
        _load(CalculateOptions, {**_calculate_payload(), "budget": 1})


def test_calculate_requires_seed_policy_no_default() -> None:
    payload = _calculate_payload()
    payload["deterministic_seed_policy"] = None  # type: ignore[assignment]
    with pytest.raises(Exception):
        _load(CalculateOptions, payload)


def test_explore_dependencies_pinned() -> None:
    options = _load(ExploreOptions, _explore_payload())
    assert options.search_algorithm.dependency_type == "algorithm"
    with pytest.raises(Exception):  # search_algorithm 固定 algorithm
        _load(ExploreOptions,
            {**_explore_payload(), "search_algorithm": _dep("engine")}
        )
    with pytest.raises(Exception):  # mode 封闭
        _load(ExploreOptions, {**_explore_payload(), "mode": "sweep"})


def test_spatial_checks_closed_enum() -> None:
    options = _load(SpatialOptions, _spatial_payload())
    assert options.checks == ("geometry_projection", "instance_identity")
    with pytest.raises(Exception):
        _load(SpatialOptions, {**_spatial_payload(), "checks": []})
    with pytest.raises(Exception):
        _load(SpatialOptions,
            {**_spatial_payload(), "checks": ["geometry_projection", "geometry_projection"]}
        )
    with pytest.raises(Exception):
        _load(SpatialOptions, {**_spatial_payload(), "checks": ["visual_check"]})


def test_export_option_set_closed() -> None:
    options = _load(ExportOptions, _export_payload())
    assert options.option_set.format == "ifc4"
    assert options.option_set.delivery_class_at_creation == "formal"
    with pytest.raises(Exception):
        _load(ExportOptionSet,
            {**_export_payload()["option_set"], "format": "obj"}  # type: ignore[dict-item]
        )
    with pytest.raises(Exception):  # exporter 固定 exporter
        _load(ExportOptions, {**_export_payload(), "exporter": _dep("engine")})
    with pytest.raises(Exception):  # 额外未知键拒绝
        _load(ExportOptionSet,
            {**_export_payload()["option_set"], "watermark": "x"}  # type: ignore[dict-item]
        )


def test_site_layout_ref_in_spatial_options() -> None:
    options = _load(SpatialOptions, _spatial_payload())
    assert isinstance(options.layout_ref, SiteLayoutRef)
    assert isinstance(options.projection_rule_set, VersionedSpecRef)
