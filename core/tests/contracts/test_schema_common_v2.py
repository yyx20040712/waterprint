"""WP1 schema_common 契约测试：通用标量、严格模型与共享版本引用。

覆盖:  domain-schemas §2.1（通用标量）、§2.3（三态分流中的 EngineeringQuantity
       引用不在此处）、§3.7（版本引用值对象）、§5.3（VersionedSpecRef）、
       §12.2/§12.4（extra=forbid、可空不等于可省略、frozen）。
"""

from __future__ import annotations

import uuid

import pytest

from waterprint.contracts.schema_common import (
    CaseVersionRef,
    ConditionPlanRef,
    Cursor,
    Date,
    DesignRevisionRef,
    HashHex,
    Id,
    SchemaVersion,
    SiteLayoutRef,
    Timestamp,
    Version,
    VersionedSpecRef,
)


def _id() -> str:
    return str(uuid.uuid4())


def _digest() -> str:
    return "ab" * 32


class _StrictModel:
    """被测引用模型共有的严格基座行为探针载体（用任一引用模型断言）。"""


# ── §2.1 通用标量 ─────────────────────────────────────────────────────────
def test_id_accepts_lowercase_uuid4() -> None:
    from pydantic import TypeAdapter

    adapter = TypeAdapter(Id)
    value = _id()
    assert adapter.validate_python(value) == value


@pytest.mark.parametrize(
    "bad",
    [
        "not-a-uuid",
        "00000000-0000-0000-0000-000000000000",  # 非 v4
        "6F9619FF-8B86-D011-B42D-00C04FC964FF",  # 大写
        "6f9619ff8b86d011b42d00c04fc964ff",  # 缺连字符
        "",
    ],
)
def test_id_rejects_malformed(bad: str) -> None:
    from pydantic import TypeAdapter, ValidationError

    with pytest.raises(ValidationError):
        TypeAdapter(Id).validate_python(bad)


def test_hash_hex_rules() -> None:
    from pydantic import TypeAdapter, ValidationError

    adapter = TypeAdapter(HashHex)
    assert adapter.validate_python(_digest()) == _digest()
    for bad in (_digest().upper(), _digest()[:-1], _digest() + "a", "z" * 64, ""):
        with pytest.raises(ValidationError):
            adapter.validate_python(bad)


def test_timestamp_six_digit_utc() -> None:
    from pydantic import TypeAdapter, ValidationError

    adapter = TypeAdapter(Timestamp)
    good = "2026-11-23T08:00:00.000000Z"
    assert adapter.validate_python(good) == good
    for bad in (
        "2026-11-23T08:00:00Z",  # 缺小数
        "2026-11-23T08:00:00.000Z",  # 三位小数
        "2026-11-23T08:00:00.000000+00:00",  # 非 Z 后缀
        "2026-11-23 08:00:00.000000Z",
        "",
    ):
        with pytest.raises(ValidationError):
            adapter.validate_python(bad)


def test_date_and_versions() -> None:
    from pydantic import TypeAdapter, ValidationError

    assert TypeAdapter(Date).validate_python("2026-11-23") == "2026-11-23"
    with pytest.raises(ValidationError):
        TypeAdapter(Date).validate_python("2026-1-1")
    assert TypeAdapter(SchemaVersion).validate_python("1.0.0") == "1.0.0"
    with pytest.raises(ValidationError):
        TypeAdapter(SchemaVersion).validate_python("v1")
    # Version 保留登记方形态（外部标准版本不强行政写 SemVer）：
    assert TypeAdapter(Version).validate_python("GB 50014-2021") == "GB 50014-2021"
    with pytest.raises(ValidationError):
        TypeAdapter(Version).validate_python("")
    assert TypeAdapter(Cursor).validate_python("opaque-cursor") == "opaque-cursor"
    with pytest.raises(ValidationError):
        TypeAdapter(Cursor).validate_python("")


# ── §3.7/§5.3 版本引用值对象 ──────────────────────────────────────────────
def test_design_revision_ref_roundtrip_and_strictness() -> None:
    value = DesignRevisionRef(
        design_revision_id=_id(),
        design_id=_id(),
        revision=7,
        process_hash=_digest(),
    )
    dumped = value.model_dump(mode="json")
    assert dumped["revision"] == 7
    assert DesignRevisionRef.model_validate(dumped) == value
    with pytest.raises(Exception):  # extra=forbid
        DesignRevisionRef.model_validate({**dumped, "extra": 1})
    with pytest.raises(Exception):  # 可空不等于可省略：必填缺失拒绝
        DesignRevisionRef.model_validate(
            {k: v for k, v in dumped.items() if k != "process_hash"}
        )
    with pytest.raises(Exception):  # revision 正整数
        DesignRevisionRef.model_validate({**dumped, "revision": 0})
    with pytest.raises(Exception):  # 严格模式：字符串不得隐式转 int
        DesignRevisionRef.model_validate({**dumped, "revision": "7"})
    with pytest.raises(Exception):  # frozen
        value.revision = 8  # type: ignore[misc]


def test_case_version_ref_fields() -> None:
    value = CaseVersionRef(
        case_version_id=_id(), case_id=_id(), revision=2, case_hash=_digest()
    )
    assert set(value.model_dump(mode="json")) == {
        "case_version_id", "case_id", "revision", "case_hash",
    }


def test_site_layout_ref_three_fields() -> None:
    value = SiteLayoutRef(layout_id=_id(), revision=1, layout_hash=_digest())
    assert set(value.model_dump(mode="json")) == {"layout_id", "revision", "layout_hash"}


def test_condition_plan_ref_owner_and_hash() -> None:
    value = ConditionPlanRef(owner_run_id=_id(), condition_hash=_digest())
    assert set(value.model_dump(mode="json")) == {"owner_run_id", "condition_hash"}


def test_versioned_spec_ref_three_fields() -> None:
    value = VersionedSpecRef(spec_key="bod5.removal", version="1.2.0", spec_hash=_digest())
    assert set(value.model_dump(mode="json")) == {"spec_key", "version", "spec_hash"}
