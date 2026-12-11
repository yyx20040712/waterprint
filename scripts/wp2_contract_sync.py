"""WP2 通道编排入口：--sync-wp2/--check-wp2 命令（自 gen_contract_lines 编排段迁出）。

输入:  scripts/wp2_file_contracts.toml（装载/校验/渲染单源=wp2_contract_registry）、
       docs/file-contracts.md 主表与职责分册（装载单源=wp2_contract_volumes；
       通道比较/渲染助手与失败打印经函数级导入自 gen_contract_lines——本件由其
       main() 派发，顶层反向导入构成循环）
输出:  主表 TOOLS 块与 wp2 分册 SOURCE/INVENTORY 块就地渲染（幂等——重跑零 diff）；
       退出码（--check-wp2 漂移退 1 不写出；登记损坏/碰撞写前发现不写出）
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from check_file_budgets import CONTRACTS_DOC, REPO
from wp2_contract_registry import (
    KIND_BLOCK,
    FileRegistration,
    RegistrationError,
    load_wp2_registry,
    render_wp2_rows,
)
from wp2_contract_volumes import (
    INDEX_BEGIN,
    ContractTable,
    ContractTableError,
    load_contract_tables,
)

__all__ = ["wp2_cli"]


def _wp2_counts(registry: list[FileRegistration]) -> str:
    """登记面计数摘要（TOOLS/SOURCE/INVENTORY 分块计数）。"""
    counts = {"TOOLS": 0, "SOURCE": 0, "INVENTORY": 0}
    for entry in registry:
        counts[KIND_BLOCK.get(entry.kind, "INVENTORY")] += 1
    return "/".join(f"{group} {counts[group]}" for group in ("TOOLS", "SOURCE", "INVENTORY"))


# 编排函数复杂度系原样迁入（同 gen_contract_lines 既有形态），不为本件重排。
def wp2_cli(check_only: bool) -> int:  # noqa: PLR0911, PLR0912, PLR0915
    """--sync-wp2/--check-wp2：WP2 通道编排（严格口径含索引与全部分册）。

    函数级导入 gen_contract_lines 通道助手（wp2_cross_problems 等）：调用时
    派发方 gen_contract_lines.main 已完整装载，避免顶层循环导入。
    """
    from gen_contract_lines import (  # noqa: PLC0415
        _OK,
        _print_fail,
        extract_wp2_block,
        wp2_block_state,
        wp2_cross_problems,
        wp2_main_doc_problems,
        wp2_main_row_collisions,
        wp2_volume_doc_problems,
        write_wp2_block,
    )
    try:
        registry = load_wp2_registry()
    except RegistrationError as exc:
        _print_fail("WP2 登记契约不合规", list(exc.problems))
        return 1
    main_text = CONTRACTS_DOC.read_text(encoding="utf-8")
    tables: tuple[ContractTable, ...] | None = None
    volume_text: str | None = None
    if INDEX_BEGIN in main_text:
        try:
            tables = load_contract_tables()
        except ContractTableError as exc:
            _print_fail("职责分册装载失败", list(exc.problems))
            return 1
        volume_text = next(("\n".join(t.lines) for t in tables if t.role == "wp2"), None)
    elif check_only:
        _print_fail("WP2 通道零漂校验", ["主表缺职责分册索引（--check-wp2 严格口径要求全组分册）"])
        return 1
    problems = [] if tables is None else wp2_cross_problems(
        tables, registry, missing_is_problem=False)
    problems += wp2_main_row_collisions(main_text, registry)
    if problems:
        _print_fail("WP2 块外碰撞（写前发现）", problems)
        return 1
    if check_only:
        problems = wp2_main_doc_problems(main_text, registry)
        problems += wp2_volume_doc_problems(volume_text, registry)
        if problems:
            _print_fail("WP2 通道零漂校验", problems)
            return 1
        print(f"[OK] WP2 通道零漂移（{_wp2_counts(registry)}；幂等——重跑零 diff；标记段内禁手编）")
        return 0
    rendered = render_wp2_rows(registry)
    new_main = main_text
    changed: list[str] = []
    tools_drifted = wp2_block_state(new_main, "TOOLS") != _OK
    if tools_drifted or extract_wp2_block(new_main, "TOOLS") != rendered["TOOLS"]:
        new_main = write_wp2_block(new_main, "TOOLS", rendered["TOOLS"])
        changed.append("主表 TOOLS")
    volume_path = next((REPO / t.path for t in tables or () if t.role == "wp2"), None)
    if volume_path is not None and volume_text is not None:
        new_volume = volume_text
        for group in ("SOURCE", "INVENTORY"):
            drifted = wp2_block_state(new_volume, group) != _OK
            if drifted or extract_wp2_block(new_volume, group) != rendered[group]:
                new_volume = write_wp2_block(new_volume, group, rendered[group])
                changed.append(f"wp2 分册 {group}")
        if new_volume != volume_text:
            volume_path.write_text(new_volume, encoding="utf-8", newline="\n")
    if new_main != main_text:
        CONTRACTS_DOC.write_text(new_main, encoding="utf-8", newline="\n")
    action = "、".join(changed) if changed else "零 diff"
    if tables is None:
        action += "（分册索引未落位——本轮只管理主表 TOOLS 块）"
    print(f"[OK] WP2 通道渲染：{action}（{_wp2_counts(registry)}；幂等——重跑零 diff；"
          "标记段内禁手编）")
    return 0
