"""closure source 子命令判定规则：新主干哈希卫生 AST 扫描（§6.2 黑面；M4 出现点裁决）。

输入:  登记新主干模块点名（core＋server 块）＋仓根（由 wp1_closure_sources 传入）
输出:  判定数据（hash_hygiene：名称/状态/详情/命中含 文件:行号；Check 包装与
       报告归 wp1_closure_sources.source_verdict_checks → check_municipal_closure）
"""

# ══════════════════════════════════════════════════════════════════
# 规格（WP1-b1 S5 整改第二波批 4，2026-12-04；S5 收尾波 2026-12-05；M4
#   「先收集出现点，再按表达式角色裁决」；implementation-plan §6.2；C-07；
#   S5ab 整改基础）：单一出现点/关系裁决——全子树遍历建立 节点→父、字段
#   角色、序号、行号（无论是否在 return、实参、推导式、装饰器、默认值、
#   嵌套都访问，不因命中父节点而跳过子节点），收齐后各谓词独立执行（不用
#   互斥 elif 把另一义务吃掉）。给坏表达式包任意纯宿主，内部角色不变，结
#   果必须不变。
#
# 【谓词面】逐条：
#   1 选择器（latest/current）：Attribute 形态任何接收者读 latest 即命中；
#     `self.current` 纯属性数据读取豁免——但作调用目标（self.current()）、
#     选择器链中段（self.current.x）、经静态可追溯别名成为调用目标或链中
#     段（callback=self.current; callback()）即拒——别名流并入调用目标/链
#     中段集合后同判，豁免不放行别名调用形态。【第四波 F1 调用者统一解
#     析】调用者解析返回「选中属性身份／已知取键操作与键位／其他或未知」
#     （_call_fact，_alias_flow 与取键位归一共用）：NamedExpr 作 callee 沿
#     其 value 取实际调用目标；本地简单别名按有限链解析函数与模块接收者
#     再判其登记的操作（getattr 函数别名、operator 模块别名同直接调用裁
#     决）；`self.current` 的调用/链中段关联到原属性出现点；单纯访问、无
#     关函数/模块不因拼写被新判敏感；沿用既有键位与深度限制，不做
#     import/执行取真实对象。【第五波 F1/F2（design §2.1/§2.2）】身份改读
#     折叠核物化 Ref 投影（终端名/属性原点/接收者根＋步数，不拿存表 AST
#     再解名）；getattr 形状门＝一位置＋（二位置或 name= 在场）；链中段归
#     一不限 value 为 Name。lookup 语义统一为取键关系：
#     下标 slice、.get/setdefault/__getitem__ 的 key 位（位置或关键字）、
#     getattr 第 1 位、operator.getitem 第 1 位归一成同一事实；不依赖接收
#     者恰名为 sources。静态折叠表（见下【静态折叠表】；文档序、同名重赋
#     值取末次静态值），无副作用字面拼接折叠归同一 occurrence；推不出安
#     全等价的疑似选择位（键位裸名 latest/current 不可折叠）留有定位的未
#     证明命中。
#   2 旧 URL 映射：统一抽取有向键值边——Dict 字面量对齐各对、普通/注记
#     赋值的下标写值（【第四波 F3 链式写边】Assign 遍历全部 targets、
#     AnnAssign 当单元素序列：每个直接 Subscript 目标各自与同一 RHS 成
#     对，Name/属性目标不屏蔽下一目标，不作全文件 URL 笛卡尔积——写边消
#     费与「哪些目标绑名」分属本谓词与折叠核）、（静态可证的）推导式键值、
#     dict(...)／.update(...) 的静态键值对序列（Dict 字面实参已由 Dict 出
#     现点覆盖不重复报）汇成有向 (key,value) 边，键含 "/api/" 且对应值以
#     "/api/v2/" 开头即拒，无论父语句；键值两侧先经静态折叠（常量/简单别
#     名/字面拼接，同上表）再判定；动态展开不可覆盖已知坏边；孤立路由/
#     文档串/仅一个 URL 不是兼容表（不做笛卡尔积）。
#   3 既有黑面：hashlib.sha1、json.dumps(sort_keys=True)、round、
#     canonical_json 之外 hashlib.sha256、第二 ErrorEnvelope（官方模块内
#     重定义）原判据不弱化。C-07：类体直接 AnnAssign 的 base_hash 字段目
#     标豁免；Compare 内 Name/Attribute 形态命中（并发比较第二通道）；非
#     比较的属性诊断读取不误报。
#
# 【静态折叠表】（收尾波退回补全——绑定形态完备化＋陈旧清除；主控对抗
#   探针 ctl-* 六形态逃逸与其镜像缺陷「陈旧绑定误报」的修复登记）：机械
#   与收录/清除形态全录按职责拆至 wp1_closure_static_fold（其规格头
#   WP1-FOLD-1 同批登记——Assign/AnnAssign 单 Name、元组解包等长逐元素、
#   AugAssign Add 折叠、walrus 收录；任何绑定形态赋不可静态折叠值即从两
#   表清除该名；文档序近似不做流敏感），本件谓词经 static_bindings/
#   resolve_static 同源取数；【第四波 F2 绑定/消费同一折叠核】实现与
#   WP1-FOLD-1（S2「同批求所有 RHS 分类再更新」「同类绑定不因普通／注记
#   ／解包宿主而丢掉可证字符串」）对齐——右侧统一分类＝常量值／简单别名
#   引用／未知，可折叠复合字符串由 resolve_static 同一规则给值，单名
#   bind 与解包形状门不再按节点类型拒掉，链式一次/解包逐元素一次用更新
#   前的表分类再原子清旧/设置；URL 两侧与 lookup 键复用该核；动态值＝不
#   可证明，不入表也不触发「未证明命中」（该层仍只对键位文本提及
#   latest/current 的裸名生效）。
#   【第六波 2026-12-05，design §2.1】下标 slice 与 lookup 键位两种键位读
#   折叠核的带证明值视图：已证且值为登记选择器才给值命中；仅未知且键表达式
#   有既有提示词才给未证明命中——已证 None 与普通常量不再因值视图恰为 None
#   被报未证明。
#
# 【能力边界】静态可识别的 Python 语法/局部证据；不承诺求解任意跨模块动
#   态调度、运行时生成字符串或执行待审代码；新增选择/重写机制须登记关系
#   及正反例，不追加宿主语句白名单。
#
# 【依赖】依赖方向单一：本模块 → wp1_closure_call_flow（调用关系，第四波
#   拆件）＋ wp1_closure_static_fold（静态折叠表，收尾波拆件）→
#   wp1_closure_common（PASS/FAIL）；扫描目标由调用方传入
#   （wp1_closure_sources），全仓无循环 import、无函数内 import。公开面
#   恰 1 名 hash_hygiene_checks（TOML 登记；check_structure 双向校验——
#   wp1_closure_sources 解析登记路径后以同名薄包装转出）。
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

import ast
import sys
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from wp1_closure_call_flow import (  # noqa: E402
    LOOKUP_FACT,
    SELECTOR_FACT,
    SELECTOR_NAMES,
    call_fact,
    selector_origin,
)
from wp1_closure_common import FAIL, PASS  # noqa: E402
from wp1_closure_static_fold import (  # noqa: E402
    resolve_static,
    resolve_static_proof,
    static_bindings,
)

__all__ = ["hash_hygiene_checks"]

_SEMANTIC_DIGEST_MODULE = "waterprint.contracts.canonical_json"
_ERROR_CATALOG_MODULE = "waterprint.contracts.error_catalog"


@dataclass(frozen=True)
class _Occurrence:
    """单节点出现点（父、字段角色、同字段序号、行号——全子树不漏）。"""

    node: ast.AST
    parent: ast.AST | None
    field: str
    index: int
    lineno: int


def _occurrences(tree: ast.Module) -> list[_Occurrence]:
    """全子树遍历：每个节点都以（父、字段、序号）登记——不因命中父而跳子。"""
    table: list[_Occurrence] = []

    def visit(node: ast.AST, parent: ast.AST | None, field: str, index: int) -> None:
        table.append(_Occurrence(node, parent, field, index, getattr(node, "lineno", 0)))
        for name, value in ast.iter_fields(node):
            if isinstance(value, ast.AST):
                visit(value, node, name, 0)
            elif isinstance(value, list):
                for position, item in enumerate(value):
                    if isinstance(item, ast.AST):
                        visit(item, node, name, position)

    visit(tree, None, "", 0)
    return table


def _origin_id(target: ast.AST | object) -> int:
    """原属性出现点 id（物化 Ref 取 origin_id；直接语法节点取本节点 id）。"""
    origin_id = getattr(target, "origin_id", 0)
    return origin_id if origin_id else id(target)


def _alias_flow(
    call_targets: set[int], chain_mids: set[int],
    occurrences: list[_Occurrence], table: dict,
) -> None:
    """别名流并入裁决面（经 call_fact／selector_origin 统一解析）：选中属性
    身份——无论直接、经 NamedExpr callee 沿 value、或经物化别名身份——到达
    调用目标/链中段位置时视同该属性原出现点处于该角色（并入原节点 id，不
    按同名/同行豁免或封禁全文件）；纯读豁免不放行别名调用形态。"""
    for item in occurrences:
        node = item.node
        if isinstance(node, ast.Call):
            fact, _method, target = call_fact(node, table)
            if fact == SELECTOR_FACT and target is not None:
                call_targets.add(_origin_id(target))
        elif isinstance(node, ast.Attribute):
            # 对每个 Attribute 的 value 表达式用同一引用归一取原选择器节点
            # （不限 value 为 Name），将其原点 id 入 chain_mids。
            origin = selector_origin(node.value, table)
            if origin is not None:
                chain_mids.add(_origin_id(origin))


def _selector_hits(
    rel: str, tree: ast.Module, occurrences: list[_Occurrence],
    table: dict,
) -> Iterator[str]:
    """选择器谓词：属性读/调用目标/选择器链/取键位（下标与方法归一）。"""
    call_targets = {
        id(item.node) for item in occurrences
        if isinstance(item.parent, ast.Call) and item.field == "func"
    }
    chain_mids = {
        id(item.node) for item in occurrences
        if isinstance(item.parent, ast.Attribute) and item.field == "value"
    }
    _alias_flow(call_targets, chain_mids, occurrences, table)
    for item in occurrences:
        node = item.node
        if isinstance(node, ast.Attribute) and node.attr in SELECTOR_NAMES:
            pure_self_read = (
                node.attr == "current"
                and isinstance(node.value, ast.Name) and node.value.id == "self"
                and id(node) not in call_targets
                and id(node) not in chain_mids
            )
            if not pure_self_read:
                role = "；作调用目标" if id(node) in call_targets else ""
                yield f"{rel}:{node.lineno} latest/current 来源选择器（§6.2 禁入{role}）"
        elif isinstance(node, ast.Subscript):
            proven, resolved = resolve_static_proof(node.slice, table)
            if proven and resolved in SELECTOR_NAMES:
                yield (
                    f"{rel}:{node.lineno} latest/current 下标来源选择器"
                    f"（{resolved!r}，§6.2 禁入）"
                )
            elif not proven and _mentions_selector_word(node.slice):
                yield (
                    f"{rel}:{node.lineno} latest/current 下标来源选择器"
                    f"（键位 {ast.unparse(node.slice)[:40]!r} 推不出安全等价——未证明命中）"
                )
        elif isinstance(node, ast.Call):
            yield from _lookup_key_hits(rel, node, table)


def _lookup_key_hits(
    rel: str, node: ast.Call, table: dict,
) -> Iterator[str]:
    """取键位归一（经 call_fact 统一解析）：.get/setdefault/__getitem__ 的
    key、getattr 第 1 参、operator.getitem 第 1 参——原名与本地简单别名同判；
    身份视图选真实键实参，值视图读该实参。"""
    fact, method, key_arg = call_fact(node, table)
    if fact != LOOKUP_FACT or key_arg is None:
        return
    proven, resolved = resolve_static_proof(key_arg, table)
    if proven and resolved in SELECTOR_NAMES:
        yield (
            f"{rel}:{node.lineno} latest/current 取键来源选择器"
            f"（{method} 键位 {resolved!r}，§6.2 禁入）"
        )
    elif not proven and _mentions_selector_word(key_arg):
        yield (
            f"{rel}:{node.lineno} latest/current 取键来源选择器"
            f"（{method} 键位 {ast.unparse(key_arg)[:40]!r} 推不出安全等价——未证明命中）"
        )


def _mentions_selector_word(expression: ast.AST) -> bool:
    """疑似选择位：键位表达式以裸名 latest/current 出现（已证者——含已证
    None 与普通常量——已先行归一，只有未知才进未证明命中）。"""
    return any(
        (isinstance(sub, ast.Name) and sub.id in SELECTOR_NAMES)
        or (isinstance(sub, ast.Attribute) and sub.attr in SELECTOR_NAMES)
        for sub in ast.walk(expression)
    )


def _url_map_hits(
    rel: str, occurrences: list[_Occurrence], table: dict,
) -> Iterator[str]:
    """旧 URL 映射谓词：统一抽取有向键值边（Dict 对/普通与注记赋值下标写/
    推导式键值/dict 与 update 的静态对序列），无论父语句。"""
    for item in occurrences:
        node = item.node
        prefix = f"{rel}:{item.lineno} "
        if isinstance(node, ast.Dict):
            for key, mapped in zip(node.keys, node.values, strict=False):
                yield from _url_edge(prefix, key, mapped, table)
        elif isinstance(node, (ast.Assign, ast.AnnAssign)):
            # F3：遍历全部 targets（AnnAssign 当单元素序列）——每一个直接
            # Subscript 目标各自与同一 RHS 成对；Name/属性目标不屏蔽下一目
            # 标；不作全文件 URL 笛卡尔积（写边消费与「哪些目标绑名」分属
            # 本谓词与折叠核，互不混淆）。
            targets = node.targets if isinstance(node, ast.Assign) else (node.target,)
            for target in targets:
                if isinstance(target, ast.Subscript) and node.value is not None:
                    yield from _url_edge(prefix, target.slice, node.value, table)
        elif isinstance(node, ast.DictComp):
            yield from _url_edge(prefix, node.key, node.value, table)
        elif isinstance(node, ast.Call):
            yield from _url_pair_edges(prefix, node, table)


def _url_pair_edges(prefix: str, node: ast.Call, table: dict) -> Iterator[str]:
    """dict(...)／.update(...) 的静态键值对序列边（Dict 字面实参已由 Dict 出
    现点覆盖，不重复报）。"""
    func = node.func
    if not ((isinstance(func, ast.Name) and func.id == "dict")
            or (isinstance(func, ast.Attribute) and func.attr == "update")):
        return
    for arg in node.args:
        if not isinstance(arg, (ast.List, ast.Tuple)):
            continue
        for element in arg.elts:
            if isinstance(element, (ast.List, ast.Tuple)) and len(element.elts) == 2:
                yield from _url_edge(prefix, element.elts[0], element.elts[1], table)


def _url_edge(
    prefix: str, key: ast.AST | None, mapped: ast.AST, table: dict,
) -> Iterator[str]:
    """单条有向键值边按既有谓词判定（两侧读同一值视图后：键含 /api/ 且值
    以 /api/v2/ 开头）。"""
    resolved_key = resolve_static(key, table)
    resolved_value = resolve_static(mapped, table)
    if not (isinstance(resolved_key, str) and isinstance(resolved_value, str)):
        return
    if "/api/" in resolved_key and resolved_value.startswith("/api/v2/"):
        yield f"{prefix}旧 URL 兼容映射（{resolved_key!r}→{resolved_value!r}，§6.2 禁入）"


def _base_hash_field_targets(tree: ast.Module) -> set[int]:
    """类体内 AnnAssign 字段声明（pydantic 契约字段）——C-07 豁免面。"""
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


def _legacy_hits(rel: str, occurrences: list[_Occurrence], tree: ast.Module) -> Iterator[str]:
    """既有黑面（原判据不弱化）：sha1/sort_keys/round/sha256/base_hash。"""
    compare_hits = {
        id(sub) for item in occurrences if isinstance(item.node, ast.Compare)
        for sub in ast.walk(item.node)
        if (isinstance(sub, ast.Name) and sub.id == "base_hash")
        or (isinstance(sub, ast.Attribute) and sub.attr == "base_hash")
    }
    field_targets = _base_hash_field_targets(tree)
    for item in occurrences:
        node = item.node
        if isinstance(node, ast.Name) and node.id == "base_hash":
            if id(node) in compare_hits:
                yield f"{rel}:{node.lineno} base_hash 并发比较（C-07 §6.2 禁入）"
            elif id(node) not in field_targets:
                yield f"{rel}:{node.lineno} base_hash 兼容映射标识（§6.2 禁入）"
        elif isinstance(node, ast.Attribute) and node.attr == "base_hash":
            if id(node) in compare_hits:
                yield f"{rel}:{node.lineno} base_hash 并发比较（C-07 §6.2 禁入）"
        elif isinstance(node, ast.Call):
            yield from _legacy_call_hits(rel, node)


def _legacy_call_hits(rel: str, node: ast.Call) -> Iterator[str]:
    """调用面黑面：sha1/sort_keys/round/sha256（canonical_json 之外）。"""
    func = node.func
    if isinstance(func, ast.Attribute) and func.attr == "sha1" \
            and isinstance(func.value, ast.Name) and func.value.id == "hashlib":
        yield f"{rel}:{node.lineno} hashlib.sha1 禁用（hashing §12.3.1）"
    if isinstance(func, ast.Attribute) and func.attr == "dumps" \
            and isinstance(func.value, ast.Name) and func.value.id == "json" \
            and any(
                keyword.arg == "sort_keys"
                and isinstance(keyword.value, ast.Constant)
                and keyword.value.value is True
                for keyword in node.keywords
            ):
        yield f"{rel}:{node.lineno} json.dumps(sort_keys=True)（§6.2 禁入旧序序列化）"
    if isinstance(func, ast.Name) and func.id == "round":
        yield f"{rel}:{node.lineno} round( 哈希预处理（§6.2 禁入）"
    if isinstance(func, ast.Attribute) and func.attr == "sha256" \
            and isinstance(func.value, ast.Name) and func.value.id == "hashlib":
        dotted = rel.removeprefix("core/")[:-3].replace("/", ".")
        if dotted != _SEMANTIC_DIGEST_MODULE:
            yield f"{rel}:{node.lineno} hashlib.sha256 语义摘要只在 canonical_json（§12.3.2）"


def _error_envelope_hits(rel: str, tree: ast.Module) -> Iterator[str]:
    """第二 ErrorEnvelope（官方模块内重定义同样命中）。"""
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
    """单模块哈希卫生扫描（先收集出现点与物化终态表，再按表达式角色独立裁决）。"""
    occurrences = _occurrences(tree)
    table = static_bindings(occurrences)
    yield from _selector_hits(rel, tree, occurrences, table)
    yield from _url_map_hits(rel, occurrences, table)
    yield from _legacy_hits(rel, occurrences, tree)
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
