"""municipal 新主干闭包门禁：source/wheel/image/acceptance 四子命令 fail-closed 扫描。

输入:  source=--entry×N/--registry-version/--openapi/--data-root/--release-manifest；
       wheel=--wheel/--require-no-mine-content；image=--image/--require-no-mine-content；
       acceptance=--junit×N/--require-complete-baseline
输出:  JSON 报告（stdout：status、逐项 checks〔命中/排除〕、扫描起点、未执行项）
       + 退出码 EXIT_OK=0 全部通过；EXIT_FAIL=1 存在 fail；EXIT_BLOCKED=2 存在
       not_implemented 或输入缺失/不可解析（未执行项绝不冒充通过）
"""

# ══════════════════════════════════════════════════════════════════
# 规格（WP1-b1 S0 骨架，2026-11-23；registry-boundary §4.2～§4.3、
# implementation-plan §7）：U-5 严格口径——新主干 wheel/OCI 契约制品/发布
# 清单不含矿井水功能代码、数据、测试或验收条目，不允许 dormant bytes
# （不可达但物理存在）作放宽口径。
#
# 【四子命令】source=自显式入口递归 AST import 闭包+24 类结构注册目录+
#   OpenAPI/data/发布清单；wheel=archive 成员/RECORD/Python·JSON·YAML 文本
#   结构；image=各层文件与 whiteout；acceptance=精确 nodeid 全集对照批准
#   基线（防参数化用例消失即假绿）。
#
# 【S0 落地面】参数框架；fail-closed 报告结构（Check/Report）；输入校验
#   （缺失/不可解析记 fail）；source 的 AST import 闭包遍历
#   （import_closure——机制起步：只展开、不判定）。判定规则——禁入模块
#   集、结构目录比对、OpenAPI 段、数据引用、wheel/image 文本扫描、
#   nodeid 基线——逐项登记 not_implemented，归实现批 S1（source）、S5
#   （wheel/image）、S7c（acceptance）。在此之前任何子命令都不可能退出
#   EXIT_OK：未执行项不得写成通过。
#
# 【报告口径】（registry §4.2）扫描必须同时报告命中、排除、扫描起点、
#   产物版本与未执行项；禁止只做 grep 后宣布合规。汇总态取
#   fail > not_implemented > pass；空检查集或存在未执行项即不得为 pass。
#
# 【闭包遍历口径】入口须是仓内具体模块（core/waterprint、server/
#   waterprint_server 两包根之下，裸包根不作入口）；解析到的模块连同其
#   运行期父包 __init__ 一并入闭包。import 语句与 from-import 基模块
#   必须解析到仓内模块，解析不到记 unresolved（fail）；`from X import
#   name` 的 X.name 解析不到文件只是 X 的属性（非子模块），不计；其余
#   顶层模块记 external（stdlib/三方，只登记不入闭包）。函数体内 import
#   （惰性导入，运行期可达）入闭包；`if TYPE_CHECKING:` 块内 import 属
#   静态面依赖、运行期不可达，不入闭包（U-5 禁 dormant bytes；
#   check_module_graph 规则①同口径）；闭包内文件不可解析记 errors。
#
# 【fail-closed】--entry/--junit 可重复且至少一项；缺参由 argparse 退出 2；
#   路径只做存在性/可解析性校验（越界与符号链接逃逸归 S5 的构建上下文
#   生成器）。纯标准库、系统 Python 直跑；YAML 解析如需经 core venv。
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

import argparse
import ast
import json
import sys
import xml.etree.ElementTree as ET
import zipfile
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
EXIT_OK, EXIT_FAIL, EXIT_BLOCKED = 0, 1, 2
PASS, FAIL, NOT_IMPLEMENTED = "pass", "fail", "not_implemented"
# 仓内 Python 包根 → 源码目录（其余顶层模块=stdlib/三方，不入闭包）
_PACKAGE_DIRS: dict[str, Path] = {
    "waterprint": REPO / "core" / "waterprint",
    "waterprint_server": REPO / "server" / "waterprint_server",
}


@dataclass(frozen=True)
class Check:
    """单项检查：status∈{pass, fail, not_implemented}；hits=命中；excluded=排除项。"""

    name: str
    status: str
    detail: str = ""
    hits: tuple[str, ...] = ()
    excluded: tuple[str, ...] = ()


@dataclass
class Report:
    """fail-closed 报告：汇总态 fail > not_implemented > pass；空检查集=拒绝。"""

    subcommand: str
    inputs: dict[str, object]
    checks: list[Check] = field(default_factory=list)
    not_run: list[str] = field(default_factory=list)

    def add(self, check: Check) -> None:
        self.checks.append(check)

    @property
    def status(self) -> str:
        """汇总态：任一 fail→fail；空集/有未执行项/任一非 pass→not_implemented；否则 pass。"""
        statuses = {check.status for check in self.checks}
        if FAIL in statuses:
            return FAIL
        if not self.checks or self.not_run or statuses != {PASS}:
            return NOT_IMPLEMENTED
        return PASS

    @property
    def exit_code(self) -> int:
        return {PASS: EXIT_OK, FAIL: EXIT_FAIL, NOT_IMPLEMENTED: EXIT_BLOCKED}[self.status]

    def to_dict(self) -> dict[str, object]:
        return {
            "subcommand": self.subcommand,
            "status": self.status,
            "exit_code": self.exit_code,
            "inputs": self.inputs,
            "checks": [
                {
                    "name": check.name,
                    "status": check.status,
                    "detail": check.detail,
                    "hits": list(check.hits),
                    "excluded": list(check.excluded),
                }
                for check in self.checks
            ],
            "not_run": list(self.not_run),
            "summary": {
                state: sum(1 for check in self.checks if check.status == state)
                for state in (PASS, FAIL, NOT_IMPLEMENTED)
            },
        }

    def emit(self) -> None:
        print(json.dumps(self.to_dict(), ensure_ascii=False, indent=2, sort_keys=True))


@dataclass(frozen=True)
class Closure:
    """AST import 闭包遍历结果（仓库相对 posix 路径/模块名，均升序）。"""

    files: tuple[str, ...]  # 闭包内仓内源文件（含运行期父包 __init__）
    unresolved: tuple[str, ...]  # 仓内包根下解析不到模块文件的 import 目标
    external: tuple[str, ...]  # 外部顶层模块名（stdlib/三方，不入闭包）
    errors: tuple[str, ...]  # 闭包内不可解析文件（path: 错误）


def _module_file(dotted: str) -> Path | None:
    """仓内模块名 → 源文件路径（含包根，包=__init__.py）；外部模块或不存在=None。"""
    head, _, rest = dotted.partition(".")
    base = _PACKAGE_DIRS.get(head)
    if base is None:
        return None
    target = base.joinpath(*rest.split(".")) if rest else base
    if (target / "__init__.py").is_file():
        return target / "__init__.py"
    module_path = target.with_suffix(".py")
    return module_path if module_path.is_file() else None


def _is_entry_module(dotted: str) -> bool:
    """入口须为仓内具体模块：裸包根（waterprint / waterprint_server）不作入口。"""
    return bool(dotted.partition(".")[2]) and _module_file(dotted) is not None


def _is_type_checking(test: ast.expr) -> bool:
    """`if TYPE_CHECKING:` 判定面（ast.Name 或 ast.Attribute，check_module_graph 规则①同口径）。"""
    return (isinstance(test, ast.Name) and test.id == "TYPE_CHECKING") or (
        isinstance(test, ast.Attribute) and test.attr == "TYPE_CHECKING"
    )


def _walk_runtime(node: ast.AST) -> Iterator[ast.AST]:
    """运行期可达节点遍历：函数体内 import（惰性导入可达）入闭包。

    `if TYPE_CHECKING:` 块整体跳过——静态面依赖运行期不可达，按 U-5 不得
    以其为由把模块打进新主干产物（dormant bytes）。
    """
    for child in ast.iter_child_nodes(node):
        if isinstance(child, ast.If) and _is_type_checking(child.test):
            continue
        yield child
        yield from _walk_runtime(child)


def _import_targets(tree: ast.Module, dotted: str) -> Iterator[tuple[str, bool]]:
    """AST 内运行期可达的 import 目标 →（模块名, 是否必须为模块）。

    import 语句与 from-import 的基模块必须解析到模块；`from X import
    name` 的 X.name 解析不到文件时只是 X 的属性（非子模块），不构成
    unresolved。
    """
    path = _module_file(dotted)
    is_package = path is not None and path.name == "__init__.py"
    package_parts = dotted.split(".") if is_package else dotted.split(".")[:-1]
    for node in _walk_runtime(tree):
        if isinstance(node, ast.Import):
            yield from ((alias.name, True) for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            if node.level == 0:
                base = node.module or ""
            else:
                head = package_parts[: len(package_parts) - (node.level - 1)]
                base = ".".join([*head, *([node.module] if node.module else [])])
            if base:
                yield base, True
                yield from ((f"{base}.{alias.name}", False) for alias in node.names)


def import_closure(entries: tuple[str, ...]) -> Closure:
    """自入口模块出发的仓内 AST import 闭包（只展开、不判定）。"""
    queue = list(entries)
    seen: set[str] = set()
    files: set[str] = set()
    unresolved: set[str] = set()
    external: set[str] = set()
    errors: set[str] = set()
    while queue:
        dotted = queue.pop()
        if dotted in seen:
            continue
        seen.add(dotted)
        path = _module_file(dotted)
        if path is None:
            unresolved.add(dotted)
            continue
        files.add(path.relative_to(REPO).as_posix())
        parts = dotted.split(".")
        queue.extend(".".join(parts[:size]) for size in range(1, len(parts)))  # 运行期父包
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"))
        except (SyntaxError, UnicodeDecodeError, OSError) as exc:
            errors.add(f"{path.relative_to(REPO).as_posix()}: {exc}")
            continue
        for target, must_be_module in _import_targets(tree, dotted):
            if _module_file(target) is not None:
                queue.append(target)
            elif must_be_module and target.partition(".")[0] in _PACKAGE_DIRS:
                unresolved.add(target)
            elif must_be_module:
                external.add(target.partition(".")[0])
    return Closure(
        files=tuple(sorted(files)),
        unresolved=tuple(sorted(unresolved)),
        external=tuple(sorted(external)),
        errors=tuple(sorted(errors)),
    )


def _add(report: Report, name: str, ok: bool, detail: str, hits: tuple[str, ...] = ()) -> None:
    """按布尔结果登记一项 pass/fail 检查。"""
    report.add(Check(name, PASS if ok else FAIL, detail, hits=hits))


def _input_present(report: Report, label: str, value: str) -> None:
    """输入在场性校验（fail-closed）：空值或仓库相对路径不存在记 fail。"""
    present = bool(value.strip()) and (REPO / value).exists()
    _add(report, f"input_present:{label}", present, "扫描输入须在场", () if present else (value,))


def _deferred(report: Report, checks: tuple[tuple[str, str], ...]) -> None:
    """判定项登记：S0 骨架未落地的规则逐项 not_implemented（归后续子步）。"""
    for name, owner in checks:
        report.add(Check(name, NOT_IMPLEMENTED, f"判定规则归 {owner}"))


def run_source(args: argparse.Namespace) -> int:
    """source：入口可解析 → AST import 闭包展开；判定项 S0 登记 not_implemented。"""
    report = Report("source", {
        "entries": list(args.entry),
        "registry_version": args.registry_version,
        "openapi": args.openapi,
        "data_root": args.data_root,
        "release_manifest": args.release_manifest,
    })
    unresolvable = tuple(entry for entry in args.entry if not _is_entry_module(entry))
    _add(report, "entries_resolvable", not unresolvable, "扫描起点须为仓内具体模块", unresolvable)
    if unresolvable:
        report.not_run.append("import_closure: 存在不可解析入口，闭包遍历未执行")
    else:
        closure = import_closure(tuple(args.entry))
        broken = closure.unresolved + closure.errors
        report.add(Check(
            "import_closure",
            FAIL if broken else PASS,
            "仅展开 AST import 闭包（S0 机制起步，不含禁入判定）",
            hits=broken,
            excluded=closure.external,
        ))
        report.inputs["closure_files"] = list(closure.files)
    _input_present(report, "openapi", args.openapi)
    _input_present(report, "data_root", args.data_root)
    _input_present(report, "release_manifest", args.release_manifest)
    _deferred(report, (
        ("forbidden_imports", "S1（禁入模块集判定）"),
        ("registry_catalog", "S1/S3（24 类结构注册目录比对）"),
        ("openapi_v2_section", "S4（OpenAPI /api/v2 段复核）"),
        ("data_package", "S1/S3（data 包与依赖索引禁入引用）"),
        ("release_manifest_rules", "S5（发布清单正允许清单比对）"),
    ))
    report.emit()
    return report.exit_code


def run_wheel(args: argparse.Namespace) -> int:
    """wheel：zip 可读性校验；成员/RECORD/文本结构扫描 S0 登记 not_implemented。"""
    report = Report(
        "wheel", {"wheel": args.wheel, "require_no_mine_content": args.require_no_mine_content}
    )
    try:
        with zipfile.ZipFile(args.wheel) as archive:
            members = len(archive.namelist())
            corrupt = archive.testzip()
    except (zipfile.BadZipFile, OSError) as exc:
        _add(report, "wheel_readable", False, "wheel 缺失或不是合法 zip", (f"{args.wheel}: {exc}",))
        report.not_run.append("archive 成员扫描：wheel 不可读，未执行")
    else:
        _add(
            report, "wheel_readable", corrupt is None, f"zip 成员 {members}",
            () if corrupt is None else (corrupt,),
        )
    _deferred(report, (
        ("archive_members", "S5（成员清单禁入文件判定）"),
        ("record_integrity", "S5（RECORD 哈希与成员对账）"),
        ("text_content", "S5（Python/JSON/YAML 文本结构扫描）"),
    ))
    report.emit()
    return report.exit_code


def run_image(args: argparse.Namespace) -> int:
    """image：镜像引用在场性；各层/whiteout/文本扫描 S0 登记 not_implemented。"""
    report = Report(
        "image", {"image": args.image, "require_no_mine_content": args.require_no_mine_content}
    )
    present = bool(args.image.strip())
    _add(report, "image_reference", present, "镜像引用须非空", () if present else (args.image,))
    _deferred(report, (
        ("image_layers", "S5（镜像各层文件扫描，经 docker save 导出 tar）"),
        ("image_whiteouts", "S5（whiteout 层比对）"),
        ("image_text_content", "S5（镜像内文本/OpenAPI/静态资源扫描）"),
    ))
    report.emit()
    return report.exit_code


def run_acceptance(args: argparse.Namespace) -> int:
    """acceptance：JUnit 逐件可读性；计数与 nodeid 基线比对 S0 登记 not_implemented。"""
    report = Report("acceptance", {
        "junit": list(args.junit),
        "require_complete_baseline": args.require_complete_baseline,
    })
    for junit in args.junit:
        try:
            cases = sum(1 for _ in ET.parse(junit).getroot().iter("testcase"))
        except (OSError, ET.ParseError) as exc:
            _add(
                report, f"junit_readable:{junit}", False, "JUnit 缺失或不可解析",
                (f"{junit}: {exc}",),
            )
        else:
            _add(report, f"junit_readable:{junit}", True, f"testcase {cases}")
    _input_present(report, "acceptance_baseline", args.require_complete_baseline)
    _deferred(report, (
        ("junit_counts_vs_manifest", "S7c（JUnit tests 总数对照 manifest 批准计数）"),
        ("nodeid_baseline_match", "S7c（精确 nodeid 全集对照批准基线）"),
    ))
    report.emit()
    return report.exit_code


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="municipal 新主干闭包门禁（U-5 严格口径；fail-closed）"
    )
    sub = parser.add_subparsers(dest="subcommand", required=True)
    strict = {"action": "store_true", "help": "严格要求不含矿井水内容"}
    source = sub.add_parser("source", help="新入口 AST import 闭包+注册目录+OpenAPI+data+发布清单")
    source.add_argument(
        "--entry", action="append", required=True, metavar="DOTTED",
        help="新主干 Python 入口模块（可重复）",
    )
    source.add_argument(
        "--registry-version", required=True, help="显式 registry_version（禁隐式 latest）"
    )
    source.add_argument("--openapi", required=True, help="OpenAPI 入库件（仓库相对路径）")
    source.add_argument("--data-root", required=True, help="municipal 数据包根（仓库相对路径）")
    source.add_argument("--release-manifest", required=True, help="发布清单（仓库相对路径）")
    source.set_defaults(run=run_source)
    wheel = sub.add_parser("wheel", help="wheel archive/RECORD/文本结构")
    wheel.add_argument("--wheel", required=True, help="新主干 wheel 路径")
    wheel.add_argument("--require-no-mine-content", **strict)
    wheel.set_defaults(run=run_wheel)
    image = sub.add_parser("image", help="镜像各层与 whiteout")
    image.add_argument("--image", required=True, help="新主干契约制品镜像引用")
    image.add_argument("--require-no-mine-content", **strict)
    image.set_defaults(run=run_image)
    acceptance = sub.add_parser("acceptance", help="精确 nodeid 全集对照批准基线")
    acceptance.add_argument("--junit", action="append", required=True, help="JUnit XML（可重复）")
    acceptance.add_argument(
        "--require-complete-baseline", required=True, help="批准的 nodeid 基线文件（仓库相对路径）"
    )
    acceptance.set_defaults(run=run_acceptance)
    return parser


def main(argv: list[str] | None = None) -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    args = _build_parser().parse_args(argv)
    return int(args.run(args))


if __name__ == "__main__":
    raise SystemExit(main())
