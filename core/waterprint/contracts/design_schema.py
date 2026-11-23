"""Project、ProcessDesign、DesignRevision、实例、边、边界与方法选择（WP1 S2a）。

输入:  domain-schemas §3.1～§3.2（Project/ProcessDesign）、§4～§4.4
       （DesignRevision/UnitInstance/InstallationScale/ProcessEdge/
       BoundaryDefinition/MethodSelection）、§12.4（不可变性）
输出:  Project/ProcessDesign 可变聚合；ParameterValue 四分支别名；
       UnitInstanceRef/UnitInstance/InstallationScale/ProcessEdge/
       BoundaryDefinition/BoundaryMetric/BoundaryPort/MethodSelection/
       DesignRevision 严格模型
"""

# ══════════════════════════════════════════════════════════════════
# 规格说明（WP1-b1 S2a，2026-11-23；domain §3.1～§4.4/§6/§12.4）
#
# 【公开接口】12 名（TOML 登记；check_structure 双向校验）
#   Project/ProcessDesign：五主对象中的可变聚合（§12.4.3 可变例外）——
#     StrictMutableModel（extra=forbid＋strict＋validate_assignment）。
#   ParameterValue＝EngineeringQuantity|string|boolean|int（§4.1 a6 四
#     分支，PEP 695 别名）；int 只承载严格整数，连续工程数值必须用
#     EngineeringQuantity（不得以 int 冒充）。
#   UnitInstanceRef{unit_type,instance_id}：registry §5.1 代码块（复合
#     标识；落点=本文件，registry-boundary 注记在案）。
#   UnitInstance/InstallationScale/ProcessEdge/BoundaryDefinition/
#     BoundaryMetric/BoundaryPort/MethodSelection：§4.1～§4.4 字段表逐
#     字段，全部 frozen 深不可变（§12.4.1/§12.4.5）。
#   DesignRevision：§4 字段表 15 字段，frozen；嵌套容器 tuple/FrozenMapping。
#
# 【行为规格】
#   R1 全模型 extra=forbid＋strict；frozen 面=DesignRevision 及全部嵌套
#      值对象（§12.4.1）；判别/枚举字段（direction/target_type 等）必填
#      禁 default（IP-D07）。
#   R2 DesignRevision 交叉校验（§12.2 第 6 条）：instance_id 唯一；各实例
#      registry_version 等于本版本 registry_version（§4.1）；边端点命中
#      instances[].instance_id（§4.2）；edge_id 唯一；boundary_id 与
#      boundary_key 各自唯一（§4.3）；method_key 唯一（§4）。
#   R3 深不可变（§12.4.2）：list/dict 字段一律 tuple/FrozenMapping；
#      嵌套对象同 frozen（改 instances[0].installation 即契约失败）。
#   R4 可空不等于可省略：head_revision 等可空字段必填（§12.2.2）。
#   R5 依赖仅 L0 下游：schema_common/engineering_quantity/unit_registry。
#
# 【测试要求】tests/contracts/test_design_schema.py（镜像件）。
# 【参照】domain-schemas §3.1～§4.4/§6/§12；registry §5.1
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import Field, StringConstraints, model_validator

from waterprint.contracts.engineering_quantity import EngineeringQuantity
from waterprint.contracts.schema_common import (
    FrozenMapping,
    HashHex,
    Id,
    RegistryVersion,
    SchemaVersion,
    StrictFrozenModel,
    StrictMutableModel,
    Timestamp,
    Version,
)
from waterprint.contracts.unit_registry import InstanceId, UnitType

__all__ = [
    "BoundaryDefinition",
    "BoundaryMetric",
    "BoundaryPort",
    "DesignRevision",
    "InstallationScale",
    "MethodSelection",
    "ParameterValue",
    "ProcessDesign",
    "ProcessEdge",
    "Project",
    "UnitInstance",
    "UnitInstanceRef",
]

type ParameterValue = EngineeringQuantity | str | bool | int

_NonEmpty = Annotated[str, StringConstraints(min_length=1)]


class Project(StrictMutableModel):
    """逻辑工作空间与显式索引（§3.1）：不含当前/最近结果槽。"""

    schema_version: SchemaVersion
    project_id: Id
    label_zh: _NonEmpty
    created_at: Timestamp
    updated_at: Timestamp
    design_ids: list[Id]
    case_ids: list[Id]
    layout_ids: list[Id]
    run_ids: list[Id]
    ai_session_ids: list[Id]
    artifact_ids: list[Id]


class ProcessDesign(StrictMutableModel):
    """稳定设计身份与版本头（§3.2）：head_revision 是版本头，不是结果 latest。"""

    schema_version: SchemaVersion
    design_id: Id
    project_id: Id
    label_zh: _NonEmpty
    design_revision_ids: list[Id]
    head_revision: int | None
    created_at: Timestamp
    updated_at: Timestamp

    @model_validator(mode="after")
    def _check_head(self) -> ProcessDesign:
        if self.head_revision is not None and self.head_revision < 1:
            raise ValueError("head_revision 为正整数或 null")
        return self


class UnitInstanceRef(StrictFrozenModel):
    """复合实例标识（registry §5.1 代码块）：类型分量＋实例分量。"""

    unit_type: UnitType
    instance_id: InstanceId


class InstallationScale(StrictFrozenModel):
    """实际安装规模（§4.1）：n−1 不改写本对象（§7.3 第 5 条）。"""

    counts: FrozenMapping[str, Annotated[int, Field(ge=1)]]
    dimensions: FrozenMapping[str, EngineeringQuantity]


class UnitInstance(StrictFrozenModel):
    """图节点实例（§4.1）：instance_id 本 DesignRevision 内唯一。"""

    instance_id: Id
    unit_type: UnitType
    registry_version: RegistryVersion
    label_zh: _NonEmpty
    parameters: FrozenMapping[str, ParameterValue]
    installation: InstallationScale


class ProcessEdge(StrictFrozenModel):
    """图拓扑边（§4.2）：端点用 instance_id，不以 unit_type 代替。"""

    edge_id: Id
    source_instance_id: Id
    source_port: str
    target_instance_id: Id
    target_port: str
    stream_type: str


class BoundaryMetric(StrictFrozenModel):
    """边界所需指标（§4.3）：签名包含单位，label 不入签名（§6.1）。"""

    metric_key: str
    unit: str
    label_zh: _NonEmpty


class BoundaryPort(StrictFrozenModel):
    """边界与图端口的语义连接（§4.3）：受控角色键，非自由文本。"""

    port_key: str
    stream_type: str
    role: str


class BoundaryDefinition(StrictFrozenModel):
    """边界接口定义（§4.3）：只定义接口，不含数值。"""

    boundary_id: Id
    boundary_key: str
    direction: Literal["influent", "effluent"]
    required_metrics: tuple[BoundaryMetric, ...]
    ports: tuple[BoundaryPort, ...]

    @model_validator(mode="after")
    def _check_shape(self) -> BoundaryDefinition:
        metric_keys = [metric.metric_key for metric in self.required_metrics]
        if len(metric_keys) != len(set(metric_keys)):
            raise ValueError("required_metrics.metric_key 必须唯一")
        if not self.ports:
            raise ValueError("ports 为非空数组（§4.3）")
        return self


class MethodSelection(StrictFrozenModel):
    """方法选择（§4.4）：固定版本与选择摘要；执行内容由 DependencyVersionRef 绑定。"""

    method_key: str
    method_version: Version
    method_hash: HashHex


class DesignRevision(StrictFrozenModel):
    """不可变工艺版本（§4）：具体数值只归 CaseVersion；公式经版本化引用绑定。"""

    schema_version: SchemaVersion
    design_revision_id: Id
    design_id: Id
    project_id: Id
    revision: Annotated[int, Field(ge=1)]
    created_at: Timestamp
    process_hash: HashHex
    registry_version: RegistryVersion
    instances: tuple[UnitInstance, ...]
    edges: tuple[ProcessEdge, ...]
    boundaries: tuple[BoundaryDefinition, ...]
    boundary_signature: HashHex
    process_assumptions: FrozenMapping[str, ParameterValue]
    method_selections: tuple[MethodSelection, ...]

    @model_validator(mode="after")
    def _check_graph_and_uniqueness(self) -> DesignRevision:
        instance_ids = {unit.instance_id for unit in self.instances}
        if len(instance_ids) != len(self.instances):
            raise ValueError("instances.instance_id 必须唯一")
        edge_ids = [edge.edge_id for edge in self.edges]
        if len(edge_ids) != len(set(edge_ids)):
            raise ValueError("edges.edge_id 必须唯一")
        for edge in self.edges:
            for endpoint in (edge.source_instance_id, edge.target_instance_id):
                if endpoint not in instance_ids:
                    raise ValueError(f"边端点必须命中 instances[].instance_id：{endpoint}")
        boundary_ids = [boundary.boundary_id for boundary in self.boundaries]
        boundary_keys = [boundary.boundary_key for boundary in self.boundaries]
        if len(boundary_ids) != len(set(boundary_ids)):
            raise ValueError("boundaries.boundary_id 必须唯一")
        if len(boundary_keys) != len(set(boundary_keys)):
            raise ValueError("boundaries.boundary_key 必须唯一")
        method_keys = [method.method_key for method in self.method_selections]
        if len(method_keys) != len(set(method_keys)):
            raise ValueError("method_selections.method_key 必须唯一")
        for unit in self.instances:
            if unit.registry_version != self.registry_version:
                raise ValueError(
                    "instances[].registry_version 必须等于 DesignRevision.registry_version"
                )
        return self
