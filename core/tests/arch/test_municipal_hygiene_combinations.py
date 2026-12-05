"""架构门禁镜像（R4 组合件）：F1–F3 组合交互完备性——调用别名裁决、绑定与
消费同一折叠核、链式写边，负例＝三波 missed 的 adv-ast-* 原样语义，正例＝
一对一 pair-*（同语法宿主、合法值＝零误报）。

输入:  scripts/check_municipal_closure.py source 子命令（仓副本完整 CLI 链，
       帮手与证人装载同 municipal_hygiene_cli_fixtures）
       ＋登记扫描模块（staleness.py）的受控改写
输出:  断言结果（每个 adv-ast-* 负例＝真实 exit 1、hash_hygiene 是唯一失败
       检查、同一条 hit 含目标文件行号与必需片段；每个 pair-* 正例＝
       exit 0、11 个检查全过、not_run 为空）；程序不执行注入源码
"""

# ══════════════════════════════════════════════════════════════════
# 规格（WP1-b1 S5 第四波，2026-12-05；rework4 设计 §2 F1/F2/F3、§6）：
#   本件是 F1/F2/F3 的常驻执法镜像（组合/交互完备性：绑定位折叠与求值位
#   折叠不一致、遍历目标不全、函数别名的取键关系）。九个负例与三波复验
#   §2 的 missed adv-ast-* 一一对应（体与片段原样）；每个负例配一对一正例
#   （id＝pair-＋完整左 ID，同宿主同拼接结构、合法键/非 v2 值＝exit 0）。
#   运行时不读取仓外过程目录；夹具只改仓副本，绝不写主仓；注入体仅作
#   AST 扫描输入，不执行。
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from types import ModuleType

import pytest

pytestmark = pytest.mark.arch


def _load(stem: str) -> ModuleType:
    """伴生夹具装载（明确同目录路径，兼容 --import-mode=importlib）。"""
    path = Path(__file__).resolve().parent / f"{stem}.py"
    spec = importlib.util.spec_from_file_location(stem, path)
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[stem] = module
    spec.loader.exec_module(module)
    return module


hf = _load("municipal_hygiene_cli_fixtures")
ENTRY_MODULE = hf.ENTRY_MODULE


@pytest.fixture(scope="module")
def repo_copy(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """基线仓副本（完整 CLI 链用）：复制整仓，十六入口 source 应 exit 0。"""
    return hf.make_repo_copy(tmp_path_factory)


# ── ① F1–F3 常驻负例（三波 missed adv-ast-* 原样语义；id 保持历史名）──

NEGATIVE_CASES = (
    pytest.param(
        "class Audit:\n    def choose(self):\n        return (callback := self.current)()\n",
        ("latest/current",),
        id="adv-ast-walrus-alias-direct-call",
    ),
    pytest.param(
        'def audit(sources):\n    lookup = getattr\n    return lookup(sources, "current")\n',
        ("current", "取键"),
        id="adv-ast-getattr-function-alias",
    ),
    pytest.param(
        'import operator\ndef audit(sources):\n    op = operator\n'
        '    return op.getitem(sources, "latest")\n',
        ("latest", "取键"),
        id="adv-ast-operator-module-alias",
    ),
    pytest.param(
        'KEY = "cur" + "rent"\ndef audit(sources):\n    return sources.get(KEY)\n',
        ("current",),
        id="adv-ast-assigned-concatenation-key",
    ),
    pytest.param(
        'KEY: str = "la" + "test"\ndef audit(sources):\n    return sources[KEY]\n',
        ("latest",),
        id="adv-ast-annassign-concatenation-key",
    ),
    pytest.param(
        'KEY, OTHER = ("la" + "test", "safe")\ndef audit(sources):\n    return sources.get(KEY)\n',
        ("latest",),
        id="adv-ast-unpack-concatenation-key",
    ),
    pytest.param(
        'def audit(sink, mapping):\n'
        '    sink["/docs"] = mapping["/api/project/save"] = "/api/v2/project/save"\n',
        ("旧 URL 兼容映射",),
        id="adv-ast-chained-subscript-second-edge",
    ),
    pytest.param(
        'def audit(mapping):\n    alias = mapping["/api/project/save"] = "/api/v2/project/save"\n',
        ("旧 URL 兼容映射",),
        id="adv-ast-chained-name-then-subscript-edge",
    ),
    pytest.param(
        'OLD = "/api/project/save"\nNEW = "/api/v2/project" + "/save"\n'
        "def audit():\n    return {OLD: NEW}\n",
        ("旧 URL 兼容映射",),
        id="adv-ast-url-value-concatenation-binding",
    ),
)


@pytest.mark.parametrize(("body", "fragments"), NEGATIVE_CASES)
def test_hygiene_combination_negative(
    repo_copy: Path, body: str, fragments: tuple[str, ...]
) -> None:
    """F1–F3 负例：组合形态必须被拒——exit 1 且 hash_hygiene 唯一失败＋定位片段。"""
    entry = repo_copy / ENTRY_MODULE
    original = entry.read_bytes()
    try:
        entry.write_bytes(original + b"\n" + body.encode("utf-8"))
        code, report = hf.run_source(repo_copy)
    finally:
        entry.write_bytes(original)
    assert code == 1, (code, report)
    assert report["status"] == "fail"
    failed = {c["name"]: c for c in report["checks"] if c["status"] != "pass"}
    assert set(failed) == {"hash_hygiene"}, failed
    joined = "\n".join(failed["hash_hygiene"]["hits"])
    assert all(fragment in joined for fragment in fragments), (fragments, joined)
    assert f"{ENTRY_MODULE.as_posix()}:" in joined, joined
    assert report["not_run"] == [], report["not_run"]


# ── ② 一对一 pair-* 正例（同宿主/同拼接结构、合法键或非 v2 值＝零误报）──

PAIR_CASES = (
    pytest.param(
        "class Audit:\n    def choose(self):\n        return (callback := self.helper)()\n",
        id="pair-adv-ast-walrus-alias-direct-call",
    ),
    pytest.param(
        'def audit(sources):\n    lookup = getattr\n    return lookup(sources, "current_phase")\n',
        id="pair-adv-ast-getattr-function-alias",
    ),
    pytest.param(
        'import operator\ndef audit(sources):\n    op = operator\n'
        '    return op.getitem(sources, "current_phase")\n',
        id="pair-adv-ast-operator-module-alias",
    ),
    pytest.param(
        'KEY = "current" + "_phase"\ndef audit(sources):\n    return sources.get(KEY)\n',
        id="pair-adv-ast-assigned-concatenation-key",
    ),
    pytest.param(
        'KEY: str = "current" + "_phase"\ndef audit(sources):\n    return sources[KEY]\n',
        id="pair-adv-ast-annassign-concatenation-key",
    ),
    pytest.param(
        'KEY, OTHER = ("cur" + "rent_phase", "safe")\ndef audit(sources):\n'
        "    return sources.get(KEY)\n",
        id="pair-adv-ast-unpack-concatenation-key",
    ),
    pytest.param(
        'def audit(sink, mapping):\n'
        '    sink["/docs"] = mapping["/api/project/save"] = "/v1/project/save"\n',
        id="pair-adv-ast-chained-subscript-second-edge",
    ),
    pytest.param(
        'def audit(mapping):\n    alias = mapping["/api/project/save"] = "/v1/project/save"\n',
        id="pair-adv-ast-chained-name-then-subscript-edge",
    ),
    pytest.param(
        'OLD = "/api/project/save"\nNEW = "/v1/project" + "/save"\n'
        "def audit():\n    return {OLD: NEW}\n",
        id="pair-adv-ast-url-value-concatenation-binding",
    ),
)


@pytest.mark.parametrize("body", PAIR_CASES)
def test_hygiene_combination_pair_positive(repo_copy: Path, body: str) -> None:
    """pair-* 正例：同语法宿主的合法形态＝exit 0、全部检查过、not_run 为空。"""
    entry = repo_copy / ENTRY_MODULE
    original = entry.read_bytes()
    try:
        entry.write_bytes(original + b"\n" + body.encode("utf-8"))
        code, report = hf.run_source(repo_copy)
    finally:
        entry.write_bytes(original)
    assert (code, report["status"]) == (0, "pass"), (code, report)
    failed = {c["name"]: c for c in report["checks"] if c["status"] != "pass"}
    assert failed == {}, failed
    assert len(report["checks"]) == 11, [c["name"] for c in report["checks"]]
    assert report["not_run"] == [], report["not_run"]
