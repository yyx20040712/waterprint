"""TS/TSX 源文本直接网络调用词法识别：非代码掩码与调用定位（返回诊断位置）。

输入:  源文本字符串＋tsx 标记（.tsx 启用 JSX 语境）
输出:  直接调用位置列表 [(行号, 匹配起点偏移, "(" 后偏移), …]——供网络门
       消费为 文件:行号 与命中片段；只处理源文本，不扫描目录、不读文件、
       不决定白名单
"""

# ══════════════════════════════════════════════════════════════════
# 规格（WP1 S4c-R 2026-12-04，implementation-plan §8；AC-11；主控再拆裁定
#   ——R1 遍历件先例「行数预算只以拆分文件满足」）：自 check_webapp.py 按
#   职责拆出的源文本词法件。纯标准库、零外部依赖、系统 Python 直跑；不
#   import pydantic 与 waterprint/waterprint_server 包，不依赖同目录兄弟。
#
# 【公开接口】1 名（TOML 登记；check_structure 双向校验）
#   direct_network_calls(text, tsx=False) -> list[(行号, 起点, "(" 后偏移)]：
#   TSX 表达式与模板插值保留为代码，注释/字符串/JSX 显示文本不算代码；
#   行号＝真实源行号（掩码保留换行与偏移）。check_webapp 负责文件选择与
#   违规报告（白名单/生成子树排除）。
#
# 【词法识别（R6，零外部依赖）】对源文本先做非代码掩码再按标识符记号匹配，
#   单行与跨行同一规则（S4c-R 前＝逐行正则，跨行漏报、字符串误报）：
#   - 行注释//、块注释/* */、单/双引号字符串的内容一律掩码——不算代码；
#   - 模板字面量 `…` 文本掩码——不算代码；${…} 插值内是实际代码，原样
#     保留并照常匹配（插值可嵌套，配对经栈跟踪；\${ 转义仍是文本）；
#   - 掩码保留换行与偏移，命中行号＝真实源行号；
#   - 匹配按 JS 标识符记号（[A-Za-z_$][A-Za-z0-9_$]*）：记号 fetch 后（仅
#     隔空白）紧跟 "(" 即命中；记号 new 后仅隔空白为记号 EventSource 且其
#     后紧跟 "(" 即命中——$fetch 等同词记号不误报。
#
# 【JSX 语境（R6 增补阻断，仅 tsx=True）】JSX 正文不是 JS——正文里的英文
#   撇号不开字符串（不得吞掉后续真实调用）、文案形如 fetch(url) 不误报：
#   - 表达式位的 `<`（return/?/:/&&/=>/( /,/=/[ 等之后，且上一记号非普通
#     标识符）开标签；标签名后须紧跟 >、/、属性名或成员点——防把 `< 比较、
#     head<T>/Array<string> 泛型、`<T,>` 前导泛型箭头当标签；
#   - 标签内属性字符串与自闭合 `/>` 识别；子级与属性大括号表达式是实际
#     代码（区域栈配对，可含嵌套 JSX）；`</…>` 闭标签回到外层语境；
#   - 元素正文与嵌套片段正文一律掩码——不算代码；tsx=False（.ts 文件）
#     不走 JSX 语境。
#   已知边界（R6 验收外不扩）：正则字面量 /…/ 的内容不排除（其中形如
#   fetch( 的记号序列按代码计）；带约束的前导泛型箭头 `<T extends U,>(…)`
#   形态上与带属性的 JSX 标签无法纯词法区分，按 JSX 处理；未闭合注释/
#   字符串到文件尾按已读部分处理。
#
# 【依赖】最低层：无同目录兄弟依赖；全仓无循环 import、无函数内 import。
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

import re

__all__ = ["direct_network_calls"]

#: JS 标识符记号（$ 与 _ 同为标识符字符——$fetch 不误报为 fetch）
_TOKEN = re.compile(r"""[A-Za-z_$][A-Za-z0-9_$]*""")
#: 其后允许开 JSX 元素的语句关键词（表达式位判定——R6 增补）
_JSX_EXPR_KEYWORDS = frozenset({
    "return", "typeof", "case", "in", "of", "instanceof", "new",
    "delete", "void", "do", "else", "yield", "await", "default",
})


def _is_word(ch: str) -> bool:
    """JS 标识符字符（$ 与 _ 同为标识符字符）。"""
    return ch.isalnum() or ch in "_$"


def _jsx_start_possible(prev_char: str, prev_word: str, nxt: str) -> bool:
    """起始位判定：仅表达式位的 `<` 可能开 JSX 元素（R6 增补）。

    上一显著记号为普通标识符/数字（`a < b` 比较）、`)`/`]`/`.`（表达式收尾）
    时不可能为 JSX；`<` 之后须为名首字符（字母/_/$）或片段 `>`——`< 3`、
    `<T,>` 之类不进入 JSX 语境。
    """
    if nxt and not (nxt.isalpha() or nxt in "_$>"):
        return False
    if prev_word:
        return prev_word in _JSX_EXPR_KEYWORDS
    return prev_char == "" or prev_char in "([{,;=:?!&|+-*/%~^<>"


def _mask_non_code(text: str, tsx: bool = False) -> str:
    """非代码掩码：注释与字符串/模板文本替换为空格（换行与偏移保留）。

    ${…} 插值内是实际代码——原样保留；配对经 regions 栈跟踪（"tpl"＝模板
    插值，收口回模板文本；"jsx"＝JSX 大括号表达式，收口回所在 JSX 语境）；
    \\${ 转义仍是文本。tsx=True 启用 JSX 语境：标签内属性字符串/大括号
    表达式与子级大括号表达式是代码，元素正文与嵌套片段正文一律掩码
    （撇号与 fetch( 字样都不构成代码）；闭合标签经 jsx_close 消费后回到
    外层语境。
    """
    out = list(text)
    n = len(text)
    i = 0
    mode = "code"  # code|line|block|quote|template|jsx_tag|jsx_text|jsx_close
    quote = ""
    quote_ret = "code"  # 字符串关闭后的返回语境（标签内属性字符串回 jsx_tag）
    comment_ret = "code"  # 注释结束后的返回语境（标签内注释回 jsx_tag）
    regions: list[tuple[str, int, str]] = []
    jsx_stack: list[str] = []  # 各未闭合元素关闭后应返回的语境
    prev_char = ""
    prev_word = ""
    tag_selfclose = False
    while i < n:
        ch = text[i]
        if mode == "code":
            nxt = text[i + 1 : i + 2]
            if ch == "/" and nxt == "/":
                out[i] = out[i + 1] = " "
                mode = "line"
                comment_ret = "code"
                i += 2
                continue
            if ch == "/" and nxt == "*":
                out[i] = out[i + 1] = " "
                mode = "block"
                comment_ret = "code"
                i += 2
                continue
            if ch in "'\"":
                out[i] = " "
                quote = ch
                quote_ret = "code"
                mode = "quote"
                i += 1
                continue
            if ch == "`":
                out[i] = " "
                mode = "template"
                i += 1
                continue
            if ch == "}" and regions and regions[-1][1] == 0:
                kind, _, ret = regions.pop()
                out[i] = " "
                mode = "template" if kind == "tpl" else ret
                i += 1
                continue
            if ch == "{" and regions:
                kind, depth, ret = regions[-1]
                regions[-1] = (kind, depth + 1, ret)
            elif ch == "}" and regions:
                kind, depth, ret = regions[-1]
                regions[-1] = (kind, depth - 1, ret)
            elif tsx and ch == "<" and _jsx_start_possible(prev_char, prev_word, nxt):
                j = i + 1
                while j < n and _is_word(text[j]):
                    j += 1
                k = j
                while k < n and text[k].isspace():
                    k += 1
                follow = text[k] if k < n else ""
                if follow in ">/$_" or follow.isalpha() or follow == ".":
                    jsx_stack.append("code")
                    mode = "jsx_tag"
                    tag_selfclose = False
                    i = j
                    continue
            if not ch.isspace():
                prev_char = ch
                prev_word = prev_word + ch if _is_word(ch) else ""
            i += 1
            continue
        if mode == "line":
            if ch == "\n":
                mode = comment_ret
            else:
                out[i] = " "
            i += 1
            continue
        if mode == "block":
            if ch == "*" and text[i + 1 : i + 2] == "/":
                out[i] = out[i + 1] = " "
                mode = comment_ret
                i += 2
                continue
            if ch != "\n":
                out[i] = " "
            i += 1
            continue
        # quote / template 共通：转义对整体掩码（\${ 不开插值）
        if ch == "\\":
            out[i] = " "
            if i + 1 < n and text[i + 1] != "\n":
                out[i + 1] = " "
            i += 2
            continue
        if mode == "quote" and ch == quote:
            out[i] = " "
            mode = quote_ret
            i += 1
            continue
        if mode == "template" and ch == "`":
            out[i] = " "
            mode = "code"
            i += 1
            continue
        if mode == "template" and ch == "$" and text[i + 1 : i + 2] == "{":
            out[i] = out[i + 1] = " "
            regions.append(("tpl", 0, ""))
            mode = "code"
            i += 2
            continue
        if mode == "jsx_tag":
            nxt = text[i + 1 : i + 2]
            if ch == ">":
                if tag_selfclose:
                    parent = jsx_stack.pop() if jsx_stack else "code"
                    if parent == "code":
                        prev_char = ")"  # 元素是完整表达式——其后按收尾位判定
                        prev_word = ""
                    mode = parent
                else:
                    mode = "jsx_text"
                i += 1
                continue
            if ch == "/" and nxt == "/":
                out[i] = out[i + 1] = " "
                mode = "line"
                comment_ret = "jsx_tag"
                i += 2
                continue
            if ch == "/" and nxt == "*":
                out[i] = out[i + 1] = " "
                mode = "block"
                comment_ret = "jsx_tag"
                i += 2
                continue
            if ch == "/":
                tag_selfclose = True
            elif ch in "'\"":
                out[i] = " "
                quote = ch
                quote_ret = "jsx_tag"
                mode = "quote"
            elif ch == "{":
                out[i] = " "
                regions.append(("jsx", 0, "jsx_tag"))
                mode = "code"
            elif not ch.isspace():
                tag_selfclose = False
            i += 1
            continue
        if mode == "jsx_text":
            nxt = text[i + 1 : i + 2]
            if ch == "{":
                out[i] = " "
                regions.append(("jsx", 0, "jsx_text"))
                mode = "code"
                i += 1
                continue
            if ch == "<" and nxt == "/":
                out[i] = out[i + 1] = " "
                mode = "jsx_close"
                i += 2
                continue
            if ch == "<" and (nxt.isalpha() or nxt in {"_", "$", ">"}):
                jsx_stack.append("jsx_text")  # 子元素或 <> 片段闭合后均回到父正文。
                mode = "jsx_tag"
                tag_selfclose = False
                i += 1
                continue
            if ch != "\n":
                out[i] = " "
            i += 1
            continue
        # jsx_close：消费 </name> 后回到元素外层语境
        if ch == ">":
            out[i] = " "
            parent = jsx_stack.pop() if jsx_stack else "code"
            if parent == "code":
                prev_char = ")"
                prev_word = ""
            mode = parent
            i += 1
            continue
        if ch != "\n":
            out[i] = " "
        i += 1
    return "".join(out)


def _skip_space(masked: str, pos: int) -> int:
    """跳过空白（掩码后的注释/字符串位置全为空格）。"""
    while pos < len(masked) and masked[pos].isspace():
        pos += 1
    return pos


def _call_follows(masked: str, pos: int) -> bool:
    """pos 之后仅隔空白即出现 "("（直接调用的触发形）。"""
    at = _skip_space(masked, pos)
    return at < len(masked) and masked[at] == "("


def _network_calls(masked: str) -> list[tuple[int, int]]:
    """掩码文本中的直接调用位置：(匹配起点, 名字记号结束偏移)。

    记号 fetch 紧跟 "(" 即命中；记号 new 后仅隔空白为记号 EventSource 且其
    后紧跟 "(" 即命中（记号间夹任何其他非空白记号均不构成 new EventSource）。
    """
    tokens = [(match.group(0), match.start(), match.end()) for match in _TOKEN.finditer(masked)]
    calls: list[tuple[int, int]] = []
    for index, (name, start, end) in enumerate(tokens):
        if name == "fetch" and _call_follows(masked, end):
            calls.append((start, end))
        elif name == "new" and index + 1 < len(tokens):
            next_name, next_start, next_end = tokens[index + 1]
            if (
                next_name == "EventSource"
                and masked[end:next_start].isspace()
                and _call_follows(masked, next_end)
            ):
                calls.append((start, next_end))
    return calls


def direct_network_calls(text: str, tsx: bool = False) -> list[tuple[int, int, int]]:
    """识别源文本中的直接网络调用，返回诊断位置（行号＝真实源行号）。

    每项＝(行号, 匹配起点偏移, "(" 之后偏移)——调用方据此截取命中片段。
    注释、字符串、模板文本与 JSX 显示文本（tsx=True）不算代码；TSX 表达式
    与模板插值保留为代码。
    """
    masked = _mask_non_code(text, tsx=tsx)
    return [
        (masked.count("\n", 0, start) + 1, start, _skip_space(masked, cursor) + 1)
        for start, cursor in _network_calls(masked)
    ]
