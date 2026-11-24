"""按注册表校验 DesignRevision 的 JSON 载荷（WP1 S3a；S4a2 第二提交自 municipal.py 拆出）。

输入:  registry（实现 UnitRegistry Protocol）＋DesignRevision 的 JSON 载荷
       （已解析对象 Mapping[str, JsonValue]）
输出:  validate_design_revision（构造出的不可变 DesignRevision；多实例身份与
       边端口校验）
"""

# ══════════════════════════════════════════════════════════════════
# 规格说明（WP1-b1 S3a，2026-11-23；registry §1.1/§1.2/§5/§7；events
#   §5.2/§5.2.1；主控裁定 C-10；拆分见 C-13 第 7 条）
#
# 【公开接口】1 名（TOML 登记；check_structure 双向校验）
#   validate_design_revision(registry, payload)：纯函数；payload＝DesignRevision
#     的 JSON 载荷（已解析对象 Mapping[str, JsonValue]），返回构造出的不可变
#     DesignRevision（不改写入参）。registry 入参为 UnitRegistry Protocol，
#     不依赖 MunicipalRegistry 具体类。
#
# 【行为规格】
#   R7 validate_design_revision 判定次序（主控裁定 C-10.10）：
#      ① 模型前扫描：payload 的 instances 为列表时，逐项取 Mapping 条目的字符串
#         instance_id，重复 → duplicate_instance_id（path＝instances/<i>/
#         instance_id，i＝重复出现的那一项）；其余形状不合规不在本步自判。
#      ② 严格模型校验，构造不可变 DesignRevision：形状非法（缺键/非 Mapping
#         条目/instance_id 非法/边端点悬空等）自然落 pydantic ValidationError。
#      ③ 注册表判定：版本未知 → unknown_registry_version；类型未注册 →
#         unknown_unit_type（按实例序）；边端口缺失/方向不符（源须 OUT、目标
#         须 IN）→ instance_type_mismatch（按边序）。
#      stream_type↔fluid 映射与边界匹配无契约，本函数不判。
#   R8 形状非法自然落 pydantic ValidationError；不可解析自然落
#      CanonicalizationError——均不吞、不改包。
#
# 【错误码映射】（全部取自 error_catalog 既有枚举，零新增）
#   duplicate_instance_id＝R7 第 ① 步；unknown_registry_version／
#   unknown_unit_type＝R7 第 ③ 步（同码转换再抛：补实例字段路径
#   instances/<i>/registry_version 或 instances/<i>/unit_type）；
#   instance_type_mismatch＝R7 第 ③ 步（path＝edges/<i>/source_port 或
#   edges/<i>/target_port）。message 不含本地绝对路径。边端点悬空等载荷形状
#   非法＝L0 ValidationError，不是本模块的带码拒绝。
#
# 【依赖】L1 只向下依赖 L0（contracts/design_schema/error_catalog/schema_common/
#   unit_registry）；不 import quantity_policies、
#   旧 discover_units/UNIT_LINES。同包兄弟恰为 waterprint.registry.municipal_package
#   （包内私有 import，主控裁定 A）：RegistryError、_tupleize。本模块不 import
#   waterprint.registry.municipal（不依赖 MunicipalRegistry 具体类）。
#
# 【测试要求】tests/registry/test_municipal_design_revision.py（多实例身份与
#   边端口；镜像件）。
# 【参照】registry-boundary §1.1.1/§1.2/§5；events §5.2/§5.2.1；test-plan §2.8
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, cast

from waterprint.contracts.design_schema import DesignRevision
from waterprint.contracts.error_catalog import ErrorCode
from waterprint.contracts.schema_common import JsonValue
from waterprint.contracts.unit_registry import UnitTypeDefinition
from waterprint.registry.municipal_package import RegistryError, _tupleize

if TYPE_CHECKING:  # UnitRegistry 仅供类型标注（运行期不可达，不入 import 闭包）
    from waterprint.contracts.unit_registry import UnitRegistry

__all__ = ["validate_design_revision"]


def _reject_duplicate_instance_ids(payload: object) -> None:
    """模型前扫描（R7 第 1 步）：载荷为 Mapping 且 instances 为列表时，字符串
    instance_id 重复即带码拒绝。

    只判字符串形态（Id 类型为字符串）；载荷非 Mapping、缺键、非 Mapping 条目、
    非字符串 instance_id 等形状不合规不在本步自判，交由随后的严格模型校验。
    """
    instances = payload.get("instances") if isinstance(payload, Mapping) else None
    if not isinstance(instances, list):
        return
    seen: set[str] = set()
    for index, instance in enumerate(instances):
        instance_id = instance.get("instance_id") if isinstance(instance, Mapping) else None
        if not isinstance(instance_id, str):
            continue
        if instance_id in seen:
            raise RegistryError(
                ErrorCode.DUPLICATE_INSTANCE_ID,
                f"instance_id {instance_id!r} 在 DesignRevision 内重复",
                f"instances/{index}/instance_id",
            )
        seen.add(instance_id)


def validate_design_revision(
    registry: UnitRegistry, payload: Mapping[str, JsonValue]
) -> DesignRevision:
    """按注册表校验 DesignRevision 的 JSON 载荷并构造不可变模型（R7）；不改写入参。"""
    _reject_duplicate_instance_ids(payload)
    revision = DesignRevision.model_validate(cast(dict[str, object], _tupleize(payload)))
    definitions: dict[str, UnitTypeDefinition] = {}
    for index, instance in enumerate(revision.instances):
        try:
            definitions[instance.instance_id] = registry.get(
                instance.unit_type, registry_version=revision.registry_version
            )
        except RegistryError as error:  # 同码转换再抛：补实例字段路径
            is_version = error.code is ErrorCode.UNKNOWN_REGISTRY_VERSION
            field_name = "registry_version" if is_version else "unit_type"
            raise RegistryError(
                error.code, error.message, f"instances/{index}/{field_name}"
            ) from error
    for index, edge in enumerate(revision.edges):  # 端点悬空已由 L0 模型校验拒绝
        endpoints = (
            (edge.source_instance_id, edge.source_port, "OUT", "source"),
            (edge.target_instance_id, edge.target_port, "IN", "target"),
        )
        for instance_id, port_id, direction, role in endpoints:
            definition = definitions[instance_id]
            port = next((item for item in definition.ports if item.port_id == port_id), None)
            if port is None:
                raise RegistryError(
                    ErrorCode.INSTANCE_TYPE_MISMATCH,
                    f"边 {edge.edge_id!r} 的 {role}_port {port_id!r} 不在实例 "
                    f"{instance_id!r} 的类型 {definition.unit_type!r} 的端口定义中",
                    f"edges/{index}/{role}_port",
                )
            if port.direction != direction:
                raise RegistryError(
                    ErrorCode.INSTANCE_TYPE_MISMATCH,
                    f"边 {edge.edge_id!r} 的 {role}_port {port_id!r} 方向不符"
                    f"（{definition.unit_type!r}.{port_id} 为 {port.direction}；"
                    "边源须 OUT、目标须 IN）",
                    f"edges/{index}/{role}_port",
                )
    return revision
