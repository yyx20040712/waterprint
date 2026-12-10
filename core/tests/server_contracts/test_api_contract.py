"""WP1 server_contracts 契约测试：合并文档的两段冻结集（S4b，C-14）。

覆盖:  api-contract §6（三防线承接——旧反射 47 操作与新清单 37 操作分轴核对）、§4.1
       （/api/v2 前缀与 tag）、§5（逐 operationId 显式 security、公开例外清单为空）、
       §7（info.version）；AC-1（openapi 3.2.0——WP2-b1 C-15/D1 迁移）；test-plan
       §2.9.1 第 1～3 条。
期望来源: api-contract §4.2 操作清单与 §5 手写的 operationId、方法、路径、tag 字面量，
       及新段组件名集字面量；旧 47 段的沿革与冻结见锁定的 server/tests/
       test_api_contract.py（本件只取端点集，不复制沿革）。期望不取自产品代码——
       不 import 清单常量来生成期望。
授权注记链: U-2 2026-11-23 → api-contract AC-4/AC-6/AC-7 → 主控裁定 C-14。
执行:  cd server && uv run pytest -c pyproject.toml --noconftest ../core/tests/server_contracts
       （同步用例、不用 conftest fixture；TestClient 不进 with——不触发 lifespan）。
"""

from __future__ import annotations

import functools
import importlib
import json
import subprocess
import sys
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import pytest
from waterprint_server.dump_openapi import dump
from waterprint_server.dump_openapi import main as dump_main
from waterprint_server.services.openapi_schema import count_operations, merge_openapi

REPO_ROOT = Path(__file__).resolve().parents[3]
STORED_OPENAPI = REPO_ROOT / "api-contracts" / "openapi.json"
SERVER_ROOT = REPO_ROOT / "server"
_main = importlib.import_module("waterprint_server.main")

HTTP_METHODS = frozenset({"get", "post", "put", "delete", "patch", "head", "options", "trace"})
V2_PREFIX = "/api/v2/"
ERROR_REF = {"$ref": "#/components/schemas/ErrorEnvelope"}
BEARER = [{"httpBearer": []}]
DUAL_CHANNEL = [{"httpBearer": []}, {"sseTokenQuery": []}]

# 旧反射面端点集（42 路径／47 操作）——与锁定测试 server/tests/test_api_contract.py
# 的 EXPECTED_ENDPOINTS 逐项相同；沿革注记不在此复制。
LEGACY_ENDPOINTS: dict[str, set[str]] = {
    "/api/projects": {"post", "get"},
    "/api/projects/{project_id}": {"get", "put", "delete"},
    "/api/projects/{project_id}/validate": {"post"},
    "/api/projects/{project_id}/copy": {"post"},
    "/api/projects/{project_id}/rename": {"post"},
    "/api/calc/run": {"post"},
    "/api/calc/enumerate": {"post"},
    "/api/calc/tasks/{task_id}": {"get"},
    "/api/calc/tasks/{task_id}/cancel": {"post"},
    "/api/calc/tasks/{task_id}/solutions": {"get"},
    "/api/calc/solutions/apply": {"post"},
    "/api/calc/design-map": {"post"},
    "/api/calc/trust/{project_id}": {"get"},
    "/api/calc/compare/{project_id}": {"get"},
    "/api/calc/sensitivity/{project_id}": {"get"},
    "/api/calc/validation/{project_id}": {"get"},
    "/api/calc/projects/{project_id}/units/{unit_id}/results": {"get"},
    "/api/calc/projects/{project_id}/report": {"get"},
    "/api/solution/joint-enumerate": {"post"},
    "/api/exports": {"get"},
    "/api/exports/calcbook": {"post"},
    "/api/exports/audit": {"post"},
    "/api/exports/dxf": {"post"},
    "/api/exports/estimate": {"post"},
    "/api/exports/report_pdf": {"post"},
    "/api/exports/ifc": {"post"},
    "/api/exports/{file_name}": {"get"},
    "/api/events/tasks/{task_id}": {"get"},
    "/api/events/projects/{project_id}": {"get"},
    "/api/scene/{project_id}": {"get"},
    "/api/elevation/{project_id}": {"get"},
    "/api/cost/{project_id}": {"get"},
    "/api/units": {"get"},
    "/api/assumptions": {"get"},
    "/api/constraints": {"get"},
    "/api/site/spacing": {"get"},
    "/api/ai/sessions": {"get"},
    "/api/ai/sessions/{session_id}/messages": {"get", "post"},
    "/api/debug/ops-chain/{project_id}": {"get"},
    "/api/ai/config": {"get", "put"},
    "/api/meta": {"get"},
    "/api/runtime": {"get"},
}

# api-contract §4.2（36 编号、37 操作——#30 两个 GET）：operationId → 方法、路径、tag
V2_OPERATIONS: dict[str, tuple[str, str, str]] = {
    "createProject": ("POST", "/api/v2/projects", "v2-projects"),
    "listProjects": ("GET", "/api/v2/projects", "v2-projects"),
    "getProject": ("GET", "/api/v2/projects/{project_id}", "v2-projects"),
    "createProcessDesign": ("POST", "/api/v2/projects/{project_id}/process-designs", "v2-process-designs"),
    "listProcessDesigns": ("GET", "/api/v2/projects/{project_id}/process-designs", "v2-process-designs"),
    "publishDesignRevision": ("POST", "/api/v2/process-designs/{design_id}/revisions", "v2-process-designs"),
    "getDesignRevision": ("GET", "/api/v2/design-revisions/{revision_id}", "v2-process-designs"),
    "getDesignRevisionContent": ("GET", "/api/v2/design-revisions/{revision_id}/content", "v2-process-designs"),
    "createCase": ("POST", "/api/v2/projects/{project_id}/cases", "v2-cases"),
    "listCases": ("GET", "/api/v2/projects/{project_id}/cases", "v2-cases"),
    "publishCaseVersion": ("POST", "/api/v2/cases/{case_id}/versions", "v2-cases"),
    "getCaseVersion": ("GET", "/api/v2/case-versions/{version_id}", "v2-cases"),
    "getCaseVersionContent": ("GET", "/api/v2/case-versions/{version_id}/content", "v2-cases"),
    "createSiteLayout": ("POST", "/api/v2/projects/{project_id}/site-layouts", "v2-site-layouts"),
    "publishSiteLayoutRevision": ("POST", "/api/v2/site-layouts/{layout_id}/revisions", "v2-site-layouts"),
    "getLayoutRevision": ("GET", "/api/v2/layout-revisions/{revision_id}", "v2-site-layouts"),
    "createRun": ("POST", "/api/v2/runs", "v2-runs"),
    "listRuns": ("GET", "/api/v2/runs", "v2-runs"),
    "getRun": ("GET", "/api/v2/runs/{run_id}", "v2-runs"),
    "cancelRun": ("POST", "/api/v2/runs/{run_id}/cancel", "v2-runs"),
    "getRunResult": ("GET", "/api/v2/runs/{run_id}/result", "v2-runs"),
    "listRunCandidates": ("GET", "/api/v2/runs/{run_id}/candidates", "v2-runs"),
    "listArtifacts": ("GET", "/api/v2/artifacts", "v2-artifacts"),
    "getArtifact": ("GET", "/api/v2/artifacts/{artifact_id}", "v2-artifacts"),
    "downloadArtifactContent": ("GET", "/api/v2/artifacts/{artifact_id}/content", "v2-artifacts"),
    "downloadArtifactAuditView": ("GET", "/api/v2/artifacts/{artifact_id}/audit-download", "v2-artifacts"),
    "getEventStream": ("GET", "/api/v2/projects/{project_id}/events", "v2-events"),
    "pullEventLog": ("GET", "/api/v2/projects/{project_id}/event-log", "v2-events"),
    "createAiSession": ("POST", "/api/v2/ai/sessions", "v2-ai"),
    "listAiSessions": ("GET", "/api/v2/ai/sessions", "v2-ai"),
    "getAiSession": ("GET", "/api/v2/ai/sessions/{session_id}", "v2-ai"),
    "createAiTurn": ("POST", "/api/v2/ai/sessions/{session_id}/turns", "v2-ai"),
    "streamAiTurn": ("GET", "/api/v2/ai/turns/{turn_id}/stream", "v2-ai"),
    "getApprovalRequest": ("GET", "/api/v2/ai/approvals/{approval_id}", "v2-ai"),
    "decideApproval": ("POST", "/api/v2/ai/approvals/{approval_id}/decide", "v2-ai"),
    "listAiRunLinks": ("GET", "/api/v2/ai/run-links", "v2-ai"),
    "getApiMeta": ("GET", "/api/v2/meta", "v2-meta"),
    "registerRunOptions": ("POST", "/api/v2/projects/{project_id}/run-options", "v2-runs"),  # WP2-b2 #37
    "getRuntimeSettings": ("GET", "/api/v2/settings", "v2-settings"),  # WP2-b2 #38
    "updateRuntimeSettings": ("POST", "/api/v2/settings", "v2-settings"),  # WP2-b2 #39
}
V2_TAGS = frozenset({
    "v2-projects", "v2-process-designs", "v2-cases", "v2-site-layouts", "v2-runs",
    "v2-artifacts", "v2-events", "v2-ai", "v2-settings", "v2-meta",  # +v2-settings（WP2-b2）
})
DUAL_CHANNEL_OPERATIONS = frozenset({"getEventStream", "streamAiTurn"})
# C-14 Q12：带幂等键的 11 条创建类 POST＋WP2-b2 两命令＝13（#20 cancelRun 不设）
IDEMPOTENT_CREATES = frozenset({
    "createProject", "createProcessDesign", "publishDesignRevision", "createCase",
    "publishCaseVersion", "createSiteLayout", "publishSiteLayoutRevision", "createRun",
    "createAiSession", "createAiTurn", "decideApproval",
    "registerRunOptions", "updateRuntimeSettings",  # WP2-b2
})
# WP2-b2 D3：声明编辑基线表示（text/plain＋条件 ETag/Vary）的三个授权详情 GET
EDIT_REPRESENTATION_GETS = frozenset({
    "getDesignRevision", "getCaseVersion", "getLayoutRevision",
})
# C-14 Q13：声明 If-Match／ETag 的三个条件保存发布操作
CONDITIONAL_SAVES = frozenset({
    "publishDesignRevision", "publishCaseVersion", "publishSiteLayoutRevision",
})

# 新段组件名集（195＝呈现层 50 名＋L0 闭包 145 名；WP2-b2 十名）；与旧 93 组件零交集
V2_COMPONENT_NAMES = frozenset({
    "AdjudicationRecord", "AiApprovalRequested", "AiApprovalResolved", "AiObjectRef",
    "AiRunLink", "AiRunLinkPage", "AiRunLinked", "AiSession",
    "AiSessionCreateRequest", "AiSessionDetail", "AiSessionSummary",
    "AiSessionSummaryPage", "AiTerminal", "AiTextDelta", "AiToolCallDelta",
    "AiToolExecuted", "AiTurn", "AiTurnCreateRequest", "AiTurnCreated",
    "AiTurnDetail", "AiTurnStateChanged", "AiUsage", "AmendmentBinding", "ApiMeta",
    "ApprovalContextVersion", "ApprovalDecisionRequest", "ApprovalDiff",
    "ApprovalRequest", "ApprovalRequestDetail", "ApprovalResult", "ApprovalRisk",
    "ArtifactCreated", "ArtifactDescriptor", "ArtifactDetail",
    "ArtifactDownloadRecorded", "ArtifactFailed", "ArtifactRegistered",
    "ArtifactSummary", "ArtifactSummaryPage", "ArtifactSuperseded",
    "ArtifactVerificationStateChanged", "BaseCondition", "BlobRef",
    "BoundaryDefinition", "BoundaryMetric", "BoundaryPort", "BoundaryValueBinding",
    "CalculateOptions",  # WP2-b2 十名之一（L0 闭包净增）
    "CalculateResult", "CalculateResultFieldRef", "CandidateEvaluation",
    "CandidateEvaluationPage", "CandidateEvaluationWritten", "CandidateSourceRef",
    "CandidateSummaryPageRef", "Case", "CaseCreateRequest", "CaseDetail",
    "CaseIndexItem", "CaseSummary", "CaseSummaryPage", "CaseVersion",
    "CaseVersionContent", "CaseVersionCreateRequest", "CaseVersionCreated",
    "CaseVersionDetail", "CaseVersionRef", "Circle2", "ClearSettingsKey", "Compartment",
    "ConditionConstraintObservation", "ConditionPlan", "ConditionPlanRef",
    "ConnectionPoint", "ConstraintObservation", "CoordinateBasis",
    "DeliveryBlockChanged", "DependencyVersionRef", "DesignRevision",
    "DeterministicSeedPolicy",
    "DesignRevisionContent", "DesignRevisionCreateRequest", "DesignRevisionCreated",
    "DesignRevisionDetail", "DesignRevisionRef", "DesignSpaceRef", "DiffOperation",
    "DischargeStandardBinding", "EffluentStandardSnapshot", "ElevationPair",
    "ElevationSet", "ElevationSetEntry", "EngineeringQuantity", "ErrorCode",
    "ErrorEnvelope", "EvaluationMetric", "EventAggregate", "EventEnvelope",
    "EventEnvelopePage", "EventType", "ExploreBudget", "ExploreOptions", "ExploreResult",
    "ExportOptionSet",
    "ExportOptions", "FormalAllowedChanged", "GeometryInstance", "GeometryPart",
    "GeometryProjection", "GeometrySlot", "GeometrySlotSource", "GeometryUnitSpec",
    "GeometryUnknown", "InstallationScale", "InstanceObservationSummary",
    "JsonObject", "JsonValue", "LeaseViolation", "Margin", "MethodSelection",
    "NMinusOneCondition", "NormativeClosure", "ObjectiveValue", "OperationContext",
    "OptimizationObjective", "ParameterValue", "Placement", "Point2",
    "PointPrimitive", "Polygon2", "Polyline2", "PreviewMarker", "ProcessDesign",
    "ProcessDesignCreateRequest", "ProcessDesignDetail", "ProcessDesignIndexItem",
    "ProcessDesignSummary", "ProcessDesignSummaryPage", "ProcessEdge", "Project",
    "ProjectConstraint", "ProjectCreateRequest", "ProjectDetail",
    "ProjectSnapshotIndex", "ProjectSummary", "ProjectSummaryPage",
    "ReceivingWaterBinding", "ReconciliationReport", "RectEnvelope2",
    "RegisterRunOptionsRequest", "ResultDetail",
    "ResultPublished", "ResultRef", "ResultSourceSet", "ResultWarning",
    "RetentionPolicyRef", "Run", "RunCancellationRequested", "RunCreateRequest",
    "RuntimeSettingsDetail",
    "RunCreated", "RunDetail", "RunFailure", "RunFingerprintSlots",
    "RunInputSnapshot", "RunLease", "RunProgress", "RunStateChanged", "RunSummary",
    "RunSummaryPage", "RunTerminal", "SetSettingsKey", "SettingsWriteRequest",
    "SiteLayoutCreateRequest", "SiteLayoutDetail",
    "SiteLayoutIndexItem", "SiteLayoutRef", "SiteLayoutRevisionCreateRequest",
    "SiteLayoutRevisionCreated", "SiteLayoutRevisionDetail", "SourceReference",
    "SnapshotConditionPlanRef", "SourceResultRef", "SpatialCheckConclusion", "SpatialOptions", "SpatialResult",
    "StandardBindingEntry", "StandardLimit", "ThresholdSpec", "ToleranceSpec",
    "UnitInstance", "UnknownDetail", "UnresolvedDependency",
    "VerificationSnapshotEntry", "VersionedSpecRef",
})
EXPECTED_V2_ENDPOINTS: dict[str, set[str]] = {}
for _method, _path, _tag in V2_OPERATIONS.values():
    EXPECTED_V2_ENDPOINTS.setdefault(_path, set()).add(_method.lower())


def _endpoints(paths: Mapping[str, Any]) -> dict[str, set[str]]:
    return {
        path: {key for key in item if key in HTTP_METHODS} for path, item in paths.items()
    }


def _split(document: Mapping[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    """按前缀拆成（旧段 paths，新段 paths）。"""
    legacy = {p: item for p, item in document["paths"].items() if not p.startswith(V2_PREFIX)}
    declared = {p: item for p, item in document["paths"].items() if p.startswith(V2_PREFIX)}
    return legacy, declared


@functools.cache
def _merged() -> dict[str, Any]:
    return merge_openapi(_main.app.openapi())


def _v2_operations() -> dict[str, dict[str, Any]]:
    _, declared = _split(_merged())
    operations: dict[str, dict[str, Any]] = {}
    for item in declared.values():
        for key, operation in item.items():
            if key in HTTP_METHODS:
                operations[operation["operationId"]] = operation
    return operations


def _success(operation: Mapping[str, Any]) -> tuple[str, dict[str, Any]]:
    """成功响应（键、对象）——新段恰一个 2xx。"""
    successes = [(key, value) for key, value in operation["responses"].items() if key.startswith("2")]
    assert len(successes) == 1
    return successes[0]


def _header_params(operation: Mapping[str, Any]) -> dict[str, dict[str, Any]]:
    return {p["name"]: p for p in operation.get("parameters", []) if p["in"] == "header"}


# ── A：旧段端点集与逐操作保全 ────────────────────────────────────────


def test_a1_legacy_endpoint_set_is_frozen() -> None:
    """A1：合并文档中非 /api/v2 路径的端点集与字面全等——42 路径／47 操作。"""
    legacy, _ = _split(_merged())
    assert _endpoints(legacy) == LEGACY_ENDPOINTS
    assert len(legacy) == 42
    assert sum(len(methods) for methods in LEGACY_ENDPOINTS.values()) == 47


def test_a2_legacy_operations_and_components_are_preserved() -> None:
    """A2：旧 47 个操作对象与 93 个旧组件逐值等于反射面（合并不改写旧面）。"""
    reflected = _main.app.openapi()
    merged = _merged()
    for path, methods in LEGACY_ENDPOINTS.items():
        assert set(merged["paths"][path]) == methods
        for method in methods:
            assert merged["paths"][path][method] == reflected["paths"][path][method]
    legacy_schemas = set(reflected["components"]["schemas"])
    assert len(legacy_schemas) == 93
    for name in legacy_schemas:
        assert merged["components"]["schemas"][name] == reflected["components"]["schemas"][name]


# ── B：新段端点集、operationId、tag、组件名集 ────────────────────────


def test_b1_v2_endpoint_set_is_frozen() -> None:
    """B1：/api/v2 端点集与字面全等——34 路径／40 操作（WP2-b2：32/37→34/40）。"""
    _, declared = _split(_merged())
    assert _endpoints(declared) == EXPECTED_V2_ENDPOINTS
    assert len(EXPECTED_V2_ENDPOINTS) == 34
    assert sum(len(methods) for methods in EXPECTED_V2_ENDPOINTS.values()) == 40


def test_b1_v2_operation_ids_and_tags_are_frozen() -> None:
    """B1：40 个 operationId、所在端点与 tag 逐条等于字面；tag 集恰为十个（WP2-b2 +v2-settings）。"""
    assert len(V2_OPERATIONS) == 40
    operations = _v2_operations()
    assert set(operations) == set(V2_OPERATIONS)
    merged_paths = _merged()["paths"]
    for operation_id, (method, path, tag) in V2_OPERATIONS.items():
        operation = operations[operation_id]
        assert merged_paths[path][method.lower()] is operation
        assert operation["tags"] == [tag]
        assert operation["summary"]
    assert {tag for _method, _path, tag in V2_OPERATIONS.values()} == V2_TAGS
    assert len(V2_TAGS) == 10


def test_b1_v2_component_names_are_frozen() -> None:
    """新段组件名集与字面全等（195 名——WP2-b2 185→195）；与旧 93 组件零交集。"""
    reflected_names = set(_main.app.openapi()["components"]["schemas"])
    new_names = set(_merged()["components"]["schemas"]) - reflected_names
    assert new_names == V2_COMPONENT_NAMES
    assert len(V2_COMPONENT_NAMES) == 195
    assert not new_names & reflected_names


# ── C：两段总数与反射轴 ──────────────────────────────────────────────


def test_c_two_segment_totals_and_reflection_axis() -> None:
    """C：合并 87 操作／76 路径（WP2-b2）；反射轴 47／42、openapi 3.2.0、不含任何 /api/v2 路径。"""
    merged = _merged()
    assert count_operations(merged) == 87
    assert len(merged["paths"]) == 76
    reflected = _main.app.openapi()
    assert count_operations(reflected) == 47
    assert len(reflected["paths"]) == 42
    assert _main.app.openapi_version == "3.2.0"  # WP2-b1 C-15/D1 迁移（红绿在档）
    assert reflected["openapi"] == "3.2.0"
    assert not [path for path in reflected["paths"] if path.startswith(V2_PREFIX)]
    # C-14 Q11 双时态：运行期文档版本不改，仍为装配参数 0.1.0
    assert reflected["info"]["version"] == "0.1.0"


# ── D：逐 operationId 的 security ───────────────────────────────────


@pytest.mark.parametrize("operation_id", sorted(V2_OPERATIONS))
def test_d_security_is_declared_per_operation_id(operation_id: str) -> None:
    """D：35 条 Bearer；两条 SSE 双通道（AC-6/AC-7）。"""
    expected = DUAL_CHANNEL if operation_id in DUAL_CHANNEL_OPERATIONS else BEARER
    assert _v2_operations()[operation_id]["security"] == expected


def test_d_v2_has_no_public_exception_and_all_84_declare_security() -> None:
    """D：新段无 security: []；合并文档 87 个操作全部显式声明 security（WP2-b2 84→87；历史函数名保留）。"""
    for operation in _v2_operations().values():
        assert operation["security"] != []
    declared = 0
    for item in _merged()["paths"].values():
        for key, operation in item.items():
            if key in HTTP_METHODS:
                assert "security" in operation
                declared += 1
    assert declared == 87


# ── E：头与拒绝面 ───────────────────────────────────────────────────


def test_e_conditional_save_headers_and_409_envelope() -> None:
    """E：三个发布操作声明 If-Match（可选）、ETag（必填）与 409 → ErrorEnvelope（test-plan §2.9.1 第 4 条）。"""
    for operation_id in CONDITIONAL_SAVES:
        operation = _v2_operations()[operation_id]
        requests = _header_params(operation)
        assert requests["If-Match"]["required"] is False
        assert requests["Idempotency-Key"]["required"] is True
        _key, success = _success(operation)
        headers = success["headers"]
        assert headers["ETag"]["required"] is True
        assert operation["responses"]["409"]["content"]["application/json"]["schema"] == ERROR_REF
    # WP2-b2 D3：返回 ETag 的＝原三发布＋指定三 GET（后者 required=false，仅
    # text/plain 编辑变体必有，且带 Vary；默认 JSON 变体不发送）
    etag_operations = {
        operation_id for operation_id, operation in _v2_operations().items()
        if "ETag" in _success(operation)[1].get("headers", {})
    }
    assert etag_operations == CONDITIONAL_SAVES | EDIT_REPRESENTATION_GETS
    for operation_id in EDIT_REPRESENTATION_GETS:
        operation = _v2_operations()[operation_id]
        headers = _success(operation)[1]["headers"]
        assert headers["ETag"]["required"] is False
        assert "Vary" in headers
        assert "If-Match" not in _header_params(operation)  # If-Match 集仍仅三发布


def test_e_idempotency_key_is_required_on_every_create() -> None:
    """E：13 条创建类操作（WP2-b2 11→13）Idempotency-Key 必填并带可选 Idempotency-Replayed；cancelRun 不设。"""
    operations = _v2_operations()
    posts = {oid for oid, (method, _p, _t) in V2_OPERATIONS.items() if method == "POST"}
    assert posts == IDEMPOTENT_CREATES | {"cancelRun"}
    for operation_id in IDEMPOTENT_CREATES:
        operation = operations[operation_id]
        assert _header_params(operation)["Idempotency-Key"]["required"] is True
        replayed = _success(operation)[1]["headers"]["Idempotency-Replayed"]
        assert replayed["required"] is False
        assert replayed["schema"] == {"type": "boolean"}
    cancel = operations["cancelRun"]
    assert "Idempotency-Key" not in _header_params(cancel)
    assert "requestBody" not in cancel


def test_e_no_legacy_rejection_surface() -> None:
    """E：无 base_hash 查询参数；路径与 operationId 不含 latest；无 Draft 资源路径。"""
    _, declared = _split(_merged())
    assert not any("latest" in path for path in declared)
    assert not any("draft" in path.lower() for path in declared)
    for operation_id, operation in _v2_operations().items():
        assert "latest" not in operation_id
        queries = [p["name"] for p in operation.get("parameters", []) if p["in"] == "query"]
        assert "base_hash" not in queries


# ── F：文档级 ───────────────────────────────────────────────────────


def test_f_document_level_fields() -> None:
    """F：info.version 3.0.0（WP2-b2，单常量）、标题同反射面、securitySchemes 同反射面、无文档级 security。"""
    reflected = _main.app.openapi()
    merged = _merged()
    assert merged["openapi"] == "3.2.0"
    assert merged["info"] == {**reflected["info"], "version": "3.0.0"}
    assert merged["components"]["securitySchemes"] == reflected["components"]["securitySchemes"]
    assert set(merged["components"]) == {"schemas", "securitySchemes"}
    assert set(merged) == {"openapi", "info", "paths", "components"}


# ── G：入库与确定性 ─────────────────────────────────────────────────


def test_g_stored_file_is_the_merged_document() -> None:
    """G：dump(merge_openapi(app.openapi())) 与入库件逐字节相等。"""
    assert dump(merge_openapi(_main.app.openapi())).encode("utf-8") == STORED_OPENAPI.read_bytes()


def test_g_dump_is_deterministic_within_process() -> None:
    """G：同一进程连算两次字节相等。"""
    first = dump(merge_openapi(_main.app.openapi()))
    second = dump(merge_openapi(_main.app.openapi()))
    assert first == second


def test_g_dump_cli_writes_the_merged_document(tmp_path: Path) -> None:
    """G：命令行入口写出的即合并文档（87 操作／76 路径——WP2-b2），与入库件逐字节相等。"""
    out = tmp_path / "openapi.json"
    assert dump_main(["--out", str(out)]) == 0
    assert out.read_bytes() == STORED_OPENAPI.read_bytes()
    document = json.loads(out.read_text(encoding="utf-8"))
    assert count_operations(document) == 87
    assert len(document["paths"]) == 76


def test_g_dump_cli_reports_write_failure(tmp_path: Path) -> None:
    """G：写出失败（目标父路径是普通文件）→ 退出码 2。"""
    blocker = tmp_path / "blocker"
    blocker.write_text("x", encoding="utf-8")
    assert dump_main(["--out", str(blocker / "openapi.json")]) == 2


def test_g_dump_module_import_has_no_side_effect() -> None:
    """G：import waterprint_server.dump_openapi 不装配 main（模块导入零副作用）。"""
    code = "import sys; import waterprint_server.dump_openapi; print('waterprint_server.main' in sys.modules)"
    result = subprocess.run(
        [sys.executable, "-c", code], cwd=SERVER_ROOT, check=True, capture_output=True, text=True
    )
    assert result.stdout.strip() == "False"
