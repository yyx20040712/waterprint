"""WP1 quantity_policies 装载器契约测试：34 行矩阵一致、pending 容忍与负夹具。

覆盖:  hashing §3.2.1（矩阵一致性——34 行身份列）、§3.2.3（蓝本结构/
       policy_id 命名与版本规则/pending 引用）、C-01 口径（引用式 pending
       容忍＋固定槽填实）；data/municipal/quantity-policies-1.0.0.json。
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from waterprint.contracts.engineering_quantity import (
    EngineeringQuantityPolicy,
    EngineeringValueError,
    QuantityPolicyRef,
)
from waterprint.registry.quantity_policies import (
    QuantityPolicyDocument,
    QuantityPolicyRow,
    load_quantity_policies,
    resolve_policy,
)

DATA_FILE = (
    Path(__file__).resolve().parents[3] / "data" / "municipal"
    / "quantity-policies-1.0.0.json"
)

# §3.2.1 矩阵 34 行 row_id 身份基线（与 hashing §3.2.1 行集一致）
EXPECTED_ROW_IDS = {
    "domain.point2.x", "domain.point2.y",
    "domain.placement.rotation", "domain.placement.ground_elevation",
    "domain.unit_instance.parameters", "domain.process_assumptions",
    "domain.installation.dimensions", "domain.project_constraint.arguments",
    "domain.boundary.values", "domain.standard_limit.value",
    "domain.optimization.target", "domain.design_space.axis_values",
    "domain.fixed_context.value", "domain.filter.value",
    "evaluation.objective.value", "evaluation.constraint.raw_value",
    "evaluation.condition.raw_value", "evaluation.margin.value",
    "evaluation.threshold.lower", "evaluation.threshold.upper",
    "evaluation.tolerance.absolute", "evaluation.tolerance.relative",
    "evaluation.parameter.default", "evaluation.parameter.discrete_values",
    "evaluation.mapping.quantity", "evaluation.value_range.min",
    "evaluation.value_range.max", "evaluation.deviation.difference",
    "spatial.water_depth", "spatial.elevation.lower",
    "spatial.elevation.upper", "spatial.circle.radius",
    "spatial.point2.x", "spatial.point2.y",
}
RESOLVED_ROW_IDS = {
    "domain.point2.x", "domain.point2.y",
    "domain.placement.rotation", "domain.placement.ground_elevation",
    "spatial.point2.x", "spatial.point2.y",
}


def _load() -> QuantityPolicyDocument:
    return load_quantity_policies(DATA_FILE)


def _row(document: QuantityPolicyDocument, row_id: str) -> QuantityPolicyRow:
    return next(row for row in document.rows if row.row_id == row_id)


def test_loads_34_rows_matching_matrix_identity() -> None:
    document = _load()
    assert document.schema_version == "1.0.0"
    assert document.registry_version == "municipal-structure-1.0"
    assert {row.row_id for row in document.rows} == EXPECTED_ROW_IDS
    assert len(document.rows) == len(EXPECTED_ROW_IDS)


def test_definition_status_split_and_pending_refs() -> None:
    document = _load()
    resolved = {row.row_id for row in document.rows if row.definition_status == "resolved"}
    pending = [row for row in document.rows if row.definition_status == "pending"]
    assert resolved == RESOLVED_ROW_IDS
    assert len(pending) == len(EXPECTED_ROW_IDS) - len(RESOLVED_ROW_IDS)
    for row in pending:  # C-01：引用式行必须带 definition_ref，null 槽=待解析
        assert row.definition_ref is not None, row.row_id
        assert row.definition_ref["fields"]
    for row_id in RESOLVED_ROW_IDS:  # 固定槽行 definition_ref=null
        assert _row(document, row_id).definition_ref is None


def test_fixed_slot_values_filled() -> None:
    document = _load()
    rotation = _row(document, "domain.placement.rotation")
    assert (rotation.scale, rotation.allowed_scales) == (3, (3,))  # S6-R B1：不可变序列
    assert (rotation.unit, rotation.dimension) == ("deg", "plane_angle")
    assert (rotation.minimum_value, rotation.maximum_value) == ("0", "359999")
    point_x = _row(document, "domain.point2.x")
    assert (point_x.scale, point_x.unit, point_x.dimension) == (3, "m", "length")
    assert point_x.minimum_value is None and point_x.maximum_value is None


def test_shared_policy_id_definitions_consistent() -> None:
    document = _load()
    by_policy: dict[str, QuantityPolicyRow] = {}
    for row in document.rows:
        if row.definition_status != "resolved":
            continue
        key = row.policy_id
        if key in by_policy:
            first = by_policy[key]
            assert (row.scale, row.allowed_scales, row.unit, row.dimension,
                    row.minimum_value, row.maximum_value, row.rounding_mode,
                    row.excess_precision) == (
                first.scale, first.allowed_scales, first.unit, first.dimension,
                first.minimum_value, first.maximum_value, first.rounding_mode,
                first.excess_precision), key
        else:
            by_policy[key] = row


def test_all_rows_policy_version_and_rounding() -> None:
    document = _load()
    for row in document.rows:
        assert row.policy_version == "1.0.0", row.row_id
        assert row.rounding_mode == "half_even", row.row_id
        assert row.excess_precision in ("quantize_and_echo", "reject")


def test_resolve_policy_fixed_slots_and_pending_tolerance() -> None:
    document = _load()
    policy = resolve_policy(document, QuantityPolicyRef(
        policy_id="layout.placement.rotation", policy_version="1.0.0"
    ))
    assert isinstance(policy, EngineeringQuantityPolicy)
    assert policy.scale == 3
    # 引用式行模板未实例化：生产数值闭包解析失败（C-01 §7.1 第 3 条）
    with pytest.raises(EngineeringValueError) as excinfo:
        resolve_policy(document, QuantityPolicyRef(
            policy_id="parameter.aao.load.input", policy_version="1.0.0"
        ))
    assert excinfo.value.code == "engineering_policy_missing"
    with pytest.raises(EngineeringValueError) as excinfo2:
        resolve_policy(document, QuantityPolicyRef(
            policy_id="layout.placement.rotation", policy_version="2.0.0"
        ))
    assert excinfo2.value.code == "engineering_policy_mismatch"


def _mutate(tmp_path: Path, change: object) -> Path:
    data = json.loads(DATA_FILE.read_text(encoding="utf-8"))
    rows = data["rows"]
    if callable(change):
        change(rows)
    target = tmp_path / "policies.json"
    target.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return target


def test_rejects_duplicate_row_id(tmp_path: Path) -> None:
    def change(rows: list[dict[str, object]]) -> None:
        rows.append(dict(rows[0]))

    with pytest.raises(Exception):
        load_quantity_policies(_mutate(tmp_path, change))


def test_rejects_missing_expected_row(tmp_path: Path) -> None:
    with pytest.raises(Exception):
        load_quantity_policies(_mutate(tmp_path, lambda rows: rows.pop(0)))


def test_rejects_resolved_row_with_scale_over_cap(tmp_path: Path) -> None:
    def change(rows: list[dict[str, object]]) -> None:
        row = next(r for r in rows if r["row_id"] == "domain.point2.x")
        row["scale"] = 25
        row["allowed_scales"] = [25]

    with pytest.raises(Exception):
        load_quantity_policies(_mutate(tmp_path, change))


def test_rejects_resolved_row_allowed_scales_mismatch(tmp_path: Path) -> None:
    def change(rows: list[dict[str, object]]) -> None:
        row = next(r for r in rows if r["row_id"] == "domain.point2.y")
        row["allowed_scales"] = [3, 4]

    with pytest.raises(Exception):
        load_quantity_policies(_mutate(tmp_path, change))


def test_rejects_pending_row_without_definition_ref(tmp_path: Path) -> None:
    def change(rows: list[dict[str, object]]) -> None:
        row = next(r for r in rows if r["row_id"] == "domain.filter.value")
        row["definition_ref"] = None

    with pytest.raises(Exception):
        load_quantity_policies(_mutate(tmp_path, change))


def test_rejects_resolved_row_with_template_policy_id(tmp_path: Path) -> None:
    def change(rows: list[dict[str, object]]) -> None:
        row = next(r for r in rows if r["row_id"] == "domain.point2.x")
        row["policy_id"] = "layout.point2.<axis>"

    with pytest.raises(Exception):
        load_quantity_policies(_mutate(tmp_path, change))


def test_rejects_unknown_unit_or_dimension(tmp_path: Path) -> None:
    def change(rows: list[dict[str, object]]) -> None:
        row = next(r for r in rows if r["row_id"] == "domain.point2.x")
        row["unit"] = "kW"

    def change2(rows: list[dict[str, object]]) -> None:
        row = next(r for r in rows if r["row_id"] == "domain.point2.x")
        row["dimension"] = "lengthx"

    with pytest.raises(Exception):
        load_quantity_policies(_mutate(tmp_path, change))
    with pytest.raises(Exception):
        load_quantity_policies(_mutate(tmp_path, change2))


def test_rejects_bad_policy_version_or_registry_version(tmp_path: Path) -> None:
    def change(rows: list[dict[str, object]]) -> None:
        rows[0]["policy_version"] = "1.0"

    with pytest.raises(Exception):
        load_quantity_policies(_mutate(tmp_path, change))


def test_rejects_duplicate_json_keys_in_file_text(tmp_path: Path) -> None:
    raw = DATA_FILE.read_text(encoding="utf-8")
    duplicated = raw.replace(
        '"schema_version": "1.0.0"', '"schema_version": "1.0.0", "schema_version": "1.0.0"', 1
    )
    assert duplicated != raw
    target = tmp_path / "dup.json"
    target.write_text(duplicated, encoding="utf-8")
    with pytest.raises(Exception):
        load_quantity_policies(target)


def test_rejects_missing_file(tmp_path: Path) -> None:
    with pytest.raises(Exception):
        load_quantity_policies(tmp_path / "absent.json")


# ── §12.4.2 深冻结（S6-R B1 整改）：蓝本容器字段不可变＋dump 字节零漂 ─────
def test_policy_document_containers_frozen_and_dump_zero_drift() -> None:
    import hashlib
    import json

    document = load_quantity_policies(DATA_FILE)
    assert isinstance(document.rows, tuple)  # 顶层 rows 冻结
    row = document.rows[0]
    assert isinstance(row.input_dto, tuple) and isinstance(row.preimage_paths, tuple)
    with pytest.raises(AttributeError):
        row.input_dto.append("x")
    with pytest.raises(AttributeError):
        document.rows.append(row)  # type: ignore[arg-type]
    pending = next(r for r in document.rows if r.definition_status == "pending")
    ref = pending.definition_ref
    assert ref is not None and isinstance(ref, dict) and isinstance(ref["fields"], tuple)
    with pytest.raises(TypeError):
        ref.__setitem__("k", 1)
    with pytest.raises(AttributeError):
        ref["fields"].append("x")  # type: ignore[index]
    dumped = json.dumps(document.model_dump(mode="json"), ensure_ascii=False)
    assert hashlib.sha256(dumped.encode()).hexdigest() == (
        "5e46b93dbb2dddf2dbc8401967f4f8a0dd4d96dbc3bf9086bcad003ab29aaa74"
    )  # S6-R 等价性固定字节向量（整改前装载 dump 的 SHA-256）
    assert hashlib.sha256(document.model_dump_json().encode()).hexdigest() == (
        "93b83a825a9fef14f9706568a654b8892df7e6296d42db254b8541269a8c3519"
    )
