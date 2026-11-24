"""closure source 子命令判定规则：新 L0/L1 模块集、禁入 import 闭包执法、哈希卫生 AST 扫描。

输入:  scripts/wp1_file_contracts.toml core 块（新 L0/L1 模块登记真源）
       + 入口模块名 + AST import 闭包遍历 + 新模块源码 AST
输出:  判定数据（名称/状态/详情/命中清单；Check 包装与报告归 check_municipal_closure）；
       禁入命中含 import 链；哈希卫生命中含 文件:行号
"""

# ══════════════════════════════════════════════════════════════════
# 规格（WP1-b1 S1，2026-11-23；implementation-plan §6.2、C-03 §7.6.1）：
#   source 子命令的判定规则模块（入口=check_municipal_closure.py，只留
#   编排与报告）。三组判定：
#   ① 新 L0/L1 模块集：真源=wp1_file_contracts.toml core 块（38 条），
#      运行期已存在的登记模块即"新主干面"；闭包执法以该集为正向允许
#      清单（加包根 __init__ 与唯一允许的旧边界 contracts.quantity.py），
#      而非仅黑名单——清单外任何仓内文件入闭包均判禁入，命中回溯
#      import 链输出（§6.2"扫描不能只靠 grep 单词，须输出 import 链"）。
#      【C-14 2026-11-24】S4b 起 §7.2 入口清单含 server 两件，执法改双区：
#      core 入口闭包仍须 ⊆ core 允许清单（server 文件在 core 区即 §6.2
#      方向禁令命中）；全量闭包须 ⊆ server 区允许清单（core ∪ TOML
#      server 块登记件 ∪ server 包根 __init__）。§6.2 语义=core 禁
#      import server，非"server 文件不入闭包"。哈希卫生扫描面同步扩至
#      server 登记件（对象是"新主干中"）。
#   ② 禁入清单（§6.2，报告用 reason 映射）：waterprint.units_lib/app/
#      app_assembly/project/graph；旧 contracts.drawing_projection、
#      drawing_projection_mine、project_schema、result_schema、
#      condition、manifest；server/webapp/agent/desktop 模块；哈希卫生
#      黑面（sha1、json.dumps(sort_keys=True) 后摘要、round( 哈希预处理、
#      latest/current 来源选择器、base_hash 兼容映射、第二 ErrorEnvelope）。
#      【C-07 2026-11-23】base_hash 判定细化：豁免类体内 AnnAssign 字段声明
#      （pydantic 契约字段——domain §10.1/§10.2 保留 base_hash 为恢复/内容
#      诊断字段）；比较/调用/赋值/函数定义/模块级用法照旧 fail，并补强
#      Compare 内 Attribute 形态（x.base_hash==y）拦截——禁的语义是用
#      base_hash 做并发比较第二通道（批准包 §10.3 C.6），不是字段本身。
#   ③ 哈希卫生：只扫新 L0/L1 模块（旧面存续期不改，U-3）。hashlib.sha256
#      只许 canonical_json 调用（hashing §12.3.2——"新主干只有登记的
#      canonicalizer 模块可为 JSON 语义摘要调用 hashlib.sha256"）。
#   纯标准库；判定数据为平凡元组，Check/Report 语义在入口文件组装。
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

import ast
import sys
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from gen_contract_lines import load_wp1_registry  # noqa: E402

_REPO = Path(__file__).resolve().parent.parent
_PASS, _FAIL = "pass", "fail"
# 仓内 Python 包根 → 源码目录（与 check_municipal_closure 同源；闭包遍历
# 随本模块承载，入口经公开面调用）
_PACKAGE_DIRS: dict[str, Path] = {
    "waterprint": _REPO / "core" / "waterprint",
    "waterprint_server": _REPO / "server" / "waterprint_server",
}
# §6.2 禁入清单（闭包执法实际用正向允许清单；本表用于命中归因报告）
FORBIDDEN_MODULE_PREFIXES: tuple[tuple[str, str], ...] = (
    ("waterprint.units_lib", "implementation-plan §6.2：新主干禁入 units_lib"),
    ("waterprint.app", "implementation-plan §6.2：新主干禁入 app"),
    ("waterprint.app_assembly", "implementation-plan §6.2：新主干禁入 app_assembly"),
    ("waterprint.project", "implementation-plan §6.2：新主干禁入 project"),
    ("waterprint.graph", "implementation-plan §6.2：新主干禁入 graph"),
    ("waterprint.contracts.drawing_projection", "旧投影契约（§6.2 清单）"),
    ("waterprint.contracts.drawing_projection_mine", "旧矿井水投影（§6.2 清单）"),
    ("waterprint.contracts.project_schema", "旧项目 Schema（§6.2 清单）"),
    ("waterprint.contracts.result_schema", "旧结果 Schema（§6.2 清单）"),
    ("waterprint.contracts.condition", "旧工况契约（§6.2 清单）"),
    ("waterprint.contracts.manifest", "旧 manifest 契约（§6.2 清单）"),
    ("waterprint_server", "server 模块不入新主干 source 闭包（§6.2）"),
)
# 唯一允许的旧核心边界（implementation-plan §6.2）
_OLD_BOUNDARY_FILES = ("core/waterprint/contracts/quantity.py",)
# 允许入闭包的包根 __init__（新模块经包根导入的运行期父包）
_PACKAGE_INIT_FILES = (
    "core/waterprint/__init__.py",
    "core/waterprint/contracts/__init__.py",
    "core/waterprint/registry/__init__.py",
)
# 哈希卫生：hashlib.sha256 唯一合法调用点（hashing §12.3.2）
_SEMANTIC_DIGEST_MODULE = "waterprint.contracts.canonical_json"


@dataclass(frozen=True)
class Closure:
    """AST import 闭包遍历结果（仓库相对 posix 路径/模块名，均升序）。

    parents 记录 闭包文件→直接导入者 映射（禁入命中回溯 import 链用）。
    """

    files: tuple[str, ...]
    unresolved: tuple[str, ...]
    external: tuple[str, ...]
    errors: tuple[str, ...]
    parents: dict[str, str] = field(default_factory=dict)


def module_file(dotted: str) -> Path | None:
    """仓内模块名 → 源文件路径（含包根，包=__init__.py）；外部模块或不存在=None。"""
    head, _, rest = dotted.partition(".")
    base = _PACKAGE_DIRS.get(head)
    if base is None:
        return None
    target = base.joinpath(*rest.split(".")) if rest else base
    if (target / "__init__.py").is_file():
        return target / "__init__.py"
    module_path = target.with_suffix(".py")
    return module_path if module_path.is_file() else None


def _is_entry_module(dotted: str) -> bool:
    """入口须为仓内具体模块：裸包根（waterprint / waterprint_server）不作入口。"""
    return bool(dotted.partition(".")[2]) and module_file(dotted) is not None


def _is_type_checking(test: ast.expr) -> bool:
    """`if TYPE_CHECKING:` 判定面（运行期不可达，不入闭包；U-5 禁 dormant bytes）。"""
    return (isinstance(test, ast.Name) and test.id == "TYPE_CHECKING") or (
        isinstance(test, ast.Attribute) and test.attr == "TYPE_CHECKING"
    )


def _walk_runtime(node: ast.AST) -> Iterator[ast.AST]:
    """运行期可达节点遍历：函数体内 import（惰性导入可达）入闭包。

    `if TYPE_CHECKING:` 块整体跳过——静态面依赖运行期不可达。
    """
    for child in ast.iter_child_nodes(node):
        if isinstance(child, ast.If) and _is_type_checking(child.test):
            continue
        yield child
        yield from _walk_runtime(child)


def _import_targets(tree: ast.Module, dotted: str) -> Iterator[tuple[str, bool]]:
    """AST 内运行期可达的 import 目标 →（模块名, 是否必须为模块）。

    import 语句与 from-import 的基模块必须解析到模块；`from X import
    name` 的 X.name 解析不到文件时只是 X 的属性（非子模块），不构成
    unresolved。
    """
    path = module_file(dotted)
    is_package = path is not None and path.name == "__init__.py"
    package_parts = dotted.split(".") if is_package else dotted.split(".")[:-1]
    for node in _walk_runtime(tree):
        if isinstance(node, ast.Import):
            yield from ((alias.name, True) for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            if node.level == 0:
                base = node.module or ""
            else:
                head = package_parts[: len(package_parts) - (node.level - 1)]
                base = ".".join([*head, *([node.module] if node.module else [])])
            if base:
                yield base, True
                yield from ((f"{base}.{alias.name}", False) for alias in node.names)


def import_closure(entries: tuple[str, ...]) -> Closure:
    """自入口模块出发的仓内 AST import 闭包（只展开、不判定）。"""
    queue: list[tuple[str, str | None]] = [(entry, None) for entry in entries]
    seen: set[str] = set()
    files: set[str] = set()
    unresolved: set[str] = set()
    external: set[str] = set()
    errors: set[str] = set()
    parents: dict[str, str] = {}
    while queue:
        dotted, importer = queue.pop()
        if dotted in seen:
            continue
        seen.add(dotted)
        path = module_file(dotted)
        if path is None:
            unresolved.add(dotted)
            continue
        rel = path.relative_to(_REPO).as_posix()
        files.add(rel)
        if importer is not None and rel not in parents:
            parents[rel] = importer
        parts = dotted.split(".")
        queue.extend(
            (".".join(parts[:size]), rel) for size in range(1, len(parts))
        )  # 运行期父包
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"))
        except (SyntaxError, UnicodeDecodeError, OSError) as exc:
            errors.add(f"{rel}: {exc}")
            continue
        for target, must_be_module in _import_targets(tree, dotted):
            if module_file(target) is not None:
                queue.append((target, rel))
            elif must_be_module and target.partition(".")[0] in _PACKAGE_DIRS:
                unresolved.add(target)
            elif must_be_module:
                external.add(target.partition(".")[0])
    return Closure(
        files=tuple(sorted(files)),
        unresolved=tuple(sorted(unresolved)),
        external=tuple(sorted(external)),
        errors=tuple(sorted(errors)),
        parents=parents,
    )


def wp1_registered_modules() -> tuple[str, ...]:
    """TOML core 块登记的新 L0/L1 模块点名（升序；含未创建的登记项）。"""
    entries = load_wp1_registry()["core"]
    names = [
        entry.path.removeprefix("core/")[:-3].replace("/", ".")
        for entry in entries
    ]
    return tuple(sorted(names))


def wp1_registered_server_modules() -> tuple[str, ...]:
    """TOML server 块登记的新主干 server 模块点名（升序；含未创建的登记项）。

    【C-14 2026-11-24】§7.2 闭包入口清单含 server 两件（openapi_catalog/
    openapi_schema），§6.2 的语义是方向禁令（core 模块禁 import server），
    不是 server 文件不得入闭包——server 登记件属新主干，允许入 server 区。
    """
    entries = load_wp1_registry()["server"]
    names = [
        entry.path.removeprefix("server/")[:-3].replace("/", ".")
        for entry in entries
    ]
    return tuple(sorted(names))


def _wp1_new_trunk_allowlist() -> frozenset[str]:
    """闭包正向允许清单（core 区）：已存在的登记新模块＋包根 __init__＋quantity.py。"""
    allowed = set(_PACKAGE_INIT_FILES) | set(_OLD_BOUNDARY_FILES)
    for dotted in wp1_registered_modules():
        path = module_file(dotted)
        if path is not None:
            allowed.add(path.relative_to(_REPO).as_posix())
    return frozenset(allowed)


#: 闭包执法允许清单（import 期求值；S1 判定面）
WP1_NEW_TRUNK_ALLOWLIST: frozenset[str] = _wp1_new_trunk_allowlist()

# server 区允许入闭包的包根 __init__（运行期父包；services 包根经 C-14 的
# TYPE_CHECKING 化后零运行期重 import）
_SERVER_PACKAGE_INIT_FILES = (
    "server/waterprint_server/__init__.py",
    "server/waterprint_server/services/__init__.py",
)


def _wp1_server_trunk_allowlist() -> frozenset[str]:
    """闭包正向允许清单（server 区）：core 区清单 ∪ server 登记模块 ∪ server 包根。"""
    allowed = set(WP1_NEW_TRUNK_ALLOWLIST) | set(_SERVER_PACKAGE_INIT_FILES)
    for dotted in wp1_registered_server_modules():
        path = module_file(dotted)
        if path is not None:
            allowed.add(path.relative_to(_REPO).as_posix())
    return frozenset(allowed)


#: server 区闭包执法允许清单（import 期求值；C-14 判定面）
WP1_SERVER_TRUNK_ALLOWLIST: frozenset[str] = _wp1_server_trunk_allowlist()


def _forbidden_reason(rel: str) -> str:
    """禁入文件归因（§6.2 清单匹配；无匹配=未登记仓内文件）。"""
    dotted = rel.removeprefix("core/")[:-3].replace("/", ".")
    if rel.startswith("server/") or rel.startswith(("agent/", "desktop/", "webapp/")):
        return "server/webapp/agent/desktop 模块不入新主干 source 闭包（§6.2）"
    for prefix, reason in FORBIDDEN_MODULE_PREFIXES:
        if dotted == prefix or dotted.startswith(prefix + ".") or (
            prefix == "waterprint_server" and rel.startswith("server/")
        ):
            return reason
    return "未登记新主干模块（不在 WP1 正向允许清单）"


def _import_chain(rel: str, parents: dict[str, str]) -> str:
    """禁入命中的 import 链（自入口回溯；环容错截断）。"""
    chain = [rel]
    current = rel
    seen = {rel}
    while current in parents:
        current = parents[current]
        if current in seen:
            break
        seen.add(current)
        chain.append(current)
    return " -> ".join(reversed(chain))


def _forbidden_findings(
    closure: Closure, allowlist: frozenset[str]
) -> tuple[tuple[str, ...], frozenset[str]]:
    """闭包文件 ∩ 允许清单补集 →（逐文件命中含 import 链与归因, 命中文件集）。"""
    hits: list[str] = []
    bad: set[str] = set()
    for rel in closure.files:
        if rel not in allowlist:
            bad.add(rel)
            hits.append(
                f"{rel}（{_forbidden_reason(rel)}；链：{_import_chain(rel, closure.parents)}）"
            )
    return tuple(hits), frozenset(bad)


def _rel_of(dotted: str) -> str | None:
    path = module_file(dotted)
    return None if path is None else path.relative_to(_REPO).as_posix()


def _base_hash_field_targets(tree: ast.Module) -> set[int]:
    """类体内 AnnAssign 字段声明（pydantic 契约字段）——C-07 豁免面。

    仅豁免 ClassDef 直接子语句的 AnnAssign 目标名（domain §10.1/§10.2
    契约字段 base_hash 声明本身）；比较/调用/赋值/函数定义/模块级用法
    照旧 fail（禁的语义=用 base_hash 做并发比较/第二通道）。
    """
    targets: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ClassDef):
            for stmt in node.body:
                if (
                    isinstance(stmt, ast.AnnAssign)
                    and isinstance(stmt.target, ast.Name)
                    and stmt.target.id == "base_hash"
                ):
                    targets.add(id(stmt.target))
    return targets


def _base_hash_in_compares(tree: ast.Module) -> set[int]:
    """Compare 节点内的 base_hash 引用（Name 或 Attribute 形态）。

    C-07 补强：原 ast.Name 检查抓不到 `x.base_hash == y.base_hash` 属性
    形态——禁入语义是并发比较第二通道（批准包 §10.3 C.6、domain §10
    "并发比较主依据是版本 token"），属性比较必须仍被拦截。
    """
    hits: set[int] = set()
    for node in ast.walk(tree):
        if not isinstance(node, ast.Compare):
            continue
        for sub in ast.walk(node):
            is_hit = (isinstance(sub, ast.Name) and sub.id == "base_hash") or (
                isinstance(sub, ast.Attribute) and sub.attr == "base_hash"
            )
            if is_hit:
                hits.add(id(sub))
    return hits


def _hygiene_findings_in(rel: str, tree: ast.Module) -> Iterator[str]:
    """单模块哈希卫生扫描（§6.2 黑面；AST 精确匹配，非 grep 单词）。"""
    field_targets = _base_hash_field_targets(tree)
    compare_hits = _base_hash_in_compares(tree)
    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute) and node.attr in {"latest", "current"}:
            if not (isinstance(node.value, ast.Name) and node.value.id == "self"):
                yield f"{rel}:{node.lineno} latest/current 来源选择器（§6.2 禁入）"
        elif isinstance(node, ast.Name) and node.id == "base_hash":
            if id(node) in compare_hits:
                yield f"{rel}:{node.lineno} base_hash 并发比较（C-07 §6.2 禁入）"
            elif id(node) not in field_targets:
                yield f"{rel}:{node.lineno} base_hash 兼容映射标识（§6.2 禁入）"
        elif isinstance(node, ast.Attribute) and node.attr == "base_hash":
            if id(node) in compare_hits:
                yield f"{rel}:{node.lineno} base_hash 并发比较（C-07 §6.2 禁入）"
        elif isinstance(node, ast.Call):
            func = node.func
            if (
                isinstance(func, ast.Attribute)
                and func.attr == "sha1"
                and isinstance(func.value, ast.Name)
                and func.value.id == "hashlib"
            ):
                yield f"{rel}:{node.lineno} hashlib.sha1 禁用（hashing §12.3.1）"
            if (
                isinstance(func, ast.Attribute)
                and func.attr == "dumps"
                and isinstance(func.value, ast.Name)
                and func.value.id == "json"
                and any(
                    keyword.arg == "sort_keys"
                    and isinstance(keyword.value, ast.Constant)
                    and keyword.value.value is True
                    for keyword in node.keywords
                )
            ):
                yield f"{rel}:{node.lineno} json.dumps(sort_keys=True)（§6.2 禁入旧序序列化）"
            if isinstance(func, ast.Name) and func.id == "round":
                yield f"{rel}:{node.lineno} round( 哈希预处理（§6.2 禁入）"
            if (
                isinstance(func, ast.Attribute)
                and func.attr == "sha256"
                and isinstance(func.value, ast.Name)
                and func.value.id == "hashlib"
            ):
                dotted = rel.removeprefix("core/")[:-3].replace("/", ".")
                if dotted != _SEMANTIC_DIGEST_MODULE:
                    yield f"{rel}:{node.lineno} hashlib.sha256 语义摘要只在 canonical_json（§12.3.2）"
        elif isinstance(node, ast.ClassDef) and node.name == "ErrorEnvelope":
            dotted = rel.removeprefix("core/")[:-3].replace("/", ".")
            if dotted != "waterprint.contracts.error_catalog":
                yield f"{rel}:{node.lineno} 第二 ErrorEnvelope 定义（§6.2 禁入）"


def hash_hygiene_checks() -> tuple[tuple[str, str, str, tuple[str, ...]], ...]:
    """新主干登记模块（core＋server 块）哈希卫生判定（含缺失登记项的自然跳过）。

    【C-14 2026-11-24】扫描面自 core 登记件扩至 server 登记件（§6.2 黑面
    的对象是"新主干中"，server 契约件属新主干）；返回逐项（名称, 状态,
    详情, 命中），只扫已存在的登记模块。
    """
    findings: list[str] = []
    scanned = 0
    for dotted in (*wp1_registered_modules(), *wp1_registered_server_modules()):
        rel = _rel_of(dotted)
        if rel is None:
            continue
        scanned += 1
        try:
            tree = ast.parse((_REPO / rel).read_text(encoding="utf-8"))
        except (SyntaxError, UnicodeDecodeError, OSError) as exc:
            findings.append(f"{rel}: 不可解析（{exc}）")
            continue
        findings.extend(_hygiene_findings_in(rel, tree))
    return (
        (
            "hash_hygiene",
            _FAIL if findings else _PASS,
            f"新主干登记模块哈希卫生（扫描 {scanned} 个已创建登记模块：core＋server）",
            tuple(sorted(findings)),
        ),
    )


def source_verdict_checks(
    closure: Closure, *, core_zone: Closure | None = None
) -> tuple[tuple[str, str, str, tuple[str, ...]], ...]:
    """source 判定汇总：禁入闭包执法＋哈希卫生（S1 面；S3/S4 项由入口登记 not_implemented）。

    【C-14 2026-11-24 双区执法】core_zone 给出时按两区判定：core 入口闭包
    须 ⊆ core 允许清单（server 文件在 core 区即命中 §6.2 方向禁令）；全量
    闭包须 ⊆ server 区允许清单（core ∪ server 登记件＋server 包根）。同一
    文件双区命中只报一次（core 区优先）。core_zone 缺省＝单区（S1 兼容面，
    等价于 core_zone=closure）。
    """
    verdicts: list[tuple[str, str, str, tuple[str, ...]]] = []
    if core_zone is None:
        forbidden, _ = _forbidden_findings(closure, WP1_NEW_TRUNK_ALLOWLIST)
        detail = "闭包文件 ⊆ 新主干正向允许清单（新模块+包根 __init__+quantity.py）"
    else:
        core_hits, core_bad = _forbidden_findings(core_zone, WP1_NEW_TRUNK_ALLOWLIST)
        extra_hits = tuple(
            f"{rel}（{_forbidden_reason(rel)}；链：{_import_chain(rel, closure.parents)}）"
            for rel in closure.files
            if rel not in WP1_SERVER_TRUNK_ALLOWLIST and rel not in core_bad
        )
        forbidden = core_hits + extra_hits
        detail = (
            "闭包文件 ⊆ 正向允许清单（core 区=core 登记件+core 包根+quantity.py；"
            "server 区另含 server 登记件+server 包根；core 区禁 server 文件——§6.2 方向禁令）"
        )
    verdicts.append((
        "forbidden_imports",
        _FAIL if forbidden else _PASS,
        detail,
        forbidden,
    ))
    verdicts.extend(hash_hygiene_checks())
    return tuple(verdicts)
