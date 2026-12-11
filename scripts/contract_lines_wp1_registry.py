"""WP1 登记解析拆件：冻结 WP1 通道的数据类、常量、字段守卫与登记源装载。

输入:  scripts/wp1_file_contracts.toml（WP1 预登记真源；meta.schema_version
       与 core/server/scripts 三块条目）
输出:  Wp1Entry/Wp1ContractError、WP1_* 常量与 load_wp1_registry（自
       gen_contract_lines.py 按职责原样搬迁——解析与字段守卫零行为变更；
       gen_contract_lines.py 同名再导出，`from gen_contract_lines import
       load_wp1_registry` 消费面保持可用；WP1 通道仍由该 TOML 驱动，不读 WP2）
"""

from __future__ import annotations

import tomllib
from dataclasses import dataclass
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from check_file_budgets import _ANNOTATION_RE  # noqa: E402  行数注记形态口径单源

__all__ = [
    "Wp1Entry",
    "Wp1ContractError",
    "WP1_TOML",
    "WP1_SCHEMA_VERSION",
    "WP1_BLOCKS",
    "WP1_CORE_LAYER_OF_PREFIX",
    "WP1_REQUIRED_FIELDS",
    "WP1_LIST_FIELDS",
    "WP1_ENTRY_KEYS",
    "WP1_NARRATIVE_FIELDS",
    "load_wp1_registry",
]

WP1_TOML = Path(__file__).resolve().parent / "wp1_file_contracts.toml"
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
