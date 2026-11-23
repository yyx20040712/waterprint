"""WP1 result 契约测试：公共信封与三类 Result 严格判别。

覆盖:  domain-schemas §9/§9.1～§9.3；spatial §2（GeometryProjection 复用）；
       §13.3 第 8 条（缺语义槽/跨 kind 拒绝）。
"""

from __future__ import annotations

import json
import uuid

import pytest

from waterprint.contracts.result import (
    CalculateResult,
    CandidateSummaryPageRef,
    ExploreResult,
    InstanceObservationSummary,
    Result,
    ResultWarning,
    SpatialCheckConclusion,
    SpatialResult,
)

TS = "2026-11-23T08:00:00.000000Z"


def _load(model: object, payload: object) -> object:
    """外部 JSON 装载路径（domain §12.2）：经 JSON 文本装载（数组→tuple 语义）。"""
    return model.model_validate_json(json.dumps(payload, ensure_ascii=False))  # type: ignore[attr-defined]



def _id() -> str:
    return str(uuid.uuid4())


def _digest() -> str:
    return "ab" * 32


def _blob() -> dict[str, object]:
    return {"content_digest": _digest(), "schema_version": "1.0.0"}


def _calculate_payload() -> dict[str, object]:
    return {
        "schema_version": "1.0.0",
        "engineering_status": "feasible",
        "instance_observations": [
            {
                "instance_id": _id(),
                "unit_type": "aao_bioreactor",
                "observations": _blob(),
                "observation_count": 3,
            }
        ],
        "warnings": [
            {
                "code": "hydraulic_weir_overflow_risk",
                "instance_id": _id(),
                "condition_key": "design",
                "details_ref": None,
            }
        ],
        "actual_dependency_index": _blob(),
    }


def _explore_payload() -> dict[str, object]:
    return {
        "schema_version": "1.0.0",
        "candidate_summary_pages": [
            {"page_index": 0, "page": _blob(), "candidate_count": 50},
            {"page_index": 1, "page": _blob(), "candidate_count": 12},
        ],
        "comparison_semantics_hash": _digest(),
        "evaluation_stage": "partial_final",
    }


def _spatial_result_payload() -> dict[str, object]:
    source = {
        "role": "calculate",
        "run_id": _id(),
        "result_id": _id(),
        "run_fingerprint": _digest(),
        "result_content_digest": _digest(),
    }
    layout_ref = {"layout_id": _id(), "revision": 1, "layout_hash": _digest()}
    return {
        "schema_version": "1.0.0",
        "spatial_check_conclusions": [
            {"check": "geometry_projection", "conclusion": "passed", "details_ref": None}
        ],
        "geometry_projection": {
            "schema_version": "1.0.0",
            "projection_rule_set": {
                "spec_key": "projection.municipal",
                "version": "1.0.0",
                "spec_hash": _digest(),
            },
            "source_set": {
                "schema_version": "result_source_set_preimage/v1",
                "kind": "spatial",
                "project_id": _id(),
                "sources": [source],
                "layout_ref": layout_ref,
                "layout_hash": layout_ref["layout_hash"],
                "condition_plan_ref": None,
                "spatial_options": {
                    "schema_version": "1.0.0",
                    "kind": "spatial",
                    "layout_ref": layout_ref,
                    "projection_rule_set": {
                        "spec_key": "projection.municipal",
                        "version": "1.0.0",
                        "spec_hash": _digest(),
                    },
                    "checks": ["geometry_projection"],
                },
                "export_options": None,
                "verification_policy": _blob(),
                "verification_snapshot_hash": None,
            },
            "units": {"length_unit": "m", "angle_unit": "deg"},
            "coordinate_basis": {
                "kind": "local_engineering",
                "length_unit": "m",
                "origin": {
                    "x": {"value": "0", "scale": 3, "unit": "m", "dimension": "length"},
                    "y": {"value": "0", "scale": 3, "unit": "m", "dimension": "length"},
                },
                "crs": None,
                "axis_convention": "wp-axis/east-north-up@1.0.0",
                "georeferencing_ref": None,
            },
            "instances": [],
            "geometry_fingerprint": _digest(),
        },
        "artifact_refs": [],
    }


def _result_payload(result_type: str = "calculate") -> dict[str, object]:
    content = {
        "calculate": _calculate_payload(),
        "explore": _explore_payload(),
        "spatial": _spatial_result_payload(),
    }[result_type]
    return {
        "result_id": _id(),
        "run_id": _id(),
        "result_type": result_type,
        "schema_version": "1.0.0",
        "content_digest": _digest(),
        "content": content,
        "created_at": TS,
    }


@pytest.mark.parametrize("result_type", ["calculate", "explore", "spatial"])
def test_result_roundtrip_branches(result_type: str) -> None:
    result = Result.model_validate_json(
        json.dumps(_result_payload(result_type), ensure_ascii=False)
    )
    assert Result.model_validate_json(result.model_dump_json()) == result
    assert result.result_type == result_type


def test_result_type_content_mismatch_rejected() -> None:
    payload = _result_payload("calculate")
    payload["result_type"] = "spatial"
    with pytest.raises(Exception):
        _load(Result, payload)
    payload = _result_payload("explore")
    payload["result_type"] = "unknown"
    with pytest.raises(Exception):
        _load(Result, payload)


def test_result_schema_version_must_match_content() -> None:
    payload = _result_payload("calculate")
    payload["schema_version"] = "2.0.0"
    with pytest.raises(Exception):
        _load(Result, payload)


def test_result_extra_forbidden_no_latest_slot() -> None:
    payload = _result_payload("calculate")
    payload["is_current"] = True
    with pytest.raises(Exception):
        _load(Result, payload)
    result = Result.model_validate_json(
        json.dumps(_result_payload("calculate"), ensure_ascii=False)
    )
    with pytest.raises(Exception):
        result.content_digest = _digest()  # type: ignore[misc]


# ── §9.1 CalculateResult ────────────────────────────────────────────────
def test_calculate_result_rules() -> None:
    payload = _calculate_payload()
    payload["engineering_status"] = "pending"
    with pytest.raises(Exception):
        _load(CalculateResult, payload)
    payload = _calculate_payload()
    observation = payload["instance_observations"][0]  # type: ignore[index]
    payload["instance_observations"] = [observation, {**observation}]  # type: ignore[list-item]
    with pytest.raises(Exception):
        _load(CalculateResult, payload)
    summary = _load(InstanceObservationSummary, observation)  # type: ignore[arg-type]
    assert summary.observation_count == 3


def test_result_warning_null_slots() -> None:
    warning = ResultWarning(
        code="plant_level_notice", instance_id=None, condition_key=None, details_ref=None
    )
    assert warning.model_dump(mode="json")["instance_id"] is None
    from waterprint.contracts.run_options import BlobRef

    page = CandidateSummaryPageRef(
        page_index=0, page=BlobRef(content_digest=_digest(), schema_version="1.0.0"),
        candidate_count=1,
    )
    assert page.model_dump(mode="json")["page"]["schema_version"] == "1.0.0"


# ── §9.2 ExploreResult ──────────────────────────────────────────────────
def test_explore_result_page_rules() -> None:
    payload = _explore_payload()
    payload["candidate_summary_pages"] = [
        {"page_index": 1, "page": _blob(), "candidate_count": 10},
        {"page_index": 0, "page": _blob(), "candidate_count": 10},
    ]
    with pytest.raises(Exception):  # page_index 必须严格递增
        _load(ExploreResult, payload)
    payload = _explore_payload()
    payload["candidate_summary_pages"] = [
        {"page_index": 0, "page": _blob(), "candidate_count": 0}
    ]
    with pytest.raises(Exception):  # 空页不得登记
        _load(ExploreResult, payload)
    payload = _explore_payload()
    payload["evaluation_stage"] = "succeeded"
    with pytest.raises(Exception):
        _load(ExploreResult, payload)


# ── §9.3 SpatialResult ──────────────────────────────────────────────────
def test_spatial_result_conclusion_rules() -> None:
    payload = _spatial_result_payload()
    payload["spatial_check_conclusions"] = [
        {"check": "geometry_projection", "conclusion": "passed", "details_ref": None},
        {"check": "geometry_projection", "conclusion": "unknown", "details_ref": _blob()},
    ]
    with pytest.raises(Exception):  # check 重复拒绝（逐项覆盖）
        _load(SpatialResult, payload)
    with pytest.raises(Exception):  # conclusion 封闭枚举
        _load(SpatialCheckConclusion,
            {"check": "unit_consistency", "conclusion": "error", "details_ref": None}
        )
