"""municipal 结构目录物化、不可变注册表与装载（WP1 S3a）。

输入:  data/municipal/manifest.json（显式路径入参；绑定 registry_version 与登记文件
       sha256）＋登记的 registry-structure-1.0.json（24 类 pending 结构目录）
输出:  load_municipal_registry（摘要/路径/完整性校验＋unit_definition_hash 计算）；
       MunicipalRegistry（不可变；实现 UnitRegistry Protocol）
"""

# ══════════════════════════════════════════════════════════════════
# 规格说明（WP1-b1 S3a，2026-11-23；registry §1.1/§1.1.1/§1.2/§5/§7；
#   hashing §5.6；主控预裁 C-10）
#
# 【公开接口】2 名（TOML 登记；check_structure 双向校验）
#   load_municipal_registry(manifest_path, *, registry_version)：显式路径＋
#     显式版本装载（无环境变量、无缺省回退、不扫描目录）。
#   MunicipalRegistry：不可变注册表（frozen dataclass＋只读索引；无运行期增删
#     接口）；实现 UnitRegistry Protocol——get(unit_type, *, registry_version)/
#     list(*, registry_version)，版本参数必填、无隐式回退；list() 序＝目录
#     声明序（＝registry §1.1.1 表序）。
#   同主题兄弟模块（S4a2 第二提交拆分，C-13 第 7 条；不设门面再导出）：
#   RegistryError 与数据包读取完整性见 municipal_package.py；
#   validate_design_revision 见 municipal_design_revision.py。
#
# 【数据形状】（C-10.9）
#   manifest.json＝{schema_version, registry_version, files[{role, path, sha256}]}；
#   role∈{unit_definitions, quantity_policies}；path＝相对 manifest 目录的
#   posix 路径；sha256＝原始字节摘要。结构文件＝{schema_version,
#   registry_version, definitions[]}，元素＝UnitTypeDefinition 字段去掉
#   unit_definition_hash（装载时由前像计算，单源）。
#
# 【行为规格】
#   R1 装载次序（任一步失败即拒绝，零部分输出）：manifest 可读→严格解析→
#      形状校验→请求版本＝manifest 绑定版本→必需角色齐备→逐登记文件：路径
#      约束（拒绝对路径/../反斜杠/符号链接逃逸）→可读→摘要相符→(JSON 文件)
#      自述版本一致→结构文档形状校验→逐定义完整性＋模型校验＋摘要计算→
#      目录不变量→构造注册表。
#      其中「manifest 可读」「必需角色齐备」「逐登记文件：路径约束→可读→
#      摘要相符→自述版本一致」与登记文件模型由 municipal_package.py 承载
#      （规格见该模块）；其余各步在本模块。
#   R2 business_line 是装载器显式不变量（先于模型校验以结构化码拒绝；L0
#      Literal 为纵深防御）——不得用 unit_type 前缀代替业务线校验。
#   R3 版本一致：结构文档顶层、逐定义、登记 JSON 文件自述的 registry_version
#      均须等于 manifest 绑定版本（一个 registry_version 是不可变整体版本）。
#   R4 结构版本 municipal-structure-1.0 追加不变量：definition_status=pending、
#      ports 非空、parameter_spec_refs 非空；unit_type 全目录唯一。
#   R5 unit_definition_hash＝hash_semantic(HashDomain("unit_definition"),
#      build_unit_definition_preimage(定义))；前像构造器单源（derived_preimages）。
#   R6 get/list：registry_version 不等于本注册表版本（含空串）→ unknown_
#      registry_version；unit_type 未注册 → unknown_unit_type；不回退到
#      其他版本、不建空定义。
#   R8 形状非法自然落 pydantic ValidationError；不可解析自然落
#      CanonicalizationError——均不吞、不改包。
#   （R7 validate_design_revision 判定次序见 municipal_design_revision.py。）
#
# 【错误码映射】（全部取自 error_catalog 既有 62 枚，零新增）
#   resource_not_found＝manifest/登记文件不可读；validation_failed＝内容完整
#   性（业务线/重复类型/版本混装/引用残缺/摘要不符/路径逃逸/结构不变量）；
#   unknown_registry_version/unknown_unit_type＝R6。message 不含本地绝对路径。
#   边端点悬空等载荷形状非法＝L0 ValidationError，不是本模块的带码拒绝。
#   （duplicate_instance_id/instance_type_mismatch＝R7，见
#   municipal_design_revision.py。）
#
# 【依赖】L1 只向下依赖 L0（canonical_json/derived_preimages/error_catalog/
#   schema_common/unit_registry）；不 import quantity_policies、旧
#   discover_units/UNIT_LINES。同包兄弟恰为 waterprint.registry.municipal_package
#   （包内私有 import，主控裁定 A）：RegistryError、_DEFINITION_ROLE、
#   _ManifestFile、_StructureFile、_tupleize、_read_bytes、_check_required_roles、
#   _read_registered_files。文件摘要经 canonical_json.hash_evidence_bytes（原始
#   字节 SHA-256 唯一落点——hashlib 单点，hashing §4.1/§12.3.2）。
#
# 【测试要求】tests/registry/test_municipal.py（镜像件；目录、显式版本、
#   隔离与重放）、test_municipal_package.py（数据包完整性）、
#   test_municipal_design_revision.py（多实例身份与边端口）。
# 【参照】registry-boundary §1.1.1/§1.2/§5；hashing §5.6；test-plan §2.8
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from types import MappingProxyType
from typing import TYPE_CHECKING, cast

from waterprint.contracts.canonical_json import (
    HashDomain,
    hash_semantic,
    parse_json_strict,
)
from waterprint.contracts.derived_preimages import build_unit_definition_preimage
from waterprint.contracts.error_catalog import ErrorCode
from waterprint.contracts.schema_common import JsonValue
from waterprint.contracts.unit_registry import UnitTypeDefinition, UnitTypeDescriptor
from waterprint.registry.municipal_package import (
    _DEFINITION_ROLE,
    RegistryError,
    _check_required_roles,
    _ManifestFile,
    _read_bytes,
    _read_registered_files,
    _StructureFile,
    _tupleize,
)

if TYPE_CHECKING:  # 静态见证（mypy）：MunicipalRegistry 结构性满足 UnitRegistry Protocol
    from waterprint.contracts.unit_registry import UnitRegistry

    def _protocol_witness(registry: MunicipalRegistry) -> UnitRegistry:
        return registry

__all__ = [
    "MunicipalRegistry",
    "load_municipal_registry",
]

_STRUCTURE_REGISTRY_VERSION = "municipal-structure-1.0"
_MUNICIPAL = "municipal"
_UNIT_DEFINITION_DOMAIN = HashDomain("unit_definition")
# 装载中态：前像排除本字段（hashing §5.6 第 2 项），占位值不入摘要、不出本模块
_STAGING_HASH = "0" * 64


def _materialize(raw: dict[str, JsonValue], index: int) -> UnitTypeDefinition:
    """单定义：业务线显式声明→不得自带摘要→模型形状校验→前像摘要→以真实摘要重建。"""
    pointer = f"definitions/{index}"
    where = f"定义 {pointer}（{raw.get('unit_type')!r}）"
    if raw.get("business_line") != _MUNICIPAL:
        raise RegistryError(
            ErrorCode.VALIDATION_FAILED,
            f"{where} 的 business_line 必须显式声明为 {_MUNICIPAL!r}："
            f"{raw.get('business_line')!r}",
            f"{pointer}/business_line",
        )
    if "unit_definition_hash" in raw:
        raise RegistryError(
            ErrorCode.VALIDATION_FAILED,
            f"{where} 不得自带 unit_definition_hash（装载时由前像计算，单源）",
            f"{pointer}/unit_definition_hash",
        )
    payload = cast(dict[str, object], _tupleize(raw))
    staged = UnitTypeDefinition.model_validate({**payload, "unit_definition_hash": _STAGING_HASH})
    preimage = build_unit_definition_preimage(staged)
    digest = hash_semantic(_UNIT_DEFINITION_DOMAIN, preimage).value
    return UnitTypeDefinition.model_validate({**payload, "unit_definition_hash": digest})


def _check_catalog_invariants(
    definitions: tuple[UnitTypeDefinition, ...], registry_version: str
) -> None:
    """目录级不变量（R3/R4）：版本一致、unit_type 唯一；结构版本追加 pending 与端口/参数槽非空。"""
    seen: set[str] = set()
    for index, definition in enumerate(definitions):
        pointer = f"definitions/{index}"
        if definition.registry_version != registry_version:
            raise RegistryError(
                ErrorCode.VALIDATION_FAILED,
                f"定义 {pointer}（{definition.unit_type!r}）的 registry_version "
                f"与目录版本不一致（版本混装）",
                f"{pointer}/registry_version",
            )
        if definition.unit_type in seen:
            raise RegistryError(
                ErrorCode.VALIDATION_FAILED,
                f"unit_type 重复：{definition.unit_type!r}",
                f"{pointer}/unit_type",
            )
        seen.add(definition.unit_type)
        if registry_version != _STRUCTURE_REGISTRY_VERSION:
            continue
        _check_structure_definition(definition, pointer, registry_version)


def _check_structure_definition(
    definition: UnitTypeDefinition, pointer: str, registry_version: str
) -> None:
    """结构版本追加不变量（R4）：pending、ports 非空、parameter_spec_refs 非空。"""
    if definition.definition_status != "pending":
        raise RegistryError(
            ErrorCode.VALIDATION_FAILED,
            f"结构版本 {registry_version!r} 的定义 {definition.unit_type!r} 必须为 pending"
            "（不得原地改写为 resolved）",
            f"{pointer}/definition_status",
        )
    for field_name, slots in (
        ("ports", definition.ports),
        ("parameter_spec_refs", definition.parameter_spec_refs),
    ):
        if not slots:
            raise RegistryError(
                ErrorCode.VALIDATION_FAILED,
                f"每类必须具有端口结构与参数槽：{definition.unit_type!r} 的 {field_name} 为空",
                f"{pointer}/{field_name}",
            )


@dataclass(frozen=True, repr=False)
class MunicipalRegistry:
    """不可变 municipal 注册表（registry §1.2：无运行期增删接口；实现 UnitRegistry Protocol）。"""

    definitions: tuple[UnitTypeDefinition, ...]
    _by_type: Mapping[str, UnitTypeDefinition] = field(init=False, repr=False, compare=False)

    def __post_init__(self) -> None:
        if not self.definitions:
            raise RegistryError(
                ErrorCode.VALIDATION_FAILED, "注册表定义集不能为空", "definitions"
            )
        versions = {definition.registry_version for definition in self.definitions}
        if len(versions) != 1:
            raise RegistryError(
                ErrorCode.VALIDATION_FAILED,
                f"注册表定义集版本混装：{sorted(versions)!r}",
                "definitions",
            )
        index: dict[str, UnitTypeDefinition] = {}
        for definition in self.definitions:
            if definition.unit_type in index:
                raise RegistryError(
                    ErrorCode.VALIDATION_FAILED,
                    f"unit_type 重复：{definition.unit_type!r}",
                    "definitions",
                )
            index[definition.unit_type] = definition
        object.__setattr__(self, "definitions", tuple(self.definitions))
        object.__setattr__(self, "_by_type", MappingProxyType(index))

    def __repr__(self) -> str:
        return (
            f"MunicipalRegistry(registry_version={self.registry_version!r}, "
            f"definitions={len(self.definitions)})"
        )

    @property
    def registry_version(self) -> str:
        """本注册表绑定的不可变整体版本。"""
        return self.definitions[0].registry_version

    def _require_version(self, registry_version: str) -> None:
        if registry_version != self.registry_version:
            raise RegistryError(
                ErrorCode.UNKNOWN_REGISTRY_VERSION,
                f"registry_version {registry_version!r} 不在本注册表"
                f"（绑定 {self.registry_version!r}；不回退到其他版本）",
            )

    def get(self, unit_type: str, *, registry_version: str) -> UnitTypeDefinition:
        """按 unit_type＋显式 registry_version 取不可变定义（R6）。"""
        self._require_version(registry_version)
        definition = self._by_type.get(unit_type)
        if definition is None:
            raise RegistryError(
                ErrorCode.UNKNOWN_UNIT_TYPE,
                f"unit_type {unit_type!r} 未注册"
                f"（registry_version={self.registry_version!r}）",
            )
        return definition

    def list(self, *, registry_version: str) -> tuple[UnitTypeDescriptor, ...]:
        """同一 registry_version 的目录描述符（目录声明序；R6）。"""
        self._require_version(registry_version)
        return tuple(
            UnitTypeDescriptor(
                unit_type=definition.unit_type,
                registry_version=definition.registry_version,
                business_line=definition.business_line,
                definition_status=definition.definition_status,
                label_zh=definition.label_zh,
                unit_definition_hash=definition.unit_definition_hash,
            )
            for definition in self.definitions
        )


def load_municipal_registry(manifest_path: Path, *, registry_version: str) -> MunicipalRegistry:
    """按显式路径与显式 registry_version 装载不可变 municipal 定义集（R1～R5）。"""
    data = _read_bytes(Path(manifest_path), "manifest", "manifest")
    manifest = _ManifestFile.model_validate(parse_json_strict(data))
    if manifest.registry_version != registry_version:
        raise RegistryError(
            ErrorCode.UNKNOWN_REGISTRY_VERSION,
            f"显式路径绑定的 registry_version 为 {manifest.registry_version!r}，"
            f"不提供 {registry_version!r}（不回退到其他版本）",
            "registry_version",
        )
    _check_required_roles(manifest)
    base_dir = Path(manifest_path).resolve().parent
    parsed_files = _read_registered_files(manifest, base_dir)
    structure_index = next(
        i for i, entry in enumerate(manifest.files) if entry.role == _DEFINITION_ROLE
    )
    structure = _StructureFile.model_validate(parsed_files[structure_index])
    definitions = tuple(
        _materialize(raw, index) for index, raw in enumerate(structure.definitions)
    )
    _check_catalog_invariants(definitions, registry_version)
    return MunicipalRegistry(definitions)
