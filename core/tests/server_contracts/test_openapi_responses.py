"""WP1 server_contracts 响应形态测试：SSE、binary、snapshot_seq 顶层规则与 ResultDetail（S4b，C-14）。

覆盖:  api-contract §4.2（#25/#26 binary）、§4.3（snapshot_seq 只在包装层）、#21（ResultDetail
       三型判别）、AC-7（SSE 声明＝text/event-stream itemSchema＋contentSchema）；
       implementation-plan §5.1 第 6 条（统一 EventEnvelope 的 SSE itemSchema）；
       C-14 Q4/Q9 与 R2（SSE 保留 FastAPI 原生 itemSchema 形态）。操作对象另见
       test_openapi_operations.py。
期望来源: 方案 §8.3 O/P/Q/R 组字面量（FastAPI 0.141.1 fastapi/sse.py 的 SSE 事件壳形态）；
       原生同构对照由测试内自建的一条 SSE 路由反射取得（不取自声明清单代码）。
授权注记链: U-2 2026-11-23 → api-contract AC-4/AC-7 → 主控裁定 C-14。
执行:  cd server && uv run pytest -c pyproject.toml --noconftest ../core/tests/server_contracts
       （同步用例、不用 conftest fixture；本件不建 app）。
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.responses import EventSourceResponse
from waterprint_server.services.openapi_schema import build_declared_section

from waterprint.contracts.event_envelope import EventEnvelope

HTTP_METHODS = frozenset({"get", "post", "put", "delete", "patch", "head", "options", "trace"})
REF_PREFIX = "#/components/schemas/"
STREAM_OPERATIONS = frozenset({"getEventStream", "streamAiTurn"})
BINARY_OPERATIONS = frozenset({"downloadArtifactContent", "downloadArtifactAuditView"})
# FastAPI 0.141.1 原生 SSE 声明：text/event-stream 的 media type 对象
SSE_ITEM_SCHEMA = {
    "type": "object",
    "properties": {
        "data": {
            "type": "string",
            "contentMediaType": "application/json",
            "contentSchema": {"$ref": REF_PREFIX + "EventEnvelope"},
        },
        "event": {"type": "string"},
        "id": {"type": "string"},
        "retry": {"type": "integer", "minimum": 0},
    },
    "required": ["data"],
}
SSE_CONTENT = {"text/event-stream": {"itemSchema": SSE_ITEM_SCHEMA}}
NATIVE_SSE_COMPONENTS = 42  # 原生 SSE 路由反射面的 EventEnvelope 闭包组件数
BINARY_SCHEMA = {"type": "string", "format": "binary"}
SNAPSHOT_SEQ_PROPERTY = {"type": "integer", "minimum": 0, "title": "Snapshot Seq"}
# 方案 §4.3：必带顶层 snapshot_seq 的组件（24 个包装＋项目快照索引）
SNAPSHOT_SEQ_COMPONENTS = frozenset({
    "ProjectDetail", "ProjectSnapshotIndex", "ProjectSummaryPage", "ProcessDesignDetail",
    "ProcessDesignSummaryPage", "DesignRevisionDetail", "DesignRevisionContent", "CaseDetail",
    "CaseSummaryPage", "CaseVersionDetail", "CaseVersionContent", "SiteLayoutDetail",
    "SiteLayoutRevisionDetail", "RunDetail", "RunSummaryPage", "ResultDetail",
    "CandidateEvaluationPage", "ArtifactDetail", "ArtifactSummaryPage", "AiSessionDetail",
    "AiSessionSummaryPage", "AiTurnDetail", "ApprovalRequestDetail", "ApprovalResult",
    "AiRunLinkPage", "RuntimeSettingsDetail",  # WP2-b2：设置投影带呈现层水位（§1）
})
# 不带：ApiMeta、Summary 投影、清单项与内层领域模型
NO_SNAPSHOT_SEQ_COMPONENTS = frozenset({
    "ApiMeta", "ProjectSummary", "ProcessDesignSummary", "CaseSummary", "RunSummary",
    "ArtifactSummary", "AiSessionSummary", "ProcessDesignIndexItem", "CaseIndexItem",
    "SiteLayoutIndexItem", "CalculateResult", "ExploreResult", "SpatialResult",
    "ArtifactDescriptor", "Run", "BlobRef",  # WP2-b2：#37 直接命令回执无水位（§1）
})


def _success(operation: dict[str, Any]) -> dict[str, Any]:
    """成功响应对象——新段恰一个 2xx。"""
    successes = {key: value for key, value in operation["responses"].items() if key.startswith("2")}
    assert len(successes) == 1
    return next(iter(successes.values()))


def _operation(section: dict[str, Any], operation_id: str) -> dict[str, Any]:
    for item in section["paths"].values():
        for method, operation in item.items():
            if method in HTTP_METHODS and operation["operationId"] == operation_id:
                return operation
    raise AssertionError(operation_id)


# ── O：SSE（#27/#32）────────────────────────────────────────────────


def test_o_sse_operations_declare_the_native_item_schema() -> None:
    """O：两条 SSE 的 200 只含 text/event-stream；itemSchema 等于 FastAPI 原生形态字面。"""
    section = build_declared_section()
    for operation_id in STREAM_OPERATIONS:
        assert _success(_operation(section, operation_id)) == {
            "description": "Successful Response", "content": SSE_CONTENT,
        }


def _fastapi_native_sse() -> tuple[dict[str, Any], dict[str, Any]]:
    """测试内自建一条原生 SSE 路由，取其反射面（同构对照的真源）。"""
    app = FastAPI()
    app.openapi_version = "3.2.0"  # 镜像生产装配（main.py；WP2-b1 迁移）

    @app.get("/probe/events", response_class=EventSourceResponse)
    async def stream() -> AsyncIterator[EventEnvelope]:
        """探针路由：只为取得返回注解，永不执行。"""
        if False:  # pragma: no cover
            yield EventEnvelope.model_construct()

    document = app.openapi()
    content = document["paths"]["/probe/events"]["get"]["responses"]["200"]["content"]
    return content, document["components"]["schemas"]


def test_o_sse_declaration_is_isomorphic_with_fastapi_native_reflection() -> None:
    """O：与原生 SSE 路由的反射面逐值相等（响应 content 与 EventEnvelope 闭包 42 个组件）。"""
    native_content, native_schemas = _fastapi_native_sse()
    section = build_declared_section()
    for operation_id in STREAM_OPERATIONS:
        assert _success(_operation(section, operation_id))["content"] == native_content
    declared = section["components"]["schemas"]
    assert len(native_schemas) == NATIVE_SSE_COMPONENTS
    assert set(native_schemas) <= set(declared)
    for name, definition in native_schemas.items():
        assert declared[name] == definition, name


# ── P：binary（#25/#26）─────────────────────────────────────────────


@pytest.mark.parametrize("operation_id", sorted(BINARY_OPERATIONS))
def test_p_binary_operations_declare_generic_octet_stream(operation_id: str) -> None:
    """P：200 无 application/json；schema＝string＋binary；描述注明按产物声明（Q9）。"""
    success = _success(_operation(build_declared_section(), operation_id))
    assert set(success["content"]) == {"application/octet-stream"}
    assert success["content"]["application/octet-stream"] == {"schema": BINARY_SCHEMA}
    assert "按产物声明" in success["description"]


# ── Q：snapshot_seq 顶层规则（组件级）────────────────────────────────


def test_q_snapshot_seq_rule_on_components() -> None:
    """Q：§4.3——应带者顶层必填且 minimum 0；内层领域模型无该属性；EventEnvelopePage（L0）自带。

    WP2-b2（ADR-041）随迁：RuntimeSettingsDetail 必带；#37 直接命令 BlobRef 不带。
    """
    schemas = build_declared_section()["components"]["schemas"]
    for name in SNAPSHOT_SEQ_COMPONENTS:
        assert "snapshot_seq" in schemas[name]["required"], name
        assert schemas[name]["properties"]["snapshot_seq"] == SNAPSHOT_SEQ_PROPERTY, name
    for name in NO_SNAPSHOT_SEQ_COMPONENTS:
        assert "snapshot_seq" not in schemas[name]["properties"], name
    assert "snapshot_seq" in schemas["EventEnvelopePage"]["required"]


# ── R：ResultDetail（#21）───────────────────────────────────────────


def test_r_result_detail_has_exactly_three_result_branches() -> None:
    """R：result 下恰 calculate/explore/spatial 三支、无第四型；result_type 必填三值。"""
    schemas = build_declared_section()["components"]["schemas"]
    detail = schemas["ResultDetail"]
    assert detail["properties"]["result"]["anyOf"] == [
        {"$ref": REF_PREFIX + "CalculateResult"},
        {"$ref": REF_PREFIX + "ExploreResult"},
        {"$ref": REF_PREFIX + "SpatialResult"},
    ]
    assert detail["properties"]["result_type"] == {
        "enum": ["calculate", "explore", "spatial"], "title": "Result Type", "type": "string",
    }
    assert detail["required"] == ["snapshot_seq", "result_type", "result"]
    assert "ExportResult" not in schemas
