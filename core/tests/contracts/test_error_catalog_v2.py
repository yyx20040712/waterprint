"""WP1 错误目录契约测试：34+4 错误码族、HTTP 映射、信封与条件保存 details。

覆盖:  events-errors-idempotency §5.1（ErrorEnvelope 五字段）、§5.2（状态码
       映射）、§5.2.1（34 枚契约/哈希/注册族）、§5.2 表后注（Run 四码）、
       §7.3（409 details 十字段）；draft_save_conflict_pending 不得进入
       服务端 code 枚举（ER-T01 口径）；期望表独立手写，不由产品枚举自证。
"""

from __future__ import annotations

import re

import pytest

from waterprint.contracts.error_catalog import (
    ASYNC_RUN_CODES,
    ERROR_HTTP_STATUS,
    ErrorCode,
    ErrorEnvelope,
    SaveBaseConflictDetails,
)

# 独立期望（events §5.2 通用映射＋§5.2.1 34 族＋表后注 Run 四码；
# 异步专用码以 None 表示不映射 HTTP——ER/ID-T01 系列断言依据）
EXPECTED_HTTP: dict[str, int | None] = {
    # §5.2 通用
    "malformed_request": 400,
    "authentication_required": 401,
    "permission_denied": 403,
    "cloud_blocked": 403,
    "resource_not_found": 404,
    "run_not_found": 404,
    "artifact_not_found": 404,
    "approval_not_found": 404,
    "save_base_conflict": 409,
    "idempotency_conflict": 409,
    "run_state_conflict": 409,
    "run_lease_conflict": 409,
    "approval_context_stale": 409,
    "approval_expired": 409,
    "formal_gate_rejected": 409,
    "event_cursor_expired": 409,
    "validation_failed": 422,
    "save_base_required": 422,
    "source_self_reference": 422,
    "source_cycle": 422,
    "source_role_invalid": 422,
    "event_cursor_invalid": 422,
    "idempotency_key_invalid": 422,
    "rate_limited": 429,
    "internal_error": 500,
    "run_execution_error": 500,
    "transaction_failed": 500,
    "provider_upstream_error": 502,
    "storage_unavailable": 503,
    "worker_unavailable": 503,
    "service_reconciling": 503,
    # §5.2.1 契约/哈希/注册族（34 枚，去与上行重复）
    "canonical_non_finite_number": 422,
    "canonical_lone_surrogate": 422,
    "canonical_integer_out_of_range": 422,
    "canonical_non_string_key": 422,
    "canonical_duplicate_key": 422,
    "canonical_unsupported_type": 422,
    "canonical_unprocessed_float": 422,
    "canonical_invalid_domain": 422,
    "canonical_resource_limit": 422,
    "run_fingerprint_mismatch": 500,
    "source_implicit_latest": 422,
    "source_duplicate_role": 422,
    "source_result_run_mismatch": 409,
    "source_fingerprint_mismatch": 409,
    "source_content_digest_mismatch": 409,
    "source_layout_mismatch": 409,
    "source_condition_mismatch": 409,
    "source_project_mismatch": 409,
    "source_options_mismatch": 409,
    "stale_context_unavailable": 422,
    "stale_context_mismatch": 409,
    "engineering_quantity_noncanonical_integer": 422,
    "engineering_policy_missing": 422,
    "engineering_policy_mismatch": 422,
    "engineering_registry_precision_exceeded": 422,
    "engineering_value_out_of_range": 422,
    "engineering_result_contract_violation": 500,
    "unknown_unit_type": 404,
    "unknown_registry_version": 404,
    "duplicate_instance_id": 400,
    "instance_type_mismatch": 400,
    # Run 四码（表后注）：前两枚 409 同步，后两枚异步持久码
    "run_lease_lost": None,
    "run_interrupted_by_restart": None,
}
_SNAKE = re.compile(r"^[a-z][a-z0-9_]*$")


def test_error_code_set_matches_independent_expectation() -> None:
    product = {code.value for code in ErrorCode}
    assert product == set(EXPECTED_HTTP)
    assert len(product) == len(EXPECTED_HTTP)


def test_http_mapping_matches_independent_expectation() -> None:
    for code, expected in EXPECTED_HTTP.items():
        if expected is None:
            assert code not in ERROR_HTTP_STATUS, code
            assert code in ASYNC_RUN_CODES, code
        else:
            assert ERROR_HTTP_STATUS[ErrorCode(code)].value == expected, code
    assert frozenset(
        ErrorCode(code) for code in ("run_lease_lost", "run_interrupted_by_restart")
    ) == ASYNC_RUN_CODES


def test_34_family_and_4_run_codes_present() -> None:
    family_34 = [
        "canonical_non_finite_number", "canonical_lone_surrogate",
        "canonical_integer_out_of_range", "canonical_non_string_key",
        "canonical_duplicate_key", "canonical_unsupported_type",
        "canonical_unprocessed_float", "canonical_invalid_domain",
        "canonical_resource_limit", "run_fingerprint_mismatch",
        "source_implicit_latest", "source_duplicate_role", "source_role_invalid",
        "source_self_reference", "source_cycle", "source_result_run_mismatch",
        "source_fingerprint_mismatch", "source_content_digest_mismatch",
        "source_layout_mismatch", "source_condition_mismatch",
        "source_project_mismatch", "source_options_mismatch",
        "stale_context_unavailable", "stale_context_mismatch",
        "engineering_quantity_noncanonical_integer", "engineering_policy_missing",
        "engineering_policy_mismatch", "engineering_registry_precision_exceeded",
        "engineering_value_out_of_range", "engineering_result_contract_violation",
        "unknown_unit_type", "unknown_registry_version",
        "duplicate_instance_id", "instance_type_mismatch",
    ]
    assert len(family_34) == 34
    for code in family_34:
        assert ErrorCode(code) in ErrorCode
    for code in ("run_state_conflict", "run_lease_conflict",
                 "run_lease_lost", "run_interrupted_by_restart"):
        assert ErrorCode(code) in ErrorCode


def test_all_codes_snake_case_and_no_client_state_code() -> None:
    for code in ErrorCode:
        assert _SNAKE.match(code.value), code
    assert "draft_save_conflict_pending" not in {c.value for c in ErrorCode}


def test_envelope_five_fields_required_and_forbids_extra() -> None:
    envelope = ErrorEnvelope(
        code=ErrorCode.SAVE_BASE_CONFLICT,
        message="版本头已前进",
        details={"conflict_type": "version_head_advanced"},
        request_id="req-1",
        retryable=False,
    )
    assert set(envelope.model_dump(mode="json")) == {
        "code", "message", "details", "request_id", "retryable",
    }
    with pytest.raises(Exception):  # 缺必填字段（可空不等于可省略）
        ErrorEnvelope(code=ErrorCode.INTERNAL_ERROR, message="x", request_id="r")
    with pytest.raises(Exception):  # extra=forbid
        ErrorEnvelope(
            code=ErrorCode.INTERNAL_ERROR, message="x", details={},
            request_id="r", retryable=True, extra=1,
        )
    with pytest.raises(Exception):  # 未登记码拒绝
        ErrorEnvelope.model_validate({
            "code": "not_a_code", "message": "x", "details": {},
            "request_id": "r", "retryable": True,
        })


def test_save_base_conflict_details_ten_fields() -> None:
    details = SaveBaseConflictDetails(
        conflict_type="version_head_advanced",
        resource_type="ProcessDesign",
        resource_id="pd-1",
        expected_base="etag-a",
        current_base="etag-b",
        current_version_id="v2",
        current_content_hash="ab" * 32,
        updated_by="actor-1",
        updated_at="2026-11-23T08:00:00.000000Z",
        winning_request_id="req-9",
    )
    assert set(details.model_dump(mode="json")) == {
        "conflict_type", "resource_type", "resource_id", "expected_base",
        "current_base", "current_version_id", "current_content_hash",
        "updated_by", "updated_at", "winning_request_id",
    }
    with pytest.raises(Exception):  # conflict_type 字面量外拒绝
        SaveBaseConflictDetails.model_validate(
            {**details.model_dump(mode="json"), "conflict_type": "other"}
        )
    with pytest.raises(Exception):  # 聚合字面量外拒绝
        SaveBaseConflictDetails.model_validate(
            {**details.model_dump(mode="json"), "resource_type": "Draft"}
        )
    with pytest.raises(Exception):  # 缺字段拒绝
        SaveBaseConflictDetails.model_validate(
            {k: v for k, v in details.model_dump(mode="json").items()
             if k != "winning_request_id"}
        )
