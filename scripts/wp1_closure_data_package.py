"""closure source 子命令判定规则：数据包清单完整性与禁入引用（data_package 判定链）。

输入:  --data-root（manifest.json＋登记文件）；manifest 已由入口读一次并以参数
       传入（不可用时为 None＋原因）
输出:  Verdict 判定数据（data_package：名称/状态/详情/命中/排除/未执行；Check
       包装与报告归 check_municipal_closure）；命中含 文件与 JSON Pointer 或
       行号
"""

# ══════════════════════════════════════════════════════════════════
# 规格（WP1-b1 S3b，2026-11-23；registry-boundary §4.2～§4.3、§1.1.1、§5.1；
#   test-plan §2.7～§2.8；implementation-plan §7.2；主控裁定 C-11；拆分见
#   C-13 第 7 条、主控裁定方案 b 与再拆裁定）：source 子命令的 data_package
#   判定（C-03 §7.6.1 拆件形态：入口只留编排与报告，判定规则归各判定模块）。
#   纯标准库、系统 Python 直跑；不 import pydantic 与 waterprint/
#   waterprint_server 包——对已解析 JSON 做结构判定，口径同 L0 模型与装载器，
#   不复用其代码。
#
# 【公开接口】1 名（TOML 登记；check_structure 双向校验）
#   data_package_check(root, manifest, unreadable)：manifest 与 unreadable 由入口
#   registry_data_checks 读一次后传入（manifest 不可用＝None＋原因）。
#
# 【data_package 判定链】逐条规则：
#   1 文件清单恰等：数据包内全部文件（符号链接一律计入，指向目录的也不展开）
#     恰等于「manifest 登记文件 ∪ {manifest.json}」。登记文件取其在数据包内的
#     规范相对路径（越出数据包的登记路径不计，归注册目录判定拒绝）。多出的记
#     「出现未登记文件（休眠内容）」，缺的记「登记文件不在场」。
#   2 manifest 不可用（缺失/不可解析/顶层非对象/files 非数组）：记 fail 命中并
#     登记未执行项「文件清单比对未执行」，内容扫描照常执行。
#   3 UTF-8 可解码：全部文件须可解码为 UTF-8（不可解码即命中）。
#   4 JSON 结构遍历（.json 文件）：严格解析（UTF-8、重复键拒、NaN/Infinity 拒；
#     不可解析即命中）；键与字符串值的禁入令牌——mine_water、factor.mine_、
#     removal.mine_、mine_43836（按含式、不区分大小写匹配，覆盖命名空间组合
#     键）；unit_kinds 数组条目含 mine 即命中。命中报文件与 RFC 6901 JSON
#     Pointer（~ → ~0、/ → ~1）。
#   5 非 JSON 文本文件：逐行文本扫描同组令牌；命中报首个命中行号。
#   6 detail 如实标注扫描范围：文件数、结构遍历 JSON 数、文本扫描文件清单。
#   7 范围声明（excluded）：运行期 actual_dependency_index（Run 实际依赖索引）是
#     WP3 产物，WP1 无该制品——不在数据包静态键面范围，记入 excluded（不记
#     not_implemented）。
#
# 【fail-closed】输入缺失/不可解析即 fail 并登记未执行项；可独立执行的检查
#   不被先失败阻断，但任一未执行项绝不冒充通过。
#
# 【依赖】依赖方向单一：本模块 → wp1_closure_common；全仓无循环 import、无
#   函数内 import。Verdict 与 PASS/FAIL 自 wp1_closure_common import；另以
#   私有名 import 其 _load_json、_resolve_registered、_reason、_pointer、
#   _MANIFEST（同目录兄弟模块间的私有 import，主控裁定 C，保留私有名）。
#   自身私有助手：_mine_tokens、_json_hits、_text_hits、_scan_file。
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from wp1_closure_common import (  # noqa: E402
    FAIL,
    PASS,
    _MANIFEST,
    Verdict,
    _load_json,
    _pointer,
    _reason,
    _resolve_registered,
)

__all__ = ["data_package_check"]

_MINE_TOKENS = ("mine_water", "factor.mine_", "removal.mine_", "mine_43836")
_UNIT_KINDS = "unit_kinds"
_JSON, _TEXT = "json", "text"
#: 范围声明（排除项）：如实报告本判定不覆盖的面
_PACKAGE_EXCLUDED = (
    "运行期 actual_dependency_index（Run 实际依赖索引）是 WP3 产物，WP1 无该制品"
    "——不在数据包静态键面范围，归 WP3",
)


def _mine_tokens(text: object) -> tuple[str, ...]:
    """文本命中的禁入令牌（不区分大小写的含式匹配）；非字符串=无命中。"""
    folded = text.casefold() if isinstance(text, str) else ""
    return tuple(token for token in _MINE_TOKENS if token in folded)


def _json_hits(node: object, pointer: str, rel: str) -> list[str]:
    """结构遍历：键与字符串值的禁入令牌；unit_kinds 数组条目含 mine。"""
    hits: list[str] = []
    if isinstance(node, dict):
        for key, value in node.items():
            at = _pointer(pointer, key)
            if tokens := _mine_tokens(key):
                hits.append(f"{rel}: {at} 键含禁入令牌 {list(tokens)}")
            if key == _UNIT_KINDS and isinstance(value, list):
                hits.extend(
                    f"{rel}: {at}/{index} unit_kinds 条目含矿井水标识：{item!r}"
                    for index, item in enumerate(value)
                    if isinstance(item, str) and "mine" in item.casefold()
                )
            hits.extend(_json_hits(value, at, rel))
    elif isinstance(node, list):
        for index, item in enumerate(node):
            hits.extend(_json_hits(item, f"{pointer}/{index}", rel))
    elif tokens := _mine_tokens(node):
        hits.append(f"{rel}: {pointer} 字符串值含禁入令牌 {list(tokens)}")
    return hits


def _text_hits(text: str, rel: str) -> list[str]:
    """非 JSON 文本文件的文本扫描（同组令牌）；报首个命中行号。"""
    lines = [
        number
        for number, line in enumerate(text.splitlines(), start=1)
        if _mine_tokens(line)
    ]
    if not lines:
        return []
    return [f"文本扫描命中禁入令牌 {list(_mine_tokens(text))}：{rel}:{lines[0]}"]


def _scan_file(path: Path, rel: str, hits: list[str]) -> str | None:
    """单文件内容扫描：UTF-8 可解码；.json 结构遍历，其余文本扫描。返回扫描方式，未扫描=None。"""
    try:
        data = path.read_bytes()
        text = data.decode("utf-8")
    except OSError as exc:
        hits.append(f"文件不可读（{_reason(exc)}）：{rel}")
        return None
    except UnicodeDecodeError:
        hits.append(f"不可解码为 UTF-8：{rel}")
        return None
    if not rel.endswith(".json"):
        hits.extend(_text_hits(text, rel))
        return _TEXT
    try:
        document = _load_json(data)
    except ValueError as exc:
        hits.append(f"JSON 不可解析（{_reason(exc)}）：{rel}")
        return None
    hits.extend(_json_hits(document, "", rel))
    return _JSON


def data_package_check(
    root: Path, manifest: dict[str, object] | None, unreadable: str
) -> Verdict:
    """data_package：文件清单恰等＋UTF-8 可解码＋JSON 结构遍历/文本扫描禁入令牌。"""
    hits: list[str] = []
    skipped: list[str] = []
    base = (root / _MANIFEST).resolve().parent
    # 符号链接一律计入清单（指向目录的也不展开），防旧目录整目录带入
    actual = sorted(
        path.relative_to(root).as_posix()
        for path in root.rglob("*")
        if path.is_symlink() or not path.is_dir()
    )
    if manifest is None:
        hits.append(unreadable)
        skipped.append("文件清单比对未执行：manifest.json 不可用")
    else:
        # 清单比对用登记文件在数据包内的规范相对路径（越出数据包的登记路径不计，归注册目录判定拒绝）
        files = manifest.get("files", [])
        if isinstance(files, list):
            targets = (
                _resolve_registered(entry.get("path"), base)
                for entry in files
                if isinstance(entry, dict)
            )
        else:
            targets = ()
        registered = {
            target.relative_to(base).as_posix() for target in targets if target is not None
        }
        expected = registered | {_MANIFEST}
        hits.extend(
            f"出现未登记文件（休眠内容）：{rel}" for rel in actual if rel not in expected
        )
        hits.extend(
            f"登记文件不在场：{rel}" for rel in sorted(registered - set(actual))
        )
    kinds = [_scan_file(root / rel, rel, hits) for rel in actual]
    texts = [rel for rel, kind in zip(actual, kinds, strict=True) if kind == _TEXT]
    detail = (
        f"数据包静态键面：文件 {len(actual)} 个；结构遍历 JSON {kinds.count(_JSON)} 个；"
        f"文本扫描 {len(texts)} 个（{'、'.join(texts) or '无'}）"
    )
    return Verdict(
        "data_package",
        FAIL if hits else PASS,
        detail,
        tuple(hits),
        _PACKAGE_EXCLUDED,
        tuple(skipped),
    )
