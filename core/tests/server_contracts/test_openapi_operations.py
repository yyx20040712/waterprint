"""WP1 server_contracts 操作对象测试：请求/响应模型、参数形态、错误信封与错误状态码（S4b，C-14）。

覆盖:  api-contract §3（K2/K4 复刻点——查询 default、参数 title、2xx 描述）、§4.2
       （请求/响应 Schema 列、路径参数、查询参数）、§5；AC-5；方案 §3.2/§3.3、§6.1 第 4 步；
       C-14 Q6/Q7/Q10/Q13。组件闭包另见 test_openapi_schema.py；响应形态另见
       test_openapi_responses.py。
期望来源: api-contract §4.2 与方案 §3.2/§3.3 手写的请求/响应模型名、错误状态码与查询
       参数字面量；错误码→状态映射取 L0 error_catalog（单源）。期望不取自产品代码。
授权注记链: U-2 2026-11-23 → api-contract AC-4/AC-5 → 主控裁定 C-14。
执行:  cd server && uv run pytest -c pyproject.toml --noconftest ../core/tests/server_contracts
       （同步用例、不用 conftest fixture；本件不建 app）。
"""

from __future__ import annotations

import re
from typing import Any

import pytest
from waterprint_server.services.openapi_schema import build_declared_section

from waterprint.contracts.error_catalog import ERROR_HTTP_STATUS, ErrorCode

HTTP_METHODS = frozenset({"get", "post", "put", "delete", "patch", "head", "options", "trace"})
REF_PREFIX = "#/components/schemas/"
UUID_V4_PATTERN = r"^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$"
STREAM_OPERATIONS = frozenset({"getEventStream", "streamAiTurn"})
BINARY_OPERATIONS = frozenset({"downloadArtifactContent", "downloadArtifactAuditView"})

# api-contract §4.2「请求/响应 Schema」列：operationId → 请求模型名（GET 与无体 POST 无）
REQUEST_MODELS = {
    "createProject": "ProjectCreateRequest",
    "createProcessDesign": "ProcessDesignCreateRequest",
    "publishDesignRevision": "DesignRevisionCreateRequest",
    "createCase": "CaseCreateRequest",
    "publishCaseVersion": "CaseVersionCreateRequest",
    "createSiteLayout": "SiteLayoutCreateRequest",
    "publishSiteLayoutRevision": "SiteLayoutRevisionCreateRequest",
    "createRun": "RunCreateRequest",
    "createAiSession": "AiSessionCreateRequest",
    "createAiTurn": "AiTurnCreateRequest",
    "decideApproval": "ApprovalDecisionRequest",
    "registerRunOptions": "RegisterRunOptionsRequest",  # WP2-b2：判别联合本身
    "updateRuntimeSettings": "SettingsWriteRequest",  # WP2-b2：严格 action 联合
}
# operationId → 成功响应模型名（SSE 与 binary 四条不在表内）
RESPONSE_MODELS = {
    "createProject": "ProjectDetail", "listProjects": "ProjectSummaryPage",
    "getProject": "ProjectDetail", "createProcessDesign": "ProcessDesignDetail",
    "listProcessDesigns": "ProcessDesignSummaryPage",
    "publishDesignRevision": "DesignRevisionDetail",
    "getDesignRevision": "DesignRevisionDetail",
    "getDesignRevisionContent": "DesignRevisionContent",
    "createCase": "CaseDetail", "listCases": "CaseSummaryPage",
    "publishCaseVersion": "CaseVersionDetail", "getCaseVersion": "CaseVersionDetail",
    "getCaseVersionContent": "CaseVersionContent",
    "createSiteLayout": "SiteLayoutDetail",
    "publishSiteLayoutRevision": "SiteLayoutRevisionDetail",
    "getLayoutRevision": "SiteLayoutRevisionDetail",
    "createRun": "RunDetail", "listRuns": "RunSummaryPage", "getRun": "RunDetail",
    "cancelRun": "RunDetail", "getRunResult": "ResultDetail",
    "listRunCandidates": "CandidateEvaluationPage",
    "listArtifacts": "ArtifactSummaryPage", "getArtifact": "ArtifactDetail",
    "pullEventLog": "EventEnvelopePage",
    "createAiSession": "AiSessionDetail", "listAiSessions": "AiSessionSummaryPage",
    "getAiSession": "AiSessionDetail", "createAiTurn": "AiTurnDetail",
    "getApprovalRequest": "ApprovalRequestDetail", "decideApproval": "ApprovalResult",
    "listAiRunLinks": "AiRunLinkPage", "getApiMeta": "ApiMeta",
    "registerRunOptions": "BlobRef",  # WP2-b2：命令回执
    "getRuntimeSettings": "RuntimeSettingsDetail",  # WP2-b2
    "updateRuntimeSettings": "RuntimeSettingsDetail",  # WP2-b2：同一脱敏状态
}
# 方案 §3.2「错误状态码」列＋WP2-b2 §2（ADR-041）：operationId → 状态码集
# （附加状态 403/429/503 按精确集合逐操作并入；#22～#26、#29～#35、#36 等待
#   readiness 不新增状态；502 仍仅 #32）
_READ_BY_ID = {401, 404, 422, 500}
_READ_LIST = {401, 422, 500}
_CREATE_NESTED = {400, 401, 404, 409, 422, 500}
_CONFLICT = {401, 404, 409, 422, 500}
ERROR_STATUSES: dict[str, set[int]] = {
    "createProject": {400, 401, 403, 409, 422, 500, 503},
    "listProjects": _READ_LIST | {503},
    "getProject": _READ_BY_ID | {503},
    "createProcessDesign": _CREATE_NESTED | {403, 503},
    "listProcessDesigns": _READ_BY_ID | {503},
    "publishDesignRevision": _CREATE_NESTED | {403, 503},
    "getDesignRevision": _READ_BY_ID | {503},
    "getDesignRevisionContent": _READ_BY_ID | {503},
    "createCase": _CREATE_NESTED | {403, 503},
    "listCases": _READ_BY_ID | {503},
    "publishCaseVersion": _CREATE_NESTED | {403, 503},
    "getCaseVersion": _READ_BY_ID | {503},
    "getCaseVersionContent": _READ_BY_ID | {503},
    "createSiteLayout": _CREATE_NESTED | {403, 503},
    "publishSiteLayoutRevision": _CREATE_NESTED | {403, 503},
    "getLayoutRevision": _READ_BY_ID | {503},
    "createRun": _CREATE_NESTED | {403, 429, 503},
    "listRuns": _READ_LIST | {503},
    "getRun": _READ_BY_ID | {503},
    "cancelRun": _CONFLICT | {403, 503},
    "getRunResult": _READ_BY_ID | {503},
    "listRunCandidates": _READ_BY_ID,
    "listArtifacts": _READ_LIST,
    "getArtifact": _READ_BY_ID,
    "downloadArtifactContent": _CONFLICT,
    "downloadArtifactAuditView": _READ_BY_ID,
    "getEventStream": _CONFLICT | {503},
    "pullEventLog": _CONFLICT | {503},
    "createAiSession": _CREATE_NESTED,
    "listAiSessions": _READ_LIST,
    "getAiSession": _READ_BY_ID,
    "createAiTurn": _CREATE_NESTED,
    "streamAiTurn": {401, 404, 422, 500, 502},
    "getApprovalRequest": _READ_BY_ID,
    "decideApproval": _CREATE_NESTED,
    "listAiRunLinks": _READ_LIST,
    "getApiMeta": {401, 500},
    "registerRunOptions": {400, 401, 403, 404, 409, 422, 429, 500, 503},
    "getRuntimeSettings": {401, 403, 500, 503},
    "updateRuntimeSettings": {400, 401, 403, 409, 422, 429, 500, 503},
}
# WP2-b2 §2 精确集合（附加状态只在这些操作声明——全集，不是示例）
FORBIDDEN_OPERATIONS = frozenset({
    "createProject", "createProcessDesign", "publishDesignRevision", "createCase",
    "publishCaseVersion", "createSiteLayout", "publishSiteLayoutRevision", "createRun",
    "cancelRun", "registerRunOptions", "getRuntimeSettings", "updateRuntimeSettings",
})
RATE_LIMITED_OPERATIONS = frozenset({"createRun", "registerRunOptions", "updateRuntimeSettings"})
SERVICE_503_OPERATIONS = frozenset({
    "createProject", "listProjects", "getProject", "createProcessDesign",
    "listProcessDesigns", "publishDesignRevision", "getDesignRevision",
    "getDesignRevisionContent", "createCase", "listCases", "publishCaseVersion",
    "getCaseVersion", "getCaseVersionContent", "createSiteLayout",
    "publishSiteLayoutRevision", "getLayoutRevision", "createRun", "listRuns",
    "getRun", "cancelRun", "getRunResult", "getEventStream", "pullEventLog",
    "registerRunOptions", "getRuntimeSettings", "updateRuntimeSettings",
})
# 方案 §3.3：查询参数（name → 是否必填，schema——含 K2 的 default 与 K4 的 title）
LIMIT = (False, {"type": "integer", "minimum": 1, "maximum": 1000, "default": 100, "title": "Limit"})
CURSOR = (False, {"type": "string", "minLength": 1, "title": "Cursor"})
AFTER_SEQ = (False, {"type": "integer", "minimum": 0, "title": "After Seq"})
PROJECT_ID_REQUIRED = (True, {"type": "string", "pattern": UUID_V4_PATTERN, "title": "Project Id"})
PROJECT_ID_OPTIONAL = (False, {"type": "string", "pattern": UUID_V4_PATTERN, "title": "Project Id"})
RUN_KIND = (False, {
    "type": "string", "title": "Kind",
    "enum": ["calculate", "explore", "spatial", "export"],
})
PAGE = {"cursor": CURSOR, "limit": LIMIT}
QUERY_PARAMETERS: dict[str, dict[str, tuple[bool, dict[str, Any]]]] = {
    "listProjects": PAGE,
    "listProcessDesigns": PAGE,
    "listCases": PAGE,
    "listRunCandidates": PAGE,
    "listRuns": {**PAGE, "kind": RUN_KIND, "project_id": PROJECT_ID_REQUIRED},
    "listArtifacts": {**PAGE, "project_id": PROJECT_ID_REQUIRED},
    "getEventStream": {"after_seq": AFTER_SEQ},
    "pullEventLog": {"after_seq": AFTER_SEQ, "limit": LIMIT},
    "listAiSessions": {**PAGE, "project_id": PROJECT_ID_OPTIONAL},
    "listAiRunLinks": {
        **PAGE, "turn_id": (True, {"type": "string", "pattern": UUID_V4_PATTERN, "title": "Turn Id"}),
    },
}
# C-14 Q13：条件保存三操作（路径参数名，路径）
CONDITIONAL_SAVE_PATHS = {
    "publishDesignRevision": ("design_id", "/api/v2/process-designs/{design_id}/revisions"),
    "publishCaseVersion": ("case_id", "/api/v2/cases/{case_id}/versions"),
    "publishSiteLayoutRevision": ("layout_id", "/api/v2/site-layouts/{layout_id}/revisions"),
}
ID_PATH_PARAMETER = {"type": "string", "pattern": UUID_V4_PATTERN, "title": "Design Id"}
OPERATION_KEYS = {
    "operationId", "summary", "tags", "parameters", "requestBody", "responses", "security",
}


def _operations() -> dict[str, tuple[str, str, dict[str, Any]]]:
    """operationId → (方法, 路径, operation 对象)。"""
    operations: dict[str, tuple[str, str, dict[str, Any]]] = {}
    for path, item in build_declared_section()["paths"].items():
        for method, operation in item.items():
            if method in HTTP_METHODS:
                operations[operation["operationId"]] = (method.upper(), path, operation)
    return operations


def _success(operation: dict[str, Any]) -> tuple[str, dict[str, Any]]:
    """成功响应（键、对象）——新段恰一个 2xx。"""
    successes = {key: value for key, value in operation["responses"].items() if key.startswith("2")}
    assert len(successes) == 1
    return next(iter(successes.items()))


# ── N：请求/响应模型、成功码、错误信封与错误状态码 ──────────────────


def test_n_request_and_success_models_follow_the_contract_table() -> None:
    operations = _operations()
    assert len(REQUEST_MODELS) == 13  # WP2-b2 11→13
    assert len(RESPONSE_MODELS) == 36  # WP2-b2 33→36
    MAX_BODY_BYTES = {"registerRunOptions": 65536, "updateRuntimeSettings": 32768}
    for operation_id, model in REQUEST_MODELS.items():
        operation = operations[operation_id][2]
        expected_request_body = {
            "content": {"application/json": {"schema": {"$ref": REF_PREFIX + model}}},
            "required": True,
        }
        if operation_id in MAX_BODY_BYTES:  # WP2-b2 §1：原始字节上限登记
            expected_request_body["x-wp-max-body-bytes"] = MAX_BODY_BYTES[operation_id]
        assert operation["requestBody"] == expected_request_body
    EDIT_MEDIA_GETS = frozenset({"getDesignRevision", "getCaseVersion", "getLayoutRevision"})
    for operation_id, model in RESPONSE_MODELS.items():
        key, response = _success(operations[operation_id][2])
        assert key == ("202" if operation_id == "createRun" else "200")  # Q5：仅 #17 为 202
        assert response["description"] == "Successful Response"
        expected_content = {  # 响应头另由 test_api_contract E 组冻结
            "application/json": {"schema": {"$ref": REF_PREFIX + model}},
        }
        if operation_id in EDIT_MEDIA_GETS:  # WP2-b2 D3：编辑基线表示（同 URI text/plain）
            assert set(response["content"]) == {"application/json", "text/plain"}
            extra = response["content"]["text/plain"]
            assert extra["schema"] == {"type": "string"}
            assert set(extra) == {"schema"}  # 媒体对象 struct-clean（媒体级 description 越出项已回撤；语义由 headers.ETag.description 承担）
            continue
        assert response["content"] == expected_content
    unlisted = set(operations) - set(RESPONSE_MODELS)
    assert unlisted == STREAM_OPERATIONS | BINARY_OPERATIONS
    assert not [oid for oid in unlisted if "requestBody" in operations[oid][2]]
    assert "requestBody" not in operations["cancelRun"][2]


@pytest.mark.parametrize("operation_id", sorted(ERROR_STATUSES))
def test_n_error_statuses_per_operation(operation_id: str) -> None:
    """N：每操作错误状态码集等于字面；错误体一律 $ref ErrorEnvelope（Q10——422 亦然）。

    WP2-b2 §2（ADR-041）：403/429/503 按精确集合逐操作并入；429 必带
    Retry-After、503 可选（描述逐操作登记允许码——不列 worker/cloud 越集码）。
    """
    responses = _operations()[operation_id][2]["responses"]
    errors = {int(key) for key in responses if not key.startswith("2")}
    assert errors == ERROR_STATUSES[operation_id]
    assert any(400 <= status < 500 for status in errors)  # 每操作至少一个 4xx
    assert 401 in errors and 500 in errors
    for key in errors:
        media = responses[str(key)]["content"]["application/json"]
        if key == 409 and operation_id in CONDITIONAL_SAVE_PATHS:  # errors 为 int 集
            # WP2-b2 §3：三发布 409 在原 $ref 旁挂 firstPublishRace 示例（不替换 schema）
            assert media["schema"] == {"$ref": REF_PREFIX + "ErrorEnvelope"}
            assert set(media) == {"schema", "examples"}
            assert set(media["examples"]) == {"firstPublishRace"}
        else:
            assert responses[str(key)]["content"] == {
                "application/json": {"schema": {"$ref": REF_PREFIX + "ErrorEnvelope"}},
            }
    assert ("422" in responses) == (
        operation_id not in {"getApiMeta", "getRuntimeSettings"}
    )  # #36 无输入面；#38 无字段输入不造 422（WP2-b2 §1）
    assert ("502" in responses) == (operation_id == "streamAiTurn")  # Q7：仅 #32
    assert (403 in errors) == (operation_id in FORBIDDEN_OPERATIONS)  # WP2-b2 §2
    assert (429 in errors) == (operation_id in RATE_LIMITED_OPERATIONS)
    assert (503 in errors) == (operation_id in SERVICE_503_OPERATIONS)
    if 429 in errors:  # 必带 Retry-After（十进制整秒，≥1）
        retry_after = responses["429"]["headers"]["Retry-After"]
        assert retry_after["required"] is True
        assert retry_after["schema"] == {"type": "integer", "minimum": 1}
        assert responses["429"]["description"].endswith("：rate_limited")
    if 503 in errors:  # 可选 Retry-After；允许码逐操作登记（worker 仅 #17）
        retry_after = responses["503"]["headers"]["Retry-After"]
        assert retry_after["required"] is False
        codes_503 = responses["503"]["description"]
        assert "storage_unavailable" in codes_503 and "service_reconciling" in codes_503
        assert ("worker_unavailable" in codes_503) == (operation_id == "createRun")
    if 403 in errors:  # 不列 cloud_blocked（WP7 外发不宣称）
        codes_403 = responses["403"]["description"]
        assert "permission_denied" in codes_403
        assert "cloud_blocked" not in codes_403


def test_n_error_codes_and_descriptions_come_from_the_l0_catalog() -> None:
    schemas = build_declared_section()["components"]["schemas"]
    assert len(ErrorCode) == 65
    assert schemas["ErrorCode"]["enum"] == [code.value for code in ErrorCode]
    assert schemas["ErrorEnvelope"]["required"] == [
        "code", "message", "details", "request_id", "retryable",
    ]
    assert schemas["ErrorEnvelope"]["properties"]["code"] == {"$ref": REF_PREFIX + "ErrorCode"}
    responses = _operations()["publishDesignRevision"][2]["responses"]
    assert responses["401"]["description"].endswith("：authentication_required")
    expected_409 = "、".join(
        code.value for code, status in ERROR_HTTP_STATUS.items() if status.value == 409
    )
    assert responses["409"]["description"].endswith("：" + expected_409)
    stream = _operations()["streamAiTurn"][2]["responses"]["502"]["description"]
    assert stream.endswith("：provider_upstream_error")


# ── 参数与操作对象形态（K2／K4 复刻点）───────────────────────────────


@pytest.mark.parametrize("operation_id", sorted(QUERY_PARAMETERS))
def test_query_parameters_match_the_contract(operation_id: str) -> None:
    """查询参数逐操作等于字面：名字、必填性、schema（K2 default 与 K4 title 原样写出）。"""
    parameters = _operations()[operation_id][2]["parameters"]
    observed = {
        parameter["name"]: (parameter["required"], parameter["schema"])
        for parameter in parameters
        if parameter["in"] == "query"
    }
    assert observed == QUERY_PARAMETERS[operation_id]
    assert [p["name"] for p in parameters if p["in"] == "query"] == sorted(
        QUERY_PARAMETERS[operation_id]
    )


def test_operations_without_query_parameters_declare_none() -> None:
    for operation_id, (_method, _path, operation) in _operations().items():
        if operation_id not in QUERY_PARAMETERS:
            assert not [p for p in operation.get("parameters", []) if p["in"] == "query"]


def test_operation_objects_replicate_the_fastapi_shape() -> None:
    """参数序 path→query→header（同组按名）、可选参数显式 required: false、2xx 描述、单 tag。"""
    operations = _operations()
    method, path, publish = operations["publishDesignRevision"]
    assert (method, path) == ("POST", CONDITIONAL_SAVE_PATHS["publishDesignRevision"][1])
    assert [(p["in"], p["name"]) for p in publish["parameters"]] == [
        ("path", "design_id"), ("header", "Idempotency-Key"), ("header", "If-Match"),
    ]
    assert publish["parameters"][0]["required"] is True
    assert publish["parameters"][0]["schema"] == ID_PATH_PARAMETER
    assert _success(publish)[1]["description"] == "Successful Response"
    assert set(publish) == OPERATION_KEYS
    list_runs = operations["listRuns"][2]["parameters"]
    assert [(p["in"], p["name"]) for p in list_runs] == [
        ("query", "cursor"), ("query", "kind"), ("query", "limit"), ("query", "project_id"),
    ]
    assert list_runs[0]["required"] is False
    events = operations["getEventStream"][2]["parameters"]
    assert [p["schema"]["title"] for p in events] == ["Project Id", "After Seq", "Last-Event-Id"]
    for _method, _path, operation in operations.values():
        assert len(operation["tags"]) == 1
        assert operation["tags"][0].startswith("v2-")


def test_path_parameters_come_from_path_templates() -> None:
    section = build_declared_section()
    for operation_id, (_name, path) in CONDITIONAL_SAVE_PATHS.items():
        assert section["paths"][path]["post"]["operationId"] == operation_id
    for path, item in section["paths"].items():
        for method, operation in item.items():
            if method not in HTTP_METHODS:
                continue
            parameters = operation.get("parameters", [])
            declared = [p["name"] for p in parameters if p["in"] == "path"]
            assert declared == sorted(re.findall(r"\{([A-Za-z_][A-Za-z0-9_]*)\}", path))
            for parameter in parameters:
                if parameter["in"] == "path":
                    assert parameter["required"] is True
                    assert parameter["schema"]["pattern"] == UUID_V4_PATTERN
