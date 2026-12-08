"""通用标量、严格模型基座、深不可变容器、共享版本引用与游标（WP1 S1/S2a）。

输入:  domain-schemas §2 通用标量/§3.7 与 §5.3 版本引用值对象/§12 dump-load
       契约；registry-boundary §5.1 身份注解（跨文档共享，S2a 移入）
输出:  Id/HashHex/Timestamp/Date/SchemaVersion/Version/Cursor 标量注解类型；
       JsonObject/JsonValue 受限 JSON 类型；UnitType/InstanceId/
       RegistryVersion 注册身份注解；StrictFrozenModel/StrictMutableModel
       公开基座；FrozenMapping 深不可变映射；DesignRevisionRef/
       CaseVersionRef/SiteLayoutRef/ConditionPlanRef/VersionedSpecRef
       不可变引用值对象
"""

# ══════════════════════════════════════════════════════════════════
# 规格说明（WP1-b1 S1 2026-11-23＋S2a 2026-11-23；domain §2/§3.7/§5.3/
#   §12；registry §5.1；C-05 §7.8.4 公开命名报批）
#
# 【公开接口】20 名（TOML 登记=计划导出名；check_structure 双向校验）
#   标量注解：Id（UUIDv4 小写连字符）、HashHex（64 位小写 hex）、
#     Timestamp（RFC 3339 UTC，六位小数秒，Z 后缀）、Date（YYYY-MM-DD）、
#     SchemaVersion（major.minor.patch）、Version（非空，保留登记方形态）、
#     Cursor（非空不透明游标）、JsonObject/JsonValue（受限 JSON 递归类型，
#     接受条件=hashing §2.2 通用输入域）。
#   注册身份注解（registry §5.1 代码块；S2a 定义于本文件——长度边界 128
#     属本数值声明面白名单（主控追认 2026-11-23），unit_registry.py 经
#     __all__ 显式再导出保持其登记导出面）：
#     UnitType/InstanceId/RegistryVersion（非空、≤128 字符）。
#   公开基座（C-05 §7.8.4：命名随 S2 报批）：
#     StrictFrozenModel＝extra=forbid＋frozen＋strict（不可变模型基座）；
#     StrictMutableModel＝extra=forbid＋strict＋validate_assignment
#     （可变聚合基座：Project/ProcessDesign/Case/Run/Draft/ViewState，
#     §12.4.3 可变例外）。S1 私有 _StrictFrozenModel 升格公开，行为零变。
#   深不可变容器（§12.4.2）：FrozenMapping[K,V]＝dict 子类冻结全部变更
#     入口（__setitem__/update/… 拒绝），pydantic 校验同 object、序列化
#     等同 dict；不可变序列直接用内建 tuple，不另设公开名。
#   引用值对象（§3.7/§5.3 字段表逐字段）：
#     DesignRevisionRef{design_revision_id,design_id,revision,process_hash}、
#     CaseVersionRef{case_version_id,case_id,revision,case_hash}、
#     SiteLayoutRef{layout_id,revision,layout_hash}、
#     ConditionPlanRef{owner_run_id,condition_hash}、
#     VersionedSpecRef{spec_key,version,spec_hash}。
#
# 【行为规格】
#   R1 严格模型基座（§12.2/§12.4）：extra=forbid＋strict——未知字段拒绝、
#      可空不等于可省略（必填缺失报错）、字符串不隐式转 int/bool；
#      frozen 基座另禁字段重赋值。
#   R2 深不可变（§12.4.2）：frozen 模型的容器字段一律 tuple（不可变序列）
#      或 FrozenMapping（不可变映射）；不得把可变 list/dict 暴露给调用者。
#   R3 Id=UUIDv4 小写（版本位 4、变体位 89ab）；【建议】级校验落正则。
#   R4 判别字段必填禁 default（implementation-plan §1.1 硬约束 2）。
#   R5 零内部依赖（L0 基座，仅标准库+pydantic）。
#   R6 受限 JSON 值域（S6-R B3 整改 2026-12-08；domain §2.1/hash §2.2）：
#      JsonValue/JsonObject 递归只含 null/布尔/I-JSON 安全整数
#      ±(2^53−1)/有限 binary64/合法 Unicode 字符串/数组/对象——
#      NaN/Infinity/lone surrogate/超安全域整数（含嵌套）在 strict
#      TypeAdapter 与 model_validate_json 两路径同拒；float 分支挡
#      lax 联合回退（超安全域 int 不得隐式转 double 通过）。
#   R7 真实日历/时钟（S6-R M1 整改 2026-12-08）：Timestamp/Date 保
#      外形（六位小数＋Z 后缀/字符串线形）外增日历真实性——
#      2026-02-30、25:61:61、平年 2-29 拒，闰年正确；PendingSpecRef.
#      since 经 Date 同批收紧。canonical_json 拒绝面不动（hash §2.5）。
#
# 【测试要求】tests/contracts/test_schema_common_v2.py（S1，往返/拒绝/
#   frozen）；S2a 基座/容器行为由各镜像测试与本文件冒烟件覆盖。
# 【参照】domain-schemas §2/§3.7/§5.3/§12；registry §5.1；hashing §2.2
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

from datetime import date as _date
from datetime import datetime as _datetime
from math import isfinite as _isfinite
from typing import Annotated, Any, get_args

from pydantic import (
    AfterValidator,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    PlainSerializer,
    StringConstraints,
)
from pydantic_core import core_schema

__all__ = [
    "CaseVersionRef",
    "ConditionPlanRef",
    "Cursor",
    "Date",
    "DesignRevisionRef",
    "FrozenMapping",
    "HashHex",
    "Id",
    "InstanceId",
    "JsonObject",
    "JsonValue",
    "RegistryVersion",
    "SchemaVersion",
    "SiteLayoutRef",
    "StrictFrozenModel",
    "StrictMutableModel",
    "Timestamp",
    "UnitType",
    "Version",
    "VersionedSpecRef",
]

Id = Annotated[
    str,
    StringConstraints(
        pattern=r"^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$"
    ),
]
HashHex = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]


def _require_real_timestamp(value: str) -> str:
    """M1（domain §2.1）：外形之外须为真实日历/时钟（六位小数＋Z 不变）。"""
    try:
        _datetime.strptime(value, "%Y-%m-%dT%H:%M:%S.%fZ")
    except ValueError:
        raise ValueError(f"Timestamp 必须为真实日历/时钟：{value!r}") from None
    return value


Timestamp = Annotated[
    str,
    StringConstraints(pattern=r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{6}Z$"),
    AfterValidator(_require_real_timestamp),
]


def _require_real_date(value: str) -> str:
    """M1：Date 同批收紧为真实日历日（闰年正确；2026-02-30 拒）。"""
    try:
        _date.fromisoformat(value)
    except ValueError:
        raise ValueError(f"Date 必须为真实日历日期：{value!r}") from None
    return value


Date = Annotated[
    str,
    StringConstraints(pattern=r"^\d{4}-\d{2}-\d{2}$"),
    AfterValidator(_require_real_date),
]
SchemaVersion = Annotated[str, StringConstraints(pattern=r"^\d+\.\d+\.\d+$")]
Version = Annotated[str, StringConstraints(min_length=1)]
Cursor = Annotated[str, StringConstraints(min_length=1)]

# 注册身份注解（registry §5.1 代码块原文 min_length=1/max_length=128；
# domain UnitInstance.instance_id 取更窄 Id，落在该非空边界内）
UnitType = Annotated[str, Field(min_length=1, max_length=128)]
InstanceId = Annotated[str, Field(min_length=1, max_length=128)]
RegistryVersion = Annotated[str, Field(min_length=1, max_length=128)]

# 受限 JSON 对象/值（hashing §2.2 通用输入域；递归只含 null/布尔/
# I-JSON 安全整数/有限 binary64/字符串/数组/对象）。PEP 695 惰性别名
# （隐式递归旧式 TypeAlias 在求值期自爆；pydantic 2.13 走别名名解析）。
# B3 整改（domain §2.1 值规则列）：各标量分支挂 AfterValidator 递归执法
# 安全整数域 ±(2^53−1)、有限 binary64、合法 Unicode（lone surrogate 拒）；
# strict TypeAdapter 与 model_validate_json 两路径同生效。
_JSON_SAFE_INT_MAX = 2**53 - 1


def _require_safe_json_int(value: int) -> int:
    if -_JSON_SAFE_INT_MAX <= value <= _JSON_SAFE_INT_MAX:
        return value
    raise ValueError(f"整数超 I-JSON 安全域 ±{_JSON_SAFE_INT_MAX}")


def _require_plain_float(value: object) -> float:
    """挡 lax 联合回退：超安全域 int 不得经 float 分支隐式转 double 通过。"""
    if isinstance(value, float):
        return value
    raise ValueError("非 float 值不得进入 double 分支（整数走安全域 int 分支）")


def _require_finite_json_float(value: float) -> float:
    if _isfinite(value):
        return value
    raise ValueError("数值必须为有限 binary64（NaN/Infinity 拒）")


def _require_utf8_json_str(value: str) -> str:
    if value.isascii() or not any("\ud800" <= ch <= "\udfff" for ch in value):
        return value
    raise ValueError("字符串含 lone surrogate（必须可严格编码 UTF-8）")


type JsonObject = dict[str, JsonValue]
type JsonValue = (
    bool
    | Annotated[int, AfterValidator(_require_safe_json_int)]
    | Annotated[
        float,
        BeforeValidator(_require_plain_float),
        AfterValidator(_require_finite_json_float),
    ]
    | Annotated[str, AfterValidator(_require_utf8_json_str)]
    | list[JsonValue]
    | JsonObject
    | None
)


class FrozenMapping[K, V](dict[K, V]):
    """深不可变映射（§12.4.2）：dict 子类冻结全部变更入口。

    pydantic 按 dict schema 校验键值后以本类包裹（见核心 schema 钩子）；
    序列化（model_dump）等同普通 dict，JSON Schema 等同 object。构造仅经
    校验路径或显式 FrozenMapping(mapping)；创建后任何变更入口抛 TypeError。
    """

    __slots__ = ()

    def _frozen(self, *args: object) -> None:
        raise TypeError("FrozenMapping 创建后不可变（domain-schemas §12.4.2）")

    __setitem__ = _frozen
    __delitem__ = _frozen
    clear = _frozen
    pop = _frozen  # type: ignore[assignment]
    popitem = _frozen  # type: ignore[assignment]
    setdefault = _frozen  # type: ignore[assignment]
    update = _frozen
    __ior__ = _frozen  # type: ignore[assignment]  # S6-R B1：|= 原地合并同封禁

    @classmethod
    def __get_pydantic_core_schema__(
        cls, source_type: Any, handler: Any
    ) -> core_schema.CoreSchema:
        args = get_args(source_type)
        key_schema = handler(args[0]) if args else handler(Any)
        value_schema = handler(args[1]) if args else handler(Any)
        return core_schema.no_info_after_validator_function(
            cls, core_schema.dict_schema(keys_schema=key_schema, values_schema=value_schema)
        )


# ── 深冻结机制（S6-R B1 整改；§12.4.2）──────────────────────────────────
# 两条装载配方（rework-spec §2.3；探针在案，不得混用）：
#   ①强类型容器字段：BeforeValidator(_freeze_sequence)（list→tuple 规整，
#     元素交由字段自身 schema 校验；strict 下 Python list/tuple 与 JSON
#     数组均装载，dump 仍数组）；
#   ②JSON 值字段（JsonValue/JsonObject 注解）：AfterValidator 深冻结存储
#     ＋PlainSerializer 序列化前复原普通 list/dict——model_dump(mode="json")
#     与 model_dump_json 双路径零新增序列化警告（逐例 catch warnings 断言，
#     禁 filter 屏蔽）。
# 显式基类调用（dict.__setitem__）与 object.__setattr__ 式解释器级故意绕过
# 属界外（非对抗性可信内部调用方威胁模型；随 C-21 收口登记）。


def _freeze_sequence(value: object) -> object:
    """配方①装载前规整：顶层 list→tuple；其余输入（tuple/None/标量）透传。"""
    return tuple(value) if isinstance(value, list) else value


#: 配方①共享别名（元素强类型的不可变序列：字符串/安全整数两型）
_FrozenStrSeq = Annotated[tuple[str, ...], BeforeValidator(_freeze_sequence)]
_FrozenIntSeq = Annotated[tuple[int, ...], BeforeValidator(_freeze_sequence)]


def _freeze_json_value(value: object) -> object:
    """配方②校验后递归深冻结：dict→FrozenMapping、list→tuple。"""
    if isinstance(value, dict):
        return FrozenMapping({k: _freeze_json_value(v) for k, v in value.items()})
    if isinstance(value, list):
        return tuple(_freeze_json_value(v) for v in value)
    return value


def _thaw_json_value(value: object) -> object:
    """配方②序列化前递归复原普通容器：FrozenMapping→dict、tuple→list。"""
    if isinstance(value, FrozenMapping):
        return {k: _thaw_json_value(v) for k, v in value.items()}
    if isinstance(value, tuple):
        return [_thaw_json_value(v) for v in value]
    return value


FrozenJsonValue = Annotated[
    JsonValue,
    AfterValidator(_freeze_json_value),
    PlainSerializer(_thaw_json_value, return_type=JsonValue),
]
FrozenJsonObject = Annotated[
    JsonObject,
    AfterValidator(_freeze_json_value),
    PlainSerializer(_thaw_json_value, return_type=JsonObject),
]
_FrozenScalarMap = Annotated[
    FrozenMapping[str, Any],
    AfterValidator(_freeze_json_value),
    PlainSerializer(_thaw_json_value, return_type=FrozenMapping),
]


class StrictFrozenModel(BaseModel):
    """严格不可变基座（§12.2/§12.4）：extra=forbid＋frozen＋strict。"""

    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)


class StrictMutableModel(BaseModel):
    """严格可变基座（§12.4.3 可变例外）：extra=forbid＋strict＋validate_assignment。"""

    model_config = ConfigDict(extra="forbid", strict=True, validate_assignment=True)


class DesignRevisionRef(StrictFrozenModel):
    """DesignRevision 显式引用（§3.7）：ID 只作显式索引，process_hash 防浮动读取。"""

    design_revision_id: Id
    design_id: Id
    revision: Annotated[int, Field(ge=1)]
    process_hash: HashHex


class CaseVersionRef(StrictFrozenModel):
    """CaseVersion 显式引用（§3.7）。"""

    case_version_id: Id
    case_id: Id
    revision: Annotated[int, Field(ge=1)]
    case_hash: HashHex


class SiteLayoutRef(StrictFrozenModel):
    """SiteLayout 显式引用（§3.7；X-25 三字段正典）。"""

    layout_id: Id
    revision: Annotated[int, Field(ge=1)]
    layout_hash: HashHex


class ConditionPlanRef(StrictFrozenModel):
    """ConditionPlan 共享引用（§3.7）：owner_run_id 仅解析，condition_hash 防漂移。"""

    owner_run_id: Id
    condition_hash: HashHex


class VersionedSpecRef(StrictFrozenModel):
    """版本化规格引用（§5.3）：spec_hash 防 VersionedSpec 内容漂移。"""

    spec_key: Annotated[str, StringConstraints(min_length=1)]
    version: Version
    spec_hash: HashHex
