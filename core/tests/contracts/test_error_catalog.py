"""error_catalog 镜像冒烟测试（锁定镜像规则 test_structure.py 要求同名件）。

主覆盖在 test_error_catalog_v2.py（wp1/test-manifest.json 登记名）；
本件保持最小冒烟，避免与 v2 件重复收集语义。
"""

from __future__ import annotations

from waterprint.contracts.error_catalog import (
    ASYNC_RUN_CODES,
    ERROR_HTTP_STATUS,
    ErrorCode,
    ErrorEnvelope,
)


def test_catalog_smoke_enum_and_mapping() -> None:
    assert len({code.value for code in ErrorCode}) == len(list(ErrorCode))
    assert ERROR_HTTP_STATUS[ErrorCode.SAVE_BASE_CONFLICT].value == 409
    assert ErrorCode.RUN_LEASE_LOST in ASYNC_RUN_CODES


def test_catalog_smoke_envelope_roundtrip() -> None:
    envelope = ErrorEnvelope(
        code=ErrorCode.VALIDATION_FAILED,
        message="字段校验失败",
        details={},
        request_id="req-smoke",
        retryable=False,
    )
    assert ErrorEnvelope.model_validate(envelope.model_dump(mode="json")) == envelope
