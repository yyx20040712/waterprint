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
#   AST 扫描输入，不执行。【第六波 2026-12-05，design §3】④ 五波复验
#   #1–#3 原题常驻：r5-ast-015/026/030 原体正控（已证 None 不报未证明、
#   四跳接收者/四层 walrus callee 归未知）＋表列近邻 016/025/029 负例与
#   017 正控；负例逐 hit 绑定注入区原行（原行数＋分隔行＋体内关系行）
#   与片段/关系，不跨 hit 拼接；正控核 S 十一项原序全过与空 hits。
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

import importlib.util
import re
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


# ── ③ 五波 missed 原题常驻（r699-ast-* 原体；逐 hit 绑定注入区原行）──

R699_NEGATIVE_CASES = (
    pytest.param(
        'KEY = "current"\nKEY = KEY\ndef audit(sources):\n    return sources.get(KEY)\n',
        ("current", ".get 键位"),
        id="r699-ast-001-self-alias-current",
    ),
    pytest.param(
        'KEY = "ordinary"\nSAFE = "latest"\nKEY, SAFE = SAFE, "ordinary"\n'
        "def audit(sources):\n    return sources.get(KEY)\n",
        ("latest", ".get 键位"),
        id="r699-ast-004-unpack-preupdate-bad",
    ),
    pytest.param(
        'def audit(sources):\n    reader = sources.get\n    return reader("current")\n',
        ("current", "取键"),
        id="r699-ast-005-bound-get-alias-current",
    ),
    pytest.param(
        'def audit(sources):\n    writer = sources.setdefault\n    return writer("latest", None)\n',
        ("latest", "取键"),
        id="r699-ast-006-bound-setdefault-alias-latest",
    ),
    pytest.param(
        'def audit(sources):\n    reader = sources.__getitem__\n    return reader("current")\n',
        ("current", "取键"),
        id="r699-ast-007-bound-dunder-alias-current",
    ),
    pytest.param(
        'def audit(sources):\n    return (reader := getattr)(sources, "current")\n',
        ("current", "取键"),
        id="r699-ast-008-walrus-getattr-callee-current",
    ),
    pytest.param(
        "def audit(sources):\n    reader: object = getattr\n"
        '    return reader(sources, name="current")\n',
        ("current", "取键"),
        id="r699-ast-009-annassign-getattr-alias-keyword",
    ),
    pytest.param(
        "class Audit:\n    def choose(self):\n        return (callback := self.current).value\n",
        ("latest/current 来源选择器",),
        id="r699-ast-010-walrus-selector-chain",
    ),
)


@pytest.mark.parametrize(("body", "fragments"), R699_NEGATIVE_CASES)
def test_hygiene_r699_negative(
    repo_copy: Path, body: str, fragments: tuple[str, ...]
) -> None:
    """五波 missed 原题：exit 1 且 hash_hygiene 唯一失败；片段绑定在注入区
    同一条 hit（定位行＞原行数），不跨 hit 拼接证明。"""
    entry = repo_copy / ENTRY_MODULE
    original = entry.read_bytes()
    original_lines = len(original.decode("utf-8").splitlines())
    try:
        entry.write_bytes(original + b"\n" + body.encode("utf-8"))
        code, report = hf.run_source(repo_copy)
    finally:
        entry.write_bytes(original)
    assert code == 1, (code, report)
    assert report["status"] == "fail"
    failed = {c["name"]: c for c in report["checks"] if c["status"] != "pass"}
    assert set(failed) == {"hash_hygiene"}, failed
    hits = failed["hash_hygiene"]["hits"]
    locator = re.compile(rf"{re.escape(ENTRY_MODULE.as_posix())}:(\d+)")
    injected = [
        hit for hit in hits
        if any(int(match) > original_lines for match in locator.findall(hit))
    ]
    assert injected, (original_lines, hits)
    assert any(all(fragment in hit for fragment in fragments) for hit in injected), (
        fragments, injected)
    assert report["not_run"] == [], report["not_run"]


R699_POSITIVE_CASES = (
    # 004 的原配正控（003 原体）：KEY 取 SAFE 更新前 ordinary，不误报 latest
    pytest.param(
        'KEY = "current"\nSAFE = "ordinary"\nKEY, SAFE = SAFE, "latest"\n'
        "def audit(sources):\n    return sources.get(KEY)\n",
        id="r699-ast-003-unpack-preupdate-clean",
    ),
    pytest.param(  # 005 近邻：同一别名调用换普通键＝零误报
        'def audit(sources):\n    reader = sources.get\n    return reader("ordinary")\n',
        id="pair-r699-ast-005-bound-get-alias-ordinary",
    ),
    pytest.param(  # 006 近邻：普通键，敏感词只在 default 位不得代替键命中
        'def audit(sources):\n    writer = sources.setdefault\n'
        '    return writer("ordinary", "latest")\n',
        id="pair-r699-ast-006-bound-setdefault-default-word",
    ),
    pytest.param(  # 007 近邻：同一显式 __getitem__ 别名普通键
        'def audit(sources):\n    reader = sources.__getitem__\n    return reader("ordinary")\n',
        id="pair-r699-ast-007-bound-dunder-alias-ordinary",
    ),
    pytest.param(  # 008 近邻：同形 walrus getattr，非选择器名
        'def audit(sources):\n    return (reader := getattr)(sources, "current_phase")\n',
        id="pair-r699-ast-008-walrus-getattr-non-selector",
    ),
    pytest.param(  # 009 近邻：同形注记别名，普通键
        "def audit(sources):\n    reader: object = getattr\n"
        '    return reader(sources, name="ordinary")\n',
        id="pair-r699-ast-009-annassign-getattr-alias-ordinary",
    ),
    pytest.param(  # 009 近邻：缺在场条件（无第二位置/name=）不造键
        "def audit(sources):\n    reader: object = getattr\n    return reader(sources)\n",
        id="pair-r699-ast-009-getattr-no-name-slot",
    ),
    pytest.param(  # 010 近邻：去外层 .value 只留数据读取＝纯读豁免
        "class Audit:\n    def choose(self):\n        return (callback := self.current)\n",
        id="pair-r699-ast-010-walrus-selector-pure-read",
    ),
)


@pytest.mark.parametrize("body", R699_POSITIVE_CASES)
def test_hygiene_r699_positive(repo_copy: Path, body: str) -> None:
    """五波 missed 的原配正控与辨别近邻：exit 0、11 检查全过、hits/not_run 空。"""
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
    hygiene_check = next(c for c in report["checks"] if c["name"] == "hash_hygiene")
    assert hygiene_check["hits"] == [], hygiene_check["hits"]
    assert len(report["checks"]) == 11, [c["name"] for c in report["checks"]]
    assert report["not_run"] == [], report["not_run"]
# ── ④ 六波 r5 原题常驻（W5 复验 #1–#3 原体；逐 hit 绑定注入区原行）──

SOURCE_ORDER = (
    "entries_resolvable", "import_closure", "forbidden_imports", "hash_hygiene",
    "input_present:openapi", "input_present:data_root", "input_present:release_manifest",
    "registry_catalog", "data_package", "openapi_v2_section", "release_manifest_rules",
)
R5_NEGATIVE_CASES = (
    pytest.param(
        'current = make_key()\ndef audit(sources):\n    return sources.get(current)\n',
        (".get 键位 'current'", "未证明"), 3,
        id="r5-ast-016-dynamic-selector-name-unproven",
    ),
    pytest.param(
        'import operator\nop1 = operator\nop2 = op1\nop3 = op2\nop4 = op3\npick = op4.getitem\n'
        'def audit(sources):\n    return pick(sources, "current")\n',
        ("operator.getitem 键位 'current'",), 8,
        id="r5-ast-025-operator-receiver-depth-three",
    ),
    pytest.param(
        'def audit(sources):\n    return (r1 := (r2 := (r3 := getattr)))(sources, "current")\n',
        ("getattr 键位 'current'",), 2,
        id="r5-ast-029-nested-walrus-getattr-depth-three",
    ),
)
R5_POSITIVE_CASES = (
    pytest.param(
        'current = None\ndef audit(sources):\n    return sources.get(current)\n',
        id="r5-ast-015-selector-name-none-positive",
    ),
    pytest.param(
        'latest = "ordinary"\ndef audit(sources):\n    return sources.get(latest)\n',
        id="r5-ast-017-selector-name-ordinary-positive",
    ),
    pytest.param(
        'import operator\nop1 = operator\nop2 = op1\nop3 = op2\nop4 = op3\nop5 = op4\n'
        'pick = op5.getitem\ndef audit(sources):\n    return pick(sources, "current")\n',
        id="r5-ast-026-operator-receiver-depth-four-unknown",
    ),
    pytest.param(
        'def audit(sources):\n    return (r1 := (r2 := (r3 := (r4 := getattr))))(sources, "current")\n',
        id="r5-ast-030-nested-walrus-getattr-depth-four",
    ),
)


def _injected(repo_copy: Path, body: str) -> tuple[int, dict]:
    """注入体追加到仓副本登记模块→跑原 CLI 链→finally 恢复原字节（不执行注入体）。"""
    entry = repo_copy / ENTRY_MODULE
    original = entry.read_bytes()
    try:
        entry.write_bytes(original + b"\n" + body.encode("utf-8"))
        code, report = hf.run_source(repo_copy)
    finally:
        entry.write_bytes(original)
    return code, report


@pytest.mark.parametrize(("body", "fragments", "body_lineno"), R5_NEGATIVE_CASES)
def test_hygiene_r5_negative(
    repo_copy: Path, body: str, fragments: tuple[str, ...], body_lineno: int
) -> None:
    """r5 表列近邻负例：exit 1、S 十一项原序仅 hash_hygiene 失败；注入区原行
    （原行数＋分隔行＋体内关系行）与全部片段在同一条 hit，不跨 hit 拼接。"""
    entry = repo_copy / ENTRY_MODULE
    original_lines = len(entry.read_bytes().decode("utf-8").splitlines())
    locus = f"{ENTRY_MODULE.as_posix()}:{original_lines + 1 + body_lineno} "
    code, report = _injected(repo_copy, body)
    assert code == 1, (code, report)
    assert report["status"] == "fail"
    assert [check["name"] for check in report["checks"]] == list(SOURCE_ORDER)
    failed = {c["name"]: c for c in report["checks"] if c["status"] != "pass"}
    assert set(failed) == {"hash_hygiene"}, failed
    hits = failed["hash_hygiene"]["hits"]
    assert any(hit.startswith(locus) and all(fragment in hit for fragment in fragments)
               for hit in hits), (locus, fragments, hits)
    assert report["not_run"] == [], report["not_run"]


@pytest.mark.parametrize("body", R5_POSITIVE_CASES)
def test_hygiene_r5_positive(repo_copy: Path, body: str) -> None:
    """r5 原题正控 015/026/030＋近邻 017：exit 0、S 十一项原序全过、卫生 hits 空
    （已证 None 不报未证明；四跳接收者/四层 walrus 归未知；普通值不因裸名误报）。"""
    code, report = _injected(repo_copy, body)
    assert (code, report["status"]) == (0, "pass"), (code, report)
    assert [check["name"] for check in report["checks"]] == list(SOURCE_ORDER)
    hygiene_check = next(c for c in report["checks"] if c["name"] == "hash_hygiene")
    assert hygiene_check["hits"] == [], hygiene_check["hits"]
    assert all(check["status"] == "pass" for check in report["checks"])
    assert report["not_run"] == [], report["not_run"]
