"""架构门禁：文件行数预算（≤500；units_lib compute.py ≤400）＋仓库文本
文件 UTF-8 可读性（永续激活）。

输入:  仓库源文件树 + scripts/check_file_budgets.py；
       仓库全树九后缀文本文件（.py/.ts/.tsx/.md/.json/.yaml/.yml/
       .toml/.txt，排除 .git/.venv/venv/node_modules 等十四个目录段）
输出:  预算断言结果（超标即失败）＋解码断言结果（非 UTF-8 即失败）
"""

# ══════════════════════════════════════════════════════════════════
# 规格：AGENTS §2 / §13.7——AI 上下文能否完整覆盖一个单元的命门。
# 无豁免清单；超标拆文件。
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.arch

REPO_ROOT = Path(__file__).resolve().parents[3]


def test_file_budget_gate() -> None:
    """行数门禁脚本全绿（含 AGENTS.md ≤500 与 compute.py ≤400 特判）。"""
    env = dict(os.environ, PYTHONUTF8="1")
    result = subprocess.run(
        [sys.executable, str(REPO_ROOT / "scripts" / "check_file_budgets.py")],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        cwd=REPO_ROOT,
        env=env,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr


def test_all_text_files_utf8_readable() -> None:
    """仓库文本文件全部可按 UTF-8 严格解码（教训 C4 的机器验证；
    自旧 test_hygiene.py 迁回：九后缀、十四排除目录段，不使用
    errors=replace/ignore，不改成只读已跟踪文件）。"""
    excluded = {
        ".git", ".venv", "venv", "node_modules", "__pycache__",
        ".pytest_cache", ".mypy_cache", ".ruff_cache", ".hypothesis",
        "__snapshots__", "dist", "build", "generated", ".mimosa",
    }
    suffixes = {".py", ".ts", ".tsx", ".md", ".json", ".yaml", ".yml", ".toml", ".txt"}
    bad: list[str] = []
    for path in REPO_ROOT.rglob("*"):
        if not path.is_file():
            continue
        if excluded.intersection(path.relative_to(REPO_ROOT).parts):
            continue
        if path.suffix not in suffixes:
            continue
        try:
            path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            bad.append(path.relative_to(REPO_ROOT).as_posix())
    assert not bad, f"非 UTF-8 文件: {bad}"
