"""closure source 子命令判定规则：新主干哈希卫生 AST 扫描（§6.2 黑面；S5ab 整改扩面）。

输入:  登记新主干模块点名（core＋server 块）＋仓根（由 wp1_closure_sources 传入）
输出:  判定数据（hash_hygiene：名称/状态/详情/命中含 文件:行号；Check 包装与
       报告归 wp1_closure_sources.source_verdict_checks → check_municipal_closure）
"""

# ══════════════════════════════════════════════════════════════════
# 规格（WP1-b1 S5ab 整改 2026-12-04，M4；implementation-plan §6.2；C-07；
#   S5ab 独立审核 6 blocker＋5 major）：自 wp1_closure_sources 按职责拆出
#   （行数预算只以拆分满足，先登记后建）。扫描对象＝新主干登记模块
#   （core＋server 块已创建件）；AST 精确匹配非 grep 单词。逐条黑面：
#   1 hashlib.sha1（hashing §12.3.1）。
#   2 json.dumps(sort_keys=True)（旧序序列化）。
#   3 round( 哈希预处理。
#   4 latest/current 来源选择器——【整改扩面】Attribute 形态任何接收者
#     （含 self）读 latest 即命中；`self.current` 纯属性读保留豁免（既有
#     正例）；下标形态 `sources["latest"]` 命中（审核探针 ast-selector-index）。
#   5 base_hash 兼容映射标识＋并发比较（C-07 豁免＝类体内 AnnAssign 字段
#     声明；Compare 内 Name/Attribute 形态命中）。
#   6 hashlib.sha256 语义摘要只在 canonical_json（§12.3.2）。
#   7 第二 ErrorEnvelope——【整改扩面】官方模块 error_catalog.py 内重定义
#     （第二定义）同样命中（审核探针 ast-duplicate-error-envelope）；其余
#     模块任一定义即命中。
#   8 旧 URL 兼容映射——【整改新增】赋值/注记赋值的 Dict 字面量，键为含
#     "/api/" 的字符串常量且对应值以 "/api/v2/" 开头（审核探针 ast-url-map；
#     禁的语义=旧 URL→新端点的兼容改写表）。
#
# 【依赖】依赖方向单一：本模块 → wp1_closure_common（PASS/FAIL）；扫描
#   目标由调用方传入（wp1_closure_sources），全仓无循环 import、无函数内
#   import。公开面恰 1 名 hash_hygiene_checks（TOML 登记；check_structure
#   双向校验——wp1_closure_sources 解析登记路径后以同名薄包装转出）。
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

import ast
import sys
from collections.abc import Iterable, Iterator
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from wp1_closure_common import FAIL, PASS  # noqa: E402

__all__ = ["hash_hygiene_checks"]

_SEMANTIC_DIGEST_MODULE = "waterprint.contracts.canonical_json"
_ERROR_CATALOG_MODULE = "waterprint.contracts.error_catalog"
_SELECTOR_NAMES = frozenset({"latest", "current"})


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


def _url_compat_map_hits(node: ast.Assign | ast.AnnAssign) -> Iterator[str]:
    """旧 URL 兼容映射（整改新增）：Dict 字面量键含 /api/ 且对应值入 /api/v2/。"""
    value = node.value
    if not isinstance(value, ast.Dict):
        return
    for key, mapped in zip(value.keys, value.values, strict=False):
        if not (isinstance(key, ast.Constant) and isinstance(key.value, str)):
            continue
        if not (isinstance(mapped, ast.Constant) and isinstance(mapped.value, str)):
            continue
        if "/api/" in key.value and mapped.value.startswith("/api/v2/"):
            yield (
                f"旧 URL 兼容映射（{key.value!r}→{mapped.value!r}，§6.2 禁入）"
            )


def _error_envelope_hits(rel: str, tree: ast.Module) -> Iterator[str]:
    """第二 ErrorEnvelope（整改扩面）：官方模块内重定义同样命中。"""
    dotted = rel.removeprefix("core/")[:-3].replace("/", ".")
    definitions = [
        node for node in ast.walk(tree)
        if isinstance(node, ast.ClassDef) and node.name == "ErrorEnvelope"
    ]
    if not definitions:
        return
    if dotted == _ERROR_CATALOG_MODULE:
        if len(definitions) > 1:
            yield (
                f"{rel}:{definitions[1].lineno} ErrorEnvelope 重定义"
                "（官方模块内第二定义，§6.2 禁入）"
            )
        return
    yield f"{rel}:{definitions[0].lineno} 第二 ErrorEnvelope 定义（§6.2 禁入）"


def _hygiene_findings_in(rel: str, tree: ast.Module) -> Iterator[str]:
    """单模块哈希卫生扫描（§6.2 黑面；AST 精确匹配，非 grep 单词）。"""
    field_targets = _base_hash_field_targets(tree)
    compare_hits = _base_hash_in_compares(tree)
    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute) and node.attr in _SELECTOR_NAMES:
            # 整改扩面：latest 任何接收者（含 self）即命中；current 仅 self 纯属性读豁免
            if node.attr == "latest" or not (
                isinstance(node.value, ast.Name) and node.value.id == "self"
            ):
                yield f"{rel}:{node.lineno} latest/current 来源选择器（§6.2 禁入）"
        elif isinstance(node, ast.Subscript):
            # 整改新增：下标形态来源选择器 sources["latest"]
            if isinstance(node.slice, ast.Constant) and node.slice.value in _SELECTOR_NAMES:
                yield (
                    f"{rel}:{node.lineno} latest/current 下标来源选择器"
                    f"（{node.slice.value!r}，§6.2 禁入）"
                )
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
        elif isinstance(node, ast.Assign | ast.AnnAssign):
            yield from _url_compat_map_hits(node)
    yield from _error_envelope_hits(rel, tree)


def hash_hygiene_checks(
    rels: Iterable[str], repo: Path
) -> tuple[tuple[str, str, str, tuple[str, ...]], ...]:
    """新主干登记模块哈希卫生判定（含缺失登记项的自然跳过）。

    扫描面＝调用方传入的登记模块仓库相对路径（core＋server 块已创建件，
    C-14 口径：§6.2 黑面的对象是"新主干中"；解析归 wp1_closure_sources）；
    返回逐项（名称, 状态, 详情, 命中）。
    """
    findings: list[str] = []
    scanned = 0
    for rel in rels:
        scanned += 1
        try:
            tree = ast.parse((repo / rel).read_text(encoding="utf-8"))
        except (SyntaxError, UnicodeDecodeError, OSError) as exc:
            findings.append(f"{rel}: 不可解析（{exc}）")
            continue
        findings.extend(_hygiene_findings_in(rel, tree))
    return (
        (
            "hash_hygiene",
            FAIL if findings else PASS,
            f"新主干登记模块哈希卫生（扫描 {scanned} 个已创建登记模块：core＋server）",
            tuple(sorted(findings)),
        ),
    )
