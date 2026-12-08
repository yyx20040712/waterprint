"""WP1 view_state 契约测试：纯显示值对象与可变 ViewState。

覆盖:  domain-schemas §11（REQ-03.4 哈希排除）；routing §2（归属消费面）。
"""

from __future__ import annotations

import json
import uuid

import pytest

from waterprint.contracts.engineering_quantity import EngineeringQuantity
from waterprint.contracts.view_state import (
    CameraState,
    CanvasViewState,
    FilterState,
    PanelState,
    Vector3,
    ViewState,
)

TS = "2026-11-23T08:00:00.000000Z"


def _load(model: object, payload: object) -> object:
    """外部 JSON 装载路径（domain §12.2）：经 JSON 文本装载（数组→tuple 语义）。"""
    return model.model_validate_json(json.dumps(payload, ensure_ascii=False))  # type: ignore[attr-defined]



def _id() -> str:
    return str(uuid.uuid4())


def _view_state_payload() -> dict[str, object]:
    return {
        "schema_version": "1.0.0",
        "view_state_id": _id(),
        "project_id": _id(),
        "view_key": "process.canvas",
        "canvas": {"x": 120.5, "y": -40.0, "zoom": 1.25},
        "camera": {
            "position": {"x": 0.0, "y": 10.0, "z": 40.0},
            "target": {"x": 0.0, "y": 0.0, "z": 0.0},
            "projection": "perspective",
        },
        "panels": {"inspector": {"open": True, "size": 320.0, "active_tab": "params"}},
        "theme": "dark",
        "filters": [
            {
                "filter_key": "instance_status",
                "value": ["running", "standby"],
                "enabled": True,
            },
            {
                "filter_key": "min_depth",
                "value": {
                    "value": "2000",
                    "scale": 3,
                    "unit": "m",
                    "dimension": "length",
                },
                "enabled": False,
            },
        ],
        "updated_at": TS,
    }


def test_view_state_roundtrip_and_mutable() -> None:
    state = ViewState.model_validate_json(json.dumps(_view_state_payload()))
    assert ViewState.model_validate_json(state.model_dump_json()) == state
    state.theme = "light"  # 可变：主题不影响 stale
    state.panels["inspector"] = PanelState(open=False, size=None, active_tab=None)
    with pytest.raises(Exception):
        state.zoom_ghost = 1  # type: ignore[attr-defined]


def test_canvas_zoom_positive() -> None:
    assert CanvasViewState(x=0.0, y=0.0, zoom=1.0).zoom == 1.0
    with pytest.raises(Exception):
        CanvasViewState(x=0.0, y=0.0, zoom=0.0)
    with pytest.raises(Exception):
        CanvasViewState(x=0.0, y=0.0, zoom=-1.0)


def test_camera_projection_closed_enum() -> None:
    payload = {
        "position": {"x": 0.0, "y": 0.0, "z": 0.0},
        "target": {"x": 0.0, "y": 0.0, "z": 0.0},
        "projection": "orthographic",
    }
    assert _load(CameraState, payload).projection == "orthographic"
    with pytest.raises(Exception):
        _load(CameraState, {**payload, "projection": "isometric"})
    vector = Vector3(x=1.0, y=2.0, z=3.0)
    assert (vector.x, vector.z) == (1.0, 3.0)


def test_panel_state_size_rules() -> None:
    assert PanelState(open=False, size=None, active_tab=None).size is None
    assert PanelState(open=True, size=280.0, active_tab="params").size == 280.0
    with pytest.raises(Exception):
        _load(PanelState, {"open": True, "size": -1.0, "active_tab": None})


def test_filter_state_value_union_rejects_bare_float() -> None:
    quantity = EngineeringQuantity(
        value="2000", scale=3, unit="m", dimension="length"
    )
    assert isinstance(
        FilterState(filter_key="min_depth", value=quantity, enabled=True).value,
        EngineeringQuantity,
    )
    assert FilterState(filter_key="stage", value="design", enabled=True).value == "design"
    assert FilterState(filter_key="hide", value=True, enabled=False).value is True
    assert FilterState(filter_key="status", value=["a", "b"], enabled=True).value == (
        "a", "b",
    )  # S6-R B1（§12.4.2）：list 输入装载后为不可变 tuple
    with pytest.raises(Exception):  # 裸 float 拒绝（a6 R5-02）
        FilterState(filter_key="min_depth", value=2.0, enabled=True)
    with pytest.raises(Exception):  # 额外键拒绝
        _load(FilterState,
            {"filter_key": "min_depth", "value": "x", "enabled": True, "weight": 1}
        )


def test_view_state_camera_null_allowed() -> None:
    payload = _view_state_payload()
    payload["camera"] = None
    state = _load(ViewState, payload)
    assert state.camera is None


def test_view_state_extra_forbidden() -> None:
    with pytest.raises(Exception):
        _load(ViewState, {**_view_state_payload(), "selected_result": _id()})


# ── §12.4.2 深冻结（S6-R B1 整改）：FilterState 离散值序列不可变 ──────────
def test_filter_state_discrete_values_immutable() -> None:
    from pydantic import TypeAdapter

    from waterprint.contracts.view_state import FilterState

    state = _load(FilterState, {"filter_key": "depth", "value": ["a", "b"],
                                "enabled": True})
    assert state.value == ("a", "b")  # list→tuple 存储
    with pytest.raises((TypeError, AttributeError)):
        state.value.append("c")  # type: ignore[union-attr]
    assert TypeAdapter(FilterState).validate_python(
        {"filter_key": "d", "value": ["x"], "enabled": False}).value == ("x",)
    assert state.model_dump(mode="json")["value"] == ["a", "b"]  # dump 仍数组
