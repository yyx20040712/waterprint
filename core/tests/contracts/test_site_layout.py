"""WP1 site_layout 契约测试：最小 SiteLayout、CoordinateBasis、Point2、Placement。

覆盖:  domain-schemas §3.5～§3.7；spatial §2.1（坐标基准）；
       hashing §3.2.1（layout.* 固定槽——量化归 policy 装载侧）。
"""

from __future__ import annotations

import json
import uuid

import pytest

from waterprint.contracts.engineering_quantity import EngineeringQuantity
from waterprint.contracts.schema_common import FrozenMapping
from waterprint.contracts.site_layout import (
    CoordinateBasis,
    Placement,
    Point2,
    SiteLayout,
)

TS = "2026-11-23T08:00:00.000000Z"


def _load(model: object, payload: object) -> object:
    """外部 JSON 装载路径（domain §12.2）：经 JSON 文本装载（数组→tuple 语义）。"""
    return model.model_validate_json(json.dumps(payload, ensure_ascii=False))  # type: ignore[attr-defined]



def _id() -> str:
    return str(uuid.uuid4())


def _digest() -> str:
    return "ab" * 32


def _point(x: str = "12000", y: str = "3400") -> Point2:
    return Point2(
        x=EngineeringQuantity(value=x, scale=3, unit="m", dimension="length"),
        y=EngineeringQuantity(value=y, scale=3, unit="m", dimension="length"),
    )


def _basis_payload() -> dict[str, object]:
    return {
        "kind": "local_engineering",
        "length_unit": "m",
        "origin": {
            "x": {"value": "0", "scale": 3, "unit": "m", "dimension": "length"},
            "y": {"value": "0", "scale": 3, "unit": "m", "dimension": "length"},
        },
        "crs": None,
        "axis_convention": "wp-axis/east-north-up@1.0.0",
        "georeferencing_ref": None,
    }


def _placement_payload() -> dict[str, object]:
    return {
        "position": {
            "x": {"value": "12500", "scale": 3, "unit": "m", "dimension": "length"},
            "y": {"value": "3800", "scale": 3, "unit": "m", "dimension": "length"},
        },
        "rotation": {"value": "90000", "scale": 3, "unit": "deg", "dimension": "plane_angle"},
        "ground_elevation": {
            "value": None, "scale": 3, "unit": "m", "dimension": "length"
        },
    }


def _layout_payload() -> dict[str, object]:
    instance_id = _id()
    return {
        "schema_version": "1.0.0",
        "layout_id": _id(),
        "project_id": _id(),
        "revision": 4,
        "layout_hash": _digest(),
        "based_on_design_revision": {
            "design_revision_id": _id(),
            "design_id": _id(),
            "revision": 5,
            "process_hash": _digest(),
        },
        "geometry_fingerprint": _digest(),
        "coordinate_basis": _basis_payload(),
        "placements": {instance_id: _placement_payload()},
        "created_at": TS,
    }


# ── §3.6 值对象 ──────────────────────────────────────────────────────────
def test_point2_unknown_keeps_policy_slots() -> None:
    point = Point2(
        x=EngineeringQuantity(value=None, scale=3, unit="m", dimension="length"),
        y=EngineeringQuantity(value="0", scale=3, unit="m", dimension="length"),
    )
    dumped = json.loads(point.model_dump_json())
    assert dumped["x"]["value"] is None and dumped["x"]["unit"] == "m"


def test_placement_roundtrip_frozen() -> None:
    placement = _load(Placement, _placement_payload())
    assert Placement.model_validate_json(placement.model_dump_json()) == placement
    with pytest.raises(Exception):
        placement.rotation = EngineeringQuantity(  # type: ignore[misc]
            value="0", scale=3, unit="deg", dimension="plane_angle"
        )


def test_coordinate_basis_local_rules() -> None:
    basis = _load(CoordinateBasis, _basis_payload())
    assert basis.kind == "local_engineering" and basis.crs is None
    with pytest.raises(Exception):  # local ⇒ crs null
        _load(CoordinateBasis, {**_basis_payload(), "crs": "EPSG:4326"})
    with pytest.raises(Exception):  # geographic ⇒ crs 必填
        _load(CoordinateBasis, {**_basis_payload(), "kind": "geographic"})
    with pytest.raises(Exception):  # 无配准（ref=null）⇒ kind 必须 local_engineering
        _load(CoordinateBasis,
            {**_basis_payload(), "kind": "geographic", "crs": "EPSG:4326"}
        )
    with pytest.raises(Exception):  # 空串 crs
        _load(CoordinateBasis, {**_basis_payload(), "kind": "geographic", "crs": ""})
    with pytest.raises(Exception):  # 空串配准引用
        _load(CoordinateBasis, {**_basis_payload(), "georeferencing_ref": ""})


def test_coordinate_basis_geographic_ok() -> None:
    basis = _load(CoordinateBasis,
        {
            **_basis_payload(),
            "kind": "geographic",
            "crs": "EPSG:4326",
            "georeferencing_ref": "survey/2026-georeferencing-report",
        }
    )
    assert basis.crs == "EPSG:4326"


def test_coordinate_basis_invalid_kind_rejected() -> None:
    with pytest.raises(Exception):
        _load(CoordinateBasis, {**_basis_payload(), "kind": "wgs84_guessed"})


# ── §3.5 SiteLayout 版本记录 ─────────────────────────────────────────────
def test_site_layout_roundtrip_and_deep_immutable() -> None:
    layout = SiteLayout.model_validate_json(json.dumps(_layout_payload()))
    assert layout.revision == 4
    assert isinstance(layout.placements, FrozenMapping)
    assert SiteLayout.model_validate_json(layout.model_dump_json()) == layout
    with pytest.raises(Exception):
        layout.revision = 5  # type: ignore[misc]
    with pytest.raises(TypeError):
        layout.placements["ghost"] = _placement_payload()  # type: ignore[index]
    with pytest.raises(Exception):
        layout.coordinate_basis.crs = "EPSG:4326"  # type: ignore[misc]


def test_site_layout_strictness() -> None:
    payload = _layout_payload()
    instance_id = next(iter(payload["placements"]))  # type: ignore[arg-type]
    # 可空不等于可省略：必填字段缺失拒绝
    payload["placements"][instance_id].pop("rotation")  # type: ignore[union-attr]
    with pytest.raises(Exception):
        _load(SiteLayout, payload)
    with pytest.raises(Exception):  # extra=forbid
        _load(SiteLayout, {**_layout_payload(), "camera": {"zoom": 1.0}})
