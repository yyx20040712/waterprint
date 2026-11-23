"""GeometryProjection、实例、六槽信封、来源与几何 primitives（WP1 S2a）。

输入:  spatial-source-contract §2～§2.5（GeometryProjection/单位与坐标/
       实例/槽位全集/primitives 最小严格集/来源/unknown）、§3（指纹
       上下文）；domain §9.3（SpatialResult 引用面）；hashing §5.5
       （geometry_fingerprint 上下文聚合输入）
输出:  GeometryProjection/GeometryUnitSpec/GeometryInstance/GeometrySlot
       /GeometrySlotSource；六 primitives 与挂接（PointPrimitive/
       Polyline2/Polygon2/RectEnvelope2/ElevationPair/Circle2/
       OutlineGeometry/GeometryPrimitive/ElevationSet/Compartment/
       ConnectionPoint/GeometryPart）；GeometryUnknown/
       CalculateResultFieldRef/GeometryFingerprintContext
"""

# ══════════════════════════════════════════════════════════════════
# 规格说明（WP1-b1 S2a，2026-11-23；spatial §2～§3；C-04 已闭合）
#
# 【公开接口】20 名（TOML 登记；check_structure 双向校验）
#   GeometryProjection{schema_version,projection_rule_set,source_set,
#     units,coordinate_basis,instances,geometry_fingerprint}：§2 七
#     字段；source_set=ResultSourceSet（hashing §8.1）；Point2/
#     Placement/CoordinateBasis 复用 site_layout 不复制（§2.3.1）。
#   六 primitives（§2.3.1，kind 封闭判别）：PointPrimitive/Polyline2/
#     Polygon2/RectEnvelope2/ElevationPair/Circle2；封闭联合
#     GeometryPrimitive 与 OutlineGeometry（后四轮廓子集）。
#   挂接（§2.3.2）：ElevationSet{pairs}（ElevationSetEntry 建议名报批）、
#     Compartment/ConnectionPoint/GeometryPart。
#   GeometrySlot：六槽统一信封（slot_key/status/required/
#     applicability/unit/value/source/unknown）——slot_key↔value 分支、
#     status↔value/unknown 匹配、available 全 known 由校验器保证。
#   GeometrySlotSource（§2.4）/GeometryUnknown（§2.5）/
#     CalculateResultFieldRef{result_id,instance_id,field_id}。
#   GeometryFingerprintContext：hashing §5.5 聚合输入（layout revision＋
#     投影＋结果内容摘要），前像构造归 S2b。
#
# 【行为规格】
#   R1 全模型 extra=forbid＋frozen＋strict；kind/slot_key/status 判别
#      必填禁 default；未知 kind/额外键拒绝（TV8-C10）。
#   R2 长度显式米制（§2.1/SP-R03）：units.length_unit 固定 m 且与
#      coordinate_basis.length_unit 相同；六槽 unit 均为 m（长度槽）。
#   R3 primitives 结构约束（§2.3.1）：Polyline2 ≥2 点；Polygon2 exterior
#      与各 hole ≥3 点、环隐式闭合不重复首点；RectEnvelope2 逐轴
#      min≤max；ElevationPair lower≤upper（按 scale 归一比较）；Circle2
#      半径 known 且实际值严格大于零。
#   R4 available 槽全 known（§2.3.1 末条）：任一所必需值 unknown 时整槽
#      以 status=unknown 表达，不生成残缺几何；unknown/not_applicable
#      时 value=null，unknown 时 GeometryUnknown 必填（§2.3 信封表）。
#   R5 GeometryInstance.instance_id 唯一（§2）；嵌套 compartment_id/
#      part_id/connection_point_id 在父实例内唯一（§2.3.2）。
#   R6 依赖仅 L0 下游：schema_common/engineering_quantity/site_layout/
#      unit_registry/source_set/run_options。
#
# 【测试要求】tests/contracts/test_spatial_schema.py（镜像件；TV8-C10
#   Schema 面：未知 kind/额外键/裸数值/非米制/半径缺 EngineeringQuantity/
#   部分未知坐标拒绝）。
# 【参照】spatial §2～§3；domain §9.3；hashing §5.5/§3.2.1（spatial.* 槽）
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

from typing import Annotated, Final, Literal

from pydantic import StringConstraints, model_validator

from waterprint.contracts.engineering_quantity import EngineeringQuantity
from waterprint.contracts.schema_common import (
    FrozenMapping,
    HashHex,
    Id,
    SchemaVersion,
    SiteLayoutRef,
    StrictFrozenModel,
    VersionedSpecRef,
)
from waterprint.contracts.site_layout import CoordinateBasis, Placement, Point2
from waterprint.contracts.source_set import ResultSourceSet
from waterprint.contracts.unit_registry import UnitType

__all__ = [
    "CalculateResultFieldRef",
    "Circle2",
    "Compartment",
    "ConnectionPoint",
    "ElevationPair",
    "ElevationSet",
    "ElevationSetEntry",
    "GeometryFingerprintContext",
    "GeometryInstance",
    "GeometryPart",
    "GeometryPrimitive",
    "GeometryProjection",
    "GeometrySlot",
    "GeometrySlotSource",
    "GeometryUnitSpec",
    "GeometryUnknown",
    "OutlineGeometry",
    "PointPrimitive",
    "Polygon2",
    "Polyline2",
    "RectEnvelope2",
]

_NonEmpty = Annotated[str, StringConstraints(min_length=1)]
# §2.3.1 结构下限（Final 常量化解比较面字面量；project_schema _BOUNDARY_MIN_POINTS 先例）
_MIN_POLYLINE_POINTS: Final[int] = 2
_MIN_RING_POINTS: Final[int] = 1 + 2


def _scaled_value(quantity: EngineeringQuantity) -> int:
    """known 数量的 scaled integer（value 已由规范形保证非空整数文本）。"""
    return int(quantity.value or "0")


def _quantity_le(
    left: EngineeringQuantity, right: EngineeringQuantity
) -> bool:
    """跨 scale 的实际值比较：a×10^-sa ≤ b×10^-sb ⟺ a×10^sb ≤ b×10^sa。"""
    left_scaled = _scaled_value(left) * (10**right.scale)
    right_scaled = _scaled_value(right) * (10**left.scale)
    return bool(left_scaled <= right_scaled)


def _require_known_point(point: Point2) -> None:
    if point.x.value is None or point.y.value is None:
        raise ValueError("available 几何不接受部分 known/部分 unknown 坐标（§2.3.1）")


class PointPrimitive(StrictFrozenModel):
    """点 primitive（§2.3.1）：position 复用 domain Point2。"""

    kind: Literal["point"]
    position: Point2

    @model_validator(mode="after")
    def _check_known(self) -> PointPrimitive:
        _require_known_point(self.position)
        return self


class Polyline2(StrictFrozenModel):
    """折线 primitive（§2.3.1）：至少两个有序点；点序是语义。"""

    kind: Literal["polyline"]
    points: tuple[Point2, ...]

    @model_validator(mode="after")
    def _check_shape(self) -> Polyline2:
        if len(self.points) < _MIN_POLYLINE_POINTS:
            raise ValueError("Polyline2 至少两个有序点（§2.3.1）")
        for point in self.points:
            _require_known_point(point)
        return self


class Polygon2(StrictFrozenModel):
    """多边形 primitive（§2.3.1）：环隐式闭合，不重复保存首点。"""

    kind: Literal["polygon"]
    exterior: tuple[Point2, ...]
    holes: tuple[tuple[Point2, ...], ...]

    @model_validator(mode="after")
    def _check_shape(self) -> Polygon2:
        if len(self.exterior) < _MIN_RING_POINTS:
            raise ValueError("Polygon2 exterior 至少三个有序点（§2.3.1）")
        for point in self.exterior:
            _require_known_point(point)
        for hole in self.holes:
            if len(hole) < _MIN_RING_POINTS:
                raise ValueError("Polygon2 每个 hole 至少三个点（§2.3.1）")
            for point in hole:
                _require_known_point(point)
        return self


class RectEnvelope2(StrictFrozenModel):
    """矩形包络 primitive（§2.3.1）：坐标轴对齐，四角由 min/max 派生。"""

    kind: Literal["rect_envelope"]
    min: Point2
    max: Point2

    @model_validator(mode="after")
    def _check_shape(self) -> RectEnvelope2:
        _require_known_point(self.min)
        _require_known_point(self.max)
        if not (
            _quantity_le(self.min.x, self.max.x) and _quantity_le(self.min.y, self.max.y)
        ):
            raise ValueError("RectEnvelope2 逐轴必须 min≤max（§2.3.1）")
        return self


class ElevationPair(StrictFrozenModel):
    """标高对 primitive（§2.3.1）：lower≤upper；缺值由所属槽 unknown 表达。"""

    kind: Literal["elevation_pair"]
    lower: EngineeringQuantity
    upper: EngineeringQuantity

    @model_validator(mode="after")
    def _check_shape(self) -> ElevationPair:
        if self.lower.value is None or self.upper.value is None:
            raise ValueError("ElevationPair 可用值须 known（§2.3.1）")
        if not _quantity_le(self.lower, self.upper):
            raise ValueError("ElevationPair 必须 lower≤upper（§2.3.1）")
        return self


class Circle2(StrictFrozenModel):
    """圆 primitive（§2.3.1）：半径 known 且实际值严格大于零。"""

    kind: Literal["circle"]
    center: Point2
    radius: EngineeringQuantity

    @model_validator(mode="after")
    def _check_shape(self) -> Circle2:
        _require_known_point(self.center)
        if self.radius.value is None:
            raise ValueError("Circle2.radius 必须 known（§2.3.1）")
        if _scaled_value(self.radius) <= 0:
            raise ValueError("Circle2.radius 实际值必须严格大于零（§2.3.1）")
        return self


OutlineGeometry = Polyline2 | Polygon2 | RectEnvelope2 | Circle2
GeometryPrimitive = (
    PointPrimitive | Polyline2 | Polygon2 | RectEnvelope2 | ElevationPair | Circle2
)


class ElevationSetEntry(StrictFrozenModel):
    """命名标高对（§2.3.2 ElevationSet 元素）：实现定稿建议名报批。"""

    name: _NonEmpty
    value: ElevationPair


class ElevationSet(StrictFrozenModel):
    """标高集合（§2.3.2）：name 唯一；不以文本数值代替 EngineeringQuantity。"""

    pairs: tuple[ElevationSetEntry, ...]

    @model_validator(mode="after")
    def _check_names(self) -> ElevationSet:
        names = [entry.name for entry in self.pairs]
        if len(names) != len(set(names)):
            raise ValueError("ElevationSet.name 在集合内必须唯一（§2.3.2）")
        return self


class Compartment(StrictFrozenModel):
    """分格（§2.3.2）：compartment_id 父实例内唯一；轮廓来自封闭联合。"""

    compartment_id: _NonEmpty
    outline: OutlineGeometry


class ConnectionPoint(StrictFrozenModel):
    """连接点（§2.3.2）：点坐标仍由父 instance_id 定位。"""

    connection_point_id: _NonEmpty
    port_id: _NonEmpty
    local_anchor: _NonEmpty
    position: PointPrimitive


class GeometryPart(StrictFrozenModel):
    """构件（§2.3.2）：part_kind 须为冻结规则集注册类别（注册面归规则集）。"""

    part_id: _NonEmpty
    part_kind: _NonEmpty
    geometry: GeometryPrimitive


class GeometryUnknown(StrictFrozenModel):
    """必需槽缺值说明（§2.5）：不接收程序异常或堆栈。"""

    reason: Literal[
        "required_calculate_result_value_missing",
        "required_site_layout_value_missing",
        "source_value_unknown",
        "geometry_rule_inputs_incomplete",
    ]
    missing_fields: tuple[str, ...]
    detail: _NonEmpty


class CalculateResultFieldRef(StrictFrozenModel):
    """CalculateResult 字段引用（§2.4）：result_id 属 source_set 冻结结果。"""

    result_id: Id
    instance_id: Id
    field_id: _NonEmpty


class GeometrySlotSource(StrictFrozenModel):
    """槽位来源（§2.4）：CalculateResult 字段＋布局 revision/字段＋规则。"""

    calculate_result_fields: tuple[CalculateResultFieldRef, ...]
    site_layout_revision: SiteLayoutRef
    site_layout_fields: tuple[str, ...]
    projection_rule: VersionedSpecRef
    derivation: str | None


_SlotValue = (
    OutlineGeometry
    | EngineeringQuantity
    | ElevationSet
    | tuple[Compartment, ...]
    | tuple[ConnectionPoint, ...]
    | tuple[GeometryPart, ...]
    | None
)


class GeometrySlot(StrictFrozenModel):
    """六槽统一信封（§2.3）：slot_key↔value 分支与 status 匹配校验。"""

    slot_key: Literal[
        "outline", "water_depth", "elevation", "compartments",
        "connection_points", "parts",
    ]
    status: Literal["available", "unknown", "not_applicable"]
    required: bool
    unit: _NonEmpty
    value: _SlotValue
    source: GeometrySlotSource
    unknown: GeometryUnknown | None

    @model_validator(mode="after")
    def _check_envelope(self) -> GeometrySlot:
        if self.unit != "m":
            raise ValueError("六槽均属长度域，unit 必须显式为 m（§2.1/§2.3）")
        if self.status == "available":
            if self.value is None:
                raise ValueError("status=available 时 value 必须非 null（§2.3）")
            if self.unknown is not None:
                raise ValueError("status=available 时 unknown 必须为 null（§2.3）")
            self._check_value_branch()
        else:
            if self.value is not None:
                raise ValueError(f"status={self.status} 时 value 必须为 null（§2.3）")
            if self.status == "unknown" and self.unknown is None:
                raise ValueError("status=unknown 时 GeometryUnknown 必填（§2.3）")
            if self.status == "not_applicable" and self.unknown is not None:
                raise ValueError("status=not_applicable 时 unknown 必须为 null（§2.3）")
        return self

    def _check_value_branch(self) -> None:
        """slot_key↔value 分支与 available 全 known（§2.3/§2.3.1 末条）。"""
        key, value = self.slot_key, self.value
        if key == "outline" and not isinstance(
            value, (Polyline2, Polygon2, RectEnvelope2, Circle2)
        ):
            raise ValueError("slot_key=outline 时 value 必须为 OutlineGeometry 分支（§2.3）")
        if (
            key == "water_depth"
            and isinstance(value, EngineeringQuantity)
            and value.value is None
        ):
            raise ValueError("available 槽的 water_depth 必须 known（§2.3.1）")
        if key == "water_depth" and not isinstance(value, EngineeringQuantity):
            raise ValueError(
                "slot_key=water_depth 时 value 必须为 EngineeringQuantity（§2.3）"
            )
        if key == "elevation" and not isinstance(value, ElevationSet):
            raise ValueError("slot_key=elevation 时 value 必须为 ElevationSet（§2.3）")
        compartments_ok = isinstance(value, tuple) and all(
            isinstance(item, Compartment) for item in value
        )
        if key == "compartments" and not compartments_ok:
            raise ValueError("slot_key=compartments 时 value 必须为 Compartment 数组（§2.3）")
        if key == "connection_points" and (
            not isinstance(value, tuple)
            or not all(isinstance(item, ConnectionPoint) for item in value)
        ):
            raise ValueError(
                "slot_key=connection_points 时 value 必须为 ConnectionPoint 数组（§2.3）"
            )
        parts_ok = isinstance(value, tuple) and all(
            isinstance(item, GeometryPart) for item in value
        )
        if key == "parts" and not parts_ok:
            raise ValueError("slot_key=parts 时 value 必须为 GeometryPart 数组（§2.3）")


class GeometryUnitSpec(StrictFrozenModel):
    """输出单位声明（§2.1）：长度固定米制 m；角度单位无默认值。"""

    length_unit: Literal["m"]
    angle_unit: _NonEmpty


class GeometryInstance(StrictFrozenModel):
    """逐实例几何（§2.2）：instance_id 唯一定位；slot_key 实例内唯一。"""

    instance_id: Id
    unit_type: UnitType
    placement: Placement
    slots: tuple[GeometrySlot, ...]

    @model_validator(mode="after")
    def _check_slots(self) -> GeometryInstance:
        keys = [slot.slot_key for slot in self.slots]
        if len(keys) != len(set(keys)):
            raise ValueError("slots.slot_key 在实例内必须唯一（§2.2）")
        return self


class GeometryProjection(StrictFrozenModel):
    """不可变几何投影（§2）：冻结来源绑定，不携带相机/图层/显示状态。"""

    schema_version: SchemaVersion
    projection_rule_set: VersionedSpecRef
    source_set: ResultSourceSet
    units: GeometryUnitSpec
    coordinate_basis: CoordinateBasis
    instances: tuple[GeometryInstance, ...]
    geometry_fingerprint: HashHex

    @model_validator(mode="after")
    def _check_units(self) -> GeometryProjection:
        if self.coordinate_basis.length_unit != self.units.length_unit:
            raise ValueError(
                "coordinate_basis.length_unit 必须与 units.length_unit 相同且为 m（§2.1）"
            )
        instance_ids = [instance.instance_id for instance in self.instances]
        if len(instance_ids) != len(set(instance_ids)):
            raise ValueError("instances.instance_id 必须唯一（§2）")
        return self


class GeometryFingerprintContext(StrictFrozenModel):
    """geometry_fingerprint 聚合输入（hashing §5.5）：前像构造归 S2b。"""

    site_layout: SiteLayoutRef
    projection: GeometryProjection
    result_content_digests: FrozenMapping[Id, HashHex]
