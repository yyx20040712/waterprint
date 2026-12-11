"""门禁聚合入口：一键运行全部架构门禁脚本（CI 与本地同口径）。

输入:  无
输出:  各门禁 PASS/FAIL 汇总（退出码 0=全绿，1=有失败）
"""

# ══════════════════════════════════════════════════════════════════
# 规格：门禁清单与 AGENTS.md「完成定义」、docs/file-contracts.md §4
# 一致。门禁只承担正文无法承载的执法，分五类：信任根（check_readonly/
# check_trust_root）、标准工具封装（check_ruff/check_mypy/
# check_lint_imports——逐根各自 venv 依赖、互不代偿，与 CI quality
# job 对齐）、登记通道（gen_contract_lines 渲染面经 check_structure/
# check_file_budgets/check_deprecation_gate）、领域数据对拍
# （constraint_sync/dim_labels_mirror/family_parity/out_dims_consistency/
# model_names——AST/正则静态实读零依赖）、发布链（check_municipal_
# closure 缺省 source 门，exit 2=fail-closed）。pytest 仍属 CI/venv
# 单独跑。2026-12-11 宪法收敛批（用户批准）：规范可由正文承载的
# 门禁清除（contract_headers/grep_gates/magic_numbers/module_graph/
# webapp 五门＋gen_status/draft_lock_manifest 独立调用面），历史
# 门禁沿革归 git 提交。
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
GATES = (
    "check_constraint_sync.py",
    "check_deprecation_gate.py",
    "check_dim_labels_mirror.py",
    "check_family_parity.py",
    "check_file_budgets.py",
    "check_lint_imports.py",
    "check_model_names.py",
    "check_municipal_closure.py",
    "check_mypy.py",
    "check_out_dims_consistency.py",
    "check_readonly.py",
    "check_ruff.py",
    "check_structure.py",
    "check_trust_root.py",
)


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    failures: list[str] = []
    for gate in GATES:
        print(f"== {gate} " + "=" * max(1, 50 - len(gate)))
        result = subprocess.run(
            [sys.executable, str(REPO / "scripts" / gate)],
            check=False,
            cwd=REPO,
        )
        if result.returncode != 0:
            failures.append(gate)
        print()
    if failures:
        print(f"[FAIL] 门禁未全绿：{', '.join(failures)}")
        return 1
    print("[OK] 全部门禁通过")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
