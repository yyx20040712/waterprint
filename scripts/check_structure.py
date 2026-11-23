"""结构同步门禁：源码文件与 docs/file-contracts.md 职责表双向一致。

输入:  职责表（markdown 表格中反引号包裹的路径）+ 实际目录树
       + scripts/wp1_file_contracts.toml（WP1 预登记源）
输出:  不同步清单（退出码 1）或 OK 摘要（退出码 0；WP1 过渡态逐项
       [PENDING] 标记并计入汇总行）
"""

# ══════════════════════════════════════════════════════════════════
# 规格说明：AGENTS §2"职责表登记"行——新增/改名文件必须同步职责表。
# 规则：
#   a) core/waterprint 与 server/waterprint_server 下每个非 __init__.py
#      必须出现在表中（已登记单元包目录内文件豁免，§3 按包登记）；
#      表中 .py 路径必须存在（WP1 预登记过渡态例外见规则 f）；
#   b) units_lib 单元包按"包目录（带斜杠）"登记；包内结构按 AGENTS §11 校验
#      （manifest.py/compute.py/constraints.py/README.md/tests/ 两测试）；
#   c) scripts/*.py 必须登记于第 4 节；
#   d) agent/waterprint_agent 下每个非 __init__.py 必须登记（AI1 集成批
#      2026-09-13——agent 面纳入与 core/server 同款双向机器强制）；
#   e) desktop/waterprint_desktop 下每个非 __init__.py 必须登记（联机
#      第七批 b7 2026-11-19，ADR-028——desktop 桌面壳面同款双向强制）；
#   f) WP1 预登记面（WP1-b1 S0 2026-11-23；implementation-plan §2.1）：
#      登记源=scripts/wp1_file_contracts.toml，经 gen_contract_lines.py
#      --sync-wp1 渲染为三个 WP1-FILE-CONTRACTS 标记块（core→§1、
#      server→§2、scripts→§4）。本门禁复用生成器的解析/渲染函数（单源
#      ——structure_nodes_lib 校验端/生成端同型先例，防两套漂移），下列
#      任一不符即 FAIL：
#      ① 标记块 ↔ 登记源：块内容须等于 render(TOML)——手编、删行、幽灵行
#         （块内有、登记源无）、改 TOML 后忘跑生成器、标记损坏；
#      ② 登记源 ↔ 标记段外旧行：同一路径双重登记=幽灵路径；
#      ③ 登记源 ↔ 磁盘：登记路径须在职责表（由①保证）；磁盘上未登记的
#         新文件由规则 a/c 的"文件未登记职责表"拦截（先登记后建文件）；
#      ④ 登记源 ↔ 源码导出面（源码已存在时）：AST 静态公开面（__all__
#         优先；否则模块级非下划线 def/class/type 别名/赋值名，import
#         不计）须与登记 exports 逐名相等——缺导出、未登记公开名、源码
#         已存在而 exports_pending 非空（登记未定稿）均 FAIL。
#      【过渡态】登记后、源码创建前的"登记文件不存在"是可审计过渡态：
#      默认不判 FAIL（锁定测试以子进程跑默认模式），但逐项列 [PENDING]
#      并计入汇总行——不得以过渡态绿掩盖；批末口径
#      --require-wp1-complete 下任一未创建即 FAIL（CI/run_gates 接线归
#      实现批 S5）。
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

import argparse
import ast
import sys
from collections.abc import Iterator
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from gen_contract_lines import (  # noqa: E402
    ROW_PATH_RE,
    Wp1ContractError,
    Wp1Entry,
    load_wp1_registry,
    wp1_doc_problems,
)

REPO = Path(__file__).resolve().parent.parent
CONTRACTS_MD = REPO / "docs" / "file-contracts.md"
UNIT_REQUIRED = (
    "manifest.py",
    "compute.py",
    "constraints.py",
    "README.md",
    "tests/test_compute.py",
    "tests/properties.py",
)


def listed_paths() -> tuple[set[str], set[str]]:
    """返回（文件路径集，包目录集）。

    包目录集含 _template 模板登记行（AUDIT-#21，b30 口径明示：本门禁
    计 33=实业务单元 32 + 模板 1；模板不注册不进图谱——实单元口径见
    check_module_graph.EXPECTED_UNIT_COUNT=32，两数并存为设计而非漂移）。
    WP1 标记块内的预登记行同入文件路径集（行格式同族；其"文件不存在"
    的过渡态处置见规则 f）。
    """
    files: set[str] = set()
    packages: set[str] = set()
    for line in CONTRACTS_MD.read_text(encoding="utf-8").splitlines():
        match = ROW_PATH_RE.match(line)
        if not match:
            continue
        entry = match.group(1)
        if entry.endswith("/"):
            packages.add(entry.rstrip("/"))
        else:
            files.add(entry)
    return files, packages


def actual_py_files(root: Path, packages: set[str]) -> set[str]:
    """非 __init__ 源文件集合；已登记单元包目录内文件豁免（§3 按包登记）。"""
    found: set[str] = set()
    for path in root.rglob("*.py"):
        if path.name == "__init__.py":
            continue
        rel = path.relative_to(REPO).as_posix()
        if any(rel.startswith(pkg + "/") for pkg in packages):
            continue
        found.add(rel)
    return found


def check_unit_package(pkg_rel: str) -> list[str]:
    pkg = REPO / pkg_rel
    if not pkg.is_dir():
        return [f"职责表登记的包不存在: {pkg_rel}"]
    problems = []
    for required in UNIT_REQUIRED:
        if not (pkg / required).is_file():
            problems.append(f"{pkg_rel}: 缺固定结构文件 {required}（docs/architecture.md §3.8 单元包结构）")
    return problems


def _bound_names(target: ast.expr) -> Iterator[str]:
    """赋值目标绑定的名（含元组/列表解包与星号解包，嵌套递归）。"""
    if isinstance(target, ast.Name):
        yield target.id
    elif isinstance(target, (ast.Tuple, ast.List)):
        for element in target.elts:
            yield from _bound_names(element)
    elif isinstance(target, ast.Starred):
        yield from _bound_names(target.value)


def module_public_names(path: Path) -> set[str]:
    """模块静态公开面（AST，零导入）：__all__ 优先；否则模块级非下划线
    def/class/type 别名/赋值名（含解包赋值；import 不计——再导出须显式
    入 __all__）。

    __all__ 非字面集合（拼接/推导）按空面处理——登记名即报缺导出，
    fail closed（不让动态 __all__ 绕过导出校验）。
    """
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in tree.body:
        if not isinstance(node, ast.Assign) or not any(
            isinstance(target, ast.Name) and target.id == "__all__" for target in node.targets
        ):
            continue
        value = node.value
        if isinstance(value, (ast.List, ast.Tuple, ast.Set)):
            return {
                element.value
                for element in value.elts
                if isinstance(element, ast.Constant) and isinstance(element.value, str)
            }
        return set()
    names: set[str] = set()
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            names.add(node.name)
        elif isinstance(node, ast.TypeAlias):
            names.add(node.name.id)
        elif isinstance(node, ast.Assign):
            names.update(name for target in node.targets for name in _bound_names(target))
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            names.add(node.target.id)
    return {name for name in names if not name.startswith("_")}


def export_problems(entry: Wp1Entry) -> list[str]:
    """规则 f-④：登记导出名 ↔ 源码静态公开面（双向）；源码不可解析同判 FAIL。"""
    try:
        public = module_public_names(REPO / entry.path)
    except (SyntaxError, UnicodeDecodeError, OSError) as exc:
        return [f"WP1 源码不可解析，导出面无从校验: {entry.path}（{exc}）"]
    problems = [
        f"WP1 缺导出（登记有、源码无）: {entry.path} → {name}"
        for name in sorted(set(entry.exports) - public)
    ]
    problems += [
        f"WP1 未登记公开名（源码有、登记无）: {entry.path} → {name}"
        for name in sorted(public - set(entry.exports))
    ]
    if entry.exports_pending:
        problems.append(
            f"WP1 导出登记未定稿（源码已存在而 exports_pending 非空）: {entry.path}"
            f" → {'、'.join(entry.exports_pending)}"
        )
    return problems


def check_wp1_face(problems: list[str]) -> tuple[set[str], list[str]]:
    """规则 f：WP1 登记面校验；返回（预登记路径集, 未创建清单）。

    登记源不合规时返回空集——标记块内行随之按"登记文件不存在"报出，
    fail closed（不因登记源损坏而放行任何一行）。
    """
    try:
        registry = load_wp1_registry()
    except Wp1ContractError as exc:
        problems.extend(f"WP1 登记契约不合规: {item}" for item in exc.problems)
        return set(), []
    doc_problems = wp1_doc_problems(CONTRACTS_MD.read_text(encoding="utf-8"), registry)
    problems.extend(f"WP1 {item}" for item in doc_problems)
    entries = [entry for group in registry.values() for entry in group]
    pending = [entry.path for entry in entries if not (REPO / entry.path).is_file()]
    not_created = set(pending)
    for entry in entries:
        if entry.path not in not_created:
            problems.extend(export_problems(entry))
    return {entry.path for entry in entries}, pending


def main(argv: list[str] | None = None) -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description="结构同步门禁（源码树 ↔ 职责表 ↔ WP1 预登记源）")
    parser.add_argument(
        "--require-wp1-complete",
        action="store_true",
        help="批末口径：WP1 预登记文件须全部已创建，任一未创建即 FAIL",
    )
    args = parser.parse_args(argv)
    problems: list[str] = []
    try:
        files, packages = listed_paths()
    except (OSError, UnicodeDecodeError) as exc:
        print(f"[FAIL] 职责表不可读（结构同步无从校验，fail closed）：{CONTRACTS_MD}（{exc}）")
        return 1

    wp1_paths, pending = check_wp1_face(problems)
    pending_set = set(pending)

    actual = actual_py_files(REPO / "core" / "waterprint", packages)
    actual |= actual_py_files(REPO / "server" / "waterprint_server", packages)
    actual |= actual_py_files(REPO / "scripts", packages)
    # AI1 集成批：agent 面纳入双向校验（规则 d）
    actual |= actual_py_files(REPO / "agent" / "waterprint_agent", packages)
    # 联机第七批（b7）：desktop 面纳入双向校验（规则 e）
    actual |= actual_py_files(REPO / "desktop" / "waterprint_desktop", packages)

    unlisted = sorted(actual - files)
    for rel in unlisted:
        problems.append(f"文件未登记职责表: {rel}")
    missing = sorted(rel for rel in files if not (REPO / rel).is_file() and rel not in pending_set)
    for rel in missing:
        problems.append(f"职责表登记的文件不存在: {rel}")

    for pkg_rel in sorted(packages):
        problems.extend(check_unit_package(pkg_rel))

    if args.require_wp1_complete:
        problems.extend(
            f"WP1 预登记文件未创建（--require-wp1-complete 批末口径）: {rel}" for rel in pending
        )

    if problems:
        print(f"[FAIL] 结构与职责表不同步 {len(problems)} 处：")
        for item in problems:
            print(f"  - {item}")
        return 1
    if pending:
        # 可审计过渡态：先登记后建源码（implementation-plan §2.1）——逐项
        # 标记而非静默；批末须归零（--require-wp1-complete 下即 FAIL）。
        print(
            f"[PENDING] WP1 预登记未创建 {len(pending)} 项（过渡态——先登记后建源码；"
            "批末须归零，--require-wp1-complete 下 fail closed）："
        )
        for rel in pending:
            print(f"  - {rel}")
    # AUDIT-#21（b30）口径明示：包计数含 _template 模板登记行（M0 行，
    # 模板不注册）；实业务单元 = 包计数剔模板行，与 check_module_graph
    # EXPECTED_UNIT_COUNT 同口径。不以删模板登记行凑两门禁同数。
    template_rows = sum(
        1 for pkg in packages if pkg == "core/waterprint/units_lib/_template"
    )
    real_units = len(packages) - template_rows
    print(
        f"[OK] 结构同步：源文件 {len(files - wp1_paths)} 项 + WP1 预登记 {len(wp1_paths)} 项"
        f"（已创建 {len(wp1_paths) - len(pending)} / 未创建 {len(pending)}）"
        f" + 单元包 {len(packages)} 项与职责表一致"
        f"（单元包 {len(packages)} = 实业务单元 {real_units}"
        f" + _template 模板登记行 {template_rows}；实单元口径同"
        " check_module_graph.EXPECTED_UNIT_COUNT）"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
