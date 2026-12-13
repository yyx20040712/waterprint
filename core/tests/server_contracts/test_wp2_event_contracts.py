"""WP2 事件切片契约测试：声明/逐操作反射/错误媒体/身份方案及负控（W4 切片）。

输入:  server/waterprint_server/municipal.create_app 真实工厂、入库
       api-contracts/openapi.json 与运行清单 municipal-implemented.toml（期望
       端独立读取）、wp2_parity_support 三层比较器、内存变异样本（单错变异
       只施加于内存样本，真实仓只读）
输出:  断言——事件切片声明逐字段全等（#27 只读声明面＋#28）；生效事件操作
       与唯一 OpenAPI 的 L1（挂载恰等）/L2（原始字段先行＋归一全等）/L3
       （可达闭包/安全方案同形）全等；单错变异可定位（多游标/query 鉴权/
       错误混入 SSE/漏页模型/组件漂移/OR 改 AND）；生效锚与真实 S nodeid 耦合
"""

# ══════════════════════════════════════════════════════════════════
# 规格：docs/norms/municipal-events.md PROTOCOL 生效段（W4＝#28 全节＋#27
# 只读声明面；WP2-B4 设计 §5/7.2）。语义与 wp2_parity_support 同源（复用其
# D 索引/L1/L2/L3 断言与原字段比较器）；生效集＝W4 只含 pullEventLog（W5
# 增 getEventStream——§8.1「先只加 #28，再加 #27」）。执行环境：server venv
# ＋ --noconftest（L 通道）；无网络 I/O。
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

import sys
from copy import deepcopy
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO_ROOT / "scripts"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from wp2_openapi_compare import l3_operation_findings  # noqa: E402
from wp2_parity_support import (  # noqa: E402
    _contexts_by_tuple,
    _expected_mounts,
    _inventory,
    _l1_findings,
    _l2_findings,
    _l3_findings,
    _operation_index,
    _production_app,
    _raw_field_findings,
    _reflected_document,
    _stored,
)

# 事件切片声明切片（入库契约两操作——手排逐字段，不从目录常量导出）。
EVENT_OPERATION_IDS = ("getEventStream", "pullEventLog")
# W4/W5 生效挂载集（§8.1 生效锚——W5 恰增 getEventStream）。
EVENT_EFFECTIVE_IDS = ("getEventStream", "pullEventLog")
_APPROVED_EVENT_ANCHORS = {
    "getEventStream": "server/tests/wp2/test_event_replay.py::test_get_event_stream",
    "pullEventLog": "server/tests/wp2/test_event_replay.py::test_pull_event_log",
}
# 手排声明期望（入库 openapi.json 原文摘录；错误 $ref 六状态逐字）。
_DECLARATION: dict[str, dict[str, object]] = {
    "getEventStream": {
        "method": "get",
        "path": "/api/v2/projects/{project_id}/events",
        "params": (("project_id", "path", True), ("after_seq", "query", False),
                   ("Last-Event-ID", "header", False)),
        "security": ("httpBearer", "sseTokenQuery"),
        "success_media": "text/event-stream",
        "success_schema_kind": "itemSchema",
        "statuses": ("200", "401", "404", "409", "422", "500", "503"),
    },
    "pullEventLog": {
        "method": "get",
        "path": "/api/v2/projects/{project_id}/event-log",
        "params": (("project_id", "path", True), ("after_seq", "query", False),
                   ("limit", "query", False)),
        "security": ("httpBearer",),
        "success_media": "application/json",
        "success_schema_kind": "$ref",
        "statuses": ("200", "401", "404", "409", "422", "500", "503"),
    },
}
_ERROR_REF = {"$ref": "#/components/schemas/ErrorEnvelope"}


def _success_media_findings(operation_id: str, op: dict[str, object],
                            want: dict[str, object]) -> list[str]:
    """200 成功媒体与页/帧模型核对（#28 $ref 页模型；#27 SSE itemSchema 帧面）。"""
    findings: list[str] = []
    responses = op["responses"]  # type: ignore[attr-defined]
    success = responses["200"]["content"]  # type: ignore[index]
    media = want["success_media"]
    if set(success) != {media}:
        findings.append(f"{operation_id} 成功媒体漂移：{sorted(success)}")
        return findings
    media_object = success[media]
    if want["success_schema_kind"] == "$ref" and media_object.get("schema") != {
        "$ref": "#/components/schemas/EventEnvelopePage",
    }:
        findings.append(f"{operation_id} 200 页模型 $ref 漂移：{media_object.get('schema')}")
    if want["success_schema_kind"] == "itemSchema" and "itemSchema" not in media_object:
        findings.append(f"{operation_id} 200 SSE itemSchema 缺失：{sorted(media_object)}")
    return findings


def _declaration_findings(sample: dict[str, object]) -> list[str]:
    """事件切片声明核对（手排期望 vs 样本——任何单错漂移即出 finding）。"""
    findings: list[str] = []
    paths = sample.get("paths", {})  # type: ignore[union-attr]
    seen: dict[str, tuple[str, str, dict[str, object]]] = {}
    for path, item in paths.items():  # type: ignore[union-attr]
        for method, op in item.items():  # type: ignore[union-attr]
            if isinstance(op, dict) and op.get("operationId") in _DECLARATION:
                seen[str(op["operationId"])] = (method, str(path), op)
    for operation_id, want in _DECLARATION.items():
        if operation_id not in seen:
            findings.append(f"{operation_id} 不在样本 paths")
            continue
        method, path, op = seen[operation_id]
        if (method, path) != (want["method"], want["path"]):
            findings.append(f"{operation_id} 方法/路径漂移：{(method, path)}")
        params = tuple((p["name"], p["in"], bool(p.get("required", False)))
                       for p in op.get("parameters", []))  # type: ignore[union-attr]
        if params != want["params"]:
            findings.append(f"{operation_id} 参数位置/顺序/required 漂移：{params}")
        security = tuple(next(iter(entry)) for entry in op.get("security", []))  # type: ignore[union-attr]
        if security != want["security"]:
            findings.append(f"{operation_id} security 方案漂移：{security}")
        responses = op.get("responses", {})  # type: ignore[union-attr]
        if tuple(sorted(responses)) != tuple(sorted(want["statuses"])):  # type: ignore[arg-type]
            findings.append(f"{operation_id} 状态集漂移：{sorted(responses)}")
        findings.extend(_success_media_findings(operation_id, op, want))
        for status in ("401", "404", "409", "422", "500", "503"):
            entry = responses[status]["content"]["application/json"]["schema"]  # type: ignore[index]
            if entry != _ERROR_REF:
                findings.append(f"{operation_id} {status} 错误 $ref 漂移：{entry}")
    return findings


def test_event_declaration_matches_contract() -> None:
    """事件切片声明逐字段全等＋生效锚耦合（W4：清单恰含 pullEventLog 真实 S 锚）。"""
    stored = _stored()
    assert _declaration_findings(stored) == []
    implemented = dict(_inventory()["implemented"])
    for operation_id, anchor in _APPROVED_EVENT_ANCHORS.items():
        assert implemented.get(operation_id) == anchor, (
            f"{operation_id} 运行清单锚漂移（缺/错即红——清单变更与可用实现同一逻辑单元）"
        )
        relative, node = anchor.split("::")
        source = (REPO_ROOT / relative).read_text(encoding="utf-8")
        assert f"def {node}(" in source  # 生效锚=可独立收集的真实正向用例


@pytest.mark.parametrize("operation_id", EVENT_EFFECTIVE_IDS)
def test_event_operation_equals_contract(operation_id: str) -> None:
    """真工厂挂载的生效事件操作与唯一 OpenAPI：L1（整套挂载恰等）/L2/L3 全等。"""
    stored = _stored()
    ids = tuple(_inventory()["implemented"])
    expected = _expected_mounts(stored, ids)
    app = _production_app()
    assert _l1_findings(app, expected) == []
    assert _l2_findings(app, stored, (operation_id,)) == []
    assert _l3_findings(app, stored, (operation_id,)) == []


def test_event_metadata_controls() -> None:
    """负控（内存变异必被定位不空集判绿）：query 鉴权/多游标/错误混入 SSE/
    漏页模型/组件漂移/OR 改 AND——原 H5 与全目录 L 常驻不由本件重复。"""
    stored = _stored()
    app = _production_app()
    method, path = _operation_index(stored)["pullEventLog"]
    assert (method.upper(), path, "pullEventLog") in _contexts_by_tuple(app), (
        "pullEventLog 未挂载（波前态/清单漂移——反射面缺上下文即红）"
    )
    document = _reflected_document(app, "pullEventLog", stored)
    op = document["paths"][path][method.lower()]
    want = stored["paths"][path][method.lower()]
    # 1. query 鉴权混入（#28 仅 Bearer——sseTokenQuery 加入即红，L2 security 面）。
    forged = deepcopy(op)
    forged["security"] = [{"httpBearer": []}, {"sseTokenQuery": []}]
    assert any("security" in finding
               for finding in _raw_field_findings("pullEventLog", forged, want))
    # 2. 多游标参数（#28 无第二位置语义——追加 cursor/头参数即红，parameters 面）。
    forged = deepcopy(op)
    forged["parameters"] = [*op["parameters"],
                            {"name": "cursor", "in": "query", "required": False}]
    assert any("parameters" in finding
               for finding in _raw_field_findings("pullEventLog", forged, want))
    # 3. 错误混入 SSE（422 媒体改 text/event-stream——#28 非 SSE 媒体，content 面）。
    forged = deepcopy(op)
    forged["responses"]["422"]["content"] = {"text/event-stream": {"schema": {}}}
    assert any("content" in finding and "422" in finding
               for finding in _raw_field_findings("pullEventLog", forged, want))
    # 4. 漏 EventEnvelopePage（200 $ref 改幽灵组件——L3 断链定位）。
    closure_broken = deepcopy(document)
    closure_broken["paths"][path][method.lower()]["responses"]["200"]["content"][
        "application/json"]["schema"] = {"$ref": "#/components/schemas/GhostSchema"}
    findings, _, _ = l3_operation_findings("pullEventLog", closure_broken, stored, method, path)
    assert findings and any("断链" in finding and "GhostSchema" in finding
                            for finding in findings)
    # 5. 组件漂移（EventEnvelope 同名异形——L3 组件面对照定位）。
    component_drift = deepcopy(document)
    component_drift["components"]["schemas"]["EventEnvelope"]["properties"]["rogue"] = {
        "type": "string"}
    findings, _, _ = l3_operation_findings("pullEventLog", component_drift, stored, method, path)
    assert findings and any("同名组件不同形" in finding and "EventEnvelope" in finding
                            for finding in findings)
    # 6. OR 改 AND（#27 声明面——双方案并入单条目即被声明核对定位）。
    and_form = deepcopy(stored)
    stream_path = _DECLARATION["getEventStream"]["path"]
    and_form["paths"][stream_path]["get"]["security"] = [{"httpBearer": [], "sseTokenQuery": []}]
    findings = _declaration_findings(and_form)
    assert findings and any("getEventStream security 方案漂移" in finding for finding in findings)
    # 7–9. #27 面负控（字符串流/漏 EventEnvelope/错误混入 SSE——助手承载）。
    _event_stream_mutations(app, stored)


def _event_stream_mutations(app, stored: dict) -> None:
    """#27 负控（内存变异必被定位不空集判绿；§7.2 L 行 W5 增量）。"""
    stream_method, stream_path = _operation_index(stored)["getEventStream"]
    # 7. 字符串流（#27 contentSchema 改 string——yield str 面即被 L2 content 定位）。
    stream_document = _reflected_document(app, "getEventStream", stored)
    string_stream = deepcopy(stream_document)
    string_stream["paths"][stream_path]["get"]["responses"]["200"]["content"][
        "text/event-stream"]["itemSchema"]["properties"]["data"]["contentSchema"] = {"type": "string"}
    assert any("content" in finding for finding in _raw_field_findings(
        "getEventStream", string_stream["paths"][stream_path]["get"],
        stored["paths"][stream_path]["get"]))
    # 8. 漏 EventEnvelope（#27 contentSchema 断链——L3 定位）。
    ghost = deepcopy(stream_document)
    ghost["paths"][stream_path]["get"]["responses"]["200"]["content"][
        "text/event-stream"]["itemSchema"]["properties"]["data"]["contentSchema"] = {
        "$ref": "#/components/schemas/GhostSchema"}
    findings, _, _ = l3_operation_findings("getEventStream", ghost, stored,
                                           stream_method, stream_path)
    assert findings and any("断链" in finding and "GhostSchema" in finding
                            for finding in findings)
    # 9. 错误混入 SSE（#27 错误体改 SSE 文案面——错误体非 ErrorEnvelope 信封）。
    mixed = deepcopy(stored)
    mixed["paths"][stream_path]["get"]["responses"]["409"]["content"][
        "application/json"]["schema"] = {"type": "string"}
    findings = _declaration_findings(mixed)
    assert findings and any("getEventStream 409 错误 $ref 漂移" in finding
                            for finding in findings)
