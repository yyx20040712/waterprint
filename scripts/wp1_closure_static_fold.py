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
# 【静态折叠表】（收尾波退回补全——绑定形态完备化＋陈旧清除；主控对抗
#   探针 ctl-* 六形态逃逸与其镜像缺陷「陈旧绑定误报」的修复登记；v3 终局
#   扩展＝链式赋值与星号解包）：文档序近似（不做流敏感；分支/作用域遮蔽
#   按文档序近似），同名重绑末次生效。收录形态＝Assign/AnnAssign 单 Name
#   目标；链式 Assign（任意多纯 Name 目标同值绑定——同一常量链到多个纯
#   名文档序静态安全；混合纯名与属性/下标目标时纯名照绑，非纯名目标不绑
#   名不影响纯名）；Assign 元组/列表解包（Tuple/List 字面值、至多一个
#   Starred 目标元素：无星号须目标与值等长，有星号须长度≥目标数−1——星
#   号前段同位直映、后段右对齐 m−n+j，均由目标数与序列长度静态确定；星
#   号名取余段列表＝置未知；长度不足/多星号/任一值元素不可折叠→整句全
#   部纯名置未知）；AugAssign（Name 目标、Add：
#   当前值与操作数均可折叠→重绑为折叠值）；NamedExpr/walrus（Name 目标，
#   取值表达式按同表折叠）；值＝常量字面入常量表、Name/Attribute 直引入
#   别名单。统一清除规则：任何绑定形态把名字赋为不可静态折叠值（AugAss
#   ign 折不出的 Add、非 Add 运算、解包任一值元素不可折叠/失配/多星号→
#   整句全部纯名置未知、链式赋值不可折叠值、for/with/except/推导式目标
#   等动态绑定形态）即从两表移除该名——陈旧绑定会对合法代码误报，绝不
#   放行。
#
# 【有原则的排除面】（已登记能力边界——清单外形态不承诺折叠，复验探出清
#   单内形态逃逸属实现缺陷、清单外属已登记边界）：函数参数（含常量默认
#   值——调用点可覆盖，非文档序安全）不入表；闭包/循环体内的流敏感重绑
#   不追踪（按文档序近似），动态值不入表也不触发「未证明命中」（该层仍
#   只对键位文本提及 latest/current 的裸名生效，归 hygiene 谓词）；
#   global/nonlocal 声明非绑定、不入表；类体属性赋值（直接位于类体 body
#   的赋值/注记赋值/自增赋值——类作用域，非模块名绑定）不绑不清、不入
#   表。新增绑定/折叠形态须在此登记并配正反例，不追加宿主语句白名单。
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
        if isinstance(item.parent, ast.ClassDef) and item.field == "body":
            continue  # 类体属性赋值＝类作用域，非模块名绑定（有原则排除面：不绑不清）
        if isinstance(node, (ast.Assign, ast.AnnAssign)):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            if node.value is None:
                continue  # 纯注记声明（无值）＝不绑定也不清除
            if len(targets) == 1 and isinstance(targets[0], ast.Name):
                bind(targets[0].id, node.value)
            elif len(targets) == 1 and isinstance(targets[0], (ast.Tuple, ast.List)):
                target_elements = targets[0].elts
                starred_positions = [index for index, element in enumerate(target_elements)
                                     if isinstance(element, ast.Starred)]
                value_elements = node.value.elts if isinstance(node.value, (ast.Tuple, ast.List)) else None
                shape_ok = value_elements is not None \
                    and len(starred_positions) <= 1 \
                    and all(isinstance(element, (ast.Name, ast.Starred))
                            for element in target_elements) \
                    and (len(value_elements) == len(target_elements) if not starred_positions
                         else len(value_elements) >= len(target_elements) - 1) \
                    and all(isinstance(element, (ast.Constant, ast.Name, ast.Attribute))
                            for element in value_elements)
                if shape_ok:
                    # 星号前/后缀位置的值由目标数与序列长度静态确定（前段同位直
                    # 映、后段右对齐 m−n+j）；星号名取余段列表＝置未知
                    offset = len(value_elements) - len(target_elements)
                    for index, target_element in enumerate(target_elements):
                        if isinstance(target_element, ast.Starred):
                            drop(*_bound_plain_names(target_element))
                        else:
                            value_index = index if not starred_positions \
                                or index < starred_positions[0] else index + offset
                            bind(target_element.id, value_elements[value_index])
                else:
                    drop(*_bound_plain_names(targets[0]))  # 长度不足/多星号/值不可折叠＝整句置未知
            elif len(targets) > 1:
                # 链式赋值：全部纯名同值绑定（bind 内含不可折叠→清除）；属性/下标
                # 目标不绑名、不影响纯名绑定
                for target in targets:
                    if isinstance(target, ast.Name):
                        bind(target.id, node.value)
                    else:
                        drop(*_bound_plain_names(target))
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
