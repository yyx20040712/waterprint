"""closure source 子命令判定规则核：哈希卫生静态折叠表（绑定收录与折叠求值）。

输入:  出现点表（wp1_closure_hygiene._Occurrence 文档序传入；本件不做 AST
       遍历裁决，只维护 名→物化结果 一表与折叠求值）
输出:  static_bindings＝物化终态表（FoldValue/FoldRef/UNKNOWN，每名恰一个
       不可变结果）；resolve_static＝键位/值位表达式的静态可解析值（推不
       出=None）；resolve_static_proof＝其带证明视图——选择器/URL 谓词同源取数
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
#
# 【S5 五波实现注记（非合同正文；实现按上方规格头执行）】绑定时刻物化：
#   每个名字只提交一个带类型的不可变结果——FoldValue（常量值＋消费步数）、
#   FoldRef（终端符号名或 属性名＋已归一接收者根名＋原属性出现点 id/行号
#   ＋消费步数）、UNKNOWN；表内无可回解析的 Name/Attribute AST、无指向
#   另一活动表项的边。绑定 RHS 一律读更新前视图：同句先形成完整有序
#   「目标→结果」批再提交（分类函数不写表，先写某名不可能改变本批其他
#   结果）；消费时以「当前表达式深度＋该证据所需步数」守住限深，已物化
#   身份不绕过限深；有旧值的自赋不是死循环。
#
# 【S5 六波实现注记（非合同正文；实现按上方规格头执行）】值证明贯通：折叠核
#   只有一套有界求值（_evaluate 内部回「可证＋值」或 UNKNOWN——字面 None、
#   限内已物化的 None 与普通常量均可证；无值节点、动态 RHS、Ref 无值证明、
#   深度超限才未知）；公开 resolve_static 签名与「已证值、未知返 None」口径
#   不变，resolve_static_proof 另给（可证, 值）；绑定分类读带证明结果，不因
#   结果恰是 None 清掉可证快照。接收者根证据连同步数：_receiver_root 回
#   （根名, 步数），_attr_ref 存入 receiver_steps（绑定属性既不重收一步也
#   不清零；入口深度下已超限的根不产出可证根名），需要模块根的消费按「当前
#   深度＋复制步数＋接收者步数≤3」才可读，.get 等键位与选择器原属性身份
#   不要求模块根、只计复制步数。

from __future__ import annotations

import ast
from dataclasses import dataclass, replace

__all__ = ["static_bindings", "resolve_static", "resolve_static_proof"]

_MAX_ALIAS_DEPTH = 3


@dataclass(frozen=True)
class FoldValue:
    """物化常量值（绑定时刻快照）：text＝可证常量值；steps＝消费该值尚需的
    简单别名跳数（绑定后直读为 0）。"""

    text: object
    steps: int = 0


@dataclass(frozen=True)
class FoldRef:
    """物化引用身份（绑定时刻快照）：终端符号名（函数/模块根身份）或 属性
    名＋已归一接收者根名＋原属性出现点 id/行号；steps 同 FoldValue；
    receiver_steps＝证得接收者根名所需的步数（步数随所需事实携带——只有
    需要模块根的消费才计）。"""

    name: str = ""
    attr: str = ""
    receiver: str = ""
    origin_id: int = 0
    origin_lineno: int = 0
    steps: int = 0
    receiver_steps: int = 0


class _Unknown:
    """内部未知标记（与真正未绑定的根名可区分；常量 None 不混入此标签）。

    未知使值/身份两视图均无旧事实：对外 resolve_static 推不出仍返回 None，
    不可被后来赋值救活（无指向活动表项的边可回解析）。"""

    def __repr__(self) -> str:
        return "UNKNOWN"


UNKNOWN = _Unknown()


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


def _receiver_root(expr: ast.AST, entries: dict) -> tuple[str | None, int]:
    """接收者根名证据（有限；不 import/执行取真实对象）＝（根名, 证得它所需
    的步数）：未绑定裸根＝本名符号身份（0 步）；已物化终端名（如 op=operator）
    随之固定并携带其别名步数——入口深度下已超限者不产出可证根名；值/未知/
    属性身份不可归一＝（None, 0），不恢复拼写旧名。"""
    if not isinstance(expr, ast.Name):
        return None, 0
    entry = entries.get(expr.id)
    if entry is None:
        return expr.id, 0
    if isinstance(entry, FoldRef) and entry.name and entry.steps <= _MAX_ALIAS_DEPTH:
        return entry.name, entry.steps
    return None, 0


def _attr_ref(node: ast.Attribute, entries: dict) -> FoldRef:
    """属性 RHS 的身份快照：属性名＋已归一接收者根名（不可归一＝空串）＋
    原属性出现点 id/行号＋接收者根证据步数；若其方法身份依赖模块接收者
    （如 operator），接收者连同达到它所需的步数固定——绑定属性本身既不重
    收一步也不清零。"""
    root, root_steps = _receiver_root(node.value, entries)
    return FoldRef(
        attr=node.attr,
        receiver=root or "",
        origin_id=id(node),
        origin_lineno=getattr(node, "lineno", 0),
        steps=0,
        receiver_steps=root_steps if root else 0,
    )


def static_bindings(occurrences: list) -> dict:
    """静态物化终态表（文档序；同名重绑末次生效；形态与清除规则见规格头
    WP1-FOLD-1：S2 绑定目标／U1 未知）：名→FoldValue/FoldRef/UNKNOWN。

    绑定 RHS 一律读更新前视图，先分类后提交；任何绑定形态把名字赋为不可
    静态折叠值即以 UNKNOWN 清除该名（陈旧绑定会对合法代码误报）；分支/
    作用域遮蔽按文档序近似，不做流敏感。"""
    entries: dict = {}

    def classify(value: ast.AST) -> object:
        """绑定右侧统一分类（F2；调用时表为更新前状态，本函数不写表）。

        FoldValue＝常量值（字面，或由同一求值核折出的可证值——含已证
        None；复合字符串拼接不再被形状门按节点类型拒掉）；FoldRef＝引用
        身份（Name 裸根＝符号身份，非字符串值、非以后可查的表键；表内
        FoldValue/FoldRef 复制并计一步；Attribute＝属性原点快照）；
        UNKNOWN＝不可证明（清除该名，不造值）。"""
        if isinstance(value, ast.Constant):
            return FoldValue(value.value, 0)
        if isinstance(value, ast.Name):
            entry = entries.get(value.id)
            if entry is None:
                return FoldRef(name=value.id, steps=0)
            if isinstance(entry, (FoldValue, FoldRef)):
                return replace(entry, steps=entry.steps + 1)
            return UNKNOWN
        if isinstance(value, ast.Attribute):
            return _attr_ref(value, entries)
        proven, folded = resolve_static_proof(value, entries)
        return FoldValue(folded, 0) if proven else UNKNOWN  # 已证 None 不清快照

    def commit(batch: list[tuple[str, object]]) -> None:
        """原子提交一批「目标→结果」（先分类后调用——不让本句先写目标污染
        分类；同名重复目标依原目标次序提交）。"""
        for name, result in batch:
            entries[name] = result

    def drop(*names: str) -> None:
        for name in names:
            entries[name] = UNKNOWN

    for item in occurrences:
        node = item.node
        if isinstance(item.parent, ast.ClassDef) and item.field == "body":
            continue  # 类体属性赋值＝类作用域，非模块名绑定（E1 排除：不绑不清）
        if isinstance(node, (ast.Assign, ast.AnnAssign)):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            if node.value is None:
                continue  # 纯注记声明（无值）＝不绑定也不清除
            if len(targets) == 1 and isinstance(targets[0], ast.Name):
                commit([(targets[0].id, classify(node.value))])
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
                    batch = [
                        (target_element.id,
                         classify(value_elements[index if not starred_positions
                                                 or index < starred_positions[0]
                                                 else index + offset]))
                        for index, target_element in enumerate(target_elements)
                        if not isinstance(target_element, ast.Starred)
                    ]
                    drop(*_bound_plain_names(targets[0]))
                    commit(batch)
                else:
                    drop(*_bound_plain_names(targets[0]))  # 失配/多星号/值非字面序列＝整句置未知
            elif len(targets) > 1:
                # 链式赋值（F2：RHS 分类一次——更新前的表，先写目标不污染后
                # 一个）：全部纯名同值绑定；属性/下标目标不绑名、不影响纯名
                folded = classify(node.value)
                batch = [(target.id, folded) for target in targets
                         if isinstance(target, ast.Name)]
                batch.extend((name, UNKNOWN) for target in targets
                             if not isinstance(target, ast.Name)
                             for name in _bound_plain_names(target))
                commit(batch)
        elif isinstance(node, ast.AugAssign) and isinstance(node.target, ast.Name):
            current = resolve_static(node.target, entries)
            operand = resolve_static(node.value, entries)
            if isinstance(node.op, ast.Add) and isinstance(current, str) \
                    and isinstance(operand, str):
                commit([(node.target.id, FoldValue(current + operand, 0))])
            else:
                drop(node.target.id)  # 折不出（含非 Add）＝置为未知
        elif isinstance(node, ast.NamedExpr):
            commit([(node.target.id, classify(node.value))])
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
    return entries


def _evaluate(key: ast.AST | None, bindings: dict, depth: int) -> object:
    """唯一有界求值核：回「可证＋值」（值本身，含 None）或 UNKNOWN。字面常量、
    限内已物化的 FoldValue（含 None）、walrus 取 RHS、Add 两侧均证为字符串时
    折叠；无值节点、引用身份（无值证明）、动态 RHS、深度超限＝UNKNOWN。"""
    if key is None or depth > _MAX_ALIAS_DEPTH:
        return UNKNOWN
    if isinstance(key, ast.Constant):
        return key.value
    if isinstance(key, ast.Name):
        entry = bindings.get(key.id)
        if isinstance(entry, FoldValue) and depth + entry.steps <= _MAX_ALIAS_DEPTH:
            return entry.text
        return UNKNOWN
    if isinstance(key, ast.NamedExpr):  # walrus：取值表达式即该位置实值
        return _evaluate(key.value, bindings, depth + 1)
    if isinstance(key, ast.BinOp) and isinstance(key.op, ast.Add):
        left = _evaluate(key.left, bindings, depth + 1)
        right = _evaluate(key.right, bindings, depth + 1)
        if isinstance(left, str) and isinstance(right, str):
            return left + right
    return UNKNOWN


def resolve_static_proof(
    key: ast.AST | None, bindings: dict, depth: int = 0
) -> tuple[bool, object]:
    """带证明的值视图：键位/值位表达式经同一有界求值核——（True, 值）＝已证
    （字面 None、限内已物化 None 与普通常量均为已证值），（False, None）＝未知
    （无值节点、动态 RHS、引用身份无值证明、深度超限）。"""
    result = _evaluate(key, bindings, depth)
    return (False, None) if result is UNKNOWN else (True, result)


def resolve_static(
    key: ast.AST | None, bindings: dict, depth: int = 0
) -> object:
    """静态可解析的键值（物化值视图：常量/简单别名步数/无副作用字面拼接折
    叠）；推不出=None（引用身份与未知都不是值；已证 None 亦呈 None——「是否
    已证」由 resolve_static_proof 另给）。消费时以「当前表达式深度＋该证据
    所需步数」守住限深；Name 取物化值，不回解析 AST 别名。"""
    proven, value = resolve_static_proof(key, bindings, depth)
    return value if proven else None
