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


# ── §2.1 Timestamp/Date 真实日历/时钟（M1 整改；domain §2.1 规则列） ──────
def test_timestamp_real_calendar_and_clock() -> None:
    """外形之外还须真实日历/时钟：2026-02-30、25:61:61 拒；闰年正确。"""
    from pydantic import TypeAdapter, ValidationError

    adapter = TypeAdapter(Timestamp)
    assert (
        adapter.validate_python("2028-02-29T23:59:59.999999Z")
        == "2028-02-29T23:59:59.999999Z"
    )
    for bad in (
        "2026-02-30T08:00:00.000000Z",  # 不存在日历日
        "2026-11-23T25:61:61.999999Z",  # 时/分超真实时钟
        "2027-02-29T08:00:00.000000Z",  # 平年 2 月 29
        "2026-04-31T08:00:00.000000Z",  # 4 月只有 30 天
        "2026-11-23T08:00:60.000000Z",  # 秒超真实时钟
        "0000-01-01T08:00:00.000000Z",  # 年 0 不存在
    ):
        with pytest.raises(ValidationError):
            adapter.validate_python(bad)


def test_date_real_calendar() -> None:
    """Date 同批收紧：真实日历日；2028-02-29 合法/2027-02-29 非法。"""
    from pydantic import TypeAdapter, ValidationError

    adapter = TypeAdapter(Date)
    assert adapter.validate_python("2028-02-29") == "2028-02-29"
    for bad in ("2026-02-30", "2027-02-29", "2026-04-31", "2026-13-01", "0000-01-01"):
        with pytest.raises(ValidationError):
            adapter.validate_python(bad)


def test_timestamp_date_json_entry_real_calendar() -> None:
    """strict 模型 model_validate_json 路径同样执法（domain §12.2 双路径）。"""
    from pydantic import BaseModel, ConfigDict, ValidationError

    from waterprint.contracts.schema_common import JsonObject

    class _Scalars(BaseModel):
        model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

        at: Timestamp
        day: Date
        extra: JsonObject

    payload = {
        "at": "2026-11-23T08:00:00.000000Z",
        "day": "2028-02-29",
        "extra": {"n": 9007199254740991},
    }
    value = _Scalars.model_validate_json(
        __import__("json").dumps(payload, ensure_ascii=False)
    )
    assert value.day == "2028-02-29"
    for mutated in (
        {**payload, "at": "2026-02-30T08:00:00.000000Z"},
        {**payload, "at": "2026-11-23T25:61:61.999999Z"},
        {**payload, "day": "2027-02-29"},
    ):
        with pytest.raises(ValidationError):
            _Scalars.model_validate_json(__import__("json").dumps(mutated))


# ── §2.1 JsonValue 受限值域（B3 整改；hashing §2.2 通用输入域） ───────────
_SAFE_MAX = 9007199254740991  # 2^53−1：I-JSON 安全整数域上界


def test_json_value_safe_integer_boundary() -> None:
    from pydantic import TypeAdapter, ValidationError

    from waterprint.contracts.schema_common import JsonValue

    adapter = TypeAdapter(JsonValue)
    assert adapter.validate_python(_SAFE_MAX) == _SAFE_MAX
    assert adapter.validate_python(-_SAFE_MAX) == -_SAFE_MAX
    for bad in (2**53, -(2**53), 2**64, _SAFE_MAX + 1):
        with pytest.raises(ValidationError):
            adapter.validate_python(bad)


def test_json_value_rejects_non_finite_numbers() -> None:
    from pydantic import TypeAdapter, ValidationError

    from waterprint.contracts.schema_common import JsonValue

    adapter = TypeAdapter(JsonValue)
    for bad in (float("nan"), float("inf"), float("-inf")):
        with pytest.raises(ValidationError):
            adapter.validate_python(bad)


def test_json_value_rejects_lone_surrogate_strings() -> None:
    from pydantic import TypeAdapter, ValidationError

    from waterprint.contracts.schema_common import JsonValue

    adapter = TypeAdapter(JsonValue)
    assert adapter.validate_python("中文/em—✓") == "中文/em—✓"
    for bad in ("\ud800", "tail\udfff", ["ok", {"deep": "\udabc"}]):
        with pytest.raises(ValidationError):
            adapter.validate_python(bad)


def test_json_value_nested_combinations() -> None:
    """嵌套组合（预审反例整体形状）逐类拒绝；合法嵌套照常接受。"""
    from pydantic import TypeAdapter, ValidationError

    from waterprint.contracts.schema_common import JsonValue

    adapter = TypeAdapter(JsonValue)
    for bad in (
        {"big": 2**53, "nan": float("nan"), "sur": "\ud800"},
        {"deep": [[{"x": [2**53]}]]},
        [1.5, float("inf")],
        {"ok": 1, "bad": {"deeper": ["\udfff"]}},
    ):
        with pytest.raises(ValidationError):
            adapter.validate_python(bad)
    good = {
        "a": [1, -_SAFE_MAX, 2.5, None, True, "中文"],
        "b": {},
        "c": {"d": [[False]]},
    }
    assert adapter.validate_python(good) == good


def test_json_value_json_entry_restricted_domain() -> None:
    """JSON 装载路径：安全域/有限数/lone surrogate 双入口一致。"""
    from pydantic import TypeAdapter, ValidationError

    from waterprint.contracts.schema_common import JsonValue

    adapter = TypeAdapter(JsonValue)
    assert adapter.validate_json("9007199254740991") == _SAFE_MAX
    for bad_json in (
        "9007199254740992",  # 2^53
        '{"s":"\\ud800"}',  # lone surrogate 经转义进入
        "1e400",  # 解析为 +Infinity
        '{"deep": [9007199254740992]}',
    ):
        with pytest.raises(ValidationError):
            adapter.validate_json(bad_json)


def test_json_value_string_scalar_rejections() -> None:
    """布尔/None/普通字符串接受面不收窄（等价性红线）。"""
    from pydantic import TypeAdapter

    from waterprint.contracts.schema_common import JsonValue

    adapter = TypeAdapter(JsonValue)
    assert adapter.validate_python(True) is True
    assert adapter.validate_python(None) is None
    assert adapter.validate_python("") == ""
    assert adapter.validate_python(0) == 0
    assert adapter.validate_python(0.0) == 0.0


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


# ── §12.4.2 深不可变容器（S6-R B1 整改）：全部普通公开变更入口封禁 ─────────
def test_frozen_mapping_blocks_all_mutation_entries() -> None:
    from waterprint.contracts.schema_common import FrozenMapping

    value = FrozenMapping({"a": 1, "b": 2})
    blocked: dict[str, bool] = {}
    for name, call in (
        ("__setitem__", lambda: value.__setitem__("c", 3)),
        ("__delitem__", lambda item, key="a": item.__delitem__(key)),
        ("update", lambda item, *a, **k: item.update(*a, **k)),
        ("pop", lambda: value.pop("a")),
        ("popitem", lambda item, *a: item.popitem(*a)),
        ("clear", lambda item, *a: item.clear(*a)),
        ("setdefault", lambda: value.setdefault("c", 3)),
        ("__ior__", lambda: value.__ior__({"c": 3})),
    ):
        try:
            call()
            blocked[name] = False  # 未拒绝=可变=红面
        except TypeError:
            blocked[name] = True
    assert all(blocked.values()), blocked
    try:
        value |= {"c": 3}  # |= 运算符路径（预审 B-3 实测可绕过）
        mutated = True
    except TypeError:
        mutated = False
    assert not mutated and dict(value) == {"a": 1, "b": 2}


def test_frozen_mapping_read_and_dump_face_unchanged() -> None:
    from waterprint.contracts.schema_common import FrozenMapping

    value = FrozenMapping({"a": 1})
    assert value["a"] == 1 and len(value) == 1 and dict(value) == {"a": 1}
    assert value == {"a": 1}  # dict 子类：序列化/比较等同 dict
