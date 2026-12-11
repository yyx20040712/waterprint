"""职责分册装载器：主表 FILE-CONTRACT-VOLUMES 索引定位、读取并验证全部分册。

输入:  docs/file-contracts.md（主表；唯一一对 FILE-CONTRACT-VOLUMES:BEGIN/END
       标记内的成员行，形态 `| [链接文本](file-contracts-*.md) | 角色 |`）
输出:  ContractTable 序列（主表恒为首元素，分册按索引序；lines/row_paths 保留
       物理出现序与重复次数）；缺索引、断/重/倒序锚、坏行、角色重复、缺必需
       角色、固定角色集外角色、缺册、孤册、非法链接目标（斜杠/片段/非 .md/
       回指主表/符号链接/越界）均抛 ContractTableError（非空问题清单，调用方
       fail closed，不以部分结果续行）
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

__all__ = ["ContractTableError", "load_contract_tables"]

INDEX_BEGIN = "<!-- FILE-CONTRACT-VOLUMES:BEGIN -->"
INDEX_END = "<!-- FILE-CONTRACT-VOLUMES:END -->"
REQUIRED_ROLES = ("clients", "wp2")  # 固定角色（B2 设计 §3.2；扩面须设计变更）
_MAIN_NAME = "file-contracts.md"
_TABLE_PATH_RE = re.compile(r"^\|\s*`([^`]+)`")  # 表行首列反引号路径（与 ROW_PATH_RE 同形；本件为 stdlib 叶不反向 import）
_INDEX_ROW_RE = re.compile(r"^\|\s*\[([^\]]+)\]\(([^()\s]+)\)\s*\|\s*([A-Za-z0-9-]+)\s*\|\s*$")


class ContractTableError(ValueError):
    """职责分册组不合规（索引/成员行/分册文件；fail-closed）；problems=逐条描述。"""

    def __init__(self, problems: list[str]) -> None:
        super().__init__("；".join(problems))
        self.problems: tuple[str, ...] = tuple(problems)


@dataclass(frozen=True)
class ContractTable:
    """一册职责表（role="main"=主表，分册=索引登记角色）；row_paths 保留重复。"""

    role: str
    path: str
    lines: tuple[str, ...]
    row_paths: tuple[str, ...]


def _read_lines(root: Path, rel: str, problems: list[str]) -> tuple[str, ...] | None:
    """读一册为行元组；缺失/符号链接/不可读/非 UTF-8 记问题并返回 None。"""
    path = root / rel
    if path.is_symlink() or not path.is_file():
        problems.append(f"{rel} 不是普通文件（缺失或符号链接）")
        return None
    try:
        return tuple(path.read_text(encoding="utf-8").split("\n"))
    except (OSError, UnicodeDecodeError) as exc:
        problems.append(f"{rel} 不可读或非 UTF-8：{exc}")
    return None


def _row_paths(lines: tuple[str, ...]) -> tuple[str, ...]:
    """首列反引号路径元组（按出现序，保留重复次数——先拒同路多行再建集合）。"""
    return tuple(
        match.group(1) for line in lines
        if (match := _TABLE_PATH_RE.match(line)) is not None
    )


def load_contract_tables(repo: Path | None = None) -> tuple[ContractTable, ...]:
    """装载主表＋索引成员分册；结构任一不合规抛 ContractTableError。

    借 docs/file-contracts-*.md 查孤册只为拒绝未链接分册，不自动发现为有效
    成员；不递归跟随正文任意链接。
    """
    root = Path(__file__).resolve().parent.parent if repo is None else Path(repo)
    docs = root / "docs"
    problems: list[str] = []
    main_lines = _read_lines(root, f"docs/{_MAIN_NAME}", problems)
    if main_lines is None:
        raise ContractTableError(problems)
    text = "\n".join(main_lines)
    begin_at, end_at = text.find(INDEX_BEGIN), text.find(INDEX_END)
    if begin_at < 0 and end_at < 0:
        raise ContractTableError([f"docs/{_MAIN_NAME} 缺职责分册索引（{INDEX_BEGIN}）"])
    if text.count(INDEX_BEGIN) != 1 or text.count(INDEX_END) != 1 or begin_at >= end_at:
        raise ContractTableError([f"docs/{_MAIN_NAME} 职责分册索引标记损坏（单边/重复/颠倒）"])
    members: list[tuple[str, str]] = []
    roles: dict[str, str] = {}
    targets: dict[str, str] = {}
    for line in text[begin_at + len(INDEX_BEGIN):end_at].strip("\n").split("\n"):
        match = _INDEX_ROW_RE.match(line)
        if match is None:
            problems.append(f"职责分册索引坏行（须 `| [文本](文件.md) | 角色 |` 形态）：{line!r}")
            continue
        target, role = match.group(2), match.group(3)
        if "/" in target or "#" in target or not target.endswith(".md") or target == _MAIN_NAME:
            problems.append(f"职责分册索引链接目标非法（禁斜杠/片段/非 .md/回指主表）：{target!r}")
            continue
        if role in roles:
            problems.append(f"职责分册索引角色重复：{role}（{roles[role]} 与 {target}）")
            continue
        if target in targets:
            problems.append(f"职责分册索引成员重复：{target}（{targets[target]} 与 {role}）")
            continue
        if role not in REQUIRED_ROLES:
            problems.append(f"职责分册索引角色 {role!r} 不在固定角色集 {REQUIRED_ROLES}")
            continue
        roles[role] = target
        targets[target] = role
        members.append((role, target))
    problems += [f"职责分册缺必需角色 {role}" for role in REQUIRED_ROLES if role not in roles]
    linked = {target for _, target in members}
    problems += [
        f"未链接分册（docs/ 下 file-contracts-*.md 孤册）: {path.name}"
        for path in sorted(docs.glob("file-contracts-*.md")) if path.name not in linked
    ]
    tables = [ContractTable("main", f"docs/{_MAIN_NAME}", main_lines, _row_paths(main_lines))]
    for role, target in members:
        vol_lines = _read_lines(root, f"docs/{target}", problems)
        if vol_lines is None:
            continue
        tables.append(ContractTable(role, f"docs/{target}", vol_lines, _row_paths(vol_lines)))
    if problems:
        raise ContractTableError(problems)
    return tuple(tables)
