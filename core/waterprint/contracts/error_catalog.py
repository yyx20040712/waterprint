"""ErrorEnvelope、snake_case 错误码、HTTP 映射及条件保存 details（WP1 S1；S4a 增一码）。

输入:  events-errors-idempotency §5～§7（§5.2 通用映射＋§5.2.1 三十五枚
       契约/哈希/注册族＋表后注 Run 四码＋§7.3 条件保存 details 十字段）
输出:  ErrorCode 静态枚举（65 枚）；ERROR_HTTP_STATUS 同步映射表；
       ASYNC_RUN_CODES 异步持久码集；ErrorEnvelope 五字段信封；
       SaveBaseConflictDetails 409 details 模型
"""

# ══════════════════════════════════════════════════════════════════
# 规格说明（WP1-b1 S1，2026-11-23；events §5～§7；S4a 2026-11-23 增一码）
#
# 【公开接口】5 名（TOML 登记；ErrorCode/ERROR_HTTP_STATUS/
#   ASYNC_RUN_CODES/SaveBaseConflictDetails 为实现定稿建议名——契约只给
#   snake_case 码串与状态码表，报主控追认〔C-03 §7.6.3〕）
#   ErrorCode：全部服务端错误码静态枚举（§5.2 表通用码 31＋§5.2.1 族 35
#      去重＋异步持久 2＝65 枚；S1 规格头旧算式「＝62 枚」有误，S4a 按实数
#      更正——62/63 是 ERROR_HTTP_STATUS 的键数）；draft_save_conflict_pending
#      是客户端本地状态名，不得收录（§7.4/ER-T01）。
#      【C-12 2026-11-23，S4a】新增 canonical_malformed_json（HTTP 422）：原始
#      字节不是合法 JSON 文档（UTF-8 解码失败且非法字节不是编码的代理项，或
#      JSON 语法错误）。canonical_unsupported_type 自此只表 hashing §2.5 原义
#      （tuple/set/Decimal/模型等未显式转换类型）——S1 以别名承载 parse 语法
#      错误的做法退役（integration-notes §7.8 第 5 条登记的契约变更候选）。
#   ERROR_HTTP_STATUS：同步码→HTTPStatus；ASYNC_RUN_CODES：
#      run_lease_lost/run_interrupted_by_restart（不映射 HTTP，入 Run
#      error/终态事件，GET Run 按资源读取语义返回）。
#   ErrorEnvelope{code,message,details,request_id,retryable}：五字段全集
#      必填（无细节时 details={}），extra=forbid＋frozen＋strict。
#   SaveBaseConflictDetails：§7.3 十字段（conflict_type/resource_type
#      字面量收窄）。
#
# 【行为规格】
#   R1 HTTP 状态码经 http.HTTPStatus 成员表达——本文件零数值字面量。
#   R2 run_fingerprint_mismatch/engineering_result_contract_violation 映
#      500 类（§5.2.1"500 类；终态复核时持久化"——同步 5xx，异步则入
#      Run error，不转同步 4xx）。
#   R3 message 非空、面向人；不含堆栈/密钥/完整本地路径（由调用方与
#      测试守卫，本模型 min_length=1）。
#
# 【测试要求】tests/contracts/test_error_catalog_v2.py（独立期望表双向
#   集合断言＋逐码 HTTP 类别＋族 35／HTTP 映射 63／枚举 65 三处计数）。
# 【参照】events-errors-idempotency §5～§7；test-plan §2.5
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

from enum import StrEnum
from http import HTTPStatus
from typing import Annotated, Literal

from pydantic import BaseModel, BeforeValidator, ConfigDict, StringConstraints

from waterprint.contracts.schema_common import (  # noqa: F401  # JsonValue 供 model_rebuild 命名空间
    FrozenJsonObject,
    HashHex,
    JsonObject,
    JsonValue,
    Timestamp,
)

__all__ = [
    "ASYNC_RUN_CODES",
    "ERROR_HTTP_STATUS",
    "ErrorCode",
    "ErrorEnvelope",
    "SaveBaseConflictDetails",
]


class ErrorCode(StrEnum):
    """服务端错误码静态枚举（snake_case，与事件命名同族；§5.1/§5.2）。"""

    # ── §5.2 通用映射 ──────────────────────────────────────────────
    MALFORMED_REQUEST = "malformed_request"
    AUTHENTICATION_REQUIRED = "authentication_required"
    PERMISSION_DENIED = "permission_denied"
    CLOUD_BLOCKED = "cloud_blocked"
    RESOURCE_NOT_FOUND = "resource_not_found"
    RUN_NOT_FOUND = "run_not_found"
    ARTIFACT_NOT_FOUND = "artifact_not_found"
    APPROVAL_NOT_FOUND = "approval_not_found"
    SAVE_BASE_CONFLICT = "save_base_conflict"
    IDEMPOTENCY_CONFLICT = "idempotency_conflict"
    RUN_STATE_CONFLICT = "run_state_conflict"
    RUN_LEASE_CONFLICT = "run_lease_conflict"
    APPROVAL_CONTEXT_STALE = "approval_context_stale"
    APPROVAL_EXPIRED = "approval_expired"
    FORMAL_GATE_REJECTED = "formal_gate_rejected"
    EVENT_CURSOR_EXPIRED = "event_cursor_expired"
    VALIDATION_FAILED = "validation_failed"
    SAVE_BASE_REQUIRED = "save_base_required"
    EVENT_CURSOR_INVALID = "event_cursor_invalid"
    IDEMPOTENCY_KEY_INVALID = "idempotency_key_invalid"
    RATE_LIMITED = "rate_limited"
    INTERNAL_ERROR = "internal_error"
    RUN_EXECUTION_ERROR = "run_execution_error"
    TRANSACTION_FAILED = "transaction_failed"
    PROVIDER_UPSTREAM_ERROR = "provider_upstream_error"
    STORAGE_UNAVAILABLE = "storage_unavailable"
    WORKER_UNAVAILABLE = "worker_unavailable"
    SERVICE_RECONCILING = "service_reconciling"
    # ── §5.2.1 契约/哈希/注册族（35 枚；三枚 source 422 族已并入上方语义）──
    CANONICAL_NON_FINITE_NUMBER = "canonical_non_finite_number"
    CANONICAL_LONE_SURROGATE = "canonical_lone_surrogate"
    CANONICAL_INTEGER_OUT_OF_RANGE = "canonical_integer_out_of_range"
    CANONICAL_NON_STRING_KEY = "canonical_non_string_key"
    CANONICAL_DUPLICATE_KEY = "canonical_duplicate_key"
    CANONICAL_MALFORMED_JSON = "canonical_malformed_json"
    CANONICAL_UNSUPPORTED_TYPE = "canonical_unsupported_type"
    CANONICAL_UNPROCESSED_FLOAT = "canonical_unprocessed_float"
    CANONICAL_INVALID_DOMAIN = "canonical_invalid_domain"
    CANONICAL_RESOURCE_LIMIT = "canonical_resource_limit"
    RUN_FINGERPRINT_MISMATCH = "run_fingerprint_mismatch"
    SOURCE_IMPLICIT_LATEST = "source_implicit_latest"
    SOURCE_DUPLICATE_ROLE = "source_duplicate_role"
    SOURCE_ROLE_INVALID = "source_role_invalid"
    SOURCE_SELF_REFERENCE = "source_self_reference"
    SOURCE_CYCLE = "source_cycle"
    SOURCE_RESULT_RUN_MISMATCH = "source_result_run_mismatch"
    SOURCE_FINGERPRINT_MISMATCH = "source_fingerprint_mismatch"
    SOURCE_CONTENT_DIGEST_MISMATCH = "source_content_digest_mismatch"
    SOURCE_LAYOUT_MISMATCH = "source_layout_mismatch"
    SOURCE_CONDITION_MISMATCH = "source_condition_mismatch"
    SOURCE_PROJECT_MISMATCH = "source_project_mismatch"
    SOURCE_OPTIONS_MISMATCH = "source_options_mismatch"
    STALE_CONTEXT_UNAVAILABLE = "stale_context_unavailable"
    STALE_CONTEXT_MISMATCH = "stale_context_mismatch"
    ENGINEERING_QUANTITY_NONCANONICAL_INTEGER = "engineering_quantity_noncanonical_integer"
    ENGINEERING_POLICY_MISSING = "engineering_policy_missing"
    ENGINEERING_POLICY_MISMATCH = "engineering_policy_mismatch"
    ENGINEERING_REGISTRY_PRECISION_EXCEEDED = "engineering_registry_precision_exceeded"
    ENGINEERING_VALUE_OUT_OF_RANGE = "engineering_value_out_of_range"
    ENGINEERING_RESULT_CONTRACT_VIOLATION = "engineering_result_contract_violation"
    UNKNOWN_UNIT_TYPE = "unknown_unit_type"
    UNKNOWN_REGISTRY_VERSION = "unknown_registry_version"
    DUPLICATE_INSTANCE_ID = "duplicate_instance_id"
    INSTANCE_TYPE_MISMATCH = "instance_type_mismatch"
    # ── 表后注异步持久码（不映射 HTTP；GET Run 按资源读取语义返回）─────────
    RUN_LEASE_LOST = "run_lease_lost"
    RUN_INTERRUPTED_BY_RESTART = "run_interrupted_by_restart"


#: 同步码 → HTTP 状态（§5.2/§5.2.1；R2 的 500 类含终态复核持久码）
ERROR_HTTP_STATUS: dict[ErrorCode, HTTPStatus] = {
    ErrorCode.MALFORMED_REQUEST: HTTPStatus.BAD_REQUEST,
    ErrorCode.AUTHENTICATION_REQUIRED: HTTPStatus.UNAUTHORIZED,
    ErrorCode.PERMISSION_DENIED: HTTPStatus.FORBIDDEN,
    ErrorCode.CLOUD_BLOCKED: HTTPStatus.FORBIDDEN,
    ErrorCode.RESOURCE_NOT_FOUND: HTTPStatus.NOT_FOUND,
    ErrorCode.RUN_NOT_FOUND: HTTPStatus.NOT_FOUND,
    ErrorCode.ARTIFACT_NOT_FOUND: HTTPStatus.NOT_FOUND,
    ErrorCode.APPROVAL_NOT_FOUND: HTTPStatus.NOT_FOUND,
    ErrorCode.UNKNOWN_UNIT_TYPE: HTTPStatus.NOT_FOUND,
    ErrorCode.UNKNOWN_REGISTRY_VERSION: HTTPStatus.NOT_FOUND,
    ErrorCode.DUPLICATE_INSTANCE_ID: HTTPStatus.BAD_REQUEST,
    ErrorCode.INSTANCE_TYPE_MISMATCH: HTTPStatus.BAD_REQUEST,
    ErrorCode.SAVE_BASE_CONFLICT: HTTPStatus.CONFLICT,
    ErrorCode.IDEMPOTENCY_CONFLICT: HTTPStatus.CONFLICT,
    ErrorCode.RUN_STATE_CONFLICT: HTTPStatus.CONFLICT,
    ErrorCode.RUN_LEASE_CONFLICT: HTTPStatus.CONFLICT,
    ErrorCode.APPROVAL_CONTEXT_STALE: HTTPStatus.CONFLICT,
    ErrorCode.APPROVAL_EXPIRED: HTTPStatus.CONFLICT,
    ErrorCode.FORMAL_GATE_REJECTED: HTTPStatus.CONFLICT,
    ErrorCode.EVENT_CURSOR_EXPIRED: HTTPStatus.CONFLICT,
    ErrorCode.SOURCE_RESULT_RUN_MISMATCH: HTTPStatus.CONFLICT,
    ErrorCode.SOURCE_FINGERPRINT_MISMATCH: HTTPStatus.CONFLICT,
    ErrorCode.SOURCE_CONTENT_DIGEST_MISMATCH: HTTPStatus.CONFLICT,
    ErrorCode.SOURCE_LAYOUT_MISMATCH: HTTPStatus.CONFLICT,
    ErrorCode.SOURCE_CONDITION_MISMATCH: HTTPStatus.CONFLICT,
    ErrorCode.SOURCE_PROJECT_MISMATCH: HTTPStatus.CONFLICT,
    ErrorCode.SOURCE_OPTIONS_MISMATCH: HTTPStatus.CONFLICT,
    ErrorCode.STALE_CONTEXT_MISMATCH: HTTPStatus.CONFLICT,
    ErrorCode.VALIDATION_FAILED: HTTPStatus.UNPROCESSABLE_ENTITY,
    ErrorCode.SAVE_BASE_REQUIRED: HTTPStatus.UNPROCESSABLE_ENTITY,
    ErrorCode.SOURCE_IMPLICIT_LATEST: HTTPStatus.UNPROCESSABLE_ENTITY,
    ErrorCode.SOURCE_DUPLICATE_ROLE: HTTPStatus.UNPROCESSABLE_ENTITY,
    ErrorCode.SOURCE_ROLE_INVALID: HTTPStatus.UNPROCESSABLE_ENTITY,
    ErrorCode.SOURCE_SELF_REFERENCE: HTTPStatus.UNPROCESSABLE_ENTITY,
    ErrorCode.SOURCE_CYCLE: HTTPStatus.UNPROCESSABLE_ENTITY,
    ErrorCode.EVENT_CURSOR_INVALID: HTTPStatus.UNPROCESSABLE_ENTITY,
    ErrorCode.IDEMPOTENCY_KEY_INVALID: HTTPStatus.UNPROCESSABLE_ENTITY,
    ErrorCode.CANONICAL_NON_FINITE_NUMBER: HTTPStatus.UNPROCESSABLE_ENTITY,
    ErrorCode.CANONICAL_LONE_SURROGATE: HTTPStatus.UNPROCESSABLE_ENTITY,
    ErrorCode.CANONICAL_INTEGER_OUT_OF_RANGE: HTTPStatus.UNPROCESSABLE_ENTITY,
    ErrorCode.CANONICAL_NON_STRING_KEY: HTTPStatus.UNPROCESSABLE_ENTITY,
    ErrorCode.CANONICAL_DUPLICATE_KEY: HTTPStatus.UNPROCESSABLE_ENTITY,
    ErrorCode.CANONICAL_MALFORMED_JSON: HTTPStatus.UNPROCESSABLE_ENTITY,
    ErrorCode.CANONICAL_UNSUPPORTED_TYPE: HTTPStatus.UNPROCESSABLE_ENTITY,
    ErrorCode.CANONICAL_UNPROCESSED_FLOAT: HTTPStatus.UNPROCESSABLE_ENTITY,
    ErrorCode.CANONICAL_INVALID_DOMAIN: HTTPStatus.UNPROCESSABLE_ENTITY,
    ErrorCode.CANONICAL_RESOURCE_LIMIT: HTTPStatus.UNPROCESSABLE_ENTITY,
    ErrorCode.STALE_CONTEXT_UNAVAILABLE: HTTPStatus.UNPROCESSABLE_ENTITY,
    ErrorCode.ENGINEERING_QUANTITY_NONCANONICAL_INTEGER: HTTPStatus.UNPROCESSABLE_ENTITY,
    ErrorCode.ENGINEERING_POLICY_MISSING: HTTPStatus.UNPROCESSABLE_ENTITY,
    ErrorCode.ENGINEERING_POLICY_MISMATCH: HTTPStatus.UNPROCESSABLE_ENTITY,
    ErrorCode.ENGINEERING_REGISTRY_PRECISION_EXCEEDED: HTTPStatus.UNPROCESSABLE_ENTITY,
    ErrorCode.ENGINEERING_VALUE_OUT_OF_RANGE: HTTPStatus.UNPROCESSABLE_ENTITY,
    ErrorCode.RATE_LIMITED: HTTPStatus.TOO_MANY_REQUESTS,
    ErrorCode.INTERNAL_ERROR: HTTPStatus.INTERNAL_SERVER_ERROR,
    ErrorCode.RUN_EXECUTION_ERROR: HTTPStatus.INTERNAL_SERVER_ERROR,
    ErrorCode.TRANSACTION_FAILED: HTTPStatus.INTERNAL_SERVER_ERROR,
    ErrorCode.RUN_FINGERPRINT_MISMATCH: HTTPStatus.INTERNAL_SERVER_ERROR,
    ErrorCode.ENGINEERING_RESULT_CONTRACT_VIOLATION: HTTPStatus.INTERNAL_SERVER_ERROR,
    ErrorCode.PROVIDER_UPSTREAM_ERROR: HTTPStatus.BAD_GATEWAY,
    ErrorCode.STORAGE_UNAVAILABLE: HTTPStatus.SERVICE_UNAVAILABLE,
    ErrorCode.WORKER_UNAVAILABLE: HTTPStatus.SERVICE_UNAVAILABLE,
    ErrorCode.SERVICE_RECONCILING: HTTPStatus.SERVICE_UNAVAILABLE,
}

#: 异步持久 Run 码（§5.2 表后注：不直接映射 HTTP）
ASYNC_RUN_CODES: frozenset[ErrorCode] = frozenset({
    ErrorCode.RUN_LEASE_LOST,
    ErrorCode.RUN_INTERRUPTED_BY_RESTART,
})


def _code_from_wire(value: object) -> object:
    """字符串码值 → 枚举成员（枚举构造精确匹配，未登记码抛 ValidationError）。"""
    return ErrorCode(value) if isinstance(value, str) else value


class ErrorEnvelope(BaseModel):
    """统一错误信封（§5.1）：五字段全集必填；不沿用 {detail,error_type} 旧面。"""

    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    # _code_from_wire：wire JSON 的字符串码值在 strict 模型下亦可装载
    # （枚举值精确匹配，未登记码拒绝）；非字符串输入同拒。
    code: Annotated[ErrorCode, BeforeValidator(_code_from_wire)]
    message: Annotated[str, StringConstraints(min_length=1)]
    details: FrozenJsonObject  # S6-R B1（§12.4.2）：深冻结（配方②）
    request_id: str
    retryable: bool


class SaveBaseConflictDetails(BaseModel):
    """条件保存 409 details（§7.3 十字段；conflict_type/resource_type 字面量收窄）。"""

    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    conflict_type: Literal["version_head_advanced", "content_changed"]
    resource_type: Literal["ProcessDesign", "Case", "SiteLayout"]
    resource_id: str
    expected_base: str
    current_base: str
    current_version_id: str
    current_content_hash: HashHex
    updated_by: str
    updated_at: Timestamp
    winning_request_id: str


# 递归 JSON 类型前向引用在此闭合（JsonObject/JsonValue 已于本模块命名空间）
ErrorEnvelope.model_rebuild()
