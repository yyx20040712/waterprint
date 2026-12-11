"""文件行数预算门禁：任何文件 ≤500 行；units_lib 的 compute.py ≤400 行；
file-contracts 主表与职责分册行数注记与实体文件一致性（B17 N14-A2 G1-05
——手工注记脱钩防线，fail-closed；分册装载单源=wp2_contract_volumes）。

输入:  仓库内 .py/.ts/.tsx/.md 源文件（逐物理 .md 扫描，分册不拼接）+
       file-contracts 主表与全部分册的注记行
输出:  违规清单（退出码 1）或 OK 摘要（退出码 0）
"""

# ══════════════════════════════════════════════════════════════════
# 规格说明：见 docs/file-contracts.md §4 与 AGENTS.md §2。
# 无豁免清单（AGENTS §2）：真有理由超标 → 拆文件，不是申请豁免。
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from wp2_contract_volumes import ContractTableError, load_contract_tables  # noqa: E402

REPO = Path(__file__).resolve().parent.parent
GLOBAL_LIMIT = 500
COMPUTE_LIMIT = 400
SCAN_SUFFIXES = {".py", ".ts", ".tsx", ".md"}
CONTRACTS_DOC = REPO / "docs" / "file-contracts.md"
# 行数注记形态：句中「N 行」——「N 行预算」系预算引用非注记，前置排除
# （B17 机器断言——G1-05：手工行数注记脱钩实测 9 处）
_ANNOTATION_RE = re.compile(r"(\d+)\s*行(?!预算)")
EXCLUDED_DIRS = {
    ".git", ".venv", "venv", "node_modules", "__pycache__",
    ".pytest_cache", ".mypy_cache", ".ruff_cache", ".hypothesis",
    "__snapshots__", "dist", "build", "generated", ".mimosa",
    # 批4 门二 P1-1（2026-09-13）：.workflow/=工作档案区（.gitignore 已
    # 忽略——审查包/探针证据/判据等过程件不入库）。预算门口径对齐
    # gitignore「只查入库文件」；过程档案超限非产品债（gate1-package.md
    # 1973 行实录红面根因）
    ".workflow",
}


def limit_for(path: Path) -> int:
    """按路径决定预算：units_lib 下的 compute.py 用更严的 400 行。"""
    parts = path.relative_to(REPO).parts
    if path.name == "compute.py" and "units_lib" in parts:
        return COMPUTE_LIMIT
    return GLOBAL_LIMIT


def iter_files() -> list[Path]:
    found: list[Path] = []
    for path in sorted(REPO.rglob("*")):
        if not path.is_file():
            continue
        if EXCLUDED_DIRS.intersection(path.relative_to(REPO).parts):
            continue
        if path.suffix in SCAN_SUFFIXES:
            found.append(path)
    return found


def _line_count(path: Path) -> int:
    """行数口径：与预算面同式（wc 形态——尾无换行计一行）。"""
    text = path.read_text(encoding="utf-8")
    return text.count("\n") + (0 if text.endswith("\n") or not text else 1)


def check_contract_annotations() -> list[str]:
    """file-contracts 主表＋职责分册 行数注记 ↔ 实体文件一致性（恰一注记
    即断言；多注记=歧义拒；「N 行预算」排除；分册组不合规=整组 fail closed）。"""
    violations: list[str] = []
    checked = 0
    try:
        tables = load_contract_tables()
    except ContractTableError as exc:
        return [
            f"职责分册装载失败（注记一致性无从整组校验，fail closed）: {item}"
            for item in exc.problems
        ]
    for table in tables:
        for line in table.lines:
            if not line.startswith("| `"):
                continue
            rel = line.split("`")[1]
            matches = _ANNOTATION_RE.findall(line)
            if not matches:
                continue
            target = REPO / rel
            if len(matches) != 1:
                violations.append(f"{table.path}: {rel} 行数注记歧义（{matches}）——file-contracts 须恰一")
                continue
            if not target.is_file():
                violations.append(f"{table.path}: {rel} 注记指向不存在文件")
                continue
            checked += 1
            actual = _line_count(target)
            if actual != int(matches[0]):
                violations.append(f"{table.path}: {rel} 注记 {matches[0]} 行 ≠ 实体 {actual} 行")
    if not violations:
        print(f"[OK] file-contracts 行数注记一致性（主表+{len(tables) - 1} 分册）：{checked} 处注记全部吻合")
    return violations


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    violations: list[str] = []
    warns: list[str] = []
    count = 0
    for path in iter_files():
        count += 1
        limit = limit_for(path)
        lines = _line_count(path)
        if lines > limit:
            violations.append(f"{path.relative_to(REPO)}: {lines} 行 > {limit}")
        elif lines >= limit * 9 // 10:  # 90% 提前告警（450/400×0.9——ENG8 A 件）
            warns.append(
                f"[WARN] {path.relative_to(REPO)}: {lines} 行"
                f" ≥ {limit * 9 // 10}/{limit}（{lines * 100 // limit}%）——接近预算"
            )
    annotations = check_contract_annotations()
    for item in warns:
        print(item)
    if annotations:
        violations.extend(annotations)
    if violations:
        print(f"[FAIL] 文件行数预算/注记违规 {len(violations)} 处：")
        for item in violations:
            print(f"  - {item}")
        return 1
    near = f"，其中 {len(warns)} 个文件接近预算" if warns else ""
    print(
        f"[OK] 文件行数预算（≤{GLOBAL_LIMIT}，compute.py ≤{COMPUTE_LIMIT}）："
        f"{count} 个文件全部合规{near}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
