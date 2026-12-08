"""municipal 数据包读取与完整性（WP1 S3a；S4a2 第二提交自 municipal.py 拆出）。

输入:  data/municipal/manifest.json（显式路径入参；绑定 registry_version 与登记文件
       sha256）＋登记的 registry-structure-1.0.json、quantity-policies-1.0.0.json
输出:  RegistryError（携 ErrorCode 的结构化拒绝）；登记文件模型与已解析的登记
       文件（供 municipal.py 物化目录）
"""

# ══════════════════════════════════════════════════════════════════
# 规格说明（WP1-b1 S3a，2026-11-23；registry §1.1/§1.1.1/§1.2/§5/§7；
#   hashing §5.6；主控预裁 C-10；拆分见 C-13 第 7 条）
#
# 【公开接口】1 名（TOML 登记；check_structure 双向校验）
#   RegistryError(code: ErrorCode, message, path)：注册边界结构化拒绝。
#   本模块是 municipal 主题的最低层：不 import 同包任何兄弟模块，供 municipal.py
#   与 municipal_design_revision.py import（避免循环 import）。不设门面再导出。
#
# 【数据形状】（C-10.9）
#   manifest.json＝{schema_version, registry_version, files[{role, path, sha256}]}；
#   role∈{unit_definitions, quantity_policies}；path＝相对 manifest 目录的
#   posix 路径；sha256＝原始字节摘要。结构文件＝{schema_version,
#   registry_version, definitions[]}，元素＝UnitTypeDefinition 字段去掉
#   unit_definition_hash（装载时由前像计算，单源）。
#
# 【行为规格】装载次序 R1 中「manifest 可读 → 必需角色齐备 → 逐登记文件」的
#   一段（任一步失败即拒绝，零部分输出；余下各步与 R1 全貌见 municipal.py）：
#   - manifest 可读（_read_bytes）→ 严格解析与模型形状校验（_ManifestFile）。
#   - 必需角色齐备（_check_required_roles）：须恰登记一个 unit_definitions 文件
#     并至少登记一个 quantity_policies 文件（引用残缺即拒）。
#   - 逐登记文件（_read_registered_files）：路径约束（拒绝对路径/../反斜杠/
#     符号链接逃逸）→ 可读 → 摘要相符 → (JSON 文件) 自述版本一致。
#   R3 版本一致（本模块负责其中登记 JSON 文件自述的一段）：登记 JSON 文件自述的
#      registry_version（如有）须等于 manifest 绑定版本（一个 registry_version
#      是不可变整体版本）。
#
# 【错误码映射】（全部取自 error_catalog 既有枚举，零新增）
#   resource_not_found＝manifest/登记文件不可读；validation_failed＝内容完整性
#   （引用残缺/摘要不符/路径逃逸/自述版本混装）。message 不含本地绝对路径。
#   不可解析自然落 CanonicalizationError——不吞、不改包。
#
# 【依赖】L1 只向下依赖 L0（canonical_json/error_catalog/schema_common）；无同包
#   兄弟依赖；不 import quantity_policies、旧 discover_units/UNIT_LINES。文件
#   摘要经 canonical_json.hash_evidence_bytes（原始字节 SHA-256 唯一落点——
#   hashlib 单点，hashing §4.1/§12.3.2）。
#   包内私有助手（下划线名，不入 __all__、不入 exports；主控裁定 A）：_tupleize、
#   _DEFINITION_ROLE、_ManifestFile、_StructureFile、_read_bytes、
#   _check_required_roles、_read_registered_files 供同包兄弟 municipal.py 使用，
#   _tupleize 另供 municipal_design_revision.py 使用。
#
# 【测试要求】tests/registry/test_municipal_package.py（数据包完整性 fail closed）；
#   tests/registry/test_municipal.py（目录、显式版本、隔离与重放）。
# 【参照】registry-boundary §1.1.1/§1.2/§5；hashing §5.6；test-plan §2.8
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path, PurePosixPath
from typing import Annotated, Final, Literal

from pydantic import BeforeValidator, StringConstraints

from waterprint.contracts.canonical_json import (
    hash_evidence_bytes,
    parse_json_strict,
)
from waterprint.contracts.error_catalog import ErrorCode
from waterprint.contracts.schema_common import (
    FrozenJsonObject,
    HashHex,
    RegistryVersion,
    SchemaVersion,
    StrictFrozenModel,
    _freeze_sequence,
)

__all__ = ["RegistryError"]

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
    files: Annotated[tuple[_ManifestEntry, ...], BeforeValidator(_freeze_sequence)]  # S6-R B1


class _StructureFile(StrictFrozenModel):
    """结构文件信封：元素形状交 UnitTypeDefinition 校验（装载中补摘要）。"""

    schema_version: SchemaVersion
    registry_version: RegistryVersion
    # S6-R B1（§12.4.2）：外层序列＋元素 dict 递归深冻结
    definitions: Annotated[tuple[FrozenJsonObject, ...], BeforeValidator(_freeze_sequence)]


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
