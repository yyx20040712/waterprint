"""WP1 condition_plan 契约测试：2+k 有序计划与 DesignSpace。

覆盖:  domain-schemas §7.1～§7.3（基线/n−1/有序性与完整性 DS-P05）、
       §7.4（DesignSpace 封闭模型与唯一性）；hashing §5.1（conditions
       数组原序入前像——H24 有序性的 Schema 面）。
"""

from __future__ import annotations

import json
import uuid

import pytest

from waterprint.contracts.condition_plan import (
    BaseCondition,
    ConditionPlan,
    DesignSpace,
    DesignSpaceAxis,
    DesignSpaceRef,
    FixedContextBinding,
    NMinusOneCondition,
)
from waterprint.contracts.engineering_quantity import EngineeringQuantity
from waterprint.contracts.schema_common import (
    DesignRevisionRef,
    VersionedSpecRef,
)


def _load(model: object, payload: object) -> object:
    """外部 JSON 装载路径（domain §12.2）：经 JSON 文本装载（数组→tuple 语义）。"""
    return model.model_validate_json(json.dumps(payload, ensure_ascii=False))  # type: ignore[attr-defined]



def _id() -> str:
    return str(uuid.uuid4())


def _digest() -> str:
    return "ab" * 32


def _n_minus_one(ordinal: int, instance_id: str | None = None) -> dict[str, object]:
    return {
        "condition_key": f"n_minus_1:{ordinal}",
        "entry_type": "n_minus_1",
        "base_flow_case": "design",
        "instance_id": instance_id or _id(),
    }


def _plan_payload(k: int = 2) -> dict[str, object]:
    return {
        "schema_version": "1.0.0",
        "conditions": [
            {"condition_key": "design", "entry_type": "base", "flow_case": "design"},
            {"condition_key": "avg", "entry_type": "base", "flow_case": "avg"},
            *[_n_minus_one(ordinal) for ordinal in range(1, k + 1)],
        ],
    }


# ── §7.1/§7.2 判别模型 ───────────────────────────────────────────────────
def test_base_condition_key_matches_flow_case() -> None:
    assert BaseCondition(
        condition_key="design", entry_type="base", flow_case="design"
    ).flow_case == "design"
    with pytest.raises(Exception):
        _load(BaseCondition,
            {"condition_key": "avg", "entry_type": "base", "flow_case": "design"}
        )


def test_n_minus_one_key_pattern() -> None:
    entry = _load(NMinusOneCondition, _n_minus_one(1))
    assert entry.condition_key == "n_minus_1:1"
    for bad_key in ("n_minus_1:0", "nm1:1", "n_minus_1", "design"):
        with pytest.raises(Exception):
            _load(NMinusOneCondition, {**_n_minus_one(1), "condition_key": bad_key})


# ── §7.3 有序性与完整性 ─────────────────────────────────────────────────
def test_plan_roundtrip_preserves_array_order() -> None:
    plan = ConditionPlan.model_validate_json(json.dumps(_plan_payload(k=3)))
    assert [type(entry).__name__ for entry in plan.conditions] == [
        "BaseCondition", "BaseCondition", "NMinusOneCondition",
        "NMinusOneCondition", "NMinusOneCondition",
    ]
    dumped = json.loads(plan.model_dump_json())
    assert [condition["condition_key"] for condition in dumped["conditions"]] == [
        "design", "avg", "n_minus_1:1", "n_minus_1:2", "n_minus_1:3",
    ]
    assert ConditionPlan.model_validate_json(plan.model_dump_json()) == plan


def test_plan_rejects_baseline_order_swap() -> None:
    payload = _plan_payload(k=0)
    payload["conditions"] = list(reversed(payload["conditions"]))  # type: ignore[arg-type]
    with pytest.raises(Exception):
        _load(ConditionPlan, payload)


def test_plan_rejects_missing_baseline_or_short_plan() -> None:
    payload = _plan_payload(k=0)
    payload["conditions"] = payload["conditions"][1:]  # type: ignore[assignment]
    with pytest.raises(Exception):
        _load(ConditionPlan, payload)
    with pytest.raises(Exception):
        _load(ConditionPlan, {"schema_version": "1.0.0", "conditions": []})


def test_plan_rejects_duplicate_baseline() -> None:
    payload = _plan_payload(k=1)
    payload["conditions"][1] = payload["conditions"][0]  # type: ignore[index]
    with pytest.raises(Exception):
        _load(ConditionPlan, payload)


def test_plan_rejects_ordinal_and_instance_violations() -> None:
    payload = _plan_payload(k=2)
    payload["conditions"][3] = _n_minus_one(2, payload["conditions"][2]["instance_id"])  # type: ignore[index,arg-type]
    with pytest.raises(Exception):  # 同 instance 重复
        _load(ConditionPlan, payload)
    payload = _plan_payload(k=2)
    payload["conditions"][3] = _n_minus_one(1)  # type: ignore[index]
    with pytest.raises(Exception):  # 序号不连续
        _load(ConditionPlan, payload)


def test_plan_deep_frozen() -> None:
    plan = ConditionPlan.model_validate_json(json.dumps(_plan_payload(k=1)))
    with pytest.raises(Exception):
        plan.conditions[0].flow_case = "avg"  # type: ignore[misc]
    with pytest.raises(Exception):
        plan.conditions = ()  # type: ignore[misc]


# ── §7.4 DesignSpace ────────────────────────────────────────────────────
def _axis(axis_key: str = "sludge_age", instance_id: str | None = None) -> dict[str, object]:
    return {
        "axis_key": axis_key,
        "parameter_spec": {
            "spec_key": "parameter.sludge_age",
            "version": "1.0.0",
            "spec_hash": _digest(),
        },
        "target_kind": "instance_parameter" if instance_id else "process_assumption",
        "instance_id": instance_id,
        "parameter_key": "sludge_age",
        "discrete_values": [
            {"value": "12000", "scale": 3, "unit": "d", "dimension": "time"},
            {"value": "20000", "scale": 3, "unit": "d", "dimension": "time"},
        ],
    }


def _space_payload() -> dict[str, object]:
    return {
        "schema_version": "1.0.0",
        "design_space_id": _id(),
        "revision": 1,
        "design_space_hash": _digest(),
        "base_design_revision": {
            "design_revision_id": _id(),
            "design_id": _id(),
            "revision": 5,
            "process_hash": _digest(),
        },
        "allowed_template_refs": [
            {"spec_key": "template.aao", "version": "1.0.0", "spec_hash": _digest()}
        ],
        "allowed_topology_operation_refs": [],
        "axes": [_axis()],
        "fixed_context": [
            {
                "context_key": "effluent_target",
                "value": {"value": "10000", "scale": 3, "unit": "mg/L", "dimension": "concentration"},
            }
        ],
        "boundary_signature": _digest(),
        "boundary_spec_refs": [],
        "specification_refs": [],
    }


def test_design_space_roundtrip_and_frozen() -> None:
    space = DesignSpace.model_validate_json(json.dumps(_space_payload()))
    assert DesignSpace.model_validate_json(space.model_dump_json()) == space
    with pytest.raises(Exception):
        space.axes[0].axis_key = "x"  # type: ignore[misc]


def test_design_space_axis_target_kind_coupling() -> None:
    payload = _space_payload()
    payload["axes"] = [_axis(instance_id=None)]
    assert payload["axes"][0]["target_kind"] == "process_assumption"
    with pytest.raises(Exception):  # instance_parameter ⇒ instance_id 必填
        payload["axes"] = [{**_axis(instance_id=None), "target_kind": "instance_parameter"}]
        _load(DesignSpace, payload)


def test_design_space_axis_discrete_values_rules() -> None:
    base = _axis()
    with pytest.raises(Exception):  # 空
        _load(DesignSpaceAxis, {**base, "discrete_values": []})
    with pytest.raises(Exception):  # unknown 档
        _load(DesignSpaceAxis,
            {
                **base,
                "discrete_values": [
                    {"value": None, "scale": 3, "unit": "d", "dimension": "time"}
                ],
            }
        )
    with pytest.raises(Exception):  # 重复
        _load(DesignSpaceAxis, {**base, "discrete_values": base["discrete_values"] * 2})  # type: ignore[operator]


def test_design_space_uniqueness_rules() -> None:
    payload = _space_payload()
    payload["axes"] = [_axis(), _axis(axis_key="sludge_age")]
    with pytest.raises(Exception):
        _load(DesignSpace, payload)
    payload = _space_payload()
    payload["allowed_template_refs"] = payload["allowed_template_refs"] * 2  # type: ignore[operator]
    with pytest.raises(Exception):
        _load(DesignSpace, payload)
    payload = _space_payload()
    payload["fixed_context"] = payload["fixed_context"] * 2  # type: ignore[operator]
    with pytest.raises(Exception):
        _load(DesignSpace, payload)


def test_design_space_extra_forbidden_and_ref_fields() -> None:
    with pytest.raises(Exception):
        _load(DesignSpace, {**_space_payload(), "budget": 10})
    ref = DesignSpaceRef(
        design_space_id=_id(), revision=2, design_space_hash=_digest()
    )
    assert set(ref.model_dump(mode="json")) == {
        "design_space_id", "revision", "design_space_hash",
    }


def test_fixed_context_binding_quantity_branch() -> None:
    binding = _load(FixedContextBinding,
        {
            "context_key": "effluent_target",
            "value": {
                "value": "10000", "scale": 3, "unit": "mg/L",
                "dimension": "concentration",
            },
        }
    )
    assert binding.value.value == "10000"
