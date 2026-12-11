"""结构同步门禁：源码文件与 docs/file-contracts.md 职责表双向一致（含职责分册）。

输入:  主表（markdown 表格中反引号包裹的路径）＋职责分册（装载单源=
       wp2_contract_volumes）+ 实际目录树 + scripts/wp1_file_contracts.toml
       （WP1 预登记源，解析拆件=contract_lines_wp1_registry）+
       scripts/wp2_file_contracts.toml（WP2 登记源，单源=wp2_contract_registry）
输出:  不同步清单（退出码 1）或 OK 摘要（退出码 0；预登记过渡态逐项
       [PENDING] 标记并计入汇总行；WP2 默认严格，--allow-wp2-pending 仅过渡）
"""

# ══════════════════════════════════════════════════════════════════
# 规格说明：AGENTS §2"职责表登记"行——新增/改名文件必须同步职责表。
# 规则：
#   a) core/waterprint 与 server/waterprint_server 下每个非 __init__.py
#      必须出现在表中（已登记单元包目录内文件豁免，§3 按包登记）；
#      表中 .py 路径必须存在（预登记过渡态例外见规则 f/g）；
#   b) units_lib 单元包按"包目录（带斜杠）"登记；包内结构按 AGENTS §11 校验
#      （manifest.py/compute.py/constraints.py/README.md/tests/ 两测试）；
#   c) scripts/*.py 必须登记（主表 §4 旧行、WP1 标记块或 WP2 TOOLS 块）；
#   d) agent/waterprint_agent 下每个非 __init__.py 必须登记（AI1 集成批
#      2026-09-13——agent 面纳入与 core/server 同款双向机器强制）；
#   e) desktop/waterprint_desktop 下每个非 __init__.py 必须登记（联机
#      第七批 b7 2026-11-19，ADR-028——desktop 桌面壳面同款双向强制）；
#   f) WP1 预登记面（WP1-b1 S0 2026-11-23）：登记源=scripts/
#      wp1_file_contracts.toml，经 --sync-wp1 渲染为三个标记块（core→§1、
#      server→§2、scripts→§4）。①标记块↔登记源渲染比对；②登记源↔标记段
#      外旧行（双重登记=幽灵路径）；③登记源↔磁盘；④登记源↔源码导出面
#      （AST 静态公开面双向相等，exports_pending 非空即红）。【过渡态】
#      默认逐项 [PENDING] 不判红；--require-wp1-complete 下 fail closed。
#   g) WP2 登记面（municipal B2 W1，2026-12-11；B2 设计 §3.6）：登记源=
#      scripts/wp2_file_contracts.toml。①主表 TOOLS 块与 wp2 分册
#      SOURCE/INVENTORY 块↔登记源渲染比对；②主表职责分册索引↔分册文件
#      双向（缺索引/断锚/坏行/角色重复/缺必需角色/缺册/孤册即红）；③登记
#      路径↔真实树/对应块（全组行路径多重性恰 1，不与 WP1/旧行交叉重复）；
#      ④登记 exports↔源码静态公开面双向相等，且字面 __all__ 逐名须有顶层
#      定义/绑定或明确再导出（动态/重复/无实际绑定=伪 __all__ 拒）。
#      【口径】默认对 WP2 即严格（已登记未创建=FAIL）；仅显式
#      --allow-wp2-pending 可用于登记过渡；--require-wp2-complete 为批末
#      显式口径（与默认同判）。--require-wp1-complete 原义及 WP1 输出不放宽。
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

import argparse
import ast
import sys
from collections.abc import Iterator
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from contract_lines_wp1_registry import load_wp1_registry  # noqa: E402
from gen_contract_lines import (  # noqa: E402
    ROW_PATH_RE,
    Wp1ContractError,
    Wp1Entry,
    wp1_doc_problems,
    wp2_cross_problems,
    wp2_main_doc_problems,
    wp2_volume_doc_problems,
)
from wp2_contract_registry import (  # noqa: E402
    KIND_BLOCK,
    FileRegistration,
    RegistrationError,
    load_wp2_registry,
)
from wp2_contract_volumes import ContractTable, ContractTableError, load_contract_tables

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
    """返回（主表文件路径集，包目录集）。

    包目录集含 _template 模板登记行（AUDIT-#21，b30 口径明示：本门禁
    计 33=实业务单元 32 + 模板 1；模板不注册不进图谱——实单元口径见
    实单元数 32，两数并存为设计而非漂移）。
    WP1 标记块与 WP2 TOOLS 块的预登记行同入文件路径集（行格式同族；其
    "文件不存在"的过渡态处置见规则 f/g）。分册成员行路径由 main 流程在
    职责分册装载成功后并入文件集。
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


def wp2_all_binding_problems(entry: FileRegistration) -> list[str]:
    """规则 g-④：WP2 字面 __all__ 逐名核对顶层定义/绑定/明确再导出（伪 __all__ 拒）。"""
    try:
        tree = ast.parse((REPO / entry.path).read_text(encoding="utf-8"))
    except (SyntaxError, UnicodeDecodeError, OSError) as exc:
        return [f"WP2 源码不可解析: {entry.path}（{exc}）"]
    declared: list[str] = []
    bound: set[str] = set()
    for node in tree.body:
        if (
            isinstance(node, ast.Assign)
            and any(isinstance(t, ast.Name) and t.id == "__all__" for t in node.targets)
            and isinstance(node.value, (ast.List, ast.Tuple))
        ):
            declared = [
                element.value
                for element in node.value.elts
                if isinstance(element, ast.Constant) and isinstance(element.value, str)
            ]
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            bound.add(node.name)
        elif isinstance(node, ast.TypeAlias):
            bound.add(node.name.id)
        elif isinstance(node, ast.Assign):
            bound.update(name for target in node.targets for name in _bound_names(target))
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            bound.add(node.target.id)
        elif isinstance(node, (ast.Import, ast.ImportFrom)):
            bound.update(alias.asname or alias.name.split(".")[0] for alias in node.names)
    problems = [
        f"WP2 __all__ 名无顶层定义/绑定（伪导出）: {entry.path} → {name}"
        for name in sorted(set(declared) - bound)
    ]
    problems += [
        f"WP2 __all__ 名重复: {entry.path} → {name}"
        for name in sorted({name for name in declared if declared.count(name) > 1})
    ]
    return problems


def wp2_export_problems(entry: FileRegistration) -> list[str]:
    """规则 g-④：登记 exports ↔ 模块静态公开面双向相等；附 __all__ 绑定核对。"""
    try:
        public = module_public_names(REPO / entry.path)
    except (SyntaxError, UnicodeDecodeError, OSError) as exc:
        return [f"WP2 源码不可解析，导出面无从校验: {entry.path}（{exc}）"]
    problems = [
        f"WP2 缺导出（登记有、源码无）: {entry.path} → {name}"
        for name in sorted(set(entry.exports) - public)
    ]
    problems += [
        f"WP2 未登记公开名（源码有、登记无）: {entry.path} → {name}"
        for name in sorted(public - set(entry.exports))
    ]
    return problems + wp2_all_binding_problems(entry)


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


def check_wp2_face(
    problems: list[str], tables: tuple[ContractTable, ...] | None
) -> tuple[set[str], list[str]]:
    """规则 g：WP2 登记面校验；返回（登记路径集, 未创建清单）。

    登记源或分册组不合规时返回空集——登记路径随之按"登记文件不存在"
    报出，fail closed（不因登记源损坏而放行任何一行）。
    """
    try:
        registry = load_wp2_registry()
    except RegistrationError as exc:
        problems.extend(f"WP2 登记契约不合规: {item}" for item in exc.problems)
        return set(), []
    if tables is not None:
        main_text = CONTRACTS_MD.read_text(encoding="utf-8")
        volume_text = next(("\n".join(t.lines) for t in tables if t.role == "wp2"), None)
        problems.extend(f"WP2 {item}" for item in wp2_main_doc_problems(main_text, registry))
        problems.extend(f"WP2 {item}" for item in wp2_cross_problems(tables, registry))
        problems.extend(f"WP2 {item}" for item in wp2_volume_doc_problems(volume_text, registry))
    else:
        problems.append("WP2 职责分册组不可用（索引/分册装载失败——块渲染与跨通道碰撞无从核对）")
    pending = [entry.path for entry in registry if not (REPO / entry.path).is_file()]
    not_created = set(pending)
    for entry in registry:
        if entry.path not in not_created and entry.kind in KIND_BLOCK:
            # 类别门（B2 W2 2026-12-11，主控裁决）：Python 公有面 AST 校验
            # 仅限 py/py-tool（KIND_BLOCK 单源）——config/test/doc 等清册
            # 类别禁走 Python 导出面（设计 §3.3/§6.2 非 Python 清册语义）。
            problems.extend(f"WP2 {item}" for item in wp2_export_problems(entry))
    return {entry.path for entry in registry}, pending


def main(argv: list[str] | None = None) -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(
        description="结构同步门禁（源码树 ↔ 职责表/分册 ↔ WP1/WP2 预登记源）"
    )
    parser.add_argument(
        "--require-wp1-complete",
        action="store_true",
        help="批末口径：WP1 预登记文件须全部已创建，任一未创建即 FAIL",
    )
    parser.add_argument(
        "--allow-wp2-pending",
        action="store_true",
        help="WP2 登记过渡口径：已登记未创建文件逐项 [PENDING] 不判红（登记过渡专用）",
    )
    parser.add_argument(
        "--require-wp2-complete",
        action="store_true",
        help="批末口径（与默认严格同判，显式声明用）：WP2 预登记文件须全部已创建",
    )
    args = parser.parse_args(argv)
    problems: list[str] = []
    try:
        files, packages = listed_paths()
    except (OSError, UnicodeDecodeError) as exc:
        print(f"[FAIL] 职责表不可读（结构同步无从校验，fail closed）：{CONTRACTS_MD}（{exc}）")
        return 1

    tables: tuple[ContractTable, ...] | None = None
    try:
        tables = load_contract_tables()
        for table in tables:
            if table.role != "main":
                files.update(table.row_paths)
    except ContractTableError as exc:
        problems.extend(f"职责分册: {item}" for item in exc.problems)

    wp1_paths, pending = check_wp1_face(problems)
    wp2_paths, wp2_pending = check_wp2_face(problems, tables)
    pending_set = set(pending) | set(wp2_pending)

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
    # --require-wp2-complete 压过 --allow-wp2-pending（批末口径赢，组合仍 fail closed）
    if wp2_pending and not (args.allow_wp2_pending and not args.require_wp2_complete):
        head = "WP2 预登记文件未创建（--require-wp2-complete 批末口径）" if args.require_wp2_complete else "WP2 预登记文件未创建（默认严格口径）"
        problems.extend(f"{head}: {rel}" for rel in wp2_pending)

    if problems:
        print(f"[FAIL] 结构与职责表不同步 {len(problems)} 处：")
        for item in problems:
            print(f"  - {item}")
        return 1
    pending_notices = pending + (wp2_pending if args.allow_wp2_pending else [])
    if pending_notices:
        # 可审计过渡态：先登记后建源码（implementation-plan §2.1 / B2 设计 §3.6）
        # ——逐项标记而非静默；批末须归零（--require-wp1-complete 下 WP1、
        # 默认严格下 WP2 即 FAIL）。
        print(
            f"[PENDING] 预登记未创建 {len(pending_notices)} 项（过渡态——先登记后建源码；"
            "批末须归零，严格口径 fail closed）："
        )
        for rel in pending_notices:
            print(f"  - {rel}")
    # AUDIT-#21（b30）口径明示：包计数含 _template 模板登记行（M0 行，
    # 模板不注册）；实业务单元 = 包计数剔模板行（实单元口径与包计数并存为设计）
    # EXPECTED_UNIT_COUNT 同口径。不以删模板登记行凑两门禁同数。
    template_rows = sum(
        1 for pkg in packages if pkg == "core/waterprint/units_lib/_template"
    )
    real_units = len(packages) - template_rows
    print(
        f"[OK] 结构同步：源文件 {len(files - wp1_paths - wp2_paths)} 项 + WP1 预登记 {len(wp1_paths)} 项"
        f"（已创建 {len(wp1_paths) - len(pending)} / 未创建 {len(pending)}）"
        f" + WP2 登记 {len(wp2_paths)} 项（已创建 {len(wp2_paths) - len(wp2_pending)}"
        f" / 未创建 {len(wp2_pending)}）"
        f" + 单元包 {len(packages)} 项与职责表一致"
        f"（单元包 {len(packages)} = 实业务单元 {real_units}"
        f" + _template 模板登记行 {template_rows}；剔模板口径与实单元一致）"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
