"""WP2-b2 契约结构测试：D2/D3=B 三新操作、判别联合、编辑表示与错误矩阵（ADR-041）。

覆盖:  WP2-b2 设计 §1（#37 登记判别联合与限字节、#37 回执恰 BlobRef、#39 只写联合、
       #38 脱敏投影封闭）、§3（D3 编辑表示与 ETag 配对）、§2（错误/Retry-After
       矩阵）、§3（首发竞争示例 expected_base 空串格）。
期望来源: WP2-b2 设计 §1～§3 手写的独立字面集合（固定 ID 七个）；对照 build_declared
       Section 声明数据断言，不取自产品常量派生，不写 HTTP 测试冒充 L2/L3——运行
       语义（真实登记/ETag 行为/限流）归 B2/B3/B5/B7 波验收。
授权注记链: WP2-b2 D2/D3=B（用户裁决 2026-12-10）→ implementation-plan §10 细化
       五项 → ADR-041。
执行:  cd server && uv run pytest -c pyproject.toml --noconftest
       ../core/tests/server_contracts/test_wp2_b2_contract.py
"""

from __future__ import annotations

import re
from typing import Any

import pytest
from waterprint_server.services.openapi_schema import build_declared_section

HTTP_METHODS = frozenset({"get", "post", "put", "delete", "patch", "head", "options", "trace"})
REF_PREFIX = "#/components/schemas/"
UUID_V4_PATTERN = r"^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$"
HASH_HEX_PATTERN = r"^[0-9a-f]{64}$"
TIMESTAMP_PATTERN = r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d{1,6})?[+-]\d{2}:\d{2}$"
# WP2-b2 §1：判别联合根与成员（独立手写集合——不从产品常量派生）
OPTIONS_UNION_MEMBERS = ("CalculateOptions", "ExploreOptions", "SpatialOptions", "ExportOptions")
OPTIONS_UNION_KINDS = ("calculate", "explore", "spatial", "export")
SETTINGS_UNION_MEMBERS = ("SetSettingsKey", "ClearSettingsKey")
SETTINGS_UNION_ACTIONS = ("set_api_key", "clear_api_key")  # 与成员序配对
# WP2-b2 §1：#37 请求体原始字节上限（拟初值）
OPTIONS_MAX_BODY_BYTES = 65536
SETTINGS_MAX_BODY_BYTES = 32768
# WP2-b2 §3：编辑基线表示三 GET 与配对三发布
EDIT_REPRESENTATION_GETS = frozenset({"getDesignRevision", "getCaseVersion", "getLayoutRevision"})
CONDITIONAL_SAVES = frozenset({
    "publishDesignRevision", "publishCaseVersion", "publishSiteLayoutRevision",
})
# WP2-b2 §2：新增状态精确集合（全集）
FORBIDDEN_OPERATIONS = frozenset({
    "createProject", "createProcessDesign", "publishDesignRevision", "createCase",
    "publishCaseVersion", "createSiteLayout", "publishSiteLayoutRevision", "createRun",
    "cancelRun", "registerRunOptions", "getRuntimeSettings", "updateRuntimeSettings",
})
RATE_LIMITED_OPERATIONS = frozenset({"createRun", "registerRunOptions", "updateRuntimeSettings"})
SERVICE_503_WITH_WORKER = frozenset({"createRun"})  # worker_unavailable 仅 #17
# §7.3 十字段（conflict_type/expected_base 十字段的完整脱敏集）
CONFLICT_DETAIL_FIELDS = frozenset({
    "conflict_type", "resource_type", "resource_id", "expected_base", "current_base",
    "current_version_id", "current_content_hash", "updated_by", "updated_at",
    "winning_request_id",
})


def _operation(section: dict[str, Any], operation_id: str) -> dict[str, Any]:
    for item in section["paths"].values():
        for method, operation in item.items():
            if method in HTTP_METHODS and operation["operationId"] == operation_id:
                return operation
    raise AssertionError(operation_id)


def _success(operation: dict[str, Any]) -> tuple[str, dict[str, Any]]:
    """成功响应（键、对象）——新段恰一个 2xx。"""
    successes = {key: value for key, value in operation["responses"].items() if key.startswith("2")}
    assert len(successes) == 1
    return next(iter(successes.items()))


def _section() -> dict[str, Any]:
    return build_declared_section()


def _header_params(operation: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {p["name"]: p for p in operation.get("parameters", []) if p["in"] == "header"}


# ── 1：#37 判别联合与限额声明 ────────────────────────────────────────


def test_options_union_and_limits() -> None:
    """#37＝判别联合本身（oneOf 四 $ref＋discriminator kind 四值 mapping）＋限字节登记。"""
    section = _section()
    schemas = section["components"]["schemas"]
    operation = _operation(section, "registerRunOptions")
    assert operation["requestBody"]["required"] is True
    assert operation["requestBody"]["x-wp-max-body-bytes"] == OPTIONS_MAX_BODY_BYTES
    assert operation["requestBody"]["content"] == {
        "application/json": {"schema": {"$ref": REF_PREFIX + "RegisterRunOptionsRequest"}},
    }
    assert _header_params(operation)["Idempotency-Key"]["required"] is True
    union = schemas["RegisterRunOptionsRequest"]
    assert union["oneOf"] == [{"$ref": REF_PREFIX + name} for name in OPTIONS_UNION_MEMBERS]
    assert union["discriminator"] == {
        "propertyName": "kind",
        "mapping": dict(zip(OPTIONS_UNION_KINDS, (REF_PREFIX + n for n in OPTIONS_UNION_MEMBERS), strict=True)),
    }
    for name, kind in zip(OPTIONS_UNION_MEMBERS, OPTIONS_UNION_KINDS, strict=True):
        # 各分支：schema_version＋kind 必填、封闭对象、kind 恰为该分支单值
        branch = schemas[name]
        assert branch["additionalProperties"] is False
        assert "schema_version" in branch["required"] and "kind" in branch["required"]
        assert branch["properties"]["kind"]["const"] == kind


# ── 2：#37 回执＝仅 BlobRef ──────────────────────────────────────────


def test_registration_receipt_is_only_blob_ref() -> None:
    """#37 成功回执＝L0 BlobRef 恰两键（可整体赋给 #17 kind_options_ref）；无通用 blob 面。"""
    section = _section()
    schemas = section["components"]["schemas"]
    operation = _operation(section, "registerRunOptions")
    key, success = _success(operation)
    assert key == "200"  # 命令回执，非 #17 的 202
    assert success["content"] == {
        "application/json": {"schema": {"$ref": REF_PREFIX + "BlobRef"}},
    }
    assert success["headers"]["Idempotency-Replayed"]["required"] is False
    blob = schemas["BlobRef"]
    assert sorted(blob["properties"]) == ["content_digest", "schema_version"]
    assert sorted(blob["required"]) == ["content_digest", "schema_version"]
    assert blob["properties"]["content_digest"]["pattern"] == HASH_HEX_PATTERN
    # 摘要恰 64 小写 hex；无 GET-by-digest、无通用 /blobs、不以该 POST 接收其它对象
    run_create = schemas["RunCreateRequest"]
    snapshot = run_create["properties"]["input_snapshot"]["$ref"]
    assert snapshot == REF_PREFIX + "RunInputSnapshot"
    assert schemas["RunInputSnapshot"]["properties"]["kind_options_ref"] == {
        "$ref": REF_PREFIX + "BlobRef"
    }
    assert not [path for path in section["paths"] if "blob" in path.lower()]


# ── 3：#39 设置只写命令联合 ──────────────────────────────────────────


def test_settings_command_is_write_only() -> None:
    """#39＝严格 action 联合（两具名分支）；api_key writeOnly/password 封闭；clear 无 api_key。"""
    section = _section()
    schemas = section["components"]["schemas"]
    operation = _operation(section, "updateRuntimeSettings")
    assert operation["requestBody"]["required"] is True
    assert operation["requestBody"]["x-wp-max-body-bytes"] == SETTINGS_MAX_BODY_BYTES
    assert operation["requestBody"]["content"] == {
        "application/json": {"schema": {"$ref": REF_PREFIX + "SettingsWriteRequest"}},
    }
    assert _header_params(operation)["Idempotency-Key"]["required"] is True
    union = schemas["SettingsWriteRequest"]
    assert union["oneOf"] == [{"$ref": REF_PREFIX + name} for name in SETTINGS_UNION_MEMBERS]
    assert union["discriminator"] == {
        "propertyName": "action",
        "mapping": dict(zip(SETTINGS_UNION_ACTIONS, (REF_PREFIX + n for n in SETTINGS_UNION_MEMBERS), strict=True)),
    }
    set_key = schemas["SetSettingsKey"]
    assert set_key["additionalProperties"] is False
    assert set_key["required"] == ["action", "api_key"]
    api_key = set_key["properties"]["api_key"]
    assert api_key["writeOnly"] is True and api_key["format"] == "password"
    assert api_key["minLength"] == 1 and api_key["maxLength"] == 4096
    assert api_key["type"] == "string"
    clear_key = schemas["ClearSettingsKey"]
    assert clear_key["additionalProperties"] is False
    assert clear_key["required"] == ["action"]
    assert set(clear_key["properties"]) == {"action"}  # 不得携 api_key
    # 只读部署注入拒绝 set/clear（403），且成功回执不回显请求（回执模型无 api_key 属性）
    assert "403" in operation["responses"]
    _key, receipt_response = _success(operation)
    receipt = receipt_response["content"]["application/json"]["schema"]["$ref"]
    assert receipt == REF_PREFIX + "RuntimeSettingsDetail"
    assert "api_key" not in schemas["RuntimeSettingsDetail"]["properties"]


# ── 4：#38 脱敏投影封闭 ──────────────────────────────────────────────


def test_settings_read_projection_is_closed() -> None:
    """#38＝键全集封闭必填（snapshot_seq/has_api_key/source/completeness），无字段输入面。"""
    section = _section()
    schemas = section["components"]["schemas"]
    operation = _operation(section, "getRuntimeSettings")
    assert "requestBody" not in operation
    assert not [p for p in operation.get("parameters", []) if p["in"] == "query"]
    assert not _header_params(operation)
    key, success = _success(operation)
    assert key == "200"
    assert success["headers"]["Cache-Control"]["required"] is True
    detail = schemas["RuntimeSettingsDetail"]
    assert detail["additionalProperties"] is False
    assert sorted(detail["required"]) == ["completeness", "has_api_key", "snapshot_seq", "source"]
    assert detail["properties"]["snapshot_seq"]["minimum"] == 0
    assert detail["properties"]["has_api_key"] == {"title": "Has Api Key", "type": "boolean"}
    assert detail["properties"]["source"]["enum"] == [
        "none", "os_keyring", "deployment_secret", "private_file",
    ]
    assert detail["properties"]["completeness"]["enum"] == ["missing", "configured"]
    # #39 与 #38 同一脱敏状态模型（写回执不另立读模型）
    _k, update_success = _success(_operation(section, "updateRuntimeSettings"))
    assert update_success["content"] == success["content"]


# ── 5：D3 编辑表示与 ETag 配对 ───────────────────────────────────────


def test_edit_representation_and_etag_pairing() -> None:
    """三详情 GET 同 URI 增 text/plain 编辑变体＋条件 ETag/Vary；JSON 默认变体不发 ETag。"""
    section = _section()
    for operation_id in EDIT_REPRESENTATION_GETS:
        operation = _operation(section, operation_id)
        _key, success = _success(operation)
        assert set(success["content"]) == {"application/json", "text/plain"}
        edit = success["content"]["text/plain"]
        assert edit["schema"] == {"type": "string"}
        assert set(edit) == {"schema"}  # 媒体对象 struct-clean（媒体级 description 越出项已回撤）
        headers = success["headers"]
        assert "text/plain" in headers["ETag"]["description"]  # 「仅 text/plain 变体必有」语义文本在头声明层
        assert headers["ETag"]["required"] is False  # 仅 text/plain 变体必有
        assert headers["Vary"]["required"] is True
        assert "If-Match" not in _header_params(operation)
        assert "Idempotency-Key" not in _header_params(operation)
    # 配对发布仍 200＋必有 ETag（required=True）、If-Match 可选、幂等键必填；成功体无 text/plain
    for operation_id in CONDITIONAL_SAVES:
        operation = _operation(section, operation_id)
        _key, success = _success(operation)
        assert success["headers"]["ETag"]["required"] is True
        assert success["headers"]["Idempotency-Replayed"]["required"] is False
        assert _header_params(operation)["If-Match"]["required"] is False
        assert set(success["content"]) == {"application/json"}
    # ETag 头声明恰六操作（三发布＋三 GET）；text/plain 恰三 GET；读面其余不声明
    etag_ops = {
        oid for oid in {
            o["operationId"] for item in section["paths"].values()
            for m, o in item.items() if m in HTTP_METHODS
        }
        if "ETag" in _success(_operation(section, oid))[1].get("headers", {})
    }
    assert etag_ops == EDIT_REPRESENTATION_GETS | CONDITIONAL_SAVES
    ifmatch_ops = {
        oid for oid in etag_ops if "If-Match" in _header_params(_operation(section, oid))
    }
    assert ifmatch_ops == CONDITIONAL_SAVES


# ── 6：错误与 Retry-After 矩阵 ───────────────────────────────────────


@pytest.mark.parametrize(
    "operation_id",
    ["registerRunOptions", "getRuntimeSettings", "updateRuntimeSettings"],
)
def test_errors_and_retry_after_matrix(operation_id: str) -> None:
    """三新操作逐错误集合（§1 全集）＋Retry-After 头（429 必带/503 可选）＋信封精确引用。"""
    section = _section()
    operation = _operation(section, operation_id)
    responses = operation["responses"]
    expected = {
        "registerRunOptions": {"200", "400", "401", "403", "404", "409", "422", "429", "500", "503"},
        "getRuntimeSettings": {"200", "401", "403", "500", "503"},
        "updateRuntimeSettings": {"200", "400", "401", "403", "409", "422", "429", "500", "503"},
    }[operation_id]
    assert set(responses) == expected
    for key in expected - {"200"}:  # 每个 4xx/5xx 媒体 schema 精确 $ref ErrorEnvelope
        error = responses[key]
        assert error["content"] == {
            "application/json": {"schema": {"$ref": REF_PREFIX + "ErrorEnvelope"}},
        }
    codes_403 = responses["403"]["description"]
    assert "permission_denied" in codes_403 and "cloud_blocked" not in codes_403
    if "429" in responses:
        retry_after = responses["429"]["headers"]["Retry-After"]
        assert retry_after["required"] is True
        assert retry_after["schema"] == {"type": "integer", "minimum": 1}
        assert responses["429"]["description"].endswith("：rate_limited")
    codes_503 = responses["503"]["description"]
    assert "storage_unavailable" in codes_503 and "service_reconciling" in codes_503
    assert ("worker_unavailable" in codes_503) == (operation_id in SERVICE_503_WITH_WORKER)
    assert responses["503"]["headers"]["Retry-After"]["required"] is False
    # 全 v2 面矩阵核对：403/429 恰在精确集合、503 全集、422 豁免恰 #36/#38、502 仅 #32
    methods = HTTP_METHODS
    operations = {
        o["operationId"]: o
        for item in section["paths"].values()
        for m, o in item.items() if m in methods
    }
    errors = {
        oid: {int(k) for k in o["responses"] if not k.startswith("2")}
        for oid, o in operations.items()
    }
    assert {oid for oid, e in errors.items() if 403 in e} == FORBIDDEN_OPERATIONS
    assert {oid for oid, e in errors.items() if 429 in e} == RATE_LIMITED_OPERATIONS
    assert {oid for oid, e in errors.items() if 503 in e} == (
        FORBIDDEN_OPERATIONS
        | {
            "listProjects", "getProject", "listProcessDesigns", "getDesignRevision",
            "getDesignRevisionContent", "listCases", "getCaseVersion",
            "getCaseVersionContent", "getLayoutRevision", "listRuns", "getRun",
            "getRunResult", "getEventStream", "pullEventLog",
        }
    )
    assert {oid for oid, e in errors.items() if 422 not in e} == {"getApiMeta", "getRuntimeSettings"}
    assert {oid for oid, e in errors.items() if 502 in e} == {"streamAiTurn"}
    for _oid, e in errors.items():
        assert 401 in e and 500 in e and any(400 <= status < 500 for status in e)


# ── 7：首发竞争示例（expected_base 空串格）───────────────────────────


@pytest.mark.parametrize("operation_id", sorted(CONDITIONAL_SAVES))
def test_first_publish_race_example(operation_id: str) -> None:
    """三发布 409 携 examples.firstPublishRace：完整脱敏十字段、expected_base 恰零长串。"""
    section = _section()
    operation = _operation(section, operation_id)
    conflict = operation["responses"]["409"]
    example = conflict["content"]["application/json"]["examples"]["firstPublishRace"]["value"]
    assert conflict["content"]["application/json"]["schema"] == {
        "$ref": REF_PREFIX + "ErrorEnvelope"
    }
    assert example["code"] == "save_base_conflict"
    assert example["retryable"] is False
    assert example["message"]
    assert example["request_id"]
    details = example["details"]
    assert set(details) == CONFLICT_DETAIL_FIELDS  # 十字段全集——不缺字段
    assert details["expected_base"] == ""  # 零长诊断串：不缺字段、非 null、非含引号头
    assert isinstance(details["expected_base"], str)
    assert details["conflict_type"] == "version_head_advanced"
    assert details["resource_type"] in {"ProcessDesign", "Case", "SiteLayout"}
    assert re.fullmatch(UUID_V4_PATTERN, details["resource_id"])
    assert details["current_base"].startswith('"') and details["current_base"].endswith('"')
    assert len(details["current_base"]) >= 3  # 完整带双引号的有效强标签
    assert re.fullmatch(UUID_V4_PATTERN, details["current_version_id"])
    assert re.fullmatch(HASH_HEX_PATTERN, details["current_content_hash"])
    assert details["updated_by"]
    assert re.fullmatch(TIMESTAMP_PATTERN, details["updated_at"])
    assert re.fullmatch(UUID_V4_PATTERN, details["winning_request_id"])
    # 示例仅三发布 409 携带（其余 409 不用示例抵扣错误模型）
    methods = HTTP_METHODS
    for item in section["paths"].values():
        for m, o in item.items():
            if m not in methods or "409" not in o.get("responses", {}):
                continue
            content = o["responses"]["409"]["content"]["application/json"]
            has_example = "examples" in content
            assert has_example == (o["operationId"] in CONDITIONAL_SAVES)
