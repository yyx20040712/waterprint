"""municipal 注册端口（ADR-043 唯一孔位）：装载快照、校验设计修订、取已登记 policy。

输入:  显式数据包 manifest 路径（data/municipal/manifest.json——显式路径入参，
       无环境回退、无目录扫描）；DesignRevision JSON 载荷；policy 引用
输出:  MunicipalRegistryPort（registry/registry_version/policy_source/
       validate_design/resolved_policy）；RegistryError 原样公开传播（不吞、
       不改包、不在 server 重写 registry 校验逻辑）
"""

# ══════════════════════════════════════════════════════════════════
# 规格说明（WP2-B3 设计 §2.2/§4.3；ADR-043——镜像测试 V::publish_design_revision）
# 【UF-33 孔位】本件是 server 全仓唯一可 import waterprint.registry 的模块：
#   四条逐边显式豁免＝waterprint.registry.{municipal,municipal_design_revision,
#   municipal_package,quantity_policies}（server/pyproject.toml forbidden 契约
#   ignore_imports）；其他服务→同一模块、本件→其余 registry 子模块、legacy
#   发现/计算路径均必红（两反例实跑留证，W3 证据目录）。本件只装载、校验、
#   转公开 RegistryError、取已登记 policy——不经动态 import/调用旧 flows 绕过。
# 【装载】manifest 经 L1 municipal_package 私有读取原语（_ManifestFile 形状/
#   _read_bytes 可读性/_registered_path 路径约束——与 load_municipal_registry
#   同一单源，不重写形状规则）取绑定 registry_version 与登记文件清单；结构
#   目录经 load_municipal_registry 全量校验（摘要/版本/业务线/目录不变量）。
# 【policy 绑定】路径/摘要/实际使用字节来自同一已验 manifest 的
#   files[role=quantity_policies]（data/municipal/manifest.json:4–14）：唯一
#   登记项 → 摘要预核（原始字节 SHA-256）→ load_quantity_policies(path) 全量
#   校验 → 摘要复核（装载前后夹逼，换字节即 RegistryError 不发布）；未登记
#   的邻近候选不在扫描/装载面（显式登记路径唯一来源）。数值只采
#   resolved_policy（L1 resolve_policy：pending/缺行/版本不符拒绝）——本件不
#   凭空填 WP3 pending 系数，不缓存可变状态。
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path

from waterprint.contracts.canonical_json import hash_evidence_bytes, parse_json_strict
from waterprint.contracts.design_schema import DesignRevision
from waterprint.contracts.engineering_quantity import EngineeringQuantityPolicy, QuantityPolicyRef
from waterprint.contracts.error_catalog import ErrorCode
from waterprint.contracts.schema_common import JsonValue
from waterprint.registry.municipal import MunicipalRegistry, load_municipal_registry
from waterprint.registry.municipal_design_revision import validate_design_revision
from waterprint.registry.municipal_package import (
    RegistryError,
    _ManifestFile,
    _read_bytes,
    _registered_path,
    _tupleize,
)
from waterprint.registry.quantity_policies import (
    QuantityPolicyDocument,
    load_quantity_policies,
    resolve_policy,
)

__all__ = ["MunicipalRegistryPort"]

_POLICY_ROLE = "quantity_policies"  # manifest 登记角色（municipal_package 同名闭集成员）


class MunicipalRegistryPort:
    """municipal 注册快照与数量政策的组合装载端口（构造即全量校验，零环境面）。

    构造参数只有显式 manifest 路径；任一登记文件摘要不符/角色残缺/版本混装
    在构造期 RegistryError 拒绝（fail closed——发布前置条件，设计 §4.3）。
    """

    def __init__(self, manifest_path: Path) -> None:
        manifest_bytes = _read_bytes(Path(manifest_path), "manifest", "manifest")
        manifest = _ManifestFile.model_validate(parse_json_strict(manifest_bytes))
        self._manifest_dir = Path(manifest_path).resolve().parent
        self._registry = load_municipal_registry(
            Path(manifest_path), registry_version=manifest.registry_version
        )
        entries = [entry for entry in manifest.files if entry.role == _POLICY_ROLE]
        if len(entries) != 1:
            raise RegistryError(
                ErrorCode.VALIDATION_FAILED,
                f"manifest 须恰登记一个 quantity_policies 文件（实登 {len(entries)} 个）",
                "files",
            )
        entry = entries[0]
        pointer = "files/quantity_policies"
        self._policy_path = _registered_path(self._manifest_dir, entry.path, f"{pointer}/path")
        self._policy_digest = entry.sha256
        self._policy = self._load_policy(pointer)

    # ── 只读投影 ──────────────────────────────────────────────────
    @property
    def registry(self) -> MunicipalRegistry:
        """已装载校验的不可变注册表（R6 显式版本判定；无运行期增删）。"""
        return self._registry

    @property
    def registry_version(self) -> str:
        """绑定 registry_version（manifest 与结构目录一致的不可变整体版本）。"""
        return self._registry.registry_version

    @property
    def policy_source(self) -> tuple[str, str]:
        """已登记 policy 的（相对路径, manifest 摘要）——一致性断言取证面。"""
        return (self._policy_path.name, self._policy_digest)

    # ── policy 装载（同一已验 manifest 的三重绑定）─────────────────
    def _load_policy(self, pointer: str) -> QuantityPolicyDocument:
        """预核摘要→L1 全量校验→复核摘要（夹逼实际使用字节＝登记字节）。"""
        before = _read_bytes(self._policy_path, "登记 policy 文件", pointer)
        self._verify_policy_bytes(before, pointer)
        document = load_quantity_policies(self._policy_path)
        after = _read_bytes(self._policy_path, "登记 policy 文件", pointer)
        self._verify_policy_bytes(after, pointer)
        return document

    def _verify_policy_bytes(self, data: bytes, pointer: str) -> None:
        if hash_evidence_bytes(data) != self._policy_digest:
            raise RegistryError(
                ErrorCode.VALIDATION_FAILED,
                "登记 policy 文件摘要不符（实际字节 ≠ manifest 登记摘要——换字节不发布）",
                f"{pointer}/sha256",
            )

    # ── 校验与取值面 ──────────────────────────────────────────────
    def validate_design(self, payload: Mapping[str, JsonValue]) -> DesignRevision:
        """按注册表校验 DesignRevision 载荷并构造不可变模型（L1 R7 判定次序）。

        未知 registry/type、重复 instance_id、边端口缺失/方向不符、形状非法
        分别以 RegistryError / L0 ValidationError 公开拒绝；不改写入参。
        版本绑定核经注册表自身 R6 判定（空实例图也核——部署只装载已验快照）。
        """
        declared = payload.get("registry_version") if isinstance(payload, Mapping) else None
        if isinstance(declared, str):
            self._registry.list(registry_version=declared)  # R6：不符即 unknown_registry_version
        return validate_design_revision(self._registry, payload)

    def construct_design(self, payload: Mapping[str, JsonValue]) -> DesignRevision:
        """严格重建 DesignRevision（二阶段终稿入口：L0 模型校验＋L1 归一）。

        只做 L0 严格构造（list→tuple 归一取 municipal_package._tupleize 单源
        ——不重写规则）；注册判定不在本入口（终稿复核走 validate_design）。
        """
        return DesignRevision.model_validate(_tupleize(dict(payload)))

    def resolved_policy(self, ref: QuantityPolicyRef) -> EngineeringQuantityPolicy:
        """生产数值闭包入口（L1 resolve_policy：pending/缺行/版本不符拒绝）。"""
        return resolve_policy(self._policy, ref)
