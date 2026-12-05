"""closure source 子命令判定规则核：调用关系统一解析（F1 调用者事实）。

输入:  ast.Call 的 callee 表达式＋静态别名表（名→AST 目标/行号；由
       wp1_closure_static_fold 建立后传入——本件不遍历模块、不建表、不
       import/执行待审代码）
输出:  call_fact＝调用者事实（选中属性身份／已知取键操作与键位／其他或未
       知）＋alias_attribute/terminal_name/module_receiver 链归一助手——
       选择器谓词的别名流并入与取键位归一共用同一解析
"""

# ══════════════════════════════════════════════════════════════════
# 规格（WP1-b1 S5 第四波创建，2026-12-05；design §4.1 F1；自
#   wp1_closure_hygiene 按职责拆出——行数预算只以拆分满足，先登记后建：
#   调用者统一解析与别名/模块接收者链归一落本件，出现点收集与各谓词裁决
#   留 hygiene；依赖方向 hygiene → 本件 →（无）——纯 ast 叶件；选择器名
#   集/取键方法集/别名深度上限随迁单源）。
#
# 【F1 调用者事实】selector＝选中属性身份（latest/current）位于调用目标：
#   直接 Attribute、NamedExpr callee（沿其 value 取实际调用目标）、本地简
#   单别名有限链三者归一，返回该属性原出现点（调用/链中段关联到原属性出
#   现点）。lookup＝已知取键操作与键位：.get/.setdefault/__getitem__ 的
#   key 位（位置或关键字）、getattr 第 1 参、operator.getitem 第 1 参——
#   原名与 getattr 函数别名、operator 模块别名同直接调用裁决。other＝单
#   纯访问、无关函数/模块不因拼写被新判敏感。沿用既有键位与深度限制，不
#   做 import/执行取真实对象（别名表只含折叠核收录的静态直引）。
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

import ast

__all__ = [
    "LOOKUP_METHODS",
    "MAX_ALIAS_DEPTH",
    "OTHER_FACT",
    "SELECTOR_FACT",
    "SELECTOR_NAMES",
    "LOOKUP_FACT",
    "alias_attribute",
    "call_fact",
    "module_receiver",
    "terminal_name",
]

SELECTOR_NAMES = frozenset({"latest", "current"})
LOOKUP_METHODS = frozenset({"get", "setdefault", "__getitem__"})
MAX_ALIAS_DEPTH = 3  # 别名链解析深度（与 static_fold 折叠深度同限）

SELECTOR_FACT = "selector"  # 选中属性身份（latest/current）位于调用目标
LOOKUP_FACT = "lookup"      # 已知取键操作与键位
OTHER_FACT = "other"        # 其他或未知


def alias_attribute(
    name: str, aliases: dict[str, tuple[ast.AST, int]], depth: int = 0
) -> ast.Attribute | None:
    """别名链（深度受限）最终指向的 latest/current 属性节点；否则 None。"""
    if depth > MAX_ALIAS_DEPTH:
        return None
    entry = aliases.get(name)
    if entry is None:
        return None
    target, _lineno = entry
    if isinstance(target, ast.Attribute):
        return target if target.attr in SELECTOR_NAMES else None
    if isinstance(target, ast.Name):
        return alias_attribute(target.id, aliases, depth + 1)
    return None


def terminal_name(
    name: str, aliases: dict[str, tuple[ast.AST, int]], depth: int = 0
) -> str | None:
    """本地简单别名有限链终点的名字（无绑定＝原名；超限或非名字终点＝None）。"""
    if depth > MAX_ALIAS_DEPTH:
        return None
    entry = aliases.get(name)
    if entry is None:
        return name
    target, _lineno = entry
    if isinstance(target, ast.Name):
        return terminal_name(target.id, aliases, depth + 1)
    return None


def module_receiver(expr: ast.AST, aliases: dict[str, tuple[ast.AST, int]]) -> str | None:
    """表达式经有限别名链最终指向的模块根名（operator 模块别名归一；不做
    import/执行取真实对象）。"""
    seen = expr
    for _step in range(MAX_ALIAS_DEPTH + 1):
        if isinstance(seen, ast.Name):
            entry = aliases.get(seen.id)
            if entry is None:
                return seen.id
            seen = entry[0]
            continue
        return None
    return None


def call_fact(
    call: ast.Call, aliases: dict[str, tuple[ast.AST, int]],
) -> tuple[str, str, ast.AST | None]:
    """调用者统一解析（F1；别名流并入与取键位归一共用）。

    返回（事实, 方法名/角色, 键位或属性节点）：selector＝选中属性身份位于
    调用目标（返回该属性原出现点——直接与别名/NamedExpr 归一）；lookup＝
    已知取键操作与键位（.get/.setdefault/__getitem__ 的 key、getattr 第 1
    参、operator.getitem 第 1 参——原名与本地简单别名同判）；other＝其他或
    未知（单纯访问、无关函数/模块不因拼写被新判敏感）。直接 Name/Attribute
    保留既有语义；NamedExpr 作 callee 沿其 value 取实际调用目标；沿用既有
    键位与深度限制，不做 import/执行取真实对象。"""
    func = call.func
    referent = func
    if isinstance(referent, ast.NamedExpr):
        referent = referent.value  # walrus callee：沿 value 取实际调用目标
    if isinstance(referent, ast.Attribute) and referent.attr in SELECTOR_NAMES:
        return SELECTOR_FACT, "", referent
    if isinstance(referent, ast.Name):
        target = alias_attribute(referent.id, aliases)
        if target is not None:
            return SELECTOR_FACT, "", target
    method = ""
    key_arg: ast.AST | None = None
    if isinstance(func, ast.Attribute) and func.attr in LOOKUP_METHODS:
        method = f".{func.attr}"
        key_arg = call.args[0] if call.args else next(
            (keyword.value for keyword in call.keywords if keyword.arg == "key"), None)
    elif isinstance(func, ast.Name) and func.id == "getattr" and len(call.args) >= 2:
        method = "getattr"
        key_arg = next(
            (keyword.value for keyword in call.keywords if keyword.arg == "name"),
            call.args[1])
    elif isinstance(func, ast.Attribute) and func.attr == "getitem" \
            and len(call.args) >= 2 \
            and module_receiver(func.value, aliases) == "operator":
        method = "operator.getitem"
        key_arg = call.args[1]
    elif isinstance(func, ast.Name) and func.id != "getattr" \
            and terminal_name(func.id, aliases) == "getattr" \
            and len(call.args) >= 2:
        method = "getattr"  # getattr 函数别名同直接调用裁决
        key_arg = next(
            (keyword.value for keyword in call.keywords if keyword.arg == "name"),
            call.args[1])
    if key_arg is not None:
        return LOOKUP_FACT, method, key_arg
    return OTHER_FACT, "", None
