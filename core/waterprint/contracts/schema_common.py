"""通用标量、严格模型基座、深不可变容器、共享版本引用与游标（WP1 S1）。

输入:  domain-schemas §2 通用标量/§3.7 与 §5.3 版本引用值对象/§12 dump-load 契约
输出:  Id/HashHex/Timestamp/Date/SchemaVersion/Version/Cursor 标量注解类型；
       JsonObject/JsonValue 受限 JSON 类型；DesignRevisionRef/CaseVersionRef/
       SiteLayoutRef/ConditionPlanRef/VersionedSpecRef 不可变引用值对象
"""

# ══════════════════════════════════════════════════════════════════
# 规格说明（WP1-b1 S1，2026-11-23；domain-schemas §2/§3.7/§5.3/§12）
#
# 【公开接口】14 名（TOML 登记=计划导出名；check_structure 双向校验）
#   标量注解：Id（UUIDv4 小写连字符）、HashHex（64 位小写 hex）、
#     Timestamp（RFC 3339 UTC，六位小数秒，Z 后缀）、Date（YYYY-MM-DD）、
#     SchemaVersion（major.minor.patch）、Version（非空，保留登记方形态）、
#     Cursor（非空不透明游标）、JsonObject/JsonValue（受限 JSON 递归类型，
#     接受条件=hashing §2.2 通用输入域）。
#   引用值对象（§3.7/§5.3 字段表逐字段）：
#     DesignRevisionRef{design_revision_id,design_id,revision,process_hash}、
#     CaseVersionRef{case_version_id,case_id,revision,case_hash}、
#     SiteLayoutRef{layout_id,revision,layout_hash}、
#     ConditionPlanRef{owner_run_id,condition_hash}、
#     VersionedSpecRef{spec_key,version,spec_hash}。
#
# 【行为规格】
#   R1 严格模型基座（§12.2/§12.4）：本文件全部模型 extra=forbid＋frozen＋
#      strict——未知字段拒绝、可空不等于可省略（必填缺失报错）、字段不可
#      重赋值、字符串不隐式转 int/bool。基座以私有 _StrictFrozenModel
#      承载：公开类型名契约未给（domain §12.4 只给行为约束），命名留
#      S2 消费面定稿时报主控裁定（C-03 §7.6.3，不虚构）。
#   R2 深不可变容器（§12.4）：本批模型无 list/dict 字段（引用值对象全
#      标量），基座 frozen 已足；容器封装随首个带容器字段的模型批定名。
#   R3 Id=UUIDv4 小写（版本位 4、变体位 89ab）；【建议】级校验落正则。
#   R4 判别字段必填禁 default（implementation-plan §1.1 硬约束 2）：
#      本文件无判别联合；全部字段必填。
#   R5 零内部依赖（L0 基座，仅标准库+pydantic）。
#
# 【测试要求】tests/contracts/test_schema_common_v2.py（往返/拒绝/frozen）。
# 【参照】domain-schemas §2/§3.7/§5.3/§12；hashing §2.2
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

__all__ = [
    "CaseVersionRef",
    "ConditionPlanRef",
    "Cursor",
    "Date",
    "DesignRevisionRef",
    "HashHex",
    "Id",
    "JsonObject",
    "JsonValue",
    "SchemaVersion",
    "SiteLayoutRef",
    "Timestamp",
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
Timestamp = Annotated[
    str, StringConstraints(pattern=r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{6}Z$")
]
Date = Annotated[str, StringConstraints(pattern=r"^\d{4}-\d{2}-\d{2}$")]
SchemaVersion = Annotated[str, StringConstraints(pattern=r"^\d+\.\d+\.\d+$")]
Version = Annotated[str, StringConstraints(min_length=1)]
Cursor = Annotated[str, StringConstraints(min_length=1)]

# 受限 JSON 对象/值（hashing §2.2 通用输入域；递归只含 null/布尔/
# I-JSON 安全整数/有限 binary64/字符串/数组/对象）。PEP 695 惰性别名
# （隐式递归旧式 TypeAlias 在求值期自爆；pydantic 2.13 走别名名解析）。
type JsonObject = dict[str, JsonValue]
type JsonValue = bool | int | float | str | list[JsonValue] | JsonObject | None

class _StrictFrozenModel(BaseModel):
    """严格不可变基座（R1）：extra=forbid＋frozen＋strict（私有，R5 注记）。"""

    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)


class DesignRevisionRef(_StrictFrozenModel):
    """DesignRevision 显式引用（§3.7）：ID 只作显式索引，process_hash 防浮动读取。"""

    design_revision_id: Id
    design_id: Id
    revision: Annotated[int, Field(ge=1)]
    process_hash: HashHex


class CaseVersionRef(_StrictFrozenModel):
    """CaseVersion 显式引用（§3.7）。"""

    case_version_id: Id
    case_id: Id
    revision: Annotated[int, Field(ge=1)]
    case_hash: HashHex


class SiteLayoutRef(_StrictFrozenModel):
    """SiteLayout 显式引用（§3.7；X-25 三字段正典）。"""

    layout_id: Id
    revision: Annotated[int, Field(ge=1)]
    layout_hash: HashHex


class ConditionPlanRef(_StrictFrozenModel):
    """ConditionPlan 共享引用（§3.7）：owner_run_id 仅解析，condition_hash 防漂移。"""

    owner_run_id: Id
    condition_hash: HashHex


class VersionedSpecRef(_StrictFrozenModel):
    """版本化规格引用（§5.3）：spec_hash 防 VersionedSpec 内容漂移。"""

    spec_key: Annotated[str, StringConstraints(min_length=1)]
    version: Version
    spec_hash: HashHex
