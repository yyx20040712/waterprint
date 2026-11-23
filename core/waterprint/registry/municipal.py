"""municipal 结构目录装载、不可变注册表与按注册表的 DesignRevision 实例校验（WP1 S3a）。

输入:  data/municipal/manifest.json（显式路径入参；绑定 registry_version 与登记文件
       sha256）＋登记的 registry-structure-1.0.json（24 类 pending 结构目录）
输出:  load_municipal_registry（摘要/路径/完整性校验＋unit_definition_hash 计算）；
       MunicipalRegistry（不可变；实现 UnitRegistry Protocol）；
       validate_design_revision（多实例身份与边端口校验）；
       RegistryError（携 ErrorCode 的结构化拒绝）
"""

# ══════════════════════════════════════════════════════════════════
# 规格说明（WP1-b1 S3a，2026-11-23；registry §1.1/§1.1.1/§1.2/§5/§7；
#   hashing §5.6；主控预裁 C-10）
#
# 【公开接口】4 名（TOML 登记；check_structure 双向校验）
#   load_municipal_registry(manifest_path, *, registry_version)：显式路径＋
#     显式版本装载（无环境变量、无缺省回退、不扫描目录）。
#   MunicipalRegistry：不可变注册表（frozen dataclass＋只读索引；无运行期增删
#     接口）；实现 UnitRegistry Protocol——get(unit_type, *, registry_version)/
#     list(*, registry_version)，版本参数必填、无隐式回退；list() 序＝目录
#     声明序（＝registry §1.1.1 表序）。
#   validate_design_revision(registry, payload)：纯函数；payload＝DesignRevision
#     的 JSON 载荷（已解析对象 Mapping[str, JsonValue]），返回构造出的不可变
#     DesignRevision（不改写入参）。
#   RegistryError(code: ErrorCode, message, path)：注册边界结构化拒绝。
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
# 【错误码映射】（全部取自 error_catalog 既有 62 枚，零新增）
#   resource_not_found＝manifest/登记文件不可读；validation_failed＝内容完整
#   性（业务线/重复类型/版本混装/引用残缺/摘要不符/路径逃逸/结构不变量）；
#   unknown_registry_version/unknown_unit_type/duplicate_instance_id/
#   instance_type_mismatch＝R6/R7。message 不含本地绝对路径。边端点悬空等
#   载荷形状非法＝L0 ValidationError，不是本模块的带码拒绝。
#
# 【依赖】L1 只向下依赖 L0（canonical_json/derived_preimages/design_schema/
#   error_catalog/schema_common/unit_registry）；不 import quantity_policies、
#   旧 discover_units/UNIT_LINES。文件摘要经 canonical_json.hash_evidence_bytes
#   （原始字节 SHA-256 唯一落点——hashlib 单点，hashing §4.1/§12.3.2）。
#
# 【测试要求】tests/registry/test_municipal.py（镜像件；REG 1～7）。
# 【参照】registry-boundary §1.1.1/§1.2/§5；hashing §5.6；test-plan §2.8
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from types import MappingProxyType
from typing import TYPE_CHECKING, Annotated, Final, Literal, cast

from pydantic import StringConstraints

from waterprint.contracts.canonical_json import (
    HashDomain,
    hash_evidence_bytes,
    hash_semantic,
    parse_json_strict,
)
from waterprint.contracts.derived_preimages import build_unit_definition_preimage
from waterprint.contracts.design_schema import DesignRevision
from waterprint.contracts.error_catalog import ErrorCode
from waterprint.contracts.schema_common import (
    HashHex,
    JsonValue,
    RegistryVersion,
    SchemaVersion,
    StrictFrozenModel,
)
from waterprint.contracts.unit_registry import UnitTypeDefinition, UnitTypeDescriptor

if TYPE_CHECKING:  # 静态见证（mypy）：MunicipalRegistry 结构性满足 UnitRegistry Protocol
    from waterprint.contracts.unit_registry import UnitRegistry

    def _protocol_witness(registry: MunicipalRegistry) -> UnitRegistry:
        return registry

__all__ = [
    "MunicipalRegistry",
    "RegistryError",
    "load_municipal_registry",
    "validate_design_revision",
]

_STRUCTURE_REGISTRY_VERSION = "municipal-structure-1.0"
_MUNICIPAL = "municipal"
_UNIT_DEFINITION_DOMAIN = HashDomain("unit_definition")
# 装载中态：前像排除本字段（hashing §5.6 第 2 项），占位值不入摘要、不出本模块
_STAGING_HASH = "0" * 64
_Role = Literal["unit_definitions", "quantity_policies"]
_DEFINITION_ROLE: Final[_Role] = "unit_definitions"
_POLICY_ROLE: Final[_Role] = "quantity_policies"


class RegistryError(Exception):
    """注册边界结构化拒绝（registry §1.1/§5.2；events §5.2/§5.2.1）：code＋message＋path。"""

    def __init__(self, code: ErrorCode, message: str, path: str = "") -> None:
        super().__init__(f"[{code.value}] path={path!r} {message}")
        self.code = code
        self.message = message
        self.path = path


class _ManifestEntry(StrictFrozenModel):
    """manifest 登记项（C-10.9）：角色＋相对路径＋原始字节摘要。"""

    role: _Role
    path: Annotated[str, StringConstraints(min_length=1)]
    sha256: HashHex


class _ManifestFile(StrictFrozenModel):
    """manifest.json 顶层：绑定 registry_version 与登记文件。"""

    schema_version: SchemaVersion
    registry_version: RegistryVersion
    files: list[_ManifestEntry]


class _StructureFile(StrictFrozenModel):
    """结构文件信封：元素形状交 UnitTypeDefinition 校验（装载中补摘要）。"""

    schema_version: SchemaVersion
    registry_version: RegistryVersion
    definitions: list[dict[str, JsonValue]]


def _tupleize(value: object) -> object:
    """已解析 JSON 归一：list→tuple、Mapping→dict（L0 strict 模式只收 tuple 与 dict 实例）。"""
    if isinstance(value, list):
        return tuple(_tupleize(item) for item in value)
    if isinstance(value, Mapping):
        return {key: _tupleize(item) for key, item in value.items()}
    return value


def _read_bytes(path: Path, label: str, pointer: str) -> bytes:
    """读取原始字节；不可读（缺失/无权限/非文件）→ resource_not_found。"""
    try:
        return path.read_bytes()
    except OSError as exc:
        raise RegistryError(
            ErrorCode.RESOURCE_NOT_FOUND,
            f"{label} 不可读（{exc.strerror or type(exc).__name__}）",
            pointer,
        ) from exc


def _registered_path(base_dir: Path, relative: str, pointer: str) -> Path:
    """登记路径约束：manifest 目录内的相对 posix 路径；拒绝绝对路径/../反斜杠/符号链接逃逸。"""
    parts = PurePosixPath(relative).parts
    if not parts or PurePosixPath(relative).is_absolute() or ".." in parts or "\\" in relative:
        raise RegistryError(
            ErrorCode.VALIDATION_FAILED,
            "登记文件 path 须为 manifest 目录内的相对路径（不得为绝对路径、含 .. 或反斜杠）",
            pointer,
        )
    target = base_dir.joinpath(*parts).resolve()
    if not target.is_relative_to(base_dir):
        raise RegistryError(
            ErrorCode.VALIDATION_FAILED, "登记文件 path 逃逸出 manifest 目录（符号链接）", pointer
        )
    return target


def _check_declared_version(parsed: object, expected: str, pointer: str) -> None:
    """登记 JSON 文件自述的 registry_version（如有）须等于 manifest 绑定版本（R3）。"""
    if not isinstance(parsed, dict):
        return
    declared = parsed.get("registry_version")
    if declared is not None and declared != expected:
        raise RegistryError(
            ErrorCode.VALIDATION_FAILED,
            f"登记文件自述 registry_version={declared!r} 与 manifest 绑定版本 "
            f"{expected!r} 不一致（版本混装）",
            f"{pointer}/registry_version",
        )


def _check_required_roles(manifest: _ManifestFile) -> None:
    """引用残缺：须恰登记一个 unit_definitions 文件并至少登记一个 quantity_policies 文件。"""
    roles = [entry.role for entry in manifest.files]
    if roles.count(_DEFINITION_ROLE) != 1 or _POLICY_ROLE not in roles:
        raise RegistryError(
            ErrorCode.VALIDATION_FAILED,
            "manifest 须恰登记一个 unit_definitions 文件并至少登记一个 "
            "quantity_policies 文件",
            "files",
        )


def _read_registered_files(manifest: _ManifestFile, base_dir: Path) -> list[object | None]:
    """逐登记文件：路径约束→读取→摘要核对→(JSON) 自述版本；返回已解析 JSON（非 JSON 为 None）。"""
    parsed_files: list[object | None] = []
    for index, entry in enumerate(manifest.files):
        pointer = f"files/{index}"
        target = _registered_path(base_dir, entry.path, f"{pointer}/path")
        data = _read_bytes(target, f"登记文件 {entry.path!r}", pointer)
        if hash_evidence_bytes(data) != entry.sha256:
            raise RegistryError(
                ErrorCode.VALIDATION_FAILED,
                f"登记文件 {entry.path!r} 摘要不符（原始字节 sha256 ≠ manifest 登记）",
                f"{pointer}/sha256",
            )
        parsed: object | None = None
        if entry.path.endswith(".json"):
            parsed = parse_json_strict(data)
            _check_declared_version(parsed, manifest.registry_version, pointer)
        parsed_files.append(parsed)
    return parsed_files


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
