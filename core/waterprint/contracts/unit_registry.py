"""注册身份、UnitTypeDefinition 与 UnitRegistry Protocol（WP1 S2a）。

输入:  registry-boundary §1.1（职责）、§5.1（类型形状代码块）、§1.1.1
       （结构目录口径）；hashing §5.6（unit_definition_hash 前像归属）
输出:  UnitType/InstanceId/RegistryVersion（schema_common 定义、本文件
       __all__ 再导出）；PendingSpecRef/UnitTypeDescriptor/UnitPort/
       UnitSourceRef/UnitTypeDefinition 严格模型；UnitRegistry Protocol
"""

# ══════════════════════════════════════════════════════════════════
# 规格说明（WP1-b1 S2a，2026-11-23；registry §1.1/§5.1；C-06 六组正典）
#
# 【公开接口】9 名（TOML 登记；check_structure 双向校验）
#   UnitType/InstanceId/RegistryVersion：注册身份注解（registry §5.1
#     代码块 min_length=1/max_length=128）——定义于 schema_common（长度
#     边界落其数值声明面白名单），本文件 __all__ 显式再导出。
#   PendingSpecRef{ref_kind,expected_spec_kind,expected_spec_key,status,
#     since}：恰五键严格 ADT（registry §5.1 a6 r2）；expected_spec_key
#     =null 仅表示尚未分配预期规格键；无 version/spec_hash，不得冒充
#     VersionedSpecRef；不得进入 evaluation_hash/actual_dependency_index/
#     正式规范依赖闭包。
#   UnitTypeDescriptor{unit_type,registry_version,business_line,
#     definition_status,label_zh,unit_definition_hash}：§5.1 代码块逐字段；
#     unit_definition_hash 收紧为 HashHex（SHA-256 hex，hashing §5.6）。
#   UnitTypeDefinition：C-06（2026-11-23）六组正典＝descriptor 六字段＋
#     四类规格引用槽（parameter/formula/constraint/condition_mapping，
#     PendingSpecRef/VersionedSpecRef 判别，与 definition_status 一致、
#     同一版本不得混用）＋端口结构槽（非规格引用、无 pending 形态——
#     municipal-structure-1.0 承载真实端口结构）＋来源引用槽（非规格
#     引用、指向 standards-register 登记号体系、可为空表）。
#   UnitPort{port_id,fluid,direction}：C-06 从旧 manifest 真实端口声明
#     逐字推导（最小=稳定 port_id＋方向＋既有流股类别词；fluid∈
#     WATER/SLUDGE、direction∈IN/OUT 沿用旧词表，不新造业务语义）；
#     port_id 在定义内唯一。
#   UnitSourceRef{source_id,clause}：C-06 最小形状（source_id＋可选条款
#     定位）；实现定稿建议名，报主控追认。
#   UnitRegistry Protocol：get(unit_type,*,registry_version)/list(*,
#     registry_version)——无默认版本、禁止隐式 latest（§5.2 行为不变量）。
#
# 【行为规格】
#   R1 全模型 extra=forbid＋frozen＋strict（§5.1 代码块 ConfigDict 同款）。
#   R2 definition_status=pending ⇒ 四类规格槽只装 PendingSpecRef 且
#      expected_spec_kind 与槽位一致；resolved ⇒ 只装 VersionedSpecRef。
#   R3 PendingSpecRef.since 为真实日期（date）；expected_spec_key 非 null
#      时非空。
#   R4 判别字段（ref_kind/expected_spec_kind/status/business_line/
#      definition_status/fluid/direction）全部必填、无 default。
#   R5 零存储：Protocol 与模型仅契约面；装载器归 registry/municipal（S3）。
#
# 【测试要求】tests/contracts/test_unit_registry.py（镜像件；往返/判别/
#   pending-resolved 混装拒绝/端口唯一性）。
# 【参照】registry-boundary §1.1/§1.1.1/§5；hashing §5.6；integration-
#   notes §7.9（C-06）
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

from typing import Annotated, Literal, Protocol

from pydantic import StringConstraints, model_validator

from waterprint.contracts.schema_common import (
    Date,
    HashHex,
    InstanceId,  # 再导出（TOML 登记导出面）
    RegistryVersion,
    StrictFrozenModel,
    UnitType,
    VersionedSpecRef,
)

__all__ = [
    "InstanceId",
    "PendingSpecRef",
    "RegistryVersion",
    "UnitPort",
    "UnitRegistry",
    "UnitSourceRef",
    "UnitType",
    "UnitTypeDefinition",
    "UnitTypeDescriptor",
]


class PendingSpecRef(StrictFrozenModel):
    """待填规格引用（registry §5.1 a6 r2）：恰五键；不得冒充 VersionedSpecRef。"""

    ref_kind: Literal["PendingSpecRef"]
    expected_spec_kind: Literal["formula", "constraint", "parameter", "condition_mapping"]
    expected_spec_key: str | None
    status: Literal["pending_formal_text"]
    since: Date  # ISO 日历日期（registry §5.1 date 的字符串标量形态，strict 往返友好）

    @model_validator(mode="after")
    def _check_keys(self) -> PendingSpecRef:
        if self.expected_spec_key == "":
            raise ValueError("expected_spec_key 非 null 时必须指向明确的待填规格槽（非空）")
        return self


_SpecRef = VersionedSpecRef | PendingSpecRef


class UnitTypeDescriptor(StrictFrozenModel):
    """单元类型描述符（registry §5.1 代码块）：目录/摘要展示的冻结字段。"""

    unit_type: UnitType
    registry_version: RegistryVersion
    business_line: Literal["municipal"]
    definition_status: Literal["pending", "resolved"]
    label_zh: Annotated[str, StringConstraints(min_length=1)]
    unit_definition_hash: HashHex


class UnitPort(StrictFrozenModel):
    """单元端口结构声明（C-06）：旧 manifest 真实端口声明逐字推导，零新语义。"""

    port_id: Annotated[str, StringConstraints(min_length=1)]
    fluid: Literal["WATER", "SLUDGE"]
    direction: Literal["IN", "OUT"]


class UnitSourceRef(StrictFrozenModel):
    """定义来源引用（C-06 最小形状）：指向 standards-register 登记号体系。"""

    source_id: Annotated[str, StringConstraints(min_length=1)]
    clause: str | None


class UnitTypeDefinition(UnitTypeDescriptor):
    """版本化单元类型定义（registry §5.1＋C-06 六组正典）。

    definition_status 与规格引用槽形状一致（R2）：municipal-structure-1.0
    全部 pending（PendingSpecRef 五键入 unit_definition_hash 前像，hashing
    §5.6）；WP3 填实的新 registry_version 用 resolved＋VersionedSpecRef。
    """

    parameter_spec_refs: tuple[_SpecRef, ...]
    formula_spec_refs: tuple[_SpecRef, ...]
    constraint_spec_refs: tuple[_SpecRef, ...]
    condition_mapping_spec_refs: tuple[_SpecRef, ...]
    ports: tuple[UnitPort, ...]
    source_refs: tuple[UnitSourceRef, ...]

    @model_validator(mode="after")
    def _check_reference_shapes(self) -> UnitTypeDefinition:
        slots: tuple[tuple[str, str, tuple[_SpecRef, ...]], ...] = (
            ("parameter", "parameter_spec_refs", self.parameter_spec_refs),
            ("formula", "formula_spec_refs", self.formula_spec_refs),
            ("constraint", "constraint_spec_refs", self.constraint_spec_refs),
            (
                "condition_mapping",
                "condition_mapping_spec_refs",
                self.condition_mapping_spec_refs,
            ),
        )
        for kind, field_name, refs in slots:
            for ref in refs:
                if self.definition_status == "pending":
                    if not isinstance(ref, PendingSpecRef):
                        raise ValueError(
                            f"definition_status=pending 时 {field_name} 只能装 "
                            "PendingSpecRef（不得混用 VersionedSpecRef）"
                        )
                    if ref.expected_spec_kind != kind:
                        raise ValueError(
                            f"{field_name} 条目的 expected_spec_kind 应为 {kind!r}："
                            f"{ref.expected_spec_kind!r}"
                        )
                elif not isinstance(ref, VersionedSpecRef):
                    raise ValueError(
                        f"definition_status=resolved 时 {field_name} 只能装 "
                        "VersionedSpecRef（不得混用 PendingSpecRef）"
                    )
        port_ids = [port.port_id for port in self.ports]
        if len(port_ids) != len(set(port_ids)):
            raise ValueError(f"ports.port_id 在定义内必须唯一：{port_ids!r}")
        return self


class UnitRegistry(Protocol):
    """版本化单元注册表接口（registry §5.1/§5.2）：无默认版本，禁隐式 latest。"""

    def get(
        self, unit_type: UnitType, *, registry_version: RegistryVersion
    ) -> UnitTypeDefinition: ...

    def list(
        self, *, registry_version: RegistryVersion
    ) -> tuple[UnitTypeDescriptor, ...]: ...
