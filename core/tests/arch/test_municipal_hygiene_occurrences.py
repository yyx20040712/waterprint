"""架构门禁镜像（H）：AST 语义域——先收集出现点，再按表达式角色裁决。

输入:  scripts/check_municipal_closure.py source 子命令（仓副本完整 CLI 链，
       帮手与 CLI 证人数据自同目录 municipal_hygiene_cli_fixtures 装载）
       ＋登记扫描模块（staleness.py）的受控改写
输出:  断言结果（原文件正控 exit 0；选择器作被调/取键位、return 内旧 URL
       映射三个假绿断言 真实 exit 1 且 hash_hygiene 是唯一失败检查）；夹具
       只改仓副本，绝不写主仓
"""

# ══════════════════════════════════════════════════════════════════
# 规格（WP1-b1 S5 整改第二波，2026-12-04；S5 收尾波 2026-12-05；设计 §4/§5；
#   第四波 R4-H 纯拆件 2026-12-05：仓副本/16 入口 CLI 帮手与 CLI 证人数据
#   抽至同目录 municipal_hygiene_cli_fixtures（非收集件）——本件保留 fixture
#   薄接入、全部测试函数、参数值/顺序/ids 与独立断言及出现点矩阵，nodeid
#   集合拆前后逐条相等）：
#   本件是 M4 的常驻执法镜像。敏感边是键/值、调用目标或 lookup-key 的性质
#   而非外层语句的性质：同一可识别表达式放进任何纯宿主，命中不变。① 正
#   控：原登记模块 source exit 0。② 常驻负例（r699 假绿＋收尾波复验 8 探
#   针一一对应，证人数据在伴生件 CASES）：hash_hygiene 必须命中该行，且是
#   报告唯一失败检查（不让别的失败替它变绿）。③ 每例配对正例（合法代码
#   零误报）；陈旧绑定清除正例（重绑不可折叠即清除——修复前红＝旧实现按
#   陈旧值误报，如实记录）。【第六波 2026-12-05，design §3】⑥ 三机制见证（r6-h-slice-proof／
#   r6-h-receiver-cost／r6-h-selector-budget；五波复验 #1–#3 的因果机制，不冒充 CLI 原题）
#   只用既有测试入口（hash_hygiene_checks 直判、static_bindings/resolve_static）取行为红。
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

import ast
import collections
import importlib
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


# ── ① 正控 ────────────────────────────────────────────────────────


def test_hygiene_positive_control(repo_copy: Path) -> None:
    """原登记模块（未改写）＝十六入口 source exit 0。"""
    code, report = hf.run_source(repo_copy)
    assert (code, report["status"]) == (0, "pass"), report


# ── ② 常驻负例（M4 假绿一一对应；证人数据＝伴生件 CASES）─────────


@pytest.mark.parametrize(("body", "fragments"), hf.CASES)
def test_hygiene_occurrence_probe(
    repo_copy: Path, body: str, fragments: tuple[str, ...]
) -> None:
    """常驻负例：仅换宿主位置的敏感表达式必须命中；hash_hygiene 是唯一失败。"""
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


# ── ③ 宿主位置矩阵（M4：语义不变则命中不变；既有函数直驱）────────

hygiene = importlib.import_module("wp1_closure_hygiene")
_PROBE_MODULE = "core/waterprint/contracts/probe.py"

# self.current() 作被调 → 任意纯宿主内命中不变
_CALLEE_BODIES = (
    pytest.param("_x = self.current()\n", id="assign-host"),
    pytest.param("_x: object = self.current()\n", id="annassign-host"),
    pytest.param("def f(self):\n    return self.current()\n", id="return-host"),
    pytest.param("def f(self, x=self.current()):\n    return x\n", id="default-host"),
    pytest.param("_f = lambda self: self.current()\n", id="lambda-host"),
    pytest.param("_xs = [self.current() for _ in range(1)]\n", id="comprehension-host"),
    pytest.param("if self.current():\n    _x = 1\n", id="condition-host"),
    pytest.param("def outer(self):\n    def inner():\n        return self.current()\n"
                 "    return inner\n", id="nested-host"),
)
# lookup 等价替换 → 同一取键事实命中
_LOOKUP_BODIES = (
    pytest.param('def a(s):\n    return s["latest"]\n', "下标来源选择器", id="lookup-subscript"),
    pytest.param('def a(s):\n    return s.get("latest")\n', "取键来源选择器", id="lookup-get"),
    pytest.param(
        'def a(s):\n    return s.setdefault("latest", [])\n', "取键来源选择器", id="lookup-setdefault"),
    pytest.param('def a(s):\n    return getattr(s, "latest")\n', "取键来源选择器", id="lookup-getattr"),
    pytest.param(
        "import operator\ndef a(s):\n    return operator.getitem(s, \"latest\")\n",
        "取键来源选择器", id="lookup-operator-getitem"),
    pytest.param(
        'LATEST = "latest"\ndef a(s):\n    return s[LATEST]\n',
        "下标来源选择器", id="lookup-static-alias"),
    pytest.param(
        'def a(s, key):\n    return s.get(key) if key else None\n',
        None, id="lookup-dynamic-key-unproven-or-clean"),
)
# 旧 URL 边 → 任意宿主内同一键值关系命中
_URL_HOSTS = (
    pytest.param('M: dict = {"/api/project/save": "/api/v2/project/save"}\n', id="url-annassign"),
    pytest.param('def f():\n    return {"/api/x": "/api/v2/x"}\n', id="url-return"),
    pytest.param('D = {}\nD["/api/x"] = "/api/v2/x"\n', id="url-subscript-store"),
    pytest.param('def f(d):\n    d.update({"/api/x": "/api/v2/x"})\n', id="url-update"),
    pytest.param('G = lambda: {"/api/x": "/api/v2/x"}\n', id="url-lambda"),
    pytest.param("if True:\n    M = {\"/api/x\": \"/api/v2/x\"}\n", id="url-nested"),
)
# 配对正例（语义上不是敏感边）
_CLEAN_BODIES = (
    pytest.param('def doc():\n    """latest/current 只是诊断词。"""\n', id="clean-docstring-word"),
    pytest.param('A = {"/api/x": "/v1/x"}\nB = {"/x": "/api/v2/y"}\n', id="clean-separated-urls"),
    pytest.param('def a(state):\n    return state["current_phase"]\n', id="clean-state-data"),
    pytest.param("def get(self):\n    return self.current\n", id="clean-pure-self-current"),
    pytest.param("class Draft:\n    base_hash: str | None = None\n", id="clean-c07-declaration"),
    # ── 收尾波 8 负例的配对正例（同机制、合法形态＝零误报）────────────
    pytest.param(
        "def f(self):\n    callback = self.helper\n    return callback()\n",
        id="clean-alias-non-selector-call",
    ),
    pytest.param(
        'def a(s):\n    return s.__getitem__("current_phase")\n',
        id="clean-dunder-getitem-state-data",
    ),
    pytest.param(
        'def a(s):\n    return s.get("la" + "st_seen")\n',
        id="clean-concatenation-non-selector-key",
    ),
    pytest.param(
        'KEY = "latest"\nKEY = "phase"\n\n\ndef a(s):\n    return s.get(KEY)\n',
        id="clean-reassigned-key-last-static",
    ),
    pytest.param(
        'def f(mapping):\n    mapping["/docs"]: str = "/other"\n',
        id="clean-annotated-subscript-url",
    ),
    pytest.param(
        'def f():\n    return dict([("/api/x", "/v1/x")])\n',
        id="clean-dict-pair-sequence",
    ),
    pytest.param(
        'def f(m):\n    m.update([("/api/x", "/v1/x")])\n',
        id="clean-update-pair-sequence",
    ),
    pytest.param(
        'OLD = "/api/x"\nNEW = "/v1/x"\n\n\ndef f():\n    return {OLD: NEW}\n',
        id="clean-static-url-constants",
    ),
    # ── 退回补全：新绑定形态的配对正例（合法值同形态＝零误报）────────
    pytest.param(
        'OLD: str = "/api/x"\nNEW: str = "/v1/x"\n\n\ndef f():\n    return {OLD: NEW}\n',
        id="clean-annassign-url-constants",
    ),
    pytest.param(
        'KEY: str = "phase"\n\n\ndef a(s):\n    return s.get(KEY)\n',
        id="clean-annassign-selector-key",
    ),
    pytest.param(
        "def f(self):\n    callback: type = self.helper\n    return callback()\n",
        id="clean-annassign-alias-call",
    ),
    pytest.param(
        'KEY = "la"\nKEY += "st_seen"\n\n\ndef a(s):\n    return s.get(KEY)\n',
        id="clean-augassign-concat-key",
    ),
    pytest.param(
        'KEY = "latest"\nKEY -= 1\n\n\ndef a(s):\n    return s.get(KEY)\n',
        id="clean-augassign-nonadd-clears-binding",
    ),
    pytest.param(
        'OLD, NEW = "/api/x", "/v1/x"\n\n\ndef f():\n    return {OLD: NEW}\n',
        id="clean-tuple-unpack-url-constants",
    ),
    pytest.param(
        'GOOD, BAD = "phase", compute()\n\n\ndef a(s):\n    return s.get(GOOD)\n',
        id="clean-tuple-unpack-unknown-clears-all",
    ),
    pytest.param(
        'def a(s):\n    return s.get(KEY := "phase")\n',
        id="clean-walrus-literal-key",
    ),
    pytest.param(
        "def a(s):\n    return s.get(KEY := fetch())\n",
        id="clean-walrus-dynamic-key-unproven",
    ),
    # ── 退回补全：陈旧绑定清除正例（修复前红＝旧实现误报，如实记录）──
    pytest.param(
        'KEY = "latest"\nKEY = compute()\n\n\ndef a(s):\n    return s.get(KEY)\n',
        id="clean-stale-rebind-cleared",
    ),
    pytest.param(
        'KEY = "latest"\nfor KEY in range(1):\n    pass\n\n\ndef a(s):\n    return s.get(KEY)\n',
        id="clean-stale-loop-rebind-cleared",
    ),
    # ── 终局扩展：链式/星号形态配对正例（合法值同形态＝零误报）────────
    pytest.param(
        'A = B = "safe"\n\n\ndef a(s):\n    return s.get(A)\n',
        id="clean-chained-assign-get-key",
    ),
    pytest.param(
        'OLD = NEW = "/api/x"\n\n\ndef f():\n    return {OLD: NEW}\n',
        id="clean-chained-assign-url-edge",
    ),
    pytest.param(
        'FIRST, *REST = "phase", "other", "x"\n\n\ndef a(s):\n    return s.get(FIRST)\n',
        id="clean-starred-unpack-get-key",
    ),
    pytest.param(
        'OLD, *REST = "/api/x", "more"\n\n\ndef f():\n    return {OLD: "/v1/x"}\n',
        id="clean-starred-unpack-url-edge",
    ),
    # 链式/星号遇不可折叠值＝整句置未知（陈旧清除规则同族，不误报）
    pytest.param(
        'A = B = compute()\n\n\ndef a(s):\n    return s.get(A)\n',
        id="clean-chained-nonfoldable-cleared",
    ),
    pytest.param(
        'FIRST, *REST = "phase", compute()\n\n\ndef a(s):\n    return s.get(FIRST)\n',
        id="clean-starred-unknown-element-cleared-all",
    ),
)


def _judge(tmp_path: Path, body: str) -> tuple[str, tuple[str, ...]]:
    """合成登记模块（仓外树）→ hash_hygiene 直判（既有函数驱动）。"""
    root = tmp_path / "repo"
    module = root / _PROBE_MODULE
    module.parent.mkdir(parents=True, exist_ok=True)
    module.write_text(body, encoding="utf-8")
    (verdict,) = hygiene.hash_hygiene_checks([_PROBE_MODULE], root)
    return verdict[1], verdict[3]


@pytest.mark.parametrize("body", [c.values[0] for c in _CALLEE_BODIES])
def test_callee_position_invariant(tmp_path: Path, body: str) -> None:
    """self.current() 换任意纯宿主：来源选择器命中不变（宿主不是豁免通道）。"""
    status, hits = _judge(tmp_path, body)
    assert status == "fail" and hits, (status, hits)
    assert any("来源选择器" in hit for hit in hits), hits


@pytest.mark.parametrize(("body", "fragment", "case_id"),
                         [(c.values[0], c.values[1], c.id) for c in _LOOKUP_BODIES
                          if c.values[1] is not None])
def test_lookup_equivalence(tmp_path: Path, body: str, fragment: str, case_id: str) -> None:
    """lookup 归一：下标/方法/静态别名同键位同事实；接收者名无关。"""
    status, hits = _judge(tmp_path, body)
    assert status == "fail" and any(fragment in hit for hit in hits), (case_id, hits)


@pytest.mark.parametrize("body", [c.values[0] for c in _URL_HOSTS])
def test_url_edge_host_invariant(tmp_path: Path, body: str) -> None:
    """同一坏键值边包任意纯宿主：旧 URL 兼容映射命中不变。"""
    status, hits = _judge(tmp_path, body)
    assert status == "fail" and any("旧 URL 兼容映射" in hit for hit in hits), hits


@pytest.mark.parametrize("body", [c.values[0] for c in _CLEAN_BODIES])
def test_paired_positives_stay_clean(tmp_path: Path, body: str) -> None:
    """配对正例：诊断词/分离 URL/合法状态数据/纯 self.current/C-07 声明＝零命中。"""
    status, hits = _judge(tmp_path, body)
    assert (status, hits) == ("pass", ()), (status, hits)


# ── ④ CLI 链：官方模块内重定义（原四类整改探针的常驻形态）────────


def test_official_envelope_duplicate_cli(repo_copy: Path) -> None:
    """官方 error_catalog.py 内第二 ErrorEnvelope＝source exit 1 且卫生唯一失败。"""
    official = repo_copy / "core/waterprint/contracts/error_catalog.py"
    original = official.read_bytes()
    try:
        official.write_bytes(original + b"\n\nclass ErrorEnvelope:\n    pass\n")
        code, report = hf.run_source(repo_copy)
    finally:
        official.write_bytes(original)
    assert code == 1, (code, report)
    failed = {c["name"] for c in report["checks"] if c["status"] != "pass"}
    assert failed == {"hash_hygiene"}, failed
    joined = "\n".join(next(c for c in report["checks"] if c["name"] == "hash_hygiene")["hits"])
    assert "ErrorEnvelope 重定义" in joined, joined


# ── ⑤ 五波 F2 物化语义证人（直驱折叠核；对中性值断言折叠结果，不经 CLI）──

fold = importlib.import_module("wp1_closure_static_fold")
_Occ = collections.namedtuple("_Occ", "node parent field index lineno")


def _collect(tree: ast.Module) -> list:
    """出现点表（文档序全子树，形状同判定件；测试自持，不触私有面）。"""
    out: list = []

    def visit(node: ast.AST, parent: ast.AST | None, field: str, index: int) -> None:
        out.append(_Occ(node, parent, field, index, getattr(node, "lineno", 0)))
        for name, value in ast.iter_fields(node):
            if isinstance(value, ast.AST):
                visit(value, node, name, 0)
            elif isinstance(value, list):
                for position, item in enumerate(value):
                    if isinstance(item, ast.AST):
                        visit(item, node, name, position)

    visit(tree, None, "", 0)
    return out


def _value(body: str, name: str):
    """中性值直读：合成体物化终态表的值视图（推不出=None；不执行代码）。"""
    table = fold.static_bindings(_collect(ast.parse(body)))
    return fold.resolve_static(ast.Name(id=name), table, 0)


def test_fold_neutral_snapshot_and_depth() -> None:
    """蓝/绿中性例与深度边界：直接读名共用终态表（两次读 K 均绿），绑定副本
    取绑定时刻快照（A＝蓝）；三跳可读四跳未知、二跳作 Add 子项可证三跳未知、
    折成值后三跳仍可读；未知重绑／前向未证名不能被后来赋值救活。"""
    body = ('K = "blue"\nA = K\nK = "green"\na1 = "cur"\na2 = a1\na3 = a2\na4 = a3\n'
            'a5 = a4\nx2 = a3 + "rent"\nx3 = a4 + "rent"\nm = "bl" + "ue"\n'
            'm1 = m\nm2 = m1\nm3 = m2\nm4 = m3\n')
    assert _value(body, "K") == "green"
    assert _value(body, "A") == "blue"
    assert _value(body, "a4") == "cur" and _value(body, "a5") is None
    assert _value(body, "x2") == "current" and _value(body, "x3") is None
    assert _value(body, "m3") == "blue" and _value(body, "m4") is None
    stale = 'KEY = "latest"\nKEY = make_key()\nA = K\nK = "latest"\n'
    assert (_value(stale, "KEY"), _value(stale, "A")) == (None, None)


def test_fold_selector_alias_origin_isolation(tmp_path: Path) -> None:
    """选择器别名：Ref 固定原属性出现点；同名属性两次出现各自隔离——命中定位
    在被消费的原点，未消费原点保持纯读豁免。"""
    body = ("class Audit:\n    def first(self):\n        callback = self.current\n"
            "        handler = self.current\n        return handler()\n")
    table = fold.static_bindings(_collect(ast.parse(body)))
    assert [(table[n].attr, table[n].origin_lineno) for n in ("callback", "handler")] \
        == [("current", 3), ("current", 4)]
    assert table["callback"].origin_id != table["handler"].origin_id
    status, hits = _judge(tmp_path, body)
    assert status == "fail" and len(hits) == 1
    assert ":4 " in hits[0] and ":3 " not in hits[0], hits


def test_fold_url_snapshot_and_pure_read(tmp_path: Path) -> None:
    """URL 两端快照：边取绑定时刻物化值（快照旧值仍禁）；重绑后的纯读不误报。"""
    snapshot = 'OLD = "/api/x"\nSNAP = OLD\nOLD = "/api/other"\ndef f():\n    return {SNAP: "/api/v2/x"}\n'
    assert _value(snapshot, "SNAP") == "/api/x"
    assert _value(snapshot, "OLD") == "/api/other"
    status, hits = _judge(tmp_path, snapshot)
    assert status == "fail" and len(hits) == 1, hits
    assert "旧 URL 兼容映射" in hits[0] and "'/api/x'" in hits[0], hits
    pure = 'OLD = "/api/x"\nNEW = "/api/v2/x"\nOLD = "/api/other"\ndef f():\n    return OLD, NEW\n'
    assert _judge(tmp_path, pure) == ("pass", ())


# ── ⑥ 六波机制见证（W5 复验 #1–#3；直驱既有入口取行为红，不以新符号导入失败充红）──


def test_r6_h_slice_proof(tmp_path: Path) -> None:
    """r6-h-slice-proof：已证 None 与动态同名下标——公开值视图两者皆 None（口径不变），
    物化表前者 FoldValue(None)、后者非值；卫生前者零命中、后者「未证明」定位命中。"""
    proven = 'current = None\ndef audit(sources):\n    return sources[current]\n'
    dynamic = 'current = make_key()\ndef audit(sources):\n    return sources[current]\n'
    assert (_value(proven, "current"), _value(dynamic, "current")) == (None, None)  # 公开口径不变
    proven_entry = fold.static_bindings(_collect(ast.parse(proven)))["current"]
    assert isinstance(proven_entry, fold.FoldValue) and proven_entry.text is None
    assert not isinstance(fold.static_bindings(_collect(ast.parse(dynamic)))["current"], fold.FoldValue)
    assert _judge(tmp_path / "proven", proven) == ("pass", ())
    status, hits = _judge(tmp_path / "dynamic", dynamic)
    assert status == "fail" and len(hits) == 1, hits
    assert "下标" in hits[0] and "'current'" in hits[0] and "未证明" in hits[0], hits


def test_r6_h_receiver_cost(tmp_path: Path) -> None:
    """r6-h-receiver-cost：三跳根可证（别名 getitem 命中）；绑定后再复制一步须续计、四跳根
    不产出可证 operator（别名与直接调用同判＝零命中）；绑定 .get 键位不要求模块根（命中）。"""
    head = 'import operator\nop1 = operator\nop2 = op1\nop3 = op2\nop4 = op3\n'
    call = 'def audit(sources):\n    return %s(sources, "current")\n'
    bound = ('a1 = sources\na2 = a1\na3 = a2\na4 = a3\nreader = a4.get\n'
             'def audit(sources):\n    return reader("current")\n')
    bodies = {
        "three": head + 'pick = op4.getitem\n' + call % "pick",
        "copied": head + 'pick = op4.getitem\nuse = pick\n' + call % "use",
        "four": head + 'op5 = op4\npick = op5.getitem\n' + call % "pick",
        "direct": head + 'op5 = op4\n' + call % "op5.getitem",
        "bound": bound,
    }
    for name, hit in (("three", "operator.getitem 键位 'current'"), ("bound", ".get 键位 'current'"),
                      ("copied", ""), ("four", ""), ("direct", "")):
        status, hits = _judge(tmp_path / name, bodies[name])
        if not hit:
            assert (status, hits) == ("pass", ()), (name, status, hits)
        else:
            assert status == "fail" and len(hits) == 1 and hit in hits[0], (name, status, hits)


def test_r6_h_selector_budget(tmp_path: Path) -> None:
    """r6-h-selector-budget：三层 selector 原属性调用/链中段仍可证（各一命中）；四层展开
    超限归未知（调用目标/链中段零命中）；纯读各层零命中。"""
    host = "class Audit:\n    def choose(self):\n        return %s\n"
    for name, expr, hit in (
        ("three_call", "(a := (b := (c := self.current)))()", True),
        ("four_call", "(a := (b := (c := (d := self.current))))()", False),
        ("three_mid", "(a := (b := (c := self.current))).value", True),
        ("four_mid", "(a := (b := (c := (d := self.current)))).value", False),
        ("three_read", "(a := (b := (c := self.current)))", False),
        ("four_read", "(a := (b := (c := (d := self.current))))", False),
    ):
        status, hits = _judge(tmp_path / name, host % expr)
        if hit:
            assert status == "fail" and len(hits) == 1 and "来源选择器" in hits[0], (name, hits)
        else:
            assert (status, hits) == ("pass", ()), (name, status, hits)
