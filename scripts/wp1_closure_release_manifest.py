"""closure source 子命令判定规则：发布清单正允许清单比对（release_manifest_rules 判定链）。

输入:  发布清单 deploy/municipal-release-manifest.json（路径由调用方给出）＋
       source 子命令已展开的 AST import 闭包文件集＋--registry-version＋仓根
输出:  Verdict 判定数据（release_manifest_rules：名称/状态/详情/命中/排除/未执行；
       Check 包装与报告归 check_municipal_closure）；命中含规则名与具体路径/指针
"""

# ══════════════════════════════════════════════════════════════════
# 规格（WP1-b1 S5a，2026-12-04；registry-boundary §4、implementation-plan
#   §7.1～§7.2；U-5；主控裁定 C-14）：source 子命令的发布清单判定（C-03
#   §7.6.1 拆件形态：入口只留编排与报告，判定规则归各判定模块）。纯标准库、
#   系统Python直跑；不 import pydantic 与 waterprint/waterprint_server 包。
#   scripts/prepare_municipal_context.py 消费同一判定面（单源）——清单不合
#   规即拒绝生成构建上下文；本判定是“清单外输入被拒绝”的执法点。
#
# 【公开接口】1 名（TOML 登记；check_structure 双向校验）
#   release_manifest_check(manifest_path, closure_files, *, registry_version,
#   repo)：manifest_path=清单绝对/任意路径；closure_files=闭包文件集（仓库
#   相对 posix 路径升序）；registry_version=门禁 --registry-version；repo=仓根
#   （入口传 check_municipal_closure.REPO，合成树测试可 monkeypatch）。
#
# 【清单 schema（schema_version 1）】顶层键集恰九：
#   schema_version／status／artifact／entries／allowlist／public_modules／
#   package_root_shims／inputs／digests。
#   entries＝发布闭包文件集（仓库相对 posix 路径，升序无重复）——恰等于
#   source 门禁自 --entry 展开的 import 闭包（多=清单外休眠内容，缺=闭包
#   文件未登记，双向 fail）。
#   allowlist＝正允许清单（目录前缀以 / 结尾或精确文件路径）：entries 与
#   inputs 的每个路径都必须落在至少一项之内——清单外路径即拒（U-5）。
#   public_modules＝公开模块点名（§7.4 仓外逐模块 import 验收的表）：
#   逐名经 wp1_closure_sources.module_file 解析到仓内文件，且该文件∈entries。
#   package_root_shims＝包根 __init__ 路径（上下文内最小包根；须∈entries 且
#   以 __init__.py 结尾）。
#   inputs＝五槽（openapi／municipal_data／public_vectors／build_config／
#   oci_recipe），每槽键集恰 {path, sha256}：path 为仓内现存文件（openapi、
#   build_config、oci_recipe）或目录（municipal_data/public_vectors）且落在
#   allowlist 内；sha256 单文件=文件字节 SHA-256，目录=聚合摘要（算法：对
#   目录内全部普通文件按仓库相对 posix 路径升序，逐行
#   f"{路径}  {文件sha256}\\n"（UTF-8）拼接后取 SHA-256——算法即登记，
#   非虚构值）；不符即“输入摘要被篡改”命中。【S5b 2026-12-04】新增两槽＝
#   严格构建的配方件：build_config=core/pyproject.toml（§7.2 上下文内
#   uv build --wheel 的构建配置）、oci_recipe=deploy/Dockerfile.municipal-
#   contracts（§7.4 契约 OCI 的构建配方）——二者必须进上下文，按「未登记
#   文件不得进上下文」以登记代放宽：进上下文前先入清单（正允许清单加
#   精确文件项），生成器按同一 inputs 面复制。【S5ab 整改 2026-12-04
#   主控裁定】目录聚合摘要格式勘误＝path-first（`相对路径  sha256`，C-16
#   第 3 条原文 sha-first 作废，已登记值不作废）——本模块实现即 path-first，
#   固定字节向量由 core/tests/arch/test_municipal_release_context.py 常驻
#   执法（独立于产品摘要助手的期望值）。
#
# 【S5ab 整改落地面（B1/M3/M5，主控裁定）】
#   冻结面恰等：source 判定与生成器共用同一组固定验收输入——
#   public_modules 恰等 _PUBLIC_MODULES_FIXED（§7.2 十六入口）、
#   package_root_shims 恰等 _SHIMS_FIXED（五包根）、inputs 五槽 path 逐槽
#   恰等 _INPUT_PATHS_FIXED——削减（公开模块/shim/闭包/槽路径）或槽位互换
#   即拒（审核 B1：从生成器侧以削减/换槽清单绕过验收输入面，现两端同闭）。
#   install_verify_tests＝顶层第十键（M5 权威集）：非空字符串数组，逐项为
#   仓内现存 core/tests/**.py 相对路径、升序无重复——安装态验收的测试
#   清单（值集由主控冻结；本判定执法形状与在场性）。
#   digests＝三槽（context_manifest_sha256／wheel_sha256／oci_image_digest）
#   ——S5b 构建前的合法空态（本判定实装的口径）：status="prepared" 时三槽
#   与 artifact.version/image_ref 必须全空（非空即“构建前不得虚构摘要”）；
#   status="released" 时三槽必须为 64 位小写十六进制且 version/image_ref
#   非空（S5b 落地后生效）。status 仅认 prepared/released；skeleton 或未知
#   状态即 fail（骨架清单被拒）。artifact.name/kind/api_version 为冻结字面
#   （C-14 面），registry_version 须等于门禁 --registry-version。
#
# 【路径纪律】entries/inputs/allowlist 路径：非空字符串、仓库相对 posix
#   （非绝对、无 ..、无反斜杠）、resolve 后不越出仓根（无符号链接逃逸）。
#
# 【fail-closed】清单缺失/不可解析/顶层非对象即 fail 并登记未执行项
#   「逐规则比对未执行」；可独立执行的规则不被单点失败阻断，但任一命中
#   即整项 fail；未执行项绝不冒充通过。
#
# 【范围声明（excluded）】wheel/OCI 制品内容判定不在 source 面（wheel/image
#   子命令，S5b 构建后）；context_manifest_sha256 的登记值由 S5b 自生成的
#   context-manifest.json 取得，本判定只核空态合法性，不自行构建。
#
# 【依赖】依赖方向单一：本模块 → wp1_closure_common＋wp1_closure_sources
#   （module_file 公开名）；全仓无循环 import、无函数内 import。基座私有名
#   （_load_json／_keyset_diff／_reason）按同目录兄弟模块私有 import 先例
#   取用。自身私有助手：_path_violation、_file_digest、_dir_digest。
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

import hashlib
import re
import sys
from pathlib import Path, PurePosixPath

sys.path.insert(0, str(Path(__file__).resolve().parent))
from wp1_closure_common import FAIL, PASS, Verdict, _keyset_diff, _load_json, _reason  # noqa: E402
from wp1_closure_sources import module_file  # noqa: E402

__all__ = ["release_manifest_check", "dir_digest"]

_SCHEMA_VERSION = 1
_STATUS_PREPARED, _STATUS_RELEASED = "prepared", "released"
_ARTIFACT_NAME = "waterprint-municipal-contracts"
_ARTIFACT_KIND = "oci-contract-artifact"
_API_VERSION = "2.0.0"  # C-14 冻结面（dump 侧 info.version 同源，openapi_v2_section 已实检）
_DIGEST_SLOTS = ("context_manifest_sha256", "wheel_sha256", "oci_image_digest")
_INPUT_SLOTS = (
    "openapi", "municipal_data", "public_vectors", "build_config", "oci_recipe",
)
# 单文件输入槽（其余槽=目录聚合摘要；S5b 起 build_config/oci_recipe 为 §7.2/§7.4 构建配方件）
_FILE_INPUT_SLOTS = frozenset({"openapi", "build_config", "oci_recipe"})
_TOP_LEVEL_KEYS = frozenset({
    "schema_version", "status", "artifact", "entries", "allowlist",
    "public_modules", "package_root_shims", "inputs", "digests",
    "install_verify_tests",
})
# ── S5ab 整改冻结面（B1）：source 判定与生成器共用的固定验收输入 ──
# §7.2 十六入口（C-14 面；WP2 扩闭包时随 entries 口径同批修订）
_PUBLIC_MODULES_FIXED = (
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
# 五包根 shim（字节不变复制的惰性聚合包根）
_SHIMS_FIXED = (
    "core/waterprint/__init__.py",
    "core/waterprint/contracts/__init__.py",
    "core/waterprint/registry/__init__.py",
    "server/waterprint_server/__init__.py",
    "server/waterprint_server/services/__init__.py",
)
# 五输入槽路径（B1 槽位互换即拒）
_INPUT_PATHS_FIXED = {
    "openapi": "api-contracts/openapi.json",
    "municipal_data": "data/municipal",
    "public_vectors": "core/tests/contracts/vectors",
    "build_config": "core/pyproject.toml",
    "oci_recipe": "deploy/Dockerfile.municipal-contracts",
}
_HEX64 = re.compile(r"^[0-9a-f]{64}$")
_SCOPE_EXCLUDED = (
    "wheel/OCI 制品内容判定不在 source 面（wheel/image 子命令，S5b 构建后执行）",
    "context_manifest_sha256 登记值归 S5b 自生成的 context-manifest.json（本判定只核空态合法性）",
)


def _path_violation(value: object, repo: Path) -> str | None:
    """仓库相对 posix 路径纪律：非空、非绝对、无 ..、无反斜杠、resolve 不越仓。"""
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
    resolved = repo.joinpath(*pure.parts).resolve()
    if not resolved.is_relative_to(repo):
        return "符号链接逃逸出仓根"
    return None


def _file_digest(path: Path) -> tuple[str, str]:
    """单文件 SHA-256；返回（摘要, 失败原因）。"""
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest(), ""
    except OSError as exc:
        return "", _reason(exc)


def dir_digest(root: Path) -> tuple[str, str]:
    """目录聚合摘要（算法即登记，见规格头）：路径升序行拼接后取 SHA-256。

    符号链接（含指向目录者）与空目录均拒绝——聚合面必须恰为普通文件全集。
    """
    nodes = list(root.rglob("*"))
    if symlink := next((n for n in nodes if n.is_symlink()), None):
        rel = symlink.relative_to(root).as_posix()
        return "", f"含符号链接 {rel}"
    files = sorted(node for node in nodes if not node.is_dir())
    if not files:
        return "", "目录为空"
    lines = ""
    for path in files:
        digest, reason = _file_digest(path)
        if reason:
            return "", f"{path.relative_to(root).as_posix()}: {reason}"
        lines += f"{path.relative_to(root).as_posix()}  {digest}\n"
    return hashlib.sha256(lines.encode("utf-8")).hexdigest(), ""


def _allowlisted(value: str, allowlist: tuple[str, ...]) -> bool:
    """路径落在正允许清单内：目录项（以 / 结尾）匹配目录自身与前缀下全部
    路径；文件项精确相等。"""
    return any(
        (value == prefix[:-1] or value.startswith(prefix))
        if prefix.endswith("/")
        else value == prefix
        for prefix in allowlist
    )


def _in_allowlist_hits(
    paths: list[str], allowlist: tuple[str, ...]
) -> list[str]:
    """清单外路径命中（正允许清单禁令：不在任何前缀内即拒）。"""
    return [f"allowlist 清单外路径：{value}" for value in paths if not _allowlisted(value, allowlist)]


def release_manifest_check(
    manifest_path: Path,
    closure_files: tuple[str, ...],
    *,
    registry_version: str,
    repo: Path,
) -> Verdict:
    """release_manifest_rules：发布清单逐规则正允许清单比对（fail-closed）。"""
    hits: list[str] = []
    skipped: list[str] = []
    try:
        document = _load_json(manifest_path.read_bytes())
    except (OSError, ValueError) as exc:
        return Verdict(
            "release_manifest_rules", FAIL,
            "发布清单不可用，逐规则比对未执行",
            (f"发布清单不可读或不可解析（{_reason(exc)}）：{manifest_path.name}",),
            _SCOPE_EXCLUDED,
            ("逐规则比对未执行：清单不可用",),
        )
    if not isinstance(document, dict):
        return Verdict(
            "release_manifest_rules", FAIL, "发布清单顶层须为对象",
            ("发布清单顶层须为对象", f"实际类型 {type(document).__name__}"),
            _SCOPE_EXCLUDED,
            ("逐规则比对未执行：清单形状非法",),
        )
    # ① schema/键集/status
    if document.get("schema_version") != _SCHEMA_VERSION:
        hits.append(f"schema_version 须为 {_SCHEMA_VERSION}：{document.get('schema_version')!r}")
    if diff := _keyset_diff(set(document), _TOP_LEVEL_KEYS):
        hits.append(f"顶层键集{diff}")
    status = document.get("status")
    if status not in {_STATUS_PREPARED, _STATUS_RELEASED}:
        hits.append(
            f"status 须为 {_STATUS_PREPARED}（S5b 构建前）或 {_STATUS_RELEASED}（构建后）"
            f"：{status!r}（骨架清单被拒）"
        )
    # ② 摘要槽空态（构建前不得虚构摘要）
    digests = document.get("digests")
    if not isinstance(digests, dict):
        hits.append(f"digests 须为对象：{type(digests).__name__}")
    else:
        if diff := _keyset_diff(set(digests), frozenset(_DIGEST_SLOTS)):
            hits.append(f"digests 键集{diff}")
        for slot in _DIGEST_SLOTS:
            value = digests.get(slot)
            if status == _STATUS_PREPARED and value != "":
                hits.append(f"digests/{slot} 构建前须为空串（不得虚构摘要）：{value!r}")
            elif status == _STATUS_RELEASED and not (
                isinstance(value, str) and _HEX64.fullmatch(value)
            ):
                hits.append(f"digests/{slot} 构建后须为 64 位小写十六进制：{value!r}")
    # ③ artifact 身份（C-14 冻结字面＋版本对账）
    artifact = document.get("artifact")
    if not isinstance(artifact, dict):
        hits.append(f"artifact 须为对象：{type(artifact).__name__}")
    else:
        for key, expected in (
            ("name", _ARTIFACT_NAME),
            ("kind", _ARTIFACT_KIND),
            ("api_version", _API_VERSION),
            ("registry_version", registry_version),
        ):
            if artifact.get(key) != expected:
                hits.append(f"artifact/{key} 须为 {expected!r}：{artifact.get(key)!r}")
        tail_empty = status == _STATUS_PREPARED
        for key in ("version", "image_ref"):
            value = artifact.get(key)
            if tail_empty and value != "":
                hits.append(f"artifact/{key} 构建前须为空串（不得虚构）：{value!r}")
            elif not tail_empty and not (isinstance(value, str) and value):
                hits.append(f"artifact/{key} 构建后须为非空字符串：{value!r}")
    # ④ 正允许清单
    allowlist_raw = document.get("allowlist")
    allowlist: tuple[str, ...] = ()
    if not isinstance(allowlist_raw, list) or not allowlist_raw:
        hits.append("allowlist 须为非空数组（空允许清单=拒绝，不得以空集过关）")
    else:
        for value in allowlist_raw:
            if violation := _path_violation(value, repo):
                hits.append(f"allowlist 路径违规（{violation}）：{value!r}")
            elif isinstance(value, str):
                allowlist += (value,)
    # ⑤ entries ≡ 闭包（双向恰等；升序无重复=重复输出禁令）
    entries_raw = document.get("entries")
    entries: list[str] = []
    if not isinstance(entries_raw, list) or not entries_raw:
        hits.append("entries 须为非空数组（空清单=拒绝）")
    else:
        if not all(isinstance(value, str) for value in entries_raw):
            hits.append("entries 条目须为字符串路径（非对象条目即拒）")
        else:
            entries = entries_raw
            if entries != sorted(set(entries)):
                hits.append("entries 须升序且无重复（重复输出禁令）")
            for value in entries:
                if violation := _path_violation(value, repo):
                    hits.append(f"entries 路径违规（{violation}）：{value!r}")
            declared, actual = set(entries), set(closure_files)
            hits.extend(
                f"entries 多于闭包（清单外休眠内容）：{value}"
                for value in sorted(declared - actual)
            )
            hits.extend(
                f"闭包文件未登记于 entries：{value}" for value in sorted(actual - declared)
            )
    # ⑥ 公开模块（§7.4 仓外 import 验收表）
    modules_raw = document.get("public_modules")
    if not isinstance(modules_raw, list) or not modules_raw:
        hits.append("public_modules 须为非空数组")
    else:
        if not all(isinstance(value, str) for value in modules_raw):
            hits.append("public_modules 条目须为字符串点名")
        else:
            if len(modules_raw) != len(set(modules_raw)):
                hits.append("public_modules 须无重复")
            if sorted(modules_raw) != sorted(_PUBLIC_MODULES_FIXED):
                extra = sorted(set(modules_raw) - set(_PUBLIC_MODULES_FIXED))
                missing = sorted(set(_PUBLIC_MODULES_FIXED) - set(modules_raw))
                hits.append(
                    f"public_modules 须恰等 §7.2 十六入口冻结面"
                    f"（多={extra} 缺={missing}——削减/替换即拒，B1）"
                )
            for dotted in modules_raw:
                path = module_file(dotted)
                if path is None:
                    hits.append(f"public_modules 解析不到仓内模块：{dotted}")
                    continue
                try:
                    rel = path.relative_to(repo).as_posix()
                except ValueError:
                    hits.append(f"public_modules 解析越出仓根（repo 与闭包引擎仓根不一致）：{dotted}")
                    continue
                if rel not in entries:
                    hits.append(f"public_modules 文件不在 entries：{dotted} → {rel}")
    # ⑦ 包根 shim
    shims_raw = document.get("package_root_shims")
    if not isinstance(shims_raw, list) or not shims_raw:
        hits.append("package_root_shims 须为非空数组")
    else:
        for value in shims_raw:
            if not isinstance(value, str):
                hits.append(f"package_root_shims 条目须为字符串路径：{value!r}")
            elif value not in entries:
                hits.append(f"package_root_shims 不在 entries：{value}")
            elif not value.endswith("__init__.py"):
                hits.append(f"package_root_shims 须为包根 __init__.py：{value}")
        if isinstance(shims_raw, list) and shims_raw and all(
            isinstance(value, str) for value in shims_raw
        ) and sorted(shims_raw) != sorted(_SHIMS_FIXED):
            extra = sorted(set(shims_raw) - set(_SHIMS_FIXED))
            missing = sorted(set(_SHIMS_FIXED) - set(shims_raw))
            hits.append(
                f"package_root_shims 须恰等五包根冻结面（多={extra} 缺={missing}——"
                "重复与削减即拒，B1）"
            )
    # ⑧ inputs（五槽 path＋sha256；摘要篡改即拒；B1 起槽路径冻结恰等）
    inputs = document.get("inputs")
    if not isinstance(inputs, dict):
        hits.append(f"inputs 须为对象：{type(inputs).__name__}")
    else:
        if diff := _keyset_diff(set(inputs), frozenset(_INPUT_SLOTS)):
            hits.append(f"inputs 键集{diff}")
        input_paths: list[str] = []
        for slot in _INPUT_SLOTS:
            spec = inputs.get(slot)
            if not isinstance(spec, dict):
                hits.append(f"inputs/{slot} 须为对象：{type(spec).__name__}")
                continue
            if diff := _keyset_diff(set(spec), frozenset({"path", "sha256"})):
                hits.append(f"inputs/{slot} 键集{diff}")
                continue
            path_value, declared = spec["path"], spec["sha256"]
            if isinstance(path_value, str) and path_value != _INPUT_PATHS_FIXED.get(slot):
                hits.append(
                    f"inputs/{slot} 路径须恰为 {_INPUT_PATHS_FIXED.get(slot)!r}：{path_value!r}"
                    "（槽位互换/替换即拒，B1）"
                )
            if violation := _path_violation(path_value, repo):
                hits.append(f"inputs/{slot} 路径违规（{violation}）：{path_value!r}")
                continue
            assert isinstance(path_value, str)
            input_paths.append(path_value)
            root = repo.joinpath(*PurePosixPath(path_value).parts)
            if slot in _FILE_INPUT_SLOTS:
                if not root.is_file():
                    hits.append(f"inputs/{slot} 须为现存文件：{path_value}")
                    continue
                actual, reason = _file_digest(root)
            else:
                if not root.is_dir():
                    hits.append(f"inputs/{slot} 须为现存目录：{path_value}")
                    continue
                actual, reason = dir_digest(root)
            if reason:
                hits.append(f"inputs/{slot} 摘要未算（{reason}）：{path_value}")
            elif actual != declared:
                hits.append(
                    f"inputs/{slot} 摘要不符（疑似被篡改）：{path_value}"
                    f" 登记={declared!r} 实算={actual!r}"
                )
        hits.extend(_in_allowlist_hits(input_paths, allowlist))
    # ⑨ entries 全量过允许清单
    hits.extend(_in_allowlist_hits(entries, allowlist))
    # ⑩ install_verify_tests（M5 权威集；形状与在场性执法，值集主控冻结）
    verify_raw = document.get("install_verify_tests")
    if not isinstance(verify_raw, list) or not verify_raw:
        hits.append(
            f"install_verify_tests 须为非空数组（安装态验收测试清单）：{type(verify_raw).__name__}"
        )
    elif not all(isinstance(value, str) for value in verify_raw):
        hits.append("install_verify_tests 条目须为字符串路径")
    elif verify_raw != sorted(set(verify_raw)):
        hits.append("install_verify_tests 须升序且无重复")
    else:
        for value in verify_raw:
            if violation := _path_violation(value, repo):
                hits.append(f"install_verify_tests 路径违规（{violation}）：{value!r}")
            elif not (value.startswith("core/tests/") and value.endswith(".py")):
                hits.append(
                    f"install_verify_tests 须为 core/tests/**.py 测试路径：{value}"
                )
            elif not (repo / value).is_file():
                hits.append(f"install_verify_tests 文件不在场：{value}")
    detail = (
        f"发布清单正允许清单比对：entries {len(entries)}≡闭包 {len(closure_files)}；"
        f"allowlist {len(allowlist)} 项；公开模块 "
        f"{len(modules_raw) if isinstance(modules_raw, list) else 0}；"
        f"包根 shim {len(shims_raw) if isinstance(shims_raw, list) else 0}；"
        f"输入摘要 {len(_INPUT_SLOTS)} 槽；安装态验收测试 "
        f"{len(verify_raw) if isinstance(verify_raw, list) else 0} 件；status={status!r}"
    )
    return Verdict(
        "release_manifest_rules", FAIL if hits else PASS, detail,
        tuple(hits), _SCOPE_EXCLUDED, tuple(skipped),
    )
