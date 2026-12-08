"""ViewState 及其纯显示值对象（WP1 S2a）。

输入:  domain-schemas §11（ViewState 字段表/CanvasViewState/CameraState/
       Vector3/PanelState/FilterState/哈希排除）；routing-and-draft-store
       §2（URL/本地存储归属——消费面）
输出:  ViewState 可变显示状态；CanvasViewState/CameraState/Vector3/
       PanelState/FilterState 纯显示值对象
"""

# ══════════════════════════════════════════════════════════════════
# 规格说明（WP1-b1 S2a，2026-11-23；domain §11；REQ-03.4）
#
# 【公开接口】6 名（TOML 登记；check_structure 双向校验）
#   ViewState：§11 十字段可变显示状态（§12.4.3 可变例外）——只承载
#     显示与交互，不生成 DesignRevision/CaseVersion/SiteLayout
#     revision/Run。
#   CanvasViewState{x,y,zoom}：CSS 像素非工程量（zoom 有限正数）。
#   CameraState{position,target,projection}＋Vector3：三维显示相机，
#     不属于 SiteLayout 工程坐标。
#   PanelState{open,size,active_tab}：面板开合与尺寸。
#   FilterState{filter_key,value,enabled}：value 判别联合 str|
#     EngineeringQuantity|bool|list[str]——连续数值筛选值只用
#     EngineeringQuantity 规范形（a6 R5-02），禁裸 float；由筛选
#     Schema 判别（filter_key 注册面归筛选注册处）。
#
# 【行为规格】
#   R1 全模型 extra=forbid＋strict；ViewState 用可变基座；嵌套显示
#      值对象 frozen。
#   R2 全部字段排除在 process/case/layout/condition/evaluation/
#      run_fingerprint 与 Result 内容摘要之外（REQ-03.4）；只可能
#      影响 view_hash（本地投影缓存键）。
#   R3 有限数约束：zoom>0、size≥0 或 null；非有限数拒绝（§11 表）。
#      显示坐标为有限 float，非 EngineeringQuantity（非工程量）。
#   R4 不自动进 OpenAPI（计划表注记）。
#
# 【测试要求】tests/contracts/test_view_state.py（镜像件；含
#   FilterState 裸 float 拒绝与哈希排除断言面）。
# 【参照】domain-schemas §11/§12.4；routing-and-draft-store §2；
#   hashing §5.3（view_hash）
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import Field, StringConstraints

from waterprint.contracts.engineering_quantity import EngineeringQuantity
from waterprint.contracts.schema_common import (
    Id,
    SchemaVersion,
    StrictFrozenModel,
    StrictMutableModel,
    Timestamp,
    _FrozenStrSeq,
)

__all__ = [
    "CameraState",
    "CanvasViewState",
    "FilterState",
    "PanelState",
    "Vector3",
    "ViewState",
]

_NonEmpty = Annotated[str, StringConstraints(min_length=1)]


class CanvasViewState(StrictFrozenModel):
    """画布视口（§11）：CSS 像素平移缩放，非工程量。"""

    x: float
    y: float
    zoom: Annotated[float, Field(gt=0)]


class Vector3(StrictFrozenModel):
    """三维显示向量（§11）：非工程哈希输入。"""

    x: float
    y: float
    z: float


class CameraState(StrictFrozenModel):
    """三维相机（§11）：显示态，不改变工程几何。"""

    position: Vector3
    target: Vector3
    projection: Literal["perspective", "orthographic"]


class PanelState(StrictFrozenModel):
    """面板状态（§11）：不进入工程哈希。"""

    open: bool
    size: Annotated[float, Field(ge=0)] | None
    active_tab: str | None


class FilterState(StrictFrozenModel):
    """筛选状态（§11）：连续数值只用 EngineeringQuantity 规范形。"""

    filter_key: str
    value: str | EngineeringQuantity | bool | _FrozenStrSeq  # S6-R B1（§12.4.2）配方①
    enabled: bool


class ViewState(StrictMutableModel):
    """纯显示与交互状态（§11）：独立变更，不产生任何工程对象。"""

    schema_version: SchemaVersion
    view_state_id: Id
    project_id: Id
    view_key: _NonEmpty
    canvas: CanvasViewState
    camera: CameraState | None
    panels: dict[str, PanelState]
    theme: _NonEmpty
    filters: list[FilterState]
    updated_at: Timestamp
