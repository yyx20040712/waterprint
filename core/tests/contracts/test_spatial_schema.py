"""WP1 spatial_schema 契约测试：六 primitives、槽位信封与 GeometryProjection。

覆盖:  spatial-source-contract §2/§2.1/§2.3.1～§2.3.2/§2.3～§2.5；
       TV8-C10 的 Schema 面（未知 kind/额外键/裸数值/非米制/部分 unknown）。
"""

from __future__ import annotations

import json
import uuid

import pytest

from waterprint.contracts.engineering_quantity import EngineeringQuantity
from waterprint.contracts.schema_common import SiteLayoutRef
from waterprint.contracts.site_layout import Placement, Point2
from waterprint.contracts.spatial_schema import (
    Circle2,
    Compartment,
    ConnectionPoint,
    ElevationPair,
    ElevationSet,
    ElevationSetEntry,
    GeometryFingerprintContext,
    GeometryInstance,
    GeometryPart,
    GeometryProjection,
    GeometrySlot,
    GeometrySlotSource,
    GeometryUnitSpec,
    GeometryUnknown,
    PointPrimitive,
    Polygon2,
    Polyline2,
    RectEnvelope2,
)

POINT_A = {"value": "1000", "scale": 3, "unit": "m", "dimension": "length"}
POINT_B = {"value": "2000", "scale": 3, "unit": "m", "dimension": "length"}
POINT_C = {"value": "3000", "scale": 3, "unit": "m", "dimension": "length"}
DEPTH = {"value": "3500", "scale": 3, "unit": "m", "dimension": "length"}


def _load(model: object, payload: object) -> object:
    """外部 JSON 装载路径（domain §12.2）：经 JSON 文本装载（数组→tuple 语义）。"""
    return model.model_validate_json(json.dumps(payload, ensure_ascii=False))  # type: ignore[attr-defined]



def _id() -> str:
    return str(uuid.uuid4())


def _digest() -> str:
    return "ab" * 32


def _slot_source_payload() -> dict[str, object]:
    return {
        "calculate_result_fields": [
            {"result_id": _id(), "instance_id": _id(), "field_id": "tank.depth"}
        ],
        "site_layout_revision": {
            "layout_id": _id(),
            "revision": 1,
            "layout_hash": _digest(),
        },
        "site_layout_fields": ["placements"],
        "projection_rule": {
            "spec_key": "projection.municipal",
            "version": "1.0.0",
            "spec_hash": _digest(),
        },
        "derivation": None,
    }


def _slot_payload(**overrides: object) -> dict[str, object]:
    base: dict[str, object] = {
        "slot_key": "water_depth",
        "status": "available",
        "required": True,
        "unit": "m",
        "value": DEPTH,
        "source": _slot_source_payload(),
        "unknown": None,
    }
    base.update(overrides)
    return base


def _outline_polygon() -> dict[str, object]:
    return {
        "kind": "polygon",
        "exterior": [
            {"x": POINT_A, "y": POINT_A},
            {"x": POINT_B, "y": POINT_A},
            {"x": POINT_B, "y": POINT_B},
        ],
        "holes": [],
    }


def _projection_payload() -> dict[str, object]:
    layout_ref = {"layout_id": _id(), "revision": 1, "layout_hash": _digest()}
    return {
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
            "sources": [
                {
                    "role": "calculate",
                    "run_id": _id(),
                    "result_id": _id(),
                    "run_fingerprint": _digest(),
                    "result_content_digest": _digest(),
                }
            ],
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
            "verification_policy": {"content_digest": _digest(), "schema_version": "1.0.0"},
            "verification_snapshot_hash": None,
        },
        "units": {"length_unit": "m", "angle_unit": "deg"},
        "coordinate_basis": {
            "kind": "local_engineering",
            "length_unit": "m",
            "origin": {"x": POINT_A, "y": POINT_A},
            "crs": None,
            "axis_convention": "wp-axis/east-north-up@1.0.0",
            "georeferencing_ref": None,
        },
        "instances": [],
        "geometry_fingerprint": _digest(),
    }


# ── §2.3.1 六 primitives ────────────────────────────────────────────────
def test_point_primitive_known_only() -> None:
    _load(PointPrimitive,
        {"kind": "point", "position": {"x": POINT_A, "y": POINT_B}}
    )
    with pytest.raises(Exception):  # 部分未知坐标拒绝
        _load(PointPrimitive,
            {"kind": "point", "position": {"x": {**POINT_A, "value": None}, "y": POINT_B}}
        )
    with pytest.raises(Exception):  # 未知 kind
        _load(PointPrimitive, {"kind": "vertex", "position": {"x": POINT_A, "y": POINT_B}})


def test_polyline_min_two_ordered_points() -> None:
    polyline = _load(Polyline2,
        {"kind": "polyline", "points": [{"x": POINT_A, "y": POINT_A}, {"x": POINT_B, "y": POINT_B}]}
    )
    assert len(polyline.points) == 2  # 点序是语义
    with pytest.raises(Exception):
        _load(Polyline2, {"kind": "polyline", "points": [{"x": POINT_A, "y": POINT_A}]})


def test_polygon_ring_minimums() -> None:
    _load(Polygon2, _outline_polygon())
    with pytest.raises(Exception):  # exterior 至少三点
        _load(Polygon2,
            {"kind": "polygon", "exterior": [{"x": POINT_A, "y": POINT_A}] * 2, "holes": []}
        )
    with pytest.raises(Exception):  # hole 同样至少三点
        _load(Polygon2,
            {
                "kind": "polygon",
                "exterior": _outline_polygon()["exterior"],
                "holes": [[{"x": POINT_A, "y": POINT_A}] * 2],
            }
        )


def test_rect_envelope_axis_order() -> None:
    payload = {
        "kind": "rect_envelope",
        "min": {"x": POINT_A, "y": POINT_B},
        "max": {"x": POINT_C, "y": POINT_B},
    }
    assert _load(RectEnvelope2, payload).max.x.value == "3000"
    with pytest.raises(Exception):  # min>max 拒绝
        _load(RectEnvelope2,
            {
                "kind": "rect_envelope",
                "min": {"x": POINT_C, "y": POINT_A},
                "max": {"x": POINT_A, "y": POINT_C},
            }
        )


def test_elevation_pair_order_and_scale_mismatch() -> None:
    _load(ElevationPair,
        {
            "kind": "elevation_pair",
            "lower": {"value": "500", "scale": 3, "unit": "m", "dimension": "length"},
            "upper": {"value": "11", "scale": 1, "unit": "m", "dimension": "length"},  # 0.5m ≤ 1.1m
        }
    )
    with pytest.raises(Exception):  # lower>upper 拒绝（跨 scale 归一比较）
        _load(ElevationPair,
            {
                "kind": "elevation_pair",
                "lower": {"value": "12000", "scale": 3, "unit": "m", "dimension": "length"},
                "upper": {"value": "11000", "scale": 3, "unit": "m", "dimension": "length"},
            }
        )
    with pytest.raises(Exception):  # 缺值不是标高对
        _load(ElevationPair,
            {
                "kind": "elevation_pair",
                "lower": {"value": None, "scale": 3, "unit": "m", "dimension": "length"},
                "upper": {"value": "11000", "scale": 3, "unit": "m", "dimension": "length"},
            }
        )


def test_circle_radius_positive_quantity() -> None:
    _load(Circle2,
        {"kind": "circle", "center": {"x": POINT_A, "y": POINT_A}, "radius": DEPTH}
    )
    zero = {**DEPTH, "value": "0"}
    with pytest.raises(Exception):
        _load(Circle2,
            {"kind": "circle", "center": {"x": POINT_A, "y": POINT_A}, "radius": zero}
        )
    with pytest.raises(Exception):  # 半径缺 EngineeringQuantity（裸 float）
        _load(Circle2,
            {"kind": "circle", "center": {"x": POINT_A, "y": POINT_A}, "radius": 3.5}
        )


# ── §2.3.2 挂接 ─────────────────────────────────────────────────────────
def test_elevation_set_unique_names() -> None:
    pair = {
        "kind": "elevation_pair",
        "lower": {"value": "10500", "scale": 3, "unit": "m", "dimension": "length"},
        "upper": {"value": "11000", "scale": 3, "unit": "m", "dimension": "length"},
    }
    entry = ElevationSetEntry(name="water_level", value=pair)
    assert ElevationSet(pairs=(entry,)).pairs[0].name == "water_level"
    with pytest.raises(Exception):
        _load(ElevationSet, {"pairs": [{"name": "a", "value": pair}] * 2})


def test_compartment_connection_part_shapes() -> None:
    compartment = _load(Compartment,
        {"compartment_id": "cell-1", "outline": _outline_polygon()}
    )
    assert compartment.outline.kind == "polygon"
    connection = _load(ConnectionPoint,
        {
            "connection_point_id": "cp-1",
            "port_id": "in",
            "local_anchor": "west-wall-center",
            "position": {"kind": "point", "position": {"x": POINT_A, "y": POINT_A}},
        }
    )
    assert connection.position.position.x.value == "1000"
    part = _load(GeometryPart,
        {
            "part_id": "weir-1",
            "part_kind": "weir",
            "geometry": {"kind": "polyline", "points": [
                {"x": POINT_A, "y": POINT_A}, {"x": POINT_B, "y": POINT_B}
            ]},
        }
    )
    assert part.geometry.kind == "polyline"


# ── §2.3 GeometrySlot 信封 ───────────────────────────────────────────────
def test_slot_available_requires_known_value() -> None:
    slot = _load(GeometrySlot, _slot_payload())
    assert slot.status == "available"
    with pytest.raises(Exception):  # available + value null
        _load(GeometrySlot, _slot_payload(value=None))
    with pytest.raises(Exception):  # unknown 槽 value 非 null
        _load(GeometrySlot,
            _slot_payload(
                status="unknown",
                unknown={
                    "reason": "required_calculate_result_value_missing",
                    "missing_fields": ["tank.depth"],
                    "detail": "结果未含水深",
                },
                value=DEPTH,
            )
        )
    with pytest.raises(Exception):  # unknown 槽缺 GeometryUnknown
        _load(GeometrySlot, _slot_payload(status="unknown", value=None))
    with pytest.raises(Exception):  # not_applicable 槽不得带 unknown
        _load(GeometrySlot,
            _slot_payload(
                status="not_applicable",
                value=None,
                unknown={
                    "reason": "source_value_unknown",
                    "missing_fields": [],
                    "detail": "x",
                },
            )
        )


def test_slot_unit_must_be_meters() -> None:
    with pytest.raises(Exception):
        _load(GeometrySlot, _slot_payload(unit="mm"))


def test_slot_outline_branch_rejects_point() -> None:
    with pytest.raises(Exception):  # point 不在 OutlineGeometry 联合
        _load(GeometrySlot,
            _slot_payload(
                slot_key="outline",
                value={"kind": "point", "position": {"x": POINT_A, "y": POINT_A}},
            )
        )
    outline = _load(GeometrySlot,
        _slot_payload(slot_key="outline", value=_outline_polygon())
    )
    assert outline.slot_key == "outline"


def test_slot_unknown_reason_closed_enum() -> None:
    with pytest.raises(Exception):
        _load(GeometryUnknown,
            {"reason": "engine_crashed", "missing_fields": [], "detail": "x"}
        )


# ── §2.2/§2 GeometryInstance 与 GeometryProjection ──────────────────────
def test_instance_slot_key_unique() -> None:
    placement = _load(Placement,
        {
            "position": {"x": POINT_A, "y": POINT_B},
            "rotation": {"value": "0", "scale": 3, "unit": "deg", "dimension": "plane_angle"},
            "ground_elevation": {"value": None, "scale": 3, "unit": "m", "dimension": "length"},
        }
    )
    instance = _load(GeometryInstance,
        {
            "instance_id": _id(),
            "unit_type": "v_type_filter",
            "placement": json.loads(placement.model_dump_json()),
            "slots": [_slot_payload()],
        }
    )
    assert instance.slots[0].slot_key == "water_depth"
    with pytest.raises(Exception):
        _load(GeometryInstance,
            {
                "instance_id": _id(),
                "unit_type": "v_type_filter",
                "placement": json.loads(placement.model_dump_json()),
                "slots": [_slot_payload(), _slot_payload()],
            }
        )


def test_projection_units_must_be_meters() -> None:
    projection = GeometryProjection.model_validate_json(
        json.dumps(_projection_payload())
    )
    assert GeometryProjection.model_validate_json(projection.model_dump_json()) == projection
    payload = _projection_payload()
    payload["units"] = {"length_unit": "mm", "angle_unit": "deg"}
    with pytest.raises(Exception):
        _load(GeometryProjection, payload)
    payload = _projection_payload()
    payload["coordinate_basis"] = {
        **payload["coordinate_basis"], "length_unit": "mm"  # type: ignore[dict-item]
    }
    with pytest.raises(Exception):
        _load(GeometryProjection, payload)


def test_geometry_slot_source_fields() -> None:
    source = _load(GeometrySlotSource, _slot_source_payload())
    assert source.derivation is None
    assert source.projection_rule.spec_key == "projection.municipal"


def test_fingerprint_context_fields() -> None:
    projection = GeometryProjection.model_validate_json(
        json.dumps(_projection_payload())
    )
    context = GeometryFingerprintContext(
        site_layout=SiteLayoutRef(
            layout_id=_id(), revision=1, layout_hash=_digest()
        ),
        projection=projection,
        result_content_digests={_id(): _digest()},
    )
    dumped = json.loads(context.model_dump_json())
    assert set(dumped) == {"site_layout", "projection", "result_content_digests"}


def test_point2_reuse_from_site_layout() -> None:
    point = _load(Point2, {"x": POINT_A, "y": POINT_B})
    assert point.x.unit == "m"
