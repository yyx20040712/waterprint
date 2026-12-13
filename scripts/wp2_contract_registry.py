"""WP2 登记注册器：scripts/wp2_file_contracts.toml 的解析、验证与确定性行渲染。

输入:  scripts/wp2_file_contracts.toml（meta.schema_version + [[file]] 记录：
       path/kind/layer/duty/source 及 py、py-tool 类别的 exports）
输出:  FileRegistration 校验记录列表（path 升序）与逐生成块内容
       （TOOLS/SOURCE/INVENTORY，不含标记行）；任一不合规抛 RegistrationError
       （fail-closed 不落盘；渲染只依赖已校验记录，排序固定，不因磁盘缺源码而变）
"""

from __future__ import annotations

import tomllib
from dataclasses import dataclass
from pathlib import Path

__all__ = [
    "FileRegistration",
    "RegistrationError",
    "load_wp2_registry",
    "render_wp2_rows",
]

WP2_TOML = Path(__file__).resolve().parent / "wp2_file_contracts.toml"
WP2_SCHEMA_VERSION = 1
# 类别 → 生成块落点（B2 设计 §3.3：py-tool→主表 TOOLS 块，py→wp2 分册 SOURCE 块，
# 其余类别→wp2 分册 INVENTORY 清册块）；TOOLS/SOURCE 为 Python 公开面类别。
KIND_BLOCK = {"py-tool": "TOOLS", "py": "SOURCE"}
_PY_KINDS = frozenset(KIND_BLOCK)
# 已核定类别集与逐类命名空间（B2 设计 §3.3；扩面须设计变更后增补本表）。
KNOWN_KINDS = frozenset(
    {"py-tool", "py", "test", "doc", "config", "data", "migration", "packaging"}
)
KIND_NAMESPACE: dict[str, tuple[str, ...]] = {
    "py-tool": ("scripts/wp2_", "scripts/contract_lines_wp1_registry.py"),
    "py": ("server/waterprint_server/municipal",),
    "test": ("core/tests/", "server/tests/"),
    "doc": ("docs/",),
    "config": ("api-contracts/",),
    "data": ("data/",),
}
# WP2-B3 设计 §2.1：py 类别增补两同目录准入（目录固定＋文件名前缀固定——
# 只认该目录直置 municipal_*.py，拒子目录/越目录/错前缀）。
_PY_SAME_DIR_FILES: tuple[tuple[str, str], ...] = (
    ("server/waterprint_server/routers/", "municipal_"),
    ("server/waterprint_server/services/", "municipal_"),
)
# WP2-B3 设计 §2.1 与 WP2-B4 设计 §2.1：migration 类别唯一准入＝随包精确 SQL
# 路径（精确枚举非前缀——拒任意 SQL/目录/错后缀/子目录/跨类冒充）。
MIGRATION_PATHS: tuple[str, ...] = (
    "server/waterprint_server/services/municipal_migrations/001_root.sql",
    "server/waterprint_server/services/municipal_migrations/002_versions.sql",
    "server/waterprint_server/services/municipal_migrations/003_event_checkpoint.sql",
)
REQUIRED_FIELDS = ("path", "kind", "layer", "duty", "source")
_CELL_FORBIDDEN = ("|", "`", "\n", "\r", "\t")

# 渲染字面（与 W0 种子产物逐字同构——WP2 通道唯一渲染形态，改即种子等价破坏）
_NOTE_TOOLS = (
    "WP2 工具预登记行（生成物——gen_contract_lines.py 自 scripts/wp2_file_contracts.toml 渲染，标记段内禁手编；工序=先登记后建源码）："
)
_NOTE_SOURCE = (
    "WP2 产品源码预登记行（生成物——gen_contract_lines.py 自 scripts/wp2_file_contracts.toml 渲染，标记段内禁手编；工序=先登记后建源码；"
    "已登记未创建文件由 scripts/check_structure.py 逐项 [PENDING]，默认严格口径）："
)
_NOTE_INVENTORY = (
    "WP2 清册登记行（生成物——gen_contract_lines.py 自 scripts/wp2_file_contracts.toml 渲染，标记段内禁手编；"
    "类别 test/doc/config/data 等禁填 exports，不冒充 Python 导出面）："
)
_HEADER_EXPORTS = "| 路径 | 类别 | 层 | 唯一职责 | 来源契约 | 计划导出名 |"
_SEP_EXPORTS = "|------|------|----|----------|----------|------------|"
_HEADER_PLAIN = "| 路径 | 类别 | 层 | 唯一职责 | 来源契约 |"
_SEP_PLAIN = "|------|------|----|----------|----------|"


def _path_admitted(kind: str, path: str) -> bool:
    """类别准入面判定：B2 前缀命名空间＋WP2-B3 §2.1 同目录 py 与精确 SQL。"""
    if kind == "migration":
        return path in MIGRATION_PATHS
    if kind == "py" and any(
        path.startswith(directory)
        and "/" not in path[len(directory):]
        and path[len(directory):].startswith(prefix)
        for directory, prefix in _PY_SAME_DIR_FILES
    ):
        return True
    namespace = KIND_NAMESPACE.get(kind, ())
    return bool(namespace) and path.startswith(namespace)


class RegistrationError(ValueError):
    """WP2 登记契约不合规（登记源形状/字段/单元格/命名空间；fail-closed）。"""

    def __init__(self, problems: list[str]) -> None:
        super().__init__("；".join(problems))
        self.problems: tuple[str, ...] = tuple(problems)


@dataclass(frozen=True)
class FileRegistration:
    """一条 WP2 登记记录；字段=TOML 条目字段（exports 仅 Python 类别非空）。"""

    path: str
    kind: str
    layer: str
    duty: str
    source: str
    exports: tuple[str, ...]


def _entry_problems(where: str, raw: dict[str, object]) -> list[str]:
    """单条记录守卫：字段集/类型/空值/单元格注入/规范路径/命名空间/导出名。"""
    kind = raw.get("kind") if isinstance(raw.get("kind"), str) else ""
    python_kind = kind in _PY_KINDS
    problems = [f"{where} 缺必填字段 {key}" for key in REQUIRED_FIELDS if key not in raw]
    allowed = set(REQUIRED_FIELDS) | ({"exports"} if python_kind else set())
    problems += [f"{where} 未知字段 {key!r}" for key in sorted(set(raw) - allowed)]
    if problems:
        return problems
    texts: dict[str, str] = {}
    for key in REQUIRED_FIELDS:
        value = raw[key]
        if not isinstance(value, str):
            problems.append(f"{where} {key} 类型须为字符串")
        else:
            texts[key] = value
    exports_raw = raw.get("exports", None)
    exports: list[str] = []
    if python_kind:
        if (
            not isinstance(exports_raw, list)
            or not exports_raw
            or not all(isinstance(name, str) for name in exports_raw)
        ):
            problems.append(f"{where} exports 类型须为非空字符串数组（Python 类别必填）")
        else:
            exports = list(exports_raw)
    elif "exports" in raw:
        problems.append(f"{where} exports 禁填（非 Python 类别不得冒充模块导出面）")
    if problems:
        return problems
    problems += [f"{where} {key} 不得为空" for key in REQUIRED_FIELDS if not texts[key]]
    problems += [
        f"{where} {key} 含禁入字符 {tok!r}"
        for key in REQUIRED_FIELDS
        for tok in _CELL_FORBIDDEN
        if tok in texts[key]
    ]
    path = texts["path"]
    parts = path.split("/")
    malformed = (
        path.startswith("/") or "\\" in path or "//" in path
        or "." in parts or ".." in parts or any(char.isspace() for char in path)
    )
    if malformed:
        problems.append(f"{where} path 非规范仓库相对 posix 路径：{path!r}")
    if python_kind and not path.endswith(".py"):
        problems.append(f"{where} Python 类别 path 须以 .py 结尾：{path}")
    kind = texts["kind"]
    if kind not in KNOWN_KINDS:
        problems.append(f"{where} 未知类别：{kind!r}（核定集={sorted(KNOWN_KINDS)}）")
    elif kind not in KIND_NAMESPACE and kind != "migration":
        problems.append(f"{where} 类别 {kind!r} 尚未核定命名空间（扩面须设计变更）")
    elif not _path_admitted(kind, path):
        admitted = KIND_NAMESPACE.get(kind, MIGRATION_PATHS)
        problems.append(f"{where} path 越出类别 {kind} 准入面 {admitted}：{path}")
    seen: set[str] = set()
    for name in exports:
        if not name.isidentifier() or name.startswith("_"):
            problems.append(f"{where} exports 非公开标识符：{name!r}")
        if name in seen:
            problems.append(f"{where} 导出名重复：{name}")
        seen.add(name)
    return problems


def load_wp2_registry(toml_text: str | None = None) -> list[FileRegistration]:
    """解析并校验 WP2 登记源；任一不合规抛 RegistrationError（fail-closed）。

    返回按 path 升序的记录列表。toml_text 仅供镜像测试注入样本。
    """
    try:
        text = WP2_TOML.read_text(encoding="utf-8") if toml_text is None else toml_text
        data = tomllib.loads(text)
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError) as exc:
        raise RegistrationError([f"{WP2_TOML.name} 不可读或不可解析：{exc}"]) from exc
    problems: list[str] = []
    if set(data) != {"meta", "file"}:
        problems.append(f"顶层键集须恰 {{meta, file}}：{sorted(data)!r}")
    meta = data.get("meta")
    if (
        not isinstance(meta, dict)
        or set(meta) != {"schema_version"}
        or meta.get("schema_version") != WP2_SCHEMA_VERSION
    ):
        problems.append(
            f"meta.schema_version 须为 {WP2_SCHEMA_VERSION} 且 meta 不得含其他键：{meta!r}"
        )
    records = data.get("file")
    if not isinstance(records, list) or not records:
        problems.append("[[file]] 缺记录或空清单（登记面整体为空=拒绝，不得以空集过关）")
        records = []
    entries: list[FileRegistration] = []
    seen: dict[str, str] = {}
    for index, raw in enumerate(records):
        where = f"[[file]][{index}]"
        if not isinstance(raw, dict):
            problems.append(f"{where} 条目须为表")
            continue
        found = _entry_problems(where, raw)
        problems.extend(found)
        path = str(raw.get("path", ""))
        duplicate = path in seen
        if duplicate:
            problems.append(f"{where} path 重复登记（首见 {seen[path]}）：{path}")
        if found or duplicate:
            continue
        seen[path] = where
        entries.append(FileRegistration(
            path, str(raw["kind"]), str(raw["layer"]), str(raw["duty"]),
            str(raw["source"]), tuple(raw.get("exports", [])),
        ))
    if problems:
        raise RegistrationError(problems)
    return sorted(entries, key=lambda item: item.path)


def _block_content(note: str, header: str, sep: str, rows: list[str]) -> str:
    """生成块内容（不含标记行）：说明行＋空行＋表头＋分隔行＋数据行。"""
    return "\n".join((note, "", header, sep, *rows))


def render_wp2_rows(registry: list[FileRegistration]) -> dict[str, str]:
    """逐生成块内容（不含标记行）；键=TOOLS/SOURCE/INVENTORY；组内按 path 升序。"""
    rows: dict[str, list[str]] = {"TOOLS": [], "SOURCE": [], "INVENTORY": []}
    for entry in sorted(registry, key=lambda item: item.path):
        if entry.kind in _PY_KINDS:
            rows[KIND_BLOCK[entry.kind]].append(
                f"| `{entry.path}` | {entry.kind} | {entry.layer} | {entry.duty} | {entry.source}"
                f" | {'、'.join(entry.exports)} |"
            )
        else:
            rows["INVENTORY"].append(
                f"| `{entry.path}` | {entry.kind} | {entry.layer} | {entry.duty} | {entry.source} |"
            )
    return {
        "TOOLS": _block_content(_NOTE_TOOLS, _HEADER_EXPORTS, _SEP_EXPORTS, rows["TOOLS"]),
        "SOURCE": _block_content(_NOTE_SOURCE, _HEADER_EXPORTS, _SEP_EXPORTS, rows["SOURCE"]),
        "INVENTORY": _block_content(_NOTE_INVENTORY, _HEADER_PLAIN, _SEP_PLAIN, rows["INVENTORY"]),
    }
