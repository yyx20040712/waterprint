"""WP1 preimages_design 契约测试：process/case 前像构造。

覆盖:  hashing §5.1（字段组/排除列）、§4.2（前像共同约束）；HASH 域
       （H01/H02 向量对拍＋排除项断言）。
"""

from __future__ import annotations

import json
from pathlib import Path

from waterprint.contracts.case_schema import (
    BoundaryValueBinding,
    CaseVersion,
    DischargeStandardBinding,
)
from waterprint.contracts.design_schema import (
    BoundaryDefinition,
    BoundaryMetric,
    BoundaryPort,
    DesignRevision,
    InstallationScale,
    MethodSelection,
    UnitInstance,
)
from waterprint.contracts.engineering_quantity import EngineeringQuantity
from waterprint.contracts.preimages_design import build_case_preimage, build_process_preimage

VECTOR_FILE = Path(__file__).parent / "vectors" / "hashing_v1.json"
H = "ab" * 32
DR_ID = "11111111-1111-4111-8111-111111111111"
DESIGN_ID = "22222222-2222-4222-8222-222222222222"
PROJECT = "33333333-3333-4333-8333-333333333333"
CV_ID = "66666666-6666-4666-8666-666666666666"
CASE_ID = "77777777-7777-4777-8777-777777777777"
INST = "44444444-4444-4444-8444-444444444444"
TS = "2026-01-01T00:00:00.000000Z"


def _design_revision(**over) -> DesignRevision:
    payload = {
        "schema_version": "1.0.0", "design_revision_id": DR_ID, "design_id": DESIGN_ID,
        "project_id": PROJECT, "revision": 1, "created_at": TS,
        "process_hash": f"{0x11:064x}", "registry_version": "municipal-structure-1.0",
        "instances": [{
            "instance_id": INST, "unit_type": "a2o_tank",
            "registry_version": "municipal-structure-1.0", "label_zh": "a2o",
            "parameters": {}, "installation": {"counts": {}, "dimensions": {}}}],
        "edges": [], "boundaries": [{
            "boundary_id": "55555555-5555-4555-8555-555555555555",
            "boundary_key": "plant_influent", "direction": "influent",
            "required_metrics": [{"metric_key": "q_avg", "unit": "m3/d", "label_zh": "q"}],
            "ports": [{"port_key": "inlet", "stream_type": "water", "role": "main"}]}],
        "boundary_signature": f"{0x22:064x}",
        "process_assumptions": {},
        "method_selections": [{"method_key": "aeration", "method_version": "1.0.0",
                               "method_hash": f"{0x33:064x}"}],
    }
    payload.update(over)
    return DesignRevision.model_validate_json(json.dumps(payload))


def _case_version(**over) -> CaseVersion:
    payload = {
        "schema_version": "1.0.0", "case_version_id": CV_ID, "case_id": CASE_ID,
        "project_id": PROJECT, "revision": 1, "created_at": TS,
        "case_hash": f"{0x44:064x}", "boundary_signature": f"{0x22:064x}",
        "influent_bindings": [], "effluent_bindings": [],
        "discharge_standard": {"status": "not_applicable", "snapshot": None},
        "project_constraints": [], "evaluation_metrics": [],
        "optimization_objectives": [],
    }
    payload.update(over)
    return CaseVersion.model_validate_json(json.dumps(payload))


def _vectors() -> dict:
    return json.loads(VECTOR_FILE.read_text(encoding="utf-8"))


def _vector(vid: str) -> dict:
    return next(v for v in _vectors()["semantic_hash_vectors"] if v["id"] == vid)


def test_process_preimage_matches_h01_vector() -> None:
    vector = _vector("H01")
    preimage = build_process_preimage(_design_revision())
    assert preimage == vector["input"]
    from waterprint.contracts.canonical_json import HashDomain, hash_semantic
    result = hash_semantic(HashDomain("process_hash"), preimage)
    assert result.value == vector["expected_sha256"]


def test_case_preimage_matches_h02_vector() -> None:
    vector = _vector("H02")
    preimage = build_case_preimage(_case_version())
    assert preimage == vector["input"]
    from waterprint.contracts.canonical_json import HashDomain, hash_semantic
    result = hash_semantic(HashDomain("case_hash"), preimage)
    assert result.value == vector["expected_sha256"]


def test_process_preimage_excludes_ids_labels_and_time() -> None:
    preimage = build_process_preimage(_design_revision(
        design_revision_id="99999999-9999-4999-8999-999999999999",
        created_at="2027-12-31T23:59:59.000000Z"))
    dumped = json.dumps(preimage, sort_keys=True)
    for excluded in ("99999999", "2027-12-31", "label_zh", "design_id", "project_id"):
        assert excluded not in dumped, excluded


def test_process_preimage_sorts_by_stable_keys() -> None:
    other = _design_revision()
    swapped = other.model_copy(update={"method_selections": other.method_selections})
    assert build_process_preimage(other) == build_process_preimage(swapped)
    two = _design_revision(instances=[
        {"instance_id": "44444444-4444-4444-8444-44444444444a",
         "unit_type": "a2o_tank", "registry_version": "municipal-structure-1.0",
         "label_zh": "a", "parameters": {}, "installation": {"counts": {}, "dimensions": {}}},
        {"instance_id": "44444444-4444-4444-8444-44444444444b",
         "unit_type": "sec_tank", "registry_version": "municipal-structure-1.0",
         "label_zh": "b", "parameters": {}, "installation": {"counts": {}, "dimensions": {}}},
    ])
    order = [item["instance_id"] for item in build_process_preimage(two)["instances"]]
    assert order == sorted(order)


def test_case_preimage_bindings_sorted_by_boundary_key() -> None:
    def binding(key: str) -> dict:
        return {
            "boundary_key": key,
            "values": {"q_avg": {"value": "129600", "scale": 0, "unit": "m3/d", "dimension": "flow"}}}
    case = _case_version(
        influent_bindings=[binding("z_in"), binding("a_in")],
        effluent_bindings=[binding("m_out")])
    preimage = build_case_preimage(case)
    keys = [b["boundary_key"] for b in preimage["influent_bindings"]]
    assert keys == sorted(keys)
    assert [b["boundary_key"] for b in preimage["effluent_bindings"]] == ["m_out"]


def test_case_preimage_snapshot_semantics_excludes_audit_fields() -> None:
    case = _case_version(discharge_standard={"status": "bound", "snapshot": {
        "standard_set_id": "12345678-1234-4123-8123-123456789012",
        "binding_entries": [{
            "source_level": "national_standard", "standard_number": "GB 18918-2002",
            "standard_version": "2002", "amendments": [],
            "effective_date": "2003-07-01", "source_refs": [{
                "registry_key": "gb18918", "notice_number": None, "clause": "4.1.3",
                "table": "1", "page": None}]}],
        "limits": [{"metric_key": "bod", "value": {
            "value": "20", "scale": 1, "unit": "mg/L", "dimension": "concentration"},
            "source": {"registry_key": "gb18918", "notice_number": None,
                       "clause": "4.1.3", "table": "1", "page": None}}],
        "receiving_water": None, "applicability_reason": "直排",
        "adjudication": [],
        "created_at": TS, "created_by": "eng"}})
    preimage = build_case_preimage(case)
    dumped = json.dumps(preimage["discharge_standard"], sort_keys=True)
    assert "standard_set_id" not in dumped and "created_at" not in dumped
    assert "created_by" not in dumped and "limits" in dumped
