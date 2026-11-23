"""file-contracts 派生面生成器：行数注记数字刷新 + WP1 预登记标记块渲染。

输入:  docs/file-contracts.md 表格行（首列反引号路径）+ 实体文件行数；
       scripts/wp1_file_contracts.toml（WP1 新源码预登记源）
输出:  「N 行」注记数字就地重写；三个 WP1 标记块（core→§1、server→§2、
       scripts→§4）就地重写（均幂等——重跑零 diff）；违规清单（退出码 1）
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
#   解析/渲染函数单源=本文件（check_structure.py import 复用，防两套漂移
#   ——structure_nodes_lib 同型先例）；不另立 _lib.py（§2.1 第 1 条）。
#   登记源 fail-closed（任一即拒写出）：TOML 不可读/不可解析、未知顶层表
#   或字段、缺必填字段、空清单、schema_version 不符、幽灵路径（绝对路径/
#   ../反斜杠/非 .py/越出块命名空间）、重复路径、与标记段外旧行双重登记、
#   单元格含表格分隔符/反引号/换行或行数注记形态、导出名非公开标识符/
#   重复/与 pending 交叠、core 层级与目录不符。
#   标记结构 fail-closed：BEGIN/END 须恰一对且有序——均缺=首次落位（在
#   所属章节末落脚手架）；单边/重复/颠倒=标记损坏，拒写出、报人工修复。
# 用法：python scripts/gen_contract_lines.py                刷新全部既有注记数字
#       python scripts/gen_contract_lines.py --sync-wp1     渲染三个 WP1 标记块
#       python scripts/gen_contract_lines.py --check-wp1    标记块零漂校验（漂移退 1）
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

import argparse
import re
import sys
import tomllib
from dataclasses import dataclass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from check_file_budgets import (  # noqa: E402
    _ANNOTATION_RE,
    _line_count,
    CONTRACTS_DOC,
    REPO,
)

WP1_TOML = REPO / "scripts" / "wp1_file_contracts.toml"
WP1_SCHEMA_VERSION = 1
# (TOML 表名, 标记名, 所属章节标题前缀, 路径命名空间前缀)
WP1_BLOCKS: tuple[tuple[str, str, str, tuple[str, ...]], ...] = (
    ("core", "CORE", "## 1. ", ("core/waterprint/contracts/", "core/waterprint/registry/")),
    ("server", "SERVER", "## 2. ", ("server/waterprint_server/",)),
    ("scripts", "SCRIPTS", "## 4. ", ("scripts/",)),
)
WP1_CORE_LAYER_OF_PREFIX = {"core/waterprint/contracts/": "L0", "core/waterprint/registry/": "L1"}
WP1_REQUIRED_FIELDS = ("path", "layer", "duty", "source")
WP1_LIST_FIELDS = ("exports", "exports_pending")
WP1_ENTRY_KEYS = frozenset({*WP1_REQUIRED_FIELDS, *WP1_LIST_FIELDS, "note"})
WP1_NARRATIVE_FIELDS = ("duty", "source", "note")  # 禁行数注记形态（注记只归手审旧行）
_CELL_FORBIDDEN = ("|", "`", "\n", "\r", "\t")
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


class Wp1ContractError(ValueError):
    """WP1 登记契约不合规（登记源或标记结构；fail-closed）；problems=逐条描述。"""

    def __init__(self, problems: list[str]) -> None:
        super().__init__("；".join(problems))
        self.problems: tuple[str, ...] = tuple(problems)


@dataclass(frozen=True)
class Wp1Entry:  # 一条 WP1 预登记；字段=TOML 条目字段
    block: str
    path: str
    layer: str
    duty: str
    source: str
    exports: tuple[str, ...]
    exports_pending: tuple[str, ...]
    note: str


def wp1_begin_mark(marker: str) -> str:
    return (
        f"<!-- WP1-FILE-CONTRACTS:{marker}:BEGIN（生成物——gen_contract_lines.py"
        " --sync-wp1 自 scripts/wp1_file_contracts.toml 渲染，标记段内禁手编；"
        "工序=改 TOML→跑生成器→check_structure 绿） -->"
    )


def wp1_end_mark(marker: str) -> str:
    return f"<!-- WP1-FILE-CONTRACTS:{marker}:END -->"


def wp1_block_state(doc_text: str, marker: str) -> str:
    """标记结构态：ok=恰一对且有序；absent=均缺；broken=单边/重复/颠倒。"""
    begin, end = wp1_begin_mark(marker), wp1_end_mark(marker)
    start, stop = doc_text.find(begin), doc_text.find(end)
    if start < 0 and stop < 0:
        return _ABSENT
    paired = doc_text.count(begin) == 1 and doc_text.count(end) == 1 and start < stop
    return _OK if paired else _BROKEN


def _entry_problems(
    block: str, prefixes: tuple[str, ...], where: str, raw: dict[str, object]
) -> list[str]:
    """单条目守卫：字段集/类型/空值/单元格/幽灵路径/导出名。"""
    problems = [f"{where} 缺必填字段 {key}" for key in WP1_REQUIRED_FIELDS if key not in raw]
    problems += [f"{where} 未知字段 {key!r}" for key in sorted(set(raw) - WP1_ENTRY_KEYS)]
    if problems:
        return problems
    texts: dict[str, str] = {}
    lists: dict[str, list[str]] = {}
    for key in sorted(WP1_ENTRY_KEYS):
        value = raw.get(key, [] if key in WP1_LIST_FIELDS else "")
        is_list = isinstance(value, list) and all(isinstance(item, str) for item in value)
        if key in WP1_LIST_FIELDS and is_list:
            lists[key] = list(value)
        elif key not in WP1_LIST_FIELDS and isinstance(value, str):
            texts[key] = value
        else:
            kind = "字符串数组" if key in WP1_LIST_FIELDS else "字符串"
            problems.append(f"{where} {key} 类型须为{kind}")
    if problems:
        return problems
    problems += [f"{where} {key} 不得为空" for key in WP1_REQUIRED_FIELDS if not texts[key]]
    for key in ("layer", *WP1_NARRATIVE_FIELDS):
        problems += [
            f"{where} {key} 含禁入字符 {tok!r}" for tok in _CELL_FORBIDDEN if tok in texts[key]
        ]
    problems += [
        f"{where} {key} 含「N 行」注记形态（注记只归手审旧行，WP1 行禁入）"
        for key in WP1_NARRATIVE_FIELDS if _ANNOTATION_RE.search(texts[key])
    ]
    path, layer = texts["path"], texts["layer"]
    parts = path.split("/")
    malformed = (
        path.startswith("/") or "\\" in path or "//" in path
        or ".." in parts or any(char.isspace() for char in path)
        or not path.endswith(".py")
    )
    if malformed:
        problems.append(f"{where} path 非仓库相对 posix .py 路径（幽灵路径形态）：{path!r}")
    if not path.startswith(prefixes):
        problems.append(f"{where} path 越出 {block} 块命名空间 {prefixes}：{path!r}")
    expected = next(
        (lay for pre, lay in WP1_CORE_LAYER_OF_PREFIX.items() if path.startswith(pre)), None
    )
    if block == "core" and expected is not None and layer != expected:
        problems.append(f"{where} layer={layer!r} 与目录不符（应为 {expected}）：{path}")
    seen: dict[str, str] = {}
    for key in WP1_LIST_FIELDS:
        for name in lists[key]:
            if not name.isidentifier() or name.startswith("_"):
                problems.append(f"{where} {key} 非公开标识符：{name!r}")
            if name in seen:
                problems.append(f"{where} 导出名重复（{seen[name]} 与 {key}）：{name}")
            seen.setdefault(name, key)
    return problems


def load_wp1_registry(toml_text: str | None = None) -> dict[str, list[Wp1Entry]]:
    """解析并校验 WP1 登记源；任一不合规抛 Wp1ContractError（fail-closed）。

    返回 {TOML 表名: 按 path 升序的条目列表}。toml_text 仅供镜像测试注入样本。
    """
    try:
        text = WP1_TOML.read_text(encoding="utf-8") if toml_text is None else toml_text
        data = tomllib.loads(text)
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError) as exc:
        raise Wp1ContractError([f"{WP1_TOML.name} 不可读或不可解析：{exc}"]) from exc
    problems = [
        f"未知顶层表：{key!r}"
        for key in sorted(set(data) - {"meta", *(name for name, _, _, _ in WP1_BLOCKS)})
    ]
    version = data.get("meta", {}).get("schema_version")
    if "meta" not in data:
        problems.append("缺顶层表 meta")
    elif version != WP1_SCHEMA_VERSION:
        problems.append(f"meta.schema_version 须为 {WP1_SCHEMA_VERSION}：{version!r}")
    registry: dict[str, list[Wp1Entry]] = {}
    seen: dict[str, str] = {}
    for block, _, _, prefixes in WP1_BLOCKS:
        raw_entries = data.get(block)
        if not isinstance(raw_entries, list) or not raw_entries:
            problems.append(f"[{block}] 缺表或空清单（空登记面=拒绝，不得以空集过关）")
            registry[block] = []
            continue
        entries: list[Wp1Entry] = []
        for index, raw in enumerate(raw_entries):
            where = f"[{block}][{index}]"
            if not isinstance(raw, dict):
                problems.append(f"{where} 条目须为表")
                continue
            found = _entry_problems(block, prefixes, where, raw)
            problems.extend(found)
            path = str(raw.get("path", ""))
            duplicate = path in seen
            if duplicate:
                problems.append(f"{where} path 重复登记（首见 {seen[path]}）：{path}")
            if found or duplicate:
                continue
            seen[path] = where
            exports, pending = tuple(raw.get("exports", [])), tuple(raw.get("exports_pending", []))
            entries.append(Wp1Entry(
                block, path, str(raw["layer"]), str(raw["duty"]), str(raw["source"]),
                exports, pending, str(raw.get("note", "")),
            ))
        registry[block] = sorted(entries, key=lambda item: item.path)
    if problems:
        raise Wp1ContractError(problems)
    return registry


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


def extract_wp1_block(doc_text: str, marker: str) -> str | None:
    """标记段内容（标记之间，去首尾换行）；标记非恰一对且有序=None。"""
    if wp1_block_state(doc_text, marker) != _OK:
        return None
    begin, end = wp1_begin_mark(marker), wp1_end_mark(marker)
    start, stop = doc_text.find(begin), doc_text.find(end)
    return doc_text[start + len(begin):stop].strip("\n")


def _write_wp1_block(doc_text: str, block: str, marker: str, content: str) -> str:
    """落位：ok=重写段内容（标记行不动）；absent=所属章节末落脚手架；broken=拒写。"""
    state = wp1_block_state(doc_text, marker)
    if state == _BROKEN:
        raise Wp1ContractError(
            [f"标记块 {marker} 标记损坏（单边/重复/颠倒）——拒写出，须人工修复标记行"]
        )
    if state == _OK:
        begin, end = wp1_begin_mark(marker), wp1_end_mark(marker)
        start, stop = doc_text.find(begin), doc_text.find(end)
        return f"{doc_text[:start + len(begin)]}\n{content}\n{doc_text[stop:]}"
    section = next((pre for name, _, pre, _ in WP1_BLOCKS if name == block), "")
    lines = doc_text.split("\n")
    heading = next((i for i, line in enumerate(lines) if line.startswith(section)), None)
    if heading is None:
        raise Wp1ContractError(
            [f"file-contracts.md 找不到章节标题前缀 {section!r}（{marker} 标记块无处落位）"]
        )
    stop = next((i for i in range(heading + 1, len(lines)) if lines[i].startswith("#")), len(lines))
    last = max(i for i in range(heading, stop) if lines[i].strip())
    scaffold = ["", wp1_begin_mark(marker), *content.split("\n"), wp1_end_mark(marker)]
    return "\n".join([*lines[:last + 1], *scaffold, *lines[last + 1:]])


def row_paths_outside_wp1(doc_text: str) -> set[str]:
    """三个 WP1 标记段之外的表行路径集（WP1 登记不得与之重叠=双重登记）。"""
    begins = {wp1_begin_mark(marker) for _, marker, _, _ in WP1_BLOCKS}
    ends = {wp1_end_mark(marker) for _, marker, _, _ in WP1_BLOCKS}
    paths: set[str] = set()
    inside = False
    for line in doc_text.split("\n"):
        if line in begins:
            inside = True
        elif line in ends:
            inside = False
        elif not inside:
            match = ROW_PATH_RE.match(line)
            if match is not None:
                paths.add(match.group(1))
    return paths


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


# ── 既有能力：行数注记数字刷新（ADR-016，行为零变）─────────────────
def refresh_line(line: str) -> tuple[str, str | None, str | None]:
    """单表行注记刷新。

    返回（新行, 路径, 违规消息）——路径非 None=该行带注记且已处理；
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
    """无参模式：刷新全部既有「N 行」注记数字（原 main 行为零变）。"""
    text = CONTRACTS_DOC.read_text(encoding="utf-8")
    problems: list[str] = []
    refreshed = 0
    consistent = 0
    out_lines: list[str] = []
    for line in text.split("\n"):
        new_line, rel, problem = refresh_line(line)
        out_lines.append(new_line)
        if problem is not None:
            problems.append(problem)
        elif rel is not None:
            if new_line != line:
                refreshed += 1
            else:
                consistent += 1
    if problems:
        print(f"[FAIL] 行数注记面违规 {len(problems)} 处（未写出任何变更）：")
        for item in problems:
            print(f"  - {item}")
        return 1
    if refreshed:
        CONTRACTS_DOC.write_text("\n".join(out_lines), encoding="utf-8", newline="\n")
    print(
        f"[OK] 行数注记刷新：改写 {refreshed} 处 / 已吻合 {consistent} 处"
        "（幂等——重跑零 diff；注记在场/缺席仍人审定夺，ADR-016）"
    )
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
        head = "WP1 标记块零漂校验" if check_only else "WP1 登记契约不合规"
        print(f"[FAIL] {head} {len(problems)} 处（未写出任何变更）：")
        for item in problems:
            print(f"  - {item}")
        return 1
    counts = "/".join(f"{marker} {len(registry[block])}" for block, marker, _, _ in WP1_BLOCKS)
    if problems:
        head = "标记块零漂校验" if check_only else "登记契约不合规"
        print(f"[FAIL] WP1 {head} {len(problems)} 处（未写出任何变更）：")
        for item in problems:
            print(f"  - {item}")
        return 1
    if not check_only and changed:
        CONTRACTS_DOC.write_text(text, encoding="utf-8", newline="\n")
    action = "零漂移" if check_only else "渲染：" + ("、".join(changed) if changed else "零 diff")
    print(f"[OK] WP1 标记块{action}（{counts}；幂等——重跑零 diff；标记段内禁手编）")
    return 0


def main(argv: list[str] | None = None) -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(
        description="file-contracts 派生面生成器（行数注记刷新 + WP1 预登记标记块）"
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
    args = parser.parse_args(argv)
    if args.sync_wp1 or args.check_wp1:
        return _wp1_cli(check_only=args.check_wp1)
    return refresh_annotations()


if __name__ == "__main__":
    raise SystemExit(main())
