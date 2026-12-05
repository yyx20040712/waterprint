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
# 【WP1-FOLD-1 版本边界】（R4-PR1：一处规范正文＋一处指回，2026-12-05）：
#   本规格头是 WP1-FOLD-1 的唯一规范正文——scripts/wp1_file_contracts.toml
#   的 static_fold 行 note 只承载版本号、三态摘要与指回关系，不复制本正
#   文；两处版本号必须一致，不一致视为登记漂移缺陷，以本规格头为准。以
#   后改语义须变版本并附正反控。版本约束的是静态证据的解释，不是 Python
#   语言的语义保证。基线取证：static_bindings 对整模块出现点产生一份最
#   终表，随后各出现点共用同一表——文档序近似＝按文档序建一份终态绑定
#   表；不是按每一使用点求到此前的值，不保证控制流或词法作用域精确。
#
# 【S1 支持：值与引用】现有常量；保留 Name/Attribute 简单引用身份；无副
#   作用的字符串 Add 两侧均可证才折叠，NamedExpr 的值为右侧；别名/表达
#   式解析有限深、循环终止。深度口径＝入口 0，递归超过 3 即未知，不将
#   「3」写成无限简单别名。选择器和 URL 的字符串值同一核；调用关系另消
#   费引用身份，不把函数或属性名当作字符串值。
#
# 【S2 支持：绑定目标】Assign/AnnAssign 单 Name；链式 Assign 的各纯名同
#   RHS；Tuple/List 字面解包，平坦 Name 目标、至多一星号，前缀同位、后
#   缀右对齐；Name 的 += 限两侧已证字符串；walrus 单名。纯注记不绑定。
#   同批求所有 RHS 分类再更新，星号余段名未知；同类绑定不因普通／注记／
#   解包宿主而丢掉可证字符串。
#
# 【S3 支持：消费角色】已登记的属性调用／链中段、下标 slice、get/
#   setdefault/显式 getitem 方法、getattr/operator.getitem 的键位，以及
#   对应静态别名；既有方向性写边及每个直接链式下标目标。等价角色同判；
#   只读 self.current、非选择键、无对应值的 URL 不误报；终态表的近似照
#   版本边界原句声明。
#
# 【U1 未知：值或绑定不可证明】动态 RHS、超深或循环别名、非 Add/非字符
#   串自增、解包失配／不可收录元素不造值；依基线规则清除两表陈旧名，失
#   配解包清整组；for/with/except/推导式的动态目标仍使陈旧普通名失效。
#   未知不等于安全证明，也不等于任意动态代码都拒；保留 hygiene 登记关键
#   词提示的「未证明」命中；URL 只评可证的同一对，不抹掉其他已证坏边；
#   不增公开报告状态。
#
# 【E1 排除：作用域与时间】函数参数即使有常量默认值也不入绑定表；闭包/
#   循环体流敏感重绑不追踪；global/nonlocal 声明本身非绑定；直接类体属
#   性赋值、注记赋值、自增赋值不绑不清模块名。不推导调用点覆盖、分支到
#   达性或逐使用点历史；排除的是绑定推论，不是跳过参数默认值、类体或循
#   环子树中独立可见的敏感角色。
#
# 【E2 排除：动态来源】不执行代码，不解析运行时造串、任意跨模块调度、
#   动态导入或用户对象重载；不做全 Python 等价证明。只有事前表内的排除
#   及不与上位合同冲突的观察可记能力外；不因新题失败临时扩 E 类。新增
#   绑定/折叠形态须在此登记并配正反例，不追加宿主语句白名单。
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
    WP1-FOLD-1：S2 绑定目标／U1 未知）：常量字面与简单别名两表。

    任何绑定形态把名字赋为不可静态折叠值即从两表清除该名（陈旧绑定会对
    合法代码误报）；分支/作用域遮蔽按文档序近似，不做流敏感。
    """
    constants: dict[str, object] = {}
    aliases: dict[str, tuple[ast.AST, int]] = {}

    def drop(*names: str) -> None:
        for name in names:
            constants.pop(name, None)
            aliases.pop(name, None)

    def classify(value: ast.AST) -> tuple[str, object, ast.AST | None]:
        """绑定右侧统一分类（F2；调用时两表为更新前状态）。

        constant＝常量值（常量字面，或由 resolve_static 同一规则折出的可证
        值——复合字符串拼接不再被形状门按节点类型拒掉）；alias＝简单别名
        引用（Name/Attribute 直引保留 AST 身份，供折叠与调用关系两个消费
        者）；unknown＝不可证明（清除该名，不造值）。"""
        if isinstance(value, ast.Constant):
            return "constant", value.value, None
        if isinstance(value, (ast.Name, ast.Attribute)):
            return "alias", None, value
        folded = resolve_static(value, (constants, aliases))
        if folded is not None:
            return "constant", folded, None
        return "unknown", None, None

    def bind(name: str, kind: str, folded: object, target: ast.AST | None) -> None:
        """原子清旧/设置（先分类后调用——不让本句先写目标污染分类）。"""
        drop(name)
        if kind == "constant":
            constants[name] = folded
        elif kind == "alias":
            aliases[name] = (target, getattr(target, "lineno", 0))

    for item in occurrences:
        node = item.node
        if isinstance(item.parent, ast.ClassDef) and item.field == "body":
            continue  # 类体属性赋值＝类作用域，非模块名绑定（E1 排除：不绑不清）
        if isinstance(node, (ast.Assign, ast.AnnAssign)):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            if node.value is None:
                continue  # 纯注记声明（无值）＝不绑定也不清除
            if len(targets) == 1 and isinstance(targets[0], ast.Name):
                kind, folded, alias_target = classify(node.value)
                bind(targets[0].id, kind, folded, alias_target)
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
                         else len(value_elements) >= len(target_elements) - 1)
                if shape_ok:
                    # 星号前/后缀位置的值由目标数与序列长度静态确定（前段同位直
                    # 映、后段右对齐 m−n+j）；星号名取余段列表＝置未知。F2：解
                    # 包逐元素一次——全部用更新前的表分类，再原子清旧/设置。
                    offset = len(value_elements) - len(target_elements)
                    classified = [
                        (target_element,
                         classify(value_elements[index if not starred_positions
                                                 or index < starred_positions[0]
                                                 else index + offset]))
                        for index, target_element in enumerate(target_elements)
                        if not isinstance(target_element, ast.Starred)
                    ]
                    drop(*_bound_plain_names(targets[0]))
                    for target_element, (kind, folded, alias_target) in classified:
                        bind(target_element.id, kind, folded, alias_target)
                else:
                    drop(*_bound_plain_names(targets[0]))  # 失配/多星号/值非字面序列＝整句置未知
            elif len(targets) > 1:
                # 链式赋值（F2：RHS 分类一次——更新前的表，先写目标不污染后
                # 一个）：全部纯名同值绑定；属性/下标目标不绑名、不影响纯名
                kind, folded, alias_target = classify(node.value)
                for target in targets:
                    if isinstance(target, ast.Name):
                        bind(target.id, kind, folded, alias_target)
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
            kind, folded, alias_target = classify(node.value)
            bind(node.target.id, kind, folded, alias_target)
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
