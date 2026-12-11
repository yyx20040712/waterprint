"""file-contracts 派生面生成器：行数注记数字刷新 + WP1/WP2 预登记标记块渲染编排。

输入:  docs/file-contracts.md 及职责分册（docs/file-contracts-clients.md、
       docs/file-contracts-wp2.md，装载单源=wp2_contract_volumes）；
       scripts/wp1_file_contracts.toml（WP1 预登记源，解析拆件=
       contract_lines_wp1_registry）；scripts/wp2_file_contracts.toml（WP2
       登记源，解析/校验/渲染单源=wp2_contract_registry）
输出:  「N 行」注记数字逐册就地重写；三个 WP1 标记块（core→§1、server→§2、
       scripts→§4）与 WP2 通道生成块（主表 TOOLS＋wp2 分册 SOURCE/INVENTORY）
       就地重写（均幂等——重跑零 diff）；违规清单（退出码 1）
"""

# ══════════════════════════════════════════════════════════════════
# 规格（GOV4 B1-2 / ADR-016，2026-09-12）：file-contracts.md 表内「N 行」
# 注记的数字段是生成物——行数变化后跑本脚本刷新（check_file_budgets 注
# 记一致性面=忘跑检测器）。注记的在场/缺席仍是人审决策；本脚本只重写
# 既有注记的数字，不增不删。行数口径单源=check_file_budgets。
#
# 【WP1 预登记标记块】（WP1-b1 S0，2026-11-23；implementation-plan §2.1）
#   真源=scripts/wp1_file_contracts.toml，渲染进对应章节的 BEGIN/END 标记
#   段。工序=先改 TOML → --sync-wp1 渲染职责行 → 再创建源码（AGENTS"新
#   源码文件先登记职责表"的机器化）。标记段内容=render(TOML) 纯函数、不含
#   磁盘状态：已登记未创建的文件属过渡态，由 check_structure.py 逐项
#   [PENDING] 标记，批末口径 --require-wp1-complete 下 fail closed。
#   解析/渲染单源=contract_lines_wp1_registry.py（2026-12-11 municipal B2
#   W1 按职责搬迁；本文件同名再导出防两套漂移）；不另立 _lib.py。
#   登记源 fail-closed（任一即拒写出）：TOML 不可读/不可解析、未知顶层表或字段、
#   缺必填字段、空清单、schema_version 不符、幽灵路径（绝对路径/../反斜杠/非 .py/
#   越出块命名空间）、重复路径、与标记段外旧行双重登记、单元格含表格分隔符/反引号/
#   换行或行数注记形态、导出名非公开标识符/重复/与 pending 交叠、core 层级与目录不符。
#   标记结构 fail-closed：BEGIN/END 须恰一对且有序——均缺=首次落位（在
#   所属章节末落脚手架）；单边/重复/颠倒=标记损坏，拒写出、报人工修复。
#
# 【WP2 通道】（municipal B2 W0/W1，2026-12-11；B2 设计 §3）
#   真源=scripts/wp2_file_contracts.toml；解析/校验/渲染单源=wp2_contract_registry.py；
#   分册装载单源=wp2_contract_volumes.py（主表 FILE-CONTRACT-VOLUMES 索引=分册成员
#   唯一来源）。--sync-wp2 渲染主表 TOOLS 块与 wp2 分册 SOURCE/INVENTORY 块（索引未
#   落位时只管理 TOOLS 并明示；--check-wp2 严格口径要求索引与全部分册在位）。跨块
#   碰撞（与 WP1 登记/主表块外旧行重叠、全组行路径多现）写前发现，任一命中不写出。
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from check_file_budgets import _ANNOTATION_RE, _line_count, CONTRACTS_DOC, REPO  # noqa: E402
from contract_lines_wp1_registry import (  # noqa: E402
    WP1_BLOCKS, Wp1ContractError, Wp1Entry, load_wp1_registry,
)
from wp2_contract_registry import (  # noqa: E402
    KIND_BLOCK, FileRegistration, RegistrationError, load_wp2_registry, render_wp2_rows,
)
from wp2_contract_volumes import (  # noqa: E402
    INDEX_BEGIN, ContractTable, ContractTableError, load_contract_tables,
)

ROW_PATH_RE = re.compile(r"^\|\s*`([^`]+)`")  # 表行首列反引号路径（check_structure 同源）
_WP1_BLOCK_NOTE = (
    "WP1 预登记行（生成物——源=scripts/wp1_file_contracts.toml；工序=先登记后建源码，"
    "路径/导出禁手编。pending=契约已提及但未确证，或契约未给 Python 名；"
    "已登记未创建的文件属过渡态，由 scripts/check_structure.py 逐项标记）："
)
_WP1_HEADER = "| 路径 | 层 | 唯一职责 | 来源契约 | 计划导出名 | 登记注记 |"
_WP1_SEPARATOR = "|------|----|----------|----------|------------|----------|"
_NO_PYTHON_NAME = "pending（契约未给 Python 名）"
_ABSENT, _OK, _BROKEN = "absent", "ok", "broken"


def _block_state(doc_text: str, begin: str, end: str) -> str:
    """标记结构态（WP1/WP2 共用）：ok=恰一对且有序；absent=均缺；broken=损坏。"""
    start, stop = doc_text.find(begin), doc_text.find(end)
    if start < 0 and stop < 0:
        return _ABSENT
    return _OK if doc_text.count(begin) == 1 and doc_text.count(end) == 1 and start < stop else _BROKEN


def _extract_block(doc_text: str, begin: str, end: str) -> str | None:
    """标记段内容（去首尾换行）；标记非恰一对且有序=None。"""
    if _block_state(doc_text, begin, end) != _OK:
        return None
    start, stop = doc_text.find(begin), doc_text.find(end)
    return doc_text[start + len(begin):stop].strip("\n")


def _write_block(
    doc_text: str, begin: str, end: str, content: str, label: str, section_of: str = ""
) -> str:
    """落位：ok=重写段内容（标记行不动）；absent=章节末或文末落脚手架；broken=拒写。"""
    state = _block_state(doc_text, begin, end)
    if state == _BROKEN:
        raise Wp1ContractError(
            [f"标记块 {label} 标记损坏（单边/重复/颠倒）——拒写出，须人工修复标记行"]
        )
    if state == _OK:
        start, stop = doc_text.find(begin), doc_text.find(end)
        return f"{doc_text[:start + len(begin)]}\n{content}\n{doc_text[stop:]}"
    if not section_of:
        return f"{doc_text.rstrip(chr(10))}\n\n{begin}\n{content}\n{end}\n"
    lines = doc_text.split("\n")
    heading = next((i for i, line in enumerate(lines) if line.startswith(section_of)), None)
    if heading is None:
        raise Wp1ContractError(
            [f"file-contracts.md 找不到章节标题前缀 {section_of!r}（{label} 标记块无处落位）"]
        )
    stop = next((i for i in range(heading + 1, len(lines)) if lines[i].startswith("#")), len(lines))
    last = max(i for i in range(heading, stop) if lines[i].strip())
    scaffold = ["", begin, *content.split("\n"), end]
    return "\n".join([*lines[:last + 1], *scaffold, *lines[last + 1:]])


# ── WP1：标记构造与渲染（解析/字段守卫/装载见 contract_lines_wp1_registry）──
def wp1_begin_mark(marker: str) -> str:
    return (
        f"<!-- WP1-FILE-CONTRACTS:{marker}:BEGIN（生成物——gen_contract_lines.py"
        " --sync-wp1 自 scripts/wp1_file_contracts.toml 渲染，标记段内禁手编；工序=改 TOML→跑生成器→check_structure 绿） -->"
    )


def wp1_end_mark(marker: str) -> str:
    return f"<!-- WP1-FILE-CONTRACTS:{marker}:END -->"


def wp1_block_state(doc_text: str, marker: str) -> str:
    """标记结构态：ok=恰一对且有序；absent=均缺；broken=单边/重复/颠倒。"""
    return _block_state(doc_text, wp1_begin_mark(marker), wp1_end_mark(marker))


def extract_wp1_block(doc_text: str, marker: str) -> str | None:
    """标记段内容（标记之间，去首尾换行）；标记非恰一对且有序=None。"""
    return _extract_block(doc_text, wp1_begin_mark(marker), wp1_end_mark(marker))


def _write_wp1_block(doc_text: str, block: str, marker: str, content: str) -> str:
    """落位：ok=重写段内容；absent=所属章节末落脚手架；broken=拒写。"""
    section = next((pre for name, _, pre, _ in WP1_BLOCKS if name == block), "")
    return _write_block(
        doc_text, wp1_begin_mark(marker), wp1_end_mark(marker), content, marker, section
    )


def render_export_cell(entry: Wp1Entry) -> str:
    """计划导出名单元格：已确证名 + 「pending：未确证名」；全空=契约未给 Python 名。"""
    parts = ["、".join(entry.exports)] if entry.exports else []
    parts += ["pending：" + "、".join(entry.exports_pending)] if entry.exports_pending else []
    return "；".join(parts) if parts else _NO_PYTHON_NAME


def render_wp1_row(entry: Wp1Entry) -> str:
    return (
        f"| `{entry.path}` | {entry.layer} | {entry.duty} | {entry.source}"
        f" | {render_export_cell(entry)} | {entry.note} |"
    )


def render_wp1_block(entries: list[Wp1Entry]) -> str:
    """标记段内容（不含标记行）：说明行 + 六列表（路径/层/职责/来源契约/导出名/注记）。"""
    lines = [_WP1_BLOCK_NOTE, "", _WP1_HEADER, _WP1_SEPARATOR]
    lines.extend(render_wp1_row(entry) for entry in sorted(entries, key=lambda item: item.path))
    return "\n".join(lines)


def _row_paths_outside(doc_text: str, begins: set[str], ends: set[str]) -> list[str]:
    """标记块之外（含 WP1/WP2 任意块对）的表行路径列表（保留重复次数）。"""
    paths: list[str] = []
    inside = False
    for line in doc_text.split("\n"):
        if line in begins:
            inside = True
        elif line in ends:
            inside = False
        elif not inside:
            match = ROW_PATH_RE.match(line)
            if match is not None:
                paths.append(match.group(1))
    return paths


def row_paths_outside_wp1(doc_text: str) -> set[str]:
    """三个 WP1 标记段之外的表行路径集（WP1 登记不得与之重叠=双重登记）。"""
    return set(_row_paths_outside(
        doc_text,
        {wp1_begin_mark(marker) for _, marker, _, _ in WP1_BLOCKS},
        {wp1_end_mark(marker) for _, marker, _, _ in WP1_BLOCKS},
    ))


def wp1_doc_problems(doc_text: str, registry: dict[str, list[Wp1Entry]]) -> list[str]:
    """职责表 WP1 面 vs 登记源：标记结构、逐块渲染比对、与旧行双重登记。"""
    problems: list[str] = []
    for block, marker, _, _ in WP1_BLOCKS:
        state = wp1_block_state(doc_text, marker)
        if state != _OK:
            problems.append(f"标记块 {marker} 标记缺对或损坏（态={state}；首次落位跑 --sync-wp1）")
        elif extract_wp1_block(doc_text, marker) != render_wp1_block(registry[block]):
            problems.append(
                f"标记块 {marker} 与登记源渲染不符（标记段内禁手编/改 TOML 后须跑 --sync-wp1）"
            )
    registered = {entry.path for entries in registry.values() for entry in entries}
    problems += [
        f"登记与标记段外旧行双重登记（幽灵路径）：{path}"
        for path in sorted(registered & row_paths_outside_wp1(doc_text))
    ]
    return problems


def sync_wp1(doc_text: str | None = None) -> tuple[str, list[str], dict[str, list[Wp1Entry]]]:
    """返回（新文档文本, 已改写块标记名, 登记表）；不落盘。"""
    registry = load_wp1_registry()
    text = CONTRACTS_DOC.read_text(encoding="utf-8") if doc_text is None else doc_text
    collisions = [item for item in wp1_doc_problems(text, registry) if "双重登记" in item]
    if collisions:
        raise Wp1ContractError(collisions)
    changed: list[str] = []
    for block, marker, _, _ in WP1_BLOCKS:
        content = render_wp1_block(registry[block])
        if wp1_block_state(text, marker) == _OK and extract_wp1_block(text, marker) == content:
            continue
        text = _write_wp1_block(text, block, marker, content)
        changed.append(marker)
    return text, changed, registry


# ── WP2 通道：登记源 → 渲染块（解析/校验/渲染单源=wp2_contract_registry）──
def wp2_begin_mark(group: str) -> str:
    return (
        f"<!-- WP2-FILE-CONTRACTS:{group}:BEGIN（生成物——gen_contract_lines.py"
        " --sync-wp2 自 scripts/wp2_file_contracts.toml 渲染，标记段内禁手编；工序=先登记后建源码） -->"
    )


def wp2_end_mark(group: str) -> str:
    return f"<!-- WP2-FILE-CONTRACTS:{group}:END -->"


def wp2_block_state(doc_text: str, group: str) -> str:
    """WP2 标记结构态（同 WP1 口径）：ok=恰一对且有序；absent=均缺；broken=损坏。"""
    return _block_state(doc_text, wp2_begin_mark(group), wp2_end_mark(group))


def extract_wp2_block(doc_text: str, group: str) -> str | None:
    """标记段内容（标记之间，去首尾换行）；标记非恰一对且有序=None。"""
    return _extract_block(doc_text, wp2_begin_mark(group), wp2_end_mark(group))


def write_wp2_block(doc_text: str, group: str, content: str) -> str:
    """落位：ok=重写段内容；absent=文末落脚手架；broken=拒写（RegistrationError）。"""
    try:
        return _write_block(doc_text, wp2_begin_mark(group), wp2_end_mark(group), content, group)
    except Wp1ContractError as exc:
        raise RegistrationError(list(exc.problems)) from exc


def wp2_main_row_collisions(main_text: str, registry: list[FileRegistration]) -> list[str]:
    """WP1 块与 TOOLS 块之外的表行出现 WP2 登记路径=双重登记（写前拒绝）。"""
    paths = _row_paths_outside(
        main_text,
        {wp1_begin_mark(marker) for _, marker, _, _ in WP1_BLOCKS} | {wp2_begin_mark("TOOLS")},
        {wp1_end_mark(marker) for _, marker, _, _ in WP1_BLOCKS} | {wp2_end_mark("TOOLS")},
    )
    registered = {entry.path for entry in registry}
    return [
        f"WP2 登记路径在主表 TOOLS 块外出现（双重登记）：{path}"
        for path in sorted(registered) if paths.count(path)
    ]


def wp2_cross_problems(tables: tuple[ContractTable, ...], registry: list[FileRegistration], missing_is_problem: bool = True) -> list[str]:
    """全组多重性＋跨通道：WP2 登记路径全组恰一行且不与 WP1 登记重叠。
    missing_is_problem=False 供 --sync-wp2 写前门（行未渲染正是 sync 职责，
    同 WP1 sync 只拦双重登记先例）；True 供严格检查（登记行须已恰一渲染）。
    """
    try:
        wp1_paths = {entry.path for entries in load_wp1_registry().values() for entry in entries}
    except Wp1ContractError as exc:
        return [f"WP1 登记源不可用，跨通道碰撞无从核对：{item}" for item in exc.problems]
    all_rows = [path for table in tables for path in table.row_paths]
    registered = [entry.path for entry in registry]
    return (
        [f"WP2 与 WP1 登记路径重叠：{path}" for path in sorted(set(registered) & wp1_paths)]
        + [
            f"WP2 登记路径在全组出现 {all_rows.count(path)} 次（须恰 1）：{path}"
            for path in registered
            if all_rows.count(path) != 1 and (missing_is_problem or all_rows.count(path) > 1)
        ]
    )


def wp2_block_problems(
    text: str, registry: list[FileRegistration], groups: tuple[str, ...]
) -> list[str]:
    """WP2 生成块 vs 登记源：逐块标记结构＋渲染比对（组内遍历）。"""
    rendered = render_wp2_rows(registry)
    problems: list[str] = []
    for group in groups:
        state = wp2_block_state(text, group)
        if state != _OK:
            problems.append(f"WP2 标记块 {group} 标记缺对或损坏（态={state}；跑 --sync-wp2 落位）")
        elif extract_wp2_block(text, group) != rendered[group]:
            problems.append(f"WP2 {group} 块与登记源渲染不符（标记段内禁手编/改 TOML 后须跑 --sync-wp2）")
    return problems


def wp2_main_doc_problems(main_text: str, registry: list[FileRegistration]) -> list[str]:
    """主表 WP2 面 vs 登记源：TOOLS 标记结构与渲染比对。"""
    return wp2_block_problems(main_text, registry, ("TOOLS",))


def wp2_volume_doc_problems(volume_text: str | None, registry: list[FileRegistration]) -> list[str]:
    """wp2 分册面 vs 登记源：SOURCE/INVENTORY 块；分册缺席=问题（fail closed）。"""
    if volume_text is None:
        return ["WP2 分册缺席或不可读（主表索引 wp2 角色须指向可读分册）"]
    return wp2_block_problems(volume_text, registry, ("SOURCE", "INVENTORY"))


def _print_fail(head: str, problems: list[str]) -> None:
    print(f"[FAIL] {head} {len(problems)} 处（未写出任何变更）：")
    for item in problems:
        print(f"  - {item}")


def _wp2_counts(registry: list[FileRegistration]) -> str:
    counts = {"TOOLS": 0, "SOURCE": 0, "INVENTORY": 0}
    for entry in registry:
        counts[KIND_BLOCK.get(entry.kind, "INVENTORY")] += 1
    return "/".join(f"{group} {counts[group]}" for group in ("TOOLS", "SOURCE", "INVENTORY"))


def wp2_cli(check_only: bool) -> int:
    """--sync-wp2/--check-wp2：WP2 通道编排（严格口径含索引与全部分册）。"""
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
    problems = [] if tables is None else wp2_cross_problems(tables, registry, missing_is_problem=False)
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
    if wp2_block_state(new_main, "TOOLS") != _OK or extract_wp2_block(new_main, "TOOLS") != rendered["TOOLS"]:
        new_main = write_wp2_block(new_main, "TOOLS", rendered["TOOLS"])
        changed.append("主表 TOOLS")
    volume_path = next((REPO / t.path for t in tables or () if t.role == "wp2"), None)
    if volume_path is not None and volume_text is not None:
        new_volume = volume_text
        for group in ("SOURCE", "INVENTORY"):
            if wp2_block_state(new_volume, group) != _OK or extract_wp2_block(new_volume, group) != rendered[group]:
                new_volume = write_wp2_block(new_volume, group, rendered[group])
                changed.append(f"wp2 分册 {group}")
        if new_volume != volume_text:
            volume_path.write_text(new_volume, encoding="utf-8", newline="\n")
    if new_main != main_text:
        CONTRACTS_DOC.write_text(new_main, encoding="utf-8", newline="\n")
    action = "、".join(changed) if changed else "零 diff"
    if tables is None:
        action += "（分册索引未落位——本轮只管理主表 TOOLS 块）"
    print(f"[OK] WP2 通道渲染：{action}（{_wp2_counts(registry)}；幂等——重跑零 diff；标记段内禁手编）")
    return 0


# ── 既有能力：行数注记数字刷新（ADR-016；主表＋职责分册逐册）─────────────
def refresh_line(line: str) -> tuple[str, str | None, str | None]:
    """单表行注记刷新：返回（新行, 路径, 违规消息）——路径非 None=带注记已处理；
    违规消息非 None=歧义/指向不存在文件（fail-closed，调用方拒写出）。
    """
    if not line.startswith("| `"):
        return line, None, None
    rel = line.split("`")[1]
    matches = _ANNOTATION_RE.findall(line)
    if not matches:
        return line, None, None
    if len(matches) != 1:
        return line, None, f"{rel}: 行数注记歧义（{matches}）——须恰一，人工消歧"
    target = REPO / rel
    if not target.is_file():
        return line, None, f"{rel}: 注记指向不存在文件"
    actual = _line_count(target)
    new_line = _ANNOTATION_RE.sub(
        lambda m: m.group(0).replace(m.group(1), str(actual), 1), line, count=1
    )
    return new_line, rel, None


def refresh_annotations() -> int:
    """无参模式：逐册刷新既有「N 行」注记数字（主表＋全部分册；整组校验后写出）。"""
    try:
        tables = load_contract_tables()
    except ContractTableError as exc:
        _print_fail("职责分册装载失败（注记刷新无从整组校验，fail closed）", list(exc.problems))
        return 1
    problems: list[str] = []
    writes: dict[Path, str] = {}
    refreshed = 0
    consistent = 0
    for table in tables:
        out_lines: list[str] = []
        for line in table.lines:
            new_line, rel, problem = refresh_line(line)
            out_lines.append(new_line)
            if problem is not None:
                problems.append(f"{table.path}: {problem}")
            elif rel is not None:
                if new_line != line:
                    refreshed += 1
                else:
                    consistent += 1
        new_text = "\n".join(out_lines)
        if new_text != "\n".join(table.lines):
            writes[REPO / table.path] = new_text
    if problems:
        print(f"[FAIL] 行数注记面违规 {len(problems)} 处（未写出任何变更）：")
        for item in problems:
            print(f"  - {item}")
        return 1
    for path, new_text in writes.items():
        path.write_text(new_text, encoding="utf-8", newline="\n")
    print(f"[OK] 行数注记刷新（主表+{len(tables) - 1} 分册）：改写 {refreshed} 处 / 已吻合 {consistent} 处（幂等——重跑零 diff；注记在场/缺席仍人审定夺，ADR-016）")
    return 0


def _wp1_cli(check_only: bool) -> int:
    problems: list[str] = []
    changed: list[str] = []
    text = ""
    registry: dict[str, list[Wp1Entry]] = {}
    try:
        if check_only:
            registry = load_wp1_registry()
            problems = wp1_doc_problems(CONTRACTS_DOC.read_text(encoding="utf-8"), registry)
        else:
            text, changed, registry = sync_wp1()
    except Wp1ContractError as exc:
        problems = list(exc.problems)
    if problems:
        _print_fail("WP1 标记块零漂校验" if check_only else "WP1 登记契约不合规", problems)
        return 1
    counts = "/".join(f"{marker} {len(registry[block])}" for block, marker, _, _ in WP1_BLOCKS)
    if not check_only and changed:
        CONTRACTS_DOC.write_text(text, encoding="utf-8", newline="\n")
    action = "零漂移" if check_only else "渲染：" + ("、".join(changed) if changed else "零 diff")
    print(f"[OK] WP1 标记块{action}（{counts}；幂等——重跑零 diff；标记段内禁手编）")
    return 0


def main(argv: list[str] | None = None) -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(
        description="file-contracts 派生面生成器（行数注记刷新 + WP1/WP2 预登记标记块）"
    )
    group = parser.add_mutually_exclusive_group()
    group.add_argument(
        "--sync-wp1", action="store_true",
        help="自 TOML 渲染三个 WP1 标记块（缺标记则在该章节末落脚手架）",
    )
    group.add_argument(
        "--check-wp1", action="store_true",
        help="WP1 标记块零漂校验（漂移/标记损坏退 1，不写出）",
    )
    group.add_argument("--sync-wp2", action="store_true", help="自 WP2 登记源渲染主表 TOOLS 块与 wp2 分册 SOURCE/INVENTORY 块")
    group.add_argument("--check-wp2", action="store_true", help="WP2 通道零漂校验（严格口径含索引与全部分册；漂移退 1，不写出）")
    args = parser.parse_args(argv)
    if args.sync_wp2 or args.check_wp2:
        return wp2_cli(check_only=args.check_wp2)
    if args.sync_wp1 or args.check_wp1:
        return _wp1_cli(check_only=args.check_wp1)
    return refresh_annotations()


if __name__ == "__main__":
    raise SystemExit(main())
