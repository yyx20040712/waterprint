"""closure source 子命令判定规则核：哈希卫生静态折叠表（绑定收录与折叠求值）。

输入:  出现点表（wp1_closure_hygiene._Occurrence 文档序传入；本件不做 AST
       遍历裁决，只维护 名→静态值 两表与折叠求值）
输出:  static_bindings＝（常量表, 别名单）；resolve_static＝键位/值位表达
       式的静态可解析值（推不出=None）——选择器/URL 谓词同源取数
"""

# ══════════════════════════════════════════════════════════════════
# 规格（WP1-b1 S5 收尾波创建，2026-12-05；自 wp1_closure_hygiene 按职责
#   拆出——行数预算只以拆分满足，先登记后建：出现点收集与各谓词裁决留
#   hygiene，静态折叠表机械落本件；依赖方向 hygiene → 本件 → common 单向
#   无环）。纯标准库（ast）。
#
# 【静态折叠表】（收尾波退回补全——绑定形态完备化＋陈旧清除；主控对抗探
#   针 ctl-* 六形态逃逸与其镜像缺陷「陈旧绑定误报」的修复登记）：文档序
#   近似（不做流敏感；分支/作用域遮蔽按文档序近似），同名重绑末次生效。
#   收录形态＝Assign/AnnAssign 单 Name 目标、Assign 元组解包（Tuple↔Tuple
#   等长、逐元素常量/简单别名）、AugAssign（Name 目标、Add：当前值与操作
#   数均可折叠→重绑为折叠值）、NamedExpr/walrus（Name 目标，取值表达式按
#   同表折叠）；值＝常量字面入常量表、Name/Attribute 直引入别名单。统一
#   清除规则：任何绑定形态把名字赋为不可静态折叠值（AugAssign 折不出的
#   Add、非 Add 运算、元组解包任一元素不可折叠→整句目标名置未知、多目标
#   /失配解包、for/with/except/推导式目标等动态绑定形态）即从两表移除该
#   名——陈旧绑定会对合法代码误报，绝不放行。动态值＝不可证明，不入表
#   也不触发「未证明命中」（该层仍只对键位文本提及 latest/current 的裸名
#   生效，归 hygiene 谓词）。新增绑定/折叠形态须在此登记并配正反例，不
#   追加宿主语句白名单。
#
# 【折叠求值】常量字面；简单别名链（Name→Name/Attribute，深度受限）；
#   无副作用字面拼接（BinOp/Add 两侧均可折叠为 str）；walrus 取值表达式
#   （NamedExpr 的实值＝其 value 的折叠值）。其余表达式推不出安全等价
#   ＝None，由调用方谓词决定是否留「未证明命中」。
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

import ast

__all__ = ["static_bindings", "resolve_static"]

_MAX_ALIAS_DEPTH = 3


def _bound_plain_names(target: ast.AST) -> tuple[str, ...]:
    """绑定目标的纯名集合（属性/下标目标不绑普通名；元组/列表/星号展开）。"""
    if isinstance(target, ast.Name):
        return (target.id,)
    if isinstance(target, ast.Starred):
        return _bound_plain_names(target.value)
    if isinstance(target, (ast.Tuple, ast.List)):
        names: list[str] = []
        for element in target.elts:
            names.extend(_bound_plain_names(element))
        return tuple(names)
    return ()


def static_bindings(
    occurrences: list,
) -> tuple[dict[str, object], dict[str, tuple[ast.AST, int]]]:
    """静态折叠表（文档序；同名重绑末次生效；形态与清除规则见规格头
    【静态折叠表】）：常量字面与简单别名两表。

    任何绑定形态把名字赋为不可静态折叠值即从两表清除该名（陈旧绑定会对
    合法代码误报）；分支/作用域遮蔽按文档序近似，不做流敏感。
    """
    constants: dict[str, object] = {}
    aliases: dict[str, tuple[ast.AST, int]] = {}

    def drop(*names: str) -> None:
        for name in names:
            constants.pop(name, None)
            aliases.pop(name, None)

    def bind(name: str, value: ast.AST) -> None:
        """单名绑定：常量字面→常量表、Name/Attribute 直引→别名单；否则清除。"""
        if not isinstance(value, (ast.Constant, ast.Name, ast.Attribute)):
            drop(name)
            return
        drop(name)
        if isinstance(value, ast.Constant):
            constants[name] = value.value
        else:
            aliases[name] = (value, getattr(value, "lineno", 0))

    for item in occurrences:
        node = item.node
        if isinstance(node, (ast.Assign, ast.AnnAssign)):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            if node.value is None:
                continue  # 纯注记声明（无值）＝不绑定也不清除
            if len(targets) == 1 and isinstance(targets[0], ast.Name):
                bind(targets[0].id, node.value)
            elif len(targets) == 1 and isinstance(targets[0], (ast.Tuple, ast.List)) \
                    and isinstance(node.value, (ast.Tuple, ast.List)) \
                    and len(targets[0].elts) == len(node.value.elts) \
                    and all(isinstance(element, ast.Name) for element in targets[0].elts):
                if all(isinstance(element, (ast.Constant, ast.Name, ast.Attribute))
                       for element in node.value.elts):
                    for name, element in zip(
                            (target.id for target in targets[0].elts),
                            node.value.elts, strict=True):
                        bind(name, element)
                else:
                    drop(*(target.id for target in targets[0].elts))  # 整句置未知
            else:
                drop(*(nid for target in targets for nid in _bound_plain_names(target)))
        elif isinstance(node, ast.AugAssign) and isinstance(node.target, ast.Name):
            current = resolve_static(node.target, (constants, aliases))
            operand = resolve_static(node.value, (constants, aliases))
            if isinstance(node.op, ast.Add) and isinstance(current, str) \
                    and isinstance(operand, str):
                drop(node.target.id)
                constants[node.target.id] = current + operand
            else:
                drop(node.target.id)  # 折不出（含非 Add）＝置为未知
        elif isinstance(node, ast.NamedExpr):
            bind(node.target.id, node.value)
        elif isinstance(node, (ast.For, ast.AsyncFor)):
            drop(*_bound_plain_names(node.target))
        elif isinstance(node, (ast.With, ast.AsyncWith)):
            for entry in node.items:
                if entry.optional_vars is not None:
                    drop(*_bound_plain_names(entry.optional_vars))
        elif isinstance(node, ast.ExceptHandler) and node.name:
            drop(node.name)
        elif isinstance(node, ast.comprehension):
            drop(*_bound_plain_names(node.target))
    return constants, aliases


def resolve_static(
    key: ast.AST | None, bindings: tuple[dict, dict], depth: int = 0
) -> object:
    """静态可解析的键值（常量/简单别名/无副作用字面拼接折叠）；推不出=None。"""
    if key is None or depth > _MAX_ALIAS_DEPTH:
        return None
    constants, aliases = bindings
    if isinstance(key, ast.Constant):
        return key.value
    if isinstance(key, ast.Name):
        if key.id in constants:
            return constants[key.id]
        if key.id in aliases:
            target, _lineno = aliases[key.id]
            return resolve_static(target, bindings, depth + 1)
    if isinstance(key, ast.NamedExpr):  # walrus：取值表达式即该位置实值
        return resolve_static(key.value, bindings, depth + 1)
    if isinstance(key, ast.BinOp) and isinstance(key.op, ast.Add):
        left = resolve_static(key.left, bindings, depth + 1)
        right = resolve_static(key.right, bindings, depth + 1)
        if isinstance(left, str) and isinstance(right, str):
            return left + right
    return None
