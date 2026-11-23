"""WP1 evaluation_specs 契约测试：五件评价规格与共用值对象。

覆盖:  evaluation §4.1（共用值对象）、§4.2（FormulaSpec）、§4.3/§4.3.1
       （ParameterSpec 严格联合）、§4.3.2（ConditionMappingSpec 封闭树）、
       §4.4（ConstraintSpec 严格方向）；SCHEMA 域。
"""

from __future__ import annotations

import json

import pytest

from waterprint.contracts.engineering_quantity import EngineeringQuantity
from waterprint.contracts.evaluation_specs import (
    ApplicabilitySpec,
    BaseConditionSelector,
    ConditionMappingSpec,
    ConstraintSpec,
    FormulaSpec,
    InstanceSetExpression,
    MappingExpression,
    NMinusOneConditionSelector,
    ParameterDefault,
    ParameterSpec,
    QuantityIO,
    SourceRef,
    ThresholdSpec,
    ToleranceSpec,
    ValueRange,
    VerificationRequirement,
)

H = "ab" * 32
def qty(v):
    return {"value": v, "scale": 1, "unit": "mg/L", "dimension": "concentration"}


def _load(model, payload):
    return model.model_validate_json(json.dumps(payload, ensure_ascii=False))


def _applic() -> dict:
    return {"condition_keys": [], "unit_types": ["a2o_tank"], "process_scope": [], "scale_range": None}


def _source() -> dict:
    return {"source_type": "independent_calc", "source_id": "hc-1", "document_version": None,
            "locator": "sheet-1", "page": None, "evidence_ref": None}


def _tol_none() -> dict:
    return {"kind": "none", "absolute_value": None, "relative_value": None, "unit": "mg/L"}


def _formula() -> dict:
    return {
        "spec_key": "formula.a2o.volume", "version": "1.0.0", "spec_hash": H,
        "controlled_entrypoint": "flows.a2o:volume",
        "inputs": [{"field_id": "q", "symbol": "Q", "quantity_kind": "flow", "unit": "m3/d"}],
        "outputs": [{"field_id": "v", "symbol": "V", "quantity_kind": "volume", "unit": "m3"}],
        "dependencies": [{"spec_key": "parameter.mlss", "version": "1.0.0", "spec_hash": H}],
        "sources": [_source()], "applicability": _applic(),
        "verification_requirements": [
            {"method": "analysis", "tolerance": _tol_none(), "required_evidence": [_source()]}],
    }


def _param(**over) -> dict:
    payload = {
        "spec_key": "parameter.mlss", "version": "1.0.0", "spec_hash": H,
        "data_type": "quantity", "unit": "mg/L",
        "value_range": {"min": qty("1500"), "max": qty("4500"), "min_inclusive": True, "max_inclusive": True},
        "default": {"value": qty("3000"), "source": _source()},
        "role": "coefficient", "explorable": False, "discrete_values": None,
        "sources": [_source()], "missing_policy": "error",
    }
    payload.update(over)
    return payload


def _constraint(direction="le", lower=None, upper="20") -> dict:
    return {
        "spec_key": "constraint.bod", "version": "1.0.0", "spec_hash": H,
        "observed_field_id": "effluent.bod",
        "threshold": {"lower": lower, "upper": qty(upper) if upper else None,
                      "lower_inclusive": True, "upper_inclusive": True},
        "unit": "mg/L", "direction": direction, "tolerance": _tol_none(),
        "applicability": _applic(), "strength": "hard", "missing_value_policy": "unknown",
        "sources": [_source()],
    }


# ── 往返与冻结 ─────────────────────────────────────────────────────
def test_formula_spec_roundtrip_and_frozen() -> None:
    spec = _load(FormulaSpec, _formula())
    again = _load(FormulaSpec, json.loads(spec.model_dump_json()))
    assert spec == again
    with pytest.raises(Exception):
        spec.spec_key = "other"  # type: ignore[misc]


def test_formula_rejects_empty_outputs_and_extra_key() -> None:
    bad = _formula() | {"outputs": []}
    with pytest.raises(Exception):
        _load(FormulaSpec, bad)
    bad2 = _formula() | {"extra": 1}
    with pytest.raises(Exception):
        _load(FormulaSpec, bad2)


def test_normative_text_requires_locator() -> None:
    bad = _source() | {"source_type": "normative_text", "document_version": None}
    with pytest.raises(Exception):
        _load(SourceRef, bad)
    ok = _source() | {"source_type": "normative_text", "document_version": "2021", "page": "12"}
    assert _load(SourceRef, ok).source_type == "normative_text"


# ── ParameterSpec 严格联合 ─────────────────────────────────────────
def test_parameter_default_branch_must_match_data_type() -> None:
    bad = _param(default={"value": "text", "source": _source()})
    with pytest.raises(Exception):
        _load(ParameterSpec, bad)


def test_parameter_quantity_requires_unit_and_range() -> None:
    with pytest.raises(Exception):
        _load(ParameterSpec, _param(unit=None))
    with pytest.raises(Exception):
        _load(ParameterSpec, _param(value_range=None))


def test_parameter_discrete_values_homogeneous_and_unique() -> None:
    good = _param(
        explorable=True,
        discrete_values=[qty("2000"), qty("3000")],
    )
    spec = _load(ParameterSpec, good)
    assert len(spec.discrete_values or ()) == 2
    with pytest.raises(Exception):
        _load(ParameterSpec, _param(discrete_values=[qty("2000"), qty("2000")]))
    with pytest.raises(Exception):
        _load(ParameterSpec, _param(discrete_values=["2000"]))
    with pytest.raises(Exception):
        _load(ParameterSpec, _param(discrete_values=[{"value": None, "scale": 1, "unit": "mg/L", "dimension": "concentration"}]))


def test_parameter_missing_policy_use_default_requires_default() -> None:
    with pytest.raises(Exception):
        _load(ParameterSpec, _param(missing_policy="use_default", default=None))


# ── ConstraintSpec 严格方向 ────────────────────────────────────────
@pytest.mark.parametrize("direction,lower,upper", [
    ("le", None, "20"), ("lt", None, "20"), ("ge", "10", None), ("gt", "10", None),
])
def test_constraint_direction_threshold_coupling(direction, lower, upper) -> None:
    spec = _load(ConstraintSpec, _constraint(direction, qty(lower) if lower else None, upper))
    assert spec.direction == direction


@pytest.mark.parametrize("direction,lower,upper", [
    ("le", "10", "20"), ("ge", "10", "20"), ("lt", "10", None), ("gt", None, "20"),
    ("band", "10", None), ("band", None, "20"),
])
def test_constraint_direction_threshold_mismatch_rejected(direction, lower, upper) -> None:
    with pytest.raises(Exception):
        _load(ConstraintSpec, _constraint(
            direction, qty(lower) if lower else None, upper if upper else None))


def test_constraint_missing_value_policy_only_unknown() -> None:
    with pytest.raises(Exception):
        _load(ConstraintSpec, _constraint() | {"missing_value_policy": "zero"})


# ── ToleranceSpec 判别耦合 ─────────────────────────────────────────
def test_tolerance_kind_coupling() -> None:
    ok = {"kind": "absolute",
          "absolute_value": qty("5"), "relative_value": None, "unit": "mg/L"}
    assert _load(ToleranceSpec, ok).kind == "absolute"
    with pytest.raises(Exception):
        _load(ToleranceSpec, ok | {"absolute_value": None})
    with pytest.raises(Exception):
        _load(ToleranceSpec, ok | {"absolute_value": {"value": "5", "scale": 1, "unit": "g/m3", "dimension": "concentration"}})


# ── ConditionMappingSpec 封闭表达式树 ──────────────────────────────
def _cond_map(selector=None, expression=None) -> dict:
    return {
        "schema_version": "1.0.0", "spec_key": "cm.a2o", "version": "1.0.0",
        "selector": selector or {"kind": "base", "flow_case": "design"},
        "target_parameter": {"spec_key": "parameter.n_active", "version": "1.0.0", "spec_hash": H},
        "expression": expression or {"kind": "quantity", "parameter": None,
                                     "value": {"value": "3", "scale": 0, "unit": "", "dimension": "dimensionless"},
                                     "operator": None, "operands": None},
        "unit": None, "quantity_policy_ref": None, "source_ref": _source(),
        "applicability": _applic(), "content_hash": H,
    }


def test_condition_mapping_selectors() -> None:
    spec = _load(ConditionMappingSpec, _cond_map())
    assert isinstance(spec.selector, BaseConditionSelector)
    nmo = _cond_map(selector={
        "kind": "n_minus_1",
        "instance_set": {"kind": "unit_type", "instance_ids": None, "unit_type": "a2o_tank"}})
    assert isinstance(_load(ConditionMappingSpec, nmo).selector, NMinusOneConditionSelector)
    with pytest.raises(Exception):
        _load(InstanceSetExpression, {"kind": "explicit_instances", "instance_ids": [], "unit_type": None})


@pytest.mark.parametrize("operator,n,ok", [
    ("add", 2, True), ("add", 1, False), ("subtract", 2, True), ("subtract", 3, False),
    ("negate", 1, True), ("negate", 2, False), ("min", 2, True), ("if", 3, True), ("if", 2, False),
])
def test_mapping_expression_operator_arity(operator, n, ok) -> None:
    # 显式 null 风格：非判别槽一律显式携带（§12.2.2 可空不等于可省略）
    operands = [
        {"kind": "constant", "parameter": None, "value": 1, "operator": None, "operands": None},
        {"kind": "constant", "parameter": None, "value": 2, "operator": None, "operands": None},
        {"kind": "constant", "parameter": None, "value": 3, "operator": None, "operands": None},
    ][:n]
    node = {"kind": "operator", "parameter": None, "value": None,
            "operator": operator, "operands": operands}
    if ok:
        assert _load(MappingExpression, node).operator == operator
    else:
        with pytest.raises(Exception):
            _load(MappingExpression, node)


def test_mapping_expression_constant_rejects_float_and_quantity_branch() -> None:
    with pytest.raises(Exception):
        _load(MappingExpression, {"kind": "constant", "parameter": None, "value": 1.5,
                                  "operator": None, "operands": None})
    ok = _load(MappingExpression, {"kind": "quantity", "parameter": None, "value": qty("3"),
                                   "operator": None, "operands": None})
    assert ok.kind == "quantity"


# ── 共用值对象杂项 ────────────────────────────────────────────────
def test_threshold_requires_at_least_one_bound() -> None:
    with pytest.raises(Exception):
        _load(ThresholdSpec, {"lower": None, "upper": None,
                              "lower_inclusive": True, "upper_inclusive": True})


def test_value_range_and_quantity_io_roundtrip() -> None:
    vr = _load(ValueRange, {"min": None, "max": qty("10"), "min_inclusive": False, "max_inclusive": True})
    assert vr.max is not None
    io = _load(QuantityIO, {"field_id": "q", "symbol": "Q", "quantity_kind": "flow", "unit": "m3/d"})
    assert io.field_id == "q"
    vr2 = _load(VerificationRequirement, {"method": "inspection", "tolerance": _tol_none(), "required_evidence": [_source()]})
    assert vr2.method == "inspection"
