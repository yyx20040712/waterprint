"""最小 SiteLayout、CoordinateBasis、Point2、Placement（WP1 S2a）。

输入:  domain-schemas §3.5～§3.7（SiteLayout 最小版本记录/最小值对象/
       版本引用）；spatial-source-contract §3.2（身份字段）、§2.1
       （坐标基准沿用）
输出:  SiteLayout 不可变版本记录；CoordinateBasis/Point2/Placement
       最小值对象
"""

# ══════════════════════════════════════════════════════════════════
# 规格说明（WP1-b1 S2a，2026-11-23；domain §3.5～§3.7；spatial §2.1/§3.2）
#
# 【公开接口】4 名（TOML 登记；check_structure 双向校验）
#   SiteLayout：§3.5 十字段版本记录（唯一键 (layout_id,revision)）；
#     红线/道路/走廊/SitePipeRun/ProfileDefinition/人工覆盖归 WP5，
#     本波不以空字段伪造其语义。
#   CoordinateBasis{kind,length_unit,origin,crs,axis_convention,
#     georeferencing_ref}：§3.6 字段表（SP-R11 轴向/配准扩展）。
#   Point2{x,y}：EngineeringQuantity 叶（layout.point2.x/y policy，
#     hashing §3.2.1 固定槽；value=null 即 unknown，缺值不补零）。
#   Placement{position,rotation,ground_elevation}：§3.6 字段表。
#
# 【行为规格】
#   R1 全模型 extra=forbid＋frozen＋strict；kind 判别必填禁 default。
#   R2 CoordinateBasis 交叉校验（§3.6/spatial §2.1）：kind=
#      local_engineering ⇒ crs=null；kind=geographic ⇒ crs 非空受控
#      标识；georeferencing_ref=null（无地理配准）⇒ kind 必须
#      local_engineering（无配准不得冒充 WGS84）。
#   R3 深不可变：placements 为 FrozenMapping[Id,Placement]（按
#      instance_id 定位，不按 unit_type 合并，§3.5）。
#   R4 数值槽仅 EngineeringQuantity（量化/范围执法归 policy 装载侧，
#      registry.quantity_policies.resolve_policy——本文件不内联范围）。
#   R5 依赖仅 L0 下游：schema_common/engineering_quantity。
#
# 【测试要求】tests/contracts/test_site_layout.py（镜像件）。
# 【参照】domain-schemas §3.5～§3.7/§12.4；spatial §2.1/§3.2；
#   hashing §3.2.1（layout.* 固定槽）
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import Field, StringConstraints, model_validator

from waterprint.contracts.engineering_quantity import EngineeringQuantity
from waterprint.contracts.schema_common import (
    DesignRevisionRef,
    FrozenMapping,
    HashHex,
    Id,
    SchemaVersion,
    StrictFrozenModel,
    Timestamp,
)

__all__ = [
    "CoordinateBasis",
    "Placement",
    "Point2",
    "SiteLayout",
]

_NonEmpty = Annotated[str, StringConstraints(min_length=1)]


class Point2(StrictFrozenModel):
    """二维工程点（§3.6）：x/y 均为长度 EngineeringQuantity；缺值不补零。"""

    x: EngineeringQuantity
    y: EngineeringQuantity


class Placement(StrictFrozenModel):
    """实例定位（§3.6）：采用所在 CoordinateBasis；不由视觉缩放推导。"""

    position: Point2
    rotation: EngineeringQuantity
    ground_elevation: EngineeringQuantity


class CoordinateBasis(StrictFrozenModel):
    """坐标基准（§3.6＋SP-R11）：坐标属性显式判别，无配准不冒充 WGS84。"""

    kind: Literal["local_engineering", "geographic"]
    length_unit: _NonEmpty
    origin: Point2
    crs: str | None
    axis_convention: _NonEmpty
    georeferencing_ref: str | None

    @model_validator(mode="after")
    def _check_georeference_shape(self) -> CoordinateBasis:
        if self.kind == "local_engineering":
            if self.crs is not None:
                raise ValueError("kind=local_engineering 时 crs 必须为 null（§3.6）")
        elif not self.crs:
            raise ValueError("kind=geographic 时 crs 必填非空受控标识（§3.6）")
        if self.georeferencing_ref is None and self.kind != "local_engineering":
            raise ValueError("无地理配准时 kind 必须为 local_engineering（§3.6）")
        if self.georeferencing_ref is not None and not self.georeferencing_ref:
            raise ValueError("georeferencing_ref 非 null 时必须为非空证据引用（§3.6）")
        return self


class SiteLayout(StrictFrozenModel):
    """最小 SiteLayout 版本记录（§3.5）：ID/时间/相机/ViewState 不入 layout_hash。"""

    schema_version: SchemaVersion
    layout_id: Id
    project_id: Id
    revision: Annotated[int, Field(ge=1)]
    layout_hash: HashHex
    based_on_design_revision: DesignRevisionRef
    geometry_fingerprint: HashHex
    coordinate_basis: CoordinateBasis
    placements: FrozenMapping[Id, Placement]
    created_at: Timestamp
