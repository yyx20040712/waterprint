"""发布清单不变量核：严格形状/冻结面/两态义务的纯函数判定（B1＋M3）。

输入:  严格解析后的清单文档（顶层须对象——由调用方严格读入）＋门禁
       registry_version（wheel/image 无独立入口参数时传 None＝只核非空）
输出:  ManifestInspection（类型化字段＋位置化错误＋两态义务命中；非法状态
       只报非法不尝试 released）——绑定面（bind_release_manifest）据其收集
       环境事实（存在/摘要/闭包），wheel/image/source/生成器同源消费
"""

# ══════════════════════════════════════════════════════════════════
# 规格（WP1-b1 S5 整改第二波批 5，2026-12-04；设计 §3.1「槽位和期望集不随
#   状态改变」＋§3.2「两态是有判别标签的互斥类型」）：领域核，纯标准库。
#   实现顺序＝严格解析（调用方）→ 共用形状 → 两态义务按已证状态选择；B1
#   与 M3 是一份前置条件，不做「先 released 后补 prepared」两份实现。
#
# 【共用形状】顶层键集恰十；schema_version 须 int 1（true 不充数；缺与
#   null 都不能替代）；status 仅有 prepared/released 两值；artifact 恰六键
#   （name/kind/api_version 冻结字面＋registry_version 须等于门禁值或非
#   空）；digests 恰三键；entries 语法面（非空字符串升序无重、仓库相对
#   posix 纪律——resolve 归绑定层）；public_modules 恰等十六入口冻结面
#   （无重）；package_root_shims 恰等五包根冻结面（无重、__init__.py 形
#   态）；inputs 恰五槽、每槽恰 {path, sha256}、槽→路径一一绑定（槽位互
#   换即拒）、sha256 形态；allowlist 非空字符串数组；install_verify_tests
#   非空升序无重 core/tests/**.py 形态。先检查字段类型，再比较/散列。
#
# 【两态义务】仅合法 prepared：三摘要＋version/image_ref 五键都在且逐个恰
#   等空串（缺、null、false、0、容器、任一混槽均拒）；仅合法 released：三
#   摘要逐个完整小写 64hex、version/image_ref 非空非空白字符串。无未知状
#   态降级、无「if declared 才比较」。
#
# 【与环境有关的存在/摘要/闭包比对归绑定层】模块解析∈entries、shim 在场、
#   输入摘要复算、entries≡独立闭包——纯形状/冻结对应归本核。
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import PurePosixPath

__all__ = ["ManifestInspection", "inspect_release_manifest"]

SCHEMA_VERSION = 1
STATUS_PREPARED, STATUS_RELEASED = "prepared", "released"
ARTIFACT_NAME = "waterprint-municipal-contracts"
ARTIFACT_KIND = "oci-contract-artifact"
API_VERSION = "3.0.0"  # WP2-b2（ADR-041）：与 info.version/ApiMeta 制品联动
DIGEST_SLOTS = ("context_manifest_sha256", "wheel_sha256", "oci_image_digest")
INPUT_SLOTS = (
    "openapi", "municipal_data", "public_vectors", "build_config", "oci_recipe",
)
FILE_INPUT_SLOTS = frozenset({"openapi", "build_config", "oci_recipe"})
TOP_LEVEL_KEYS = frozenset({
    "schema_version", "status", "artifact", "entries", "allowlist",
    "public_modules", "package_root_shims", "inputs", "digests",
    "install_verify_tests",
})
# ── 冻结面（B1；S5ab 起源 wp1_closure_release_manifest，批 5 迁此单源）──
PUBLIC_MODULES_FIXED = (
    "waterprint.contracts.canonical_json",
    "waterprint.contracts.derived_preimages",
    "waterprint.contracts.idempotency_conditional_save",
    "waterprint.contracts.preimages_context",
    "waterprint.contracts.preimages_design",
    "waterprint.contracts.request_fingerprint",
    "waterprint.contracts.result_fingerprints",
    "waterprint.contracts.run_fingerprint",
    "waterprint.contracts.source_set",
    "waterprint.contracts.staleness",
    "waterprint.registry.municipal",
    "waterprint.registry.municipal_design_revision",
    "waterprint.registry.municipal_package",
    "waterprint.registry.quantity_policies",
    "waterprint_server.services.openapi_catalog",
    "waterprint_server.services.openapi_schema",
)
SHIMS_FIXED = (
    "core/waterprint/__init__.py",
    "core/waterprint/contracts/__init__.py",
    "core/waterprint/registry/__init__.py",
    "server/waterprint_server/__init__.py",
    "server/waterprint_server/services/__init__.py",
)
INPUT_PATHS_FIXED = {
    "openapi": "api-contracts/openapi.json",
    "municipal_data": "data/municipal",
    "public_vectors": "core/tests/contracts/vectors",
    "build_config": "core/pyproject.toml",
    "oci_recipe": "deploy/Dockerfile.municipal-contracts",
}
ARTIFACT_KEYS = frozenset({
    "name", "kind", "api_version", "registry_version", "version", "image_ref",
})
_HEX64 = re.compile(r"^[0-9a-f]{64}$")


@dataclass(frozen=True)
class ManifestInspection:
    """清单形状判定结果（类型化字段＋位置化错误＋两态义务命中）。"""

    errors: tuple[str, ...] = ()
    state_errors: tuple[str, ...] = ()
    status: object = None
    artifact: dict = field(default_factory=dict)
    digests: dict = field(default_factory=dict)
    entries: tuple[str, ...] = ()
    inputs: dict = field(default_factory=dict)
    public_modules: tuple[str, ...] = ()
    package_root_shims: tuple[str, ...] = ()
    allowlist: tuple[str, ...] = ()
    install_verify_tests: tuple[str, ...] = ()

    @property
    def state(self) -> str:
        """已证状态：prepared／released；非法状态返回 <invalid>（不降级）。"""
        return self.status if self.status in (STATUS_PREPARED, STATUS_RELEASED) else "<invalid>"

    @property
    def shaped(self) -> bool:
        """共用形状零命中。"""
        return not self.errors

    @property
    def proven(self) -> bool:
        """形状与两态义务全过（绑定面才继续收集环境事实）。"""
        return not self.errors and not self.state_errors


def _path_syntax_violation(value: object) -> str | None:
    """仓库相对 posix 路径语法纪律（resolve/越界归绑定层）。"""
    if not isinstance(value, str) or not value:
        return "须为非空字符串"
    pure = PurePosixPath(value)
    if pure.is_absolute():
        return "绝对路径"
    if not pure.parts:
        return "空路径"
    if ".." in pure.parts:
        return "含 .."
    if "\\" in value:
        return "含反斜杠"
    return None


def _typed_list(document: dict, key: str, errors: list[str]) -> list:
    return _string_list(document.get(key), key, errors)


def _string_list(value: object, key: str, errors: list[str]) -> list:
    """非空字符串数组形状核（空/非数组/非字符串条目即拒）。"""
    if not isinstance(value, list) or not value:
        errors.append(f"{key} 须为非空数组（空清单=拒绝）：{type(value).__name__}")
        return []
    if not all(isinstance(item, str) for item in value):
        errors.append(f"{key} 条目须为字符串：{type(value[0]).__name__ if value else '空'}")
        return []
    return value


def inspect_release_manifest(
    document: object, *, registry_version: str | None,
) -> ManifestInspection:
    """严格形状→类型化字段→两态义务（按已证状态；非法状态只报非法）。"""
    errors: list[str] = []
    state_errors: list[str] = []
    if not isinstance(document, dict):
        return ManifestInspection(errors=("发布清单顶层须为对象",))
    if (diff := _keyset(set(document), TOP_LEVEL_KEYS)) :
        errors.append(f"顶层键集{diff}")
    schema = document.get("schema_version")
    if isinstance(schema, bool) or not isinstance(schema, int) or schema != SCHEMA_VERSION:
        errors.append(f"schema_version 须为整数 {SCHEMA_VERSION}（true 不充数）：{schema!r}")
    status = document.get("status")
    if status not in (STATUS_PREPARED, STATUS_RELEASED) or not isinstance(status, str):
        errors.append(
            f"status 须为 {STATUS_PREPARED}（S5b 构建前）或 {STATUS_RELEASED}（构建后）：{status!r}"
            "（骨架清单被拒）"
        )
        status = None
    artifact = _inspect_artifact(
        document.get("artifact"), status, registry_version, errors, state_errors,
    )
    digests = _inspect_digests(document.get("digests"), status, errors, state_errors)
    entries = _inspect_entries(document.get("entries"), errors)
    modules = _string_list(document.get("public_modules"), "public_modules", errors)
    if modules and sorted(modules) != sorted(PUBLIC_MODULES_FIXED):
        extra, missing = _set_diff(modules, PUBLIC_MODULES_FIXED)
        errors.append(
            f"public_modules 须恰等 §7.2 十六入口冻结面"
            f"（多={extra} 缺={missing}——削减/替换即拒，B1）"
        )
    if modules and len(modules) != len(set(modules)):
        errors.append("public_modules 须无重复")
    shims = _string_list(document.get("package_root_shims"), "package_root_shims", errors)
    if shims:
        if sorted(shims) != sorted(SHIMS_FIXED):
            extra, missing = _set_diff(shims, SHIMS_FIXED)
            errors.append(
                f"package_root_shims 须恰等五包根冻结面（多={extra} 缺={missing}——"
                "重复与削减即拒，B1）"
            )
        for value in shims:
            if not value.endswith("__init__.py"):
                errors.append(f"package_root_shims 须为包根 __init__.py：{value}")
    inputs = _inspect_inputs(document.get("inputs"), errors)
    allowlist_values = _string_list(document.get("allowlist"), "allowlist", errors)
    for value in allowlist_values:
        if violation := _path_syntax_violation(value):
            errors.append(f"allowlist 路径违规（{violation}）：{value!r}")
    verify = _inspect_verify_tests(document.get("install_verify_tests"), errors)
    return ManifestInspection(
        errors=tuple(errors),
        state_errors=tuple(state_errors),
        status=status,
        artifact=artifact,
        digests=digests,
        entries=entries,
        inputs=inputs,
        public_modules=tuple(modules) if sorted(modules) == sorted(PUBLIC_MODULES_FIXED) else tuple(modules),
        package_root_shims=tuple(shims),
        allowlist=tuple(allowlist_values),
        install_verify_tests=tuple(verify),
    )


def _keyset(actual: set[str], expected: frozenset[str]) -> str | None:
    extra, missing = sorted(actual - expected), sorted(expected - actual)
    return None if not extra and not missing else f"多={extra} 缺={missing}"


def _set_diff(actual: object, expected: tuple[str, ...]) -> tuple[list[str], list[str]]:
    actual_set = set(actual) if isinstance(actual, list) else set()
    return sorted(actual_set - set(expected)), sorted(set(expected) - actual_set)


def _inspect_artifact(value: object, status: object, registry_version: str | None,
                      errors: list[str], state_errors: list[str]) -> dict:
    """artifact 恰六键＋冻结字面＋两态 version/image_ref 义务。"""
    if not isinstance(value, dict):
        errors.append(f"artifact 须为对象：{type(value).__name__}")
        return {}
    if diff := _keyset(set(value), ARTIFACT_KEYS):
        errors.append(f"artifact 键集{diff}")
    for key, expected in (("name", ARTIFACT_NAME), ("kind", ARTIFACT_KIND),
                          ("api_version", API_VERSION)):
        if value.get(key) != expected:
            errors.append(f"artifact/{key} 须为 {expected!r}：{value.get(key)!r}")
    declared_registry = value.get("registry_version")
    if registry_version is None:
        if not isinstance(declared_registry, str) or not declared_registry.strip():
            errors.append(f"artifact/registry_version 须为明确非空字符串：{declared_registry!r}")
    elif declared_registry != registry_version:
        errors.append(f"artifact/registry_version 须为 {registry_version!r}：{declared_registry!r}")
    for key in ("version", "image_ref"):
        reported = value.get(key)
        if status == STATUS_PREPARED and reported != "":
            state_errors.append(
                f"artifact/{key} 构建前须为空串（不得虚构）：{reported!r}"
            )
        elif status == STATUS_RELEASED and (
            not isinstance(reported, str) or not reported or not reported.strip()
        ):
            state_errors.append(
                f"artifact/{key} 构建后须为非空字符串（且非纯空白）：{reported!r}"
            )
    return value


def _inspect_digests(value: object, status: object, errors: list[str],
                     state_errors: list[str]) -> dict:
    """digests 恰三键＋两态义务（prepared 全空／released 64hex）。"""
    if not isinstance(value, dict):
        errors.append(f"digests 须为对象：{type(value).__name__}")
        return {}
    if diff := _keyset(set(value), frozenset(DIGEST_SLOTS)):
        errors.append(f"digests 键集{diff}")
    for slot in DIGEST_SLOTS:
        reported = value.get(slot)
        if status == STATUS_PREPARED and reported != "":
            state_errors.append(
                f"digests/{slot} 构建前须为空串（不得虚构摘要）：{reported!r}"
            )
        elif status == STATUS_RELEASED and not (
            isinstance(reported, str) and _HEX64.fullmatch(reported)
        ):
            state_errors.append(
                f"digests/{slot} 构建后须为 64 位小写十六进制：{reported!r}"
            )
    return value


def _inspect_entries(value: object, errors: list[str]) -> tuple[str, ...]:
    """entries＝合法仓库相对路径的非空升序唯一表（resolve 归绑定层）。"""
    values = _typed_list_entries(value, errors)
    if values != sorted(set(values)):
        errors.append("entries 须升序且无重复（重复输出禁令）")
    for rel in values:
        if violation := _path_syntax_violation(rel):
            errors.append(f"entries 路径违规（{violation}）：{rel!r}")
    return tuple(values) if values == sorted(set(values)) else tuple(sorted(set(values)))


def _typed_list_entries(value: object, errors: list[str]) -> list[str]:
    if not isinstance(value, list) or not value:
        errors.append("entries 须为非空数组（空清单=拒绝）")
        return []
    if not all(isinstance(item, str) for item in value):
        errors.append("entries 条目须为字符串路径（非对象条目即拒）")
        return []
    return value


def _inspect_inputs(value: object, errors: list[str]) -> dict:
    """inputs 恰五槽、每槽恰 {path, sha256}、槽→路径一一绑定、摘要形态。"""
    if not isinstance(value, dict):
        errors.append(f"inputs 须为对象：{type(value).__name__}")
        return {}
    if diff := _keyset(set(value), frozenset(INPUT_SLOTS)):
        errors.append(f"inputs 键集{diff}")
    inputs: dict = {}
    for slot in INPUT_SLOTS:
        spec = value.get(slot)
        if not isinstance(spec, dict):
            errors.append(f"inputs/{slot} 须为对象：{type(spec).__name__}")
            continue
        if diff := _keyset(set(spec), frozenset({"path", "sha256"})):
            errors.append(f"inputs/{slot} 键集{diff}")
            continue
        path_value, declared = spec["path"], spec["sha256"]
        if path_value != INPUT_PATHS_FIXED.get(slot):
            errors.append(
                f"inputs/{slot} 路径须恰为 {INPUT_PATHS_FIXED.get(slot)!r}：{path_value!r}"
                "（槽位互换/替换即拒，B1）"
            )
        if violation := _path_syntax_violation(path_value):
            errors.append(f"inputs/{slot} 路径违规（{violation}）：{path_value!r}")
        if not (isinstance(declared, str) and _HEX64.fullmatch(declared)):
            errors.append(
                f"inputs/{slot} sha256 须 64 位小写十六进制：{declared!r}"
            )
        inputs[slot] = spec
    return inputs


def _inspect_verify_tests(value: object, errors: list[str]) -> tuple[str, ...]:
    """install_verify_tests＝非空有序无重 core/tests/**.py 形态（在场归绑定层）。"""
    values = _string_list(value, "install_verify_tests", errors)
    if values != sorted(set(values)):
        errors.append("install_verify_tests 须升序且无重复")
    for rel in values:
        if not (rel.startswith("core/tests/") and rel.endswith(".py")):
            errors.append(f"install_verify_tests 须为 core/tests/**.py 测试路径：{rel}")
    return tuple(values)
