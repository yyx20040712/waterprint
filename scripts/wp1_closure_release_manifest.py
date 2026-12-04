"""closure source 子命令判定规则：发布清单逐规则比对（inspection＋绑定两段）。

输入:  发布清单 deploy/municipal-release-manifest.json（路径由调用方给出）＋
       source 子命令已展开的 AST import 闭包文件集＋--registry-version＋仓根
输出:  Verdict 判定数据（release_manifest_rules：名称/状态/详情/命中/排除/未
       执行；Check 包装与报告归 check_municipal_closure）；命中含规则名与具体
       路径/指针；bind_release_manifest＝wheel/image/生成器同源的统一绑定入口
"""

# ══════════════════════════════════════════════════════════════════
# 规格（WP1-b1 S5a 创建；S5 整改批 5 重构——B1/M3 一份前置条件，主控裁定）。
# 纯标准库、系统 Python 直跑；不 import pydantic 与 waterprint/waterprint_
# server 包。
#
# 【两段判定】形状/冻结面/两态义务归 wp1_closure_manifest_invariants
#   .inspect_release_manifest（冻结字面自本件迁入单源——十六公开模块/五包
#   根/五输入槽一一绑定/artifact 六键/摘要三槽/顶层十键，不复制两套）；与
#   环境有关的存在/摘要/闭包比对归本件绑定段（bind_release_manifest＝统一
#   绑定入口：严格读**一份字节**→形状核→以给定 repo/registry/独立闭包收集
#   文件事实，仅绑定成功才有可消费视图）。wheel/image 调同一绑定，不在 CLI
#   复写字段规则；无独立闭包参数时自冻结十六入口复算（闭包失算或 repo 解
#   析根不一致即拒）。release_manifest_check 保持公开签名（内部包装规则；
#   prepare_municipal_context 消费同一判定面）。
#
# 【绑定事实】公开模块逐名 module_file 解析∈entries；package_root_shims 在
#   场且为包根 __init__.py；entries/inputs 落正允许清单；inputs 逐件复算
#   （单文件 SHA-256／目录 dir_digest 聚合——path-first 逐行 f"{路径}  "
#   f"{sha256}\\n"（UTF-8）拼接后取 SHA-256；目录拒符号链接与空集）；
#   install_verify_tests 逐件在场。输入摘要与三制品槽不是同一组。
#
# 【fail-closed】清单缺失/不可解析/顶层非对象即 fail 并登记未执行项；可独
#   立执行的规则不被单点失败阻断，但任一命中即整项 fail。
#
# 【依赖】依赖方向单一：本模块 → wp1_closure_manifest_invariants＋
#   wp1_closure_common＋wp1_closure_sources（import_closure/module_file）；
#   全仓无循环 import、无函数内 import。
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

import hashlib
import sys
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath

sys.path.insert(0, str(Path(__file__).resolve().parent))
from wp1_closure_common import FAIL, PASS, Verdict, _load_json, _reason  # noqa: E402
from wp1_closure_manifest_invariants import (  # noqa: E402
    FILE_INPUT_SLOTS,
    INPUT_PATHS_FIXED,
    PUBLIC_MODULES_FIXED,
    inspect_release_manifest,
)
from wp1_closure_sources import import_closure, module_file  # noqa: E402

__all__ = ["release_manifest_check", "dir_digest", "bind_release_manifest"]

_SCOPE_EXCLUDED = (
    "wheel/OCI 制品内容判定不在 source 面（wheel/image 子命令，S5b 构建后执行）",
    "context_manifest_sha256 登记值归 S5b 自生成的 context-manifest.json（本判定只核空态合法性）",
)


def _path_violation_env(value: object, repo: Path) -> str | None:
    """仓库相对路径环境纪律（resolve 不越仓根；语法面归不变量核）。"""
    if not isinstance(value, str) or not value:
        return "须为非空字符串"
    resolved = repo.joinpath(*PurePosixPath(value).parts).resolve()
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
    """目录聚合摘要（算法即登记，path-first；S5ab 勘误后唯一格式）。"""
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
    """路径落在正允许清单内：目录项（以 / 结尾）匹配前缀下全部路径。"""
    return any(
        (value == prefix[:-1] or value.startswith(prefix))
        if prefix.endswith("/")
        else value == prefix
        for prefix in allowlist
    )


@dataclass(frozen=True)
class Binding:
    """发布清单绑定：形状凭据＋环境事实（仅 ok 时才有可消费视图）。"""

    inspection: object                      # ManifestInspection
    document: dict
    closure_files: tuple[str, ...]
    reasons: tuple[str, ...] = ()
    resolved_closure: tuple[str, ...] = field(default_factory=tuple)

    @property
    def ok(self) -> bool:
        """形状与两态义务全过且环境事实零命中。"""
        inspection = self.inspection
        return inspection.proven and not self.reasons

    @property
    def state(self) -> str:
        return self.inspection.state


def bind_release_manifest(
    manifest_path: Path,
    *,
    registry_version: str | None,
    repo: Path,
    closure_files: tuple[str, ...] | None = None,
) -> Binding:
    """统一绑定入口：严格读一份字节→形状核→收集环境事实（wheel/image/生成
    器同源；无独立闭包参数时自冻结十六入口复算）。"""
    try:
        document = _load_json(manifest_path.read_bytes())
        if not isinstance(document, dict):
            raise ValueError("顶层须为对象")
    except (OSError, ValueError) as exc:
        return Binding(
            inspection=inspect_release_manifest({}, registry_version=registry_version),
            document={},
            closure_files=(),
            reasons=(f"发布清单不可读或不可解析（{_reason(exc)}）：{manifest_path.name}",),
        )
    inspection = inspect_release_manifest(document, registry_version=registry_version)
    # 形状失败也收集可独立运行的环境事实（可解析版本与非法公开名分别留诊断）
    reasons: list[str] = []
    resolved = _collect_facts(inspection, document, repo, closure_files, reasons)
    return Binding(
        inspection=inspection, document=document, closure_files=tuple(closure_files or ()),
        reasons=tuple(reasons), resolved_closure=resolved,
    )


def _collect_facts(inspection, document: dict, repo: Path,
                   closure_files: tuple[str, ...] | None, reasons: list[str]) -> tuple[str, ...]:
    """环境事实：闭包≡entries、模块解析、shim 在场、输入摘要复算、允许面。"""
    if closure_files is None:
        closure = import_closure(tuple(inspection.public_modules))
        if closure.unresolved or closure.errors:
            reasons.append("发布闭包复算残缺（冻结十六入口起点）")
            reasons.extend([*closure.unresolved, *closure.errors][:8])
            closure_files = ()
        else:
            closure_files = closure.files
    declared, actual = set(inspection.entries), set(closure_files)
    reasons.extend(
        f"entries 多于闭包（清单外休眠内容）：{value}" for value in sorted(declared - actual)
    )
    reasons.extend(f"闭包文件未登记于 entries：{value}" for value in sorted(actual - declared))
    allowlist = inspection.allowlist
    for dotted in inspection.public_modules:
        path = module_file(dotted)
        if path is None:
            reasons.append(f"public_modules 解析不到仓内模块：{dotted}")
            continue
        try:
            rel = path.relative_to(repo).as_posix()
        except ValueError:
            reasons.append(f"public_modules 解析越出仓根（repo 与闭包引擎仓根不一致）：{dotted}")
            continue
        if rel not in declared:
            reasons.append(f"public_modules 文件不在 entries：{dotted} → {rel}")
    for value in inspection.package_root_shims:
        if value not in declared:
            reasons.append(f"package_root_shims 不在 entries：{value}")
        if not (repo / value).is_file():
            reasons.append(f"package_root_shims 须为在场的包根 __init__.py：{value}")
    for slot, spec in inspection.inputs.items():
        path_value, declared_digest = spec["path"], spec["sha256"]
        if violation := _path_violation_env(path_value, repo):
            reasons.append(f"inputs/{slot} 路径违规（{violation}）：{path_value!r}")
            continue
        root = repo.joinpath(*PurePosixPath(path_value).parts)
        if slot in FILE_INPUT_SLOTS:
            if not root.is_file():
                reasons.append(f"inputs/{slot} 须为现存文件：{path_value}")
                continue
            actual_digest, reason = _file_digest(root)
        else:
            if not root.is_dir():
                reasons.append(f"inputs/{slot} 须为现存目录：{path_value}")
                continue
            actual_digest, reason = dir_digest(root)
        if reason:
            reasons.append(f"inputs/{slot} 摘要未算（{reason}）：{path_value}")
        elif actual_digest != declared_digest:
            reasons.append(
                f"inputs/{slot} 摘要不符（疑似被篡改）：{path_value}"
                f" 登记={declared_digest!r} 实算={actual_digest!r}"
            )
    for value in (*inspection.entries, *(spec["path"] for spec in inspection.inputs.values())):
        if not _allowlisted(value, allowlist):
            reasons.append(f"allowlist 清单外路径：{value}")
    for value in inspection.install_verify_tests:
        if violation := _path_violation_env(value, repo):
            reasons.append(f"install_verify_tests 路径违规（{violation}）：{value!r}")
        elif not (repo / value).is_file():
            reasons.append(f"install_verify_tests 文件不在场：{value}")
    return tuple(closure_files or ())


def release_manifest_check(
    manifest_path: Path,
    closure_files: tuple[str, ...],
    *,
    registry_version: str,
    repo: Path,
) -> Verdict:
    """release_manifest_rules：发布清单逐规则比对（fail-closed；签名不变）。"""
    binding = bind_release_manifest(
        manifest_path, registry_version=registry_version, repo=repo,
        closure_files=tuple(closure_files),
    )
    inspection = binding.inspection
    if not isinstance(binding.document, dict) and binding.reasons and not inspection.errors:
        return Verdict(
            "release_manifest_rules", FAIL,
            "发布清单不可用，逐规则比对未执行",
            tuple(binding.reasons), _SCOPE_EXCLUDED,
            ("逐规则比对未执行：清单不可用",),
        )
    if not isinstance(binding.document, dict):
        return Verdict(
            "release_manifest_rules", FAIL, "发布清单顶层须为对象",
            tuple(inspection.errors) or ("发布清单顶层须为对象",),
            _SCOPE_EXCLUDED, ("逐规则比对未执行：清单形状非法",),
        )
    hits = [*inspection.errors, *inspection.state_errors, *binding.reasons]
    detail = (
        f"发布清单正允许清单比对：entries {len(inspection.entries)}≡闭包 "
        f"{len(binding.resolved_closure)}；allowlist {len(inspection.allowlist)} 项；"
        f"公开模块 {len(inspection.public_modules)}；包根 shim "
        f"{len(inspection.package_root_shims)}；输入摘要 5 槽；安装态验收测试 "
        f"{len(inspection.install_verify_tests)} 件；status={inspection.status!r}"
    )
    return Verdict(
        "release_manifest_rules", FAIL if hits else PASS, detail,
        tuple(hits), _SCOPE_EXCLUDED, (),
    )
