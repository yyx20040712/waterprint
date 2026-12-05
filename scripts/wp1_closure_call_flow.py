"""closure source 子命令判定规则核：调用关系统一解析（F1 调用者事实）。

输入:  ast.Call 的 callee 表达式＋物化终态表（名→FoldValue/FoldRef/UNKNOWN；
       由 wp1_closure_static_fold 建立后传入——本件不遍历模块、不建表、不
       import/执行待审代码）
输出:  call_fact＝调用者事实（选中属性身份／已知取键操作与键位／其他或未
       知）＋alias_attribute/terminal_name/module_receiver/selector_origin
       链归一助手——选择器谓词的别名流并入与取键位归一共用同一解析
"""

# ══════════════════════════════════════════════════════════════════
# 规格（WP1-b1 S5 第四波创建，2026-12-05；design §4.1 F1；S5 第五波
#   2026-12-05 design §2.2：引用身份改读折叠核物化 Ref 投影——自
#   wp1_closure_hygiene 按职责拆出：调用者统一解析与别名/模块接收者链归
#   一落本件，出现点收集与各谓词裁决留 hygiene；依赖方向 hygiene → 本件
#   → static_fold 类型 单向无环；选择器名集/取键方法集/别名深度上限随迁
#   单源）。
#
# 【F1 调用者事实】selector＝选中属性身份（latest/current）位于调用目标：
#   直接 Attribute、NamedExpr callee（沿其 value 取实际调用目标，嵌套受
#   限）、本地简单别名（物化 FoldRef）四者归一——直接语法节点来自本次出
#   现点；别名返回物化身份（含原属性出现点 id/行号，由消费方并入原节点
#   id），绝不拿存表 AST 再解名。lookup＝已知取键操作与键位：属性方法
#   .get/.setdefault/显式 __getitem__ 直接或经 Name 别名共用「首位置，否
#   则 key=」取键（接收者身份无关）；getattr 原名与有限函数别名（含
#   NamedExpr 展开）只走一处形状门＝至少一个位置实参且第二位置或 name=
#   关键字在场（name= 在场优先，否则第二位置；不无条件先算 args[1]，无
#   首位置或缺键不猜）；operator.getitem 须证得登记模块根且有第二位置
#   （模块根可经物化终端名）。other＝单纯访问、无关函数/模块不因变量拼
#   写被新判敏感。物化身份不绕过限深（当前深度＋该证据步数＞3 即未知）；
#   本项是已登记静态语法角色，不执行 Python 来试调用。【第六波 2026-12-05，
#   design §2.2/§2.3】callee 展开与链中段共用单一受限展开助手：已用深度从 0
#   起，逢 NamedExpr 先核余量再消费一步，走满三步仍见 NamedExpr 即归 other/
#   unknown（不取第四层终点、不回退拼写）；接收者根证据连同步数——需要模块
#   根的 getitem 按「已用深度＋复制步数＋接收者证据步数≤3」才可读，直接与
#   别名同一计法；.get 等键位与选择器原属性身份不要求模块根、不计接收者步数。
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

import ast
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from wp1_closure_static_fold import FoldRef  # noqa: E402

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
    "selector_origin",
    "terminal_name",
]

SELECTOR_NAMES = frozenset({"latest", "current"})
LOOKUP_METHODS = frozenset({"get", "setdefault", "__getitem__"})
MAX_ALIAS_DEPTH = 3  # 别名链解析深度（与 static_fold 折叠深度同限）

SELECTOR_FACT = "selector"  # 选中属性身份（latest/current）位于调用目标
LOOKUP_FACT = "lookup"      # 已知取键操作与键位
OTHER_FACT = "other"        # 其他或未知


def alias_attribute(
    name: str, refs: dict, depth: int = 0
) -> FoldRef | None:
    """名别名（深度受限）最终指向的 latest/current 物化属性身份；否则 None。"""
    entry = refs.get(name)
    if isinstance(entry, FoldRef) and depth + entry.steps <= MAX_ALIAS_DEPTH:
        return entry if entry.attr in SELECTOR_NAMES else None
    return None


def terminal_name(name: str, refs: dict, depth: int = 0) -> str | None:
    """本地简单别名有限链终点的名字（无别名绑定＝原名；超限或非名字终
    点＝None）。"""
    entry = refs.get(name)
    if isinstance(entry, FoldRef):
        if not entry.name or depth + entry.steps > MAX_ALIAS_DEPTH:
            return None
        return entry.name
    return name


def _unwrap_named(expr: ast.AST) -> tuple[ast.AST, int] | None:
    """单一受限展开助手：自已用 0 起，逢 NamedExpr 先核余量再消费一步；走满
    三步仍见 NamedExpr＝None（不取第四层终点、不回退拼写）。成功回（终点,
    已用深度）。"""
    seen, used = expr, 0
    while isinstance(seen, ast.NamedExpr):
        if used >= MAX_ALIAS_DEPTH:
            return None
        seen, used = seen.value, used + 1
    return seen, used


def module_receiver(expr: ast.AST, refs: dict, depth: int = 0) -> str | None:
    """表达式最终指向的模块根名（物化终端名归一＋接收者证据步数；不做
    import/执行取真实对象）：根证据步数并入已用深度，超限即无可证根。"""
    unwrapped = _unwrap_named(expr)
    if unwrapped is None or not isinstance(unwrapped[0], ast.Name):
        return None
    seen, used = unwrapped
    entry = refs.get(seen.id)
    if isinstance(entry, FoldRef) and entry.name:
        return entry.name if depth + used + entry.steps <= MAX_ALIAS_DEPTH else None
    if entry is None:
        return seen.id if depth + used <= MAX_ALIAS_DEPTH else None
    return None


def selector_origin(expr: ast.AST, refs: dict) -> ast.AST | FoldRef | None:
    """有界引用归一（F1 共用入口）：表达式（不限 Name）经受限展开沿 value
    （嵌套受限）与物化身份投影后指向的 latest/current 原选择器——返回该属
    性身份（FoldRef 含原属性出现点）或直接 Attribute 节点。"""
    unwrapped = _unwrap_named(expr)
    if unwrapped is None:
        return None
    seen, used = unwrapped
    if isinstance(seen, ast.Attribute):
        return seen if seen.attr in SELECTOR_NAMES else None
    if isinstance(seen, ast.Name):
        return alias_attribute(seen.id, refs, used)
    return None


def _lookup_method_key(call: ast.Call) -> ast.AST | None:
    """已知取键方法（get/setdefault/显式 __getitem__）的键位：首位置，否
    则 key= 关键字（接收者身份无关）。"""
    if call.args:
        return call.args[0]
    return next((keyword.value for keyword in call.keywords
                 if keyword.arg == "key"), None)


def _getattr_key(call: ast.Call) -> ast.AST | None:
    """getattr 键位形状门＝至少一个位置实参且第二位置或 name= 关键字在场：
    沿既有 name= 在场优先，否则第二位置；无首位置或缺键不猜（不在查关键
    字的默认实参中无条件先算 args[1]）。"""
    if not call.args:
        return None
    named = next((keyword.value for keyword in call.keywords
                  if keyword.arg == "name"), None)
    if named is not None:
        return named
    if len(call.args) >= 2:
        return call.args[1]
    return None


def call_fact(
    call: ast.Call, refs: dict,
) -> tuple[str, str, ast.AST | FoldRef | None]:
    """调用者统一解析（F1；别名流并入与取键位归一共用）。

    返回（事实, 方法名/角色, 键位或属性身份）：selector＝选中属性身份位于
    调用目标（直接 Attribute 返回本节点、别名返回物化 FoldRef——消费方并
    入原属性出现点 id）；lookup＝已知取键操作与键位（.get/.setdefault/
    __getitem__ 的 key、getattr 第 1 位、operator.getitem 第 1 位——原名、
    getattr 函数别名、绑定方法别名、operator 模块别名同直接调用裁决）；
    other＝其他或未知（单纯访问、无关函数/模块不因拼写被新判敏感）。
    NamedExpr 作 callee 经受限展开取实际调用目标（已用深度并入后续证据步
    数）；物化身份不绕过限深；不做 import/执行取真实对象。"""
    unwrapped = _unwrap_named(call.func)
    if unwrapped is None:  # 展开超深：拒绝该推论＝other/unknown（子树其他关系照常）
        return OTHER_FACT, "", None
    referent, used = unwrapped
    entry = refs.get(referent.id) if isinstance(referent, ast.Name) else None
    if isinstance(referent, ast.Attribute) and referent.attr in SELECTOR_NAMES:
        return SELECTOR_FACT, "", referent
    if isinstance(referent, ast.Name):
        target = alias_attribute(referent.id, refs, used)
        if target is not None:
            return SELECTOR_FACT, "", target
    method = ""
    key_arg: ast.AST | None = None
    if isinstance(referent, ast.Attribute) and referent.attr in LOOKUP_METHODS:
        method = f".{referent.attr}"
        key_arg = _lookup_method_key(call)
    elif isinstance(entry, FoldRef) and entry.attr in LOOKUP_METHODS \
            and used + entry.steps <= MAX_ALIAS_DEPTH:
        method = f".{entry.attr}"  # 绑定方法经 Name 别名（接收者身份无关）
        key_arg = _lookup_method_key(call)
    elif isinstance(referent, ast.Name) and (
            referent.id == "getattr"
            or (referent.id != "getattr" and terminal_name(referent.id, refs, used) == "getattr")):
        key_arg = _getattr_key(call)  # getattr 原名/函数别名共用形状门
        if key_arg is not None:
            method = "getattr"
    elif isinstance(entry, FoldRef) and entry.attr == "getitem" \
            and entry.receiver == "operator" \
            and used + entry.steps + entry.receiver_steps <= MAX_ALIAS_DEPTH \
            and len(call.args) >= 2:
        method = "operator.getitem"  # operator.getitem 经绑定方法别名（根证据续计）
        key_arg = call.args[1]
    elif isinstance(referent, ast.Attribute) and referent.attr == "getitem" \
            and len(call.args) >= 2 \
            and module_receiver(referent.value, refs, used) == "operator":
        method = "operator.getitem"
        key_arg = call.args[1]
    if key_arg is not None:
        return LOOKUP_FACT, method, key_arg
    return OTHER_FACT, "", None
