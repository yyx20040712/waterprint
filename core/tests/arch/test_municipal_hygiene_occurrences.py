"""架构门禁镜像（H）：AST 语义域——先收集出现点，再按表达式角色裁决。

输入:  scripts/check_municipal_closure.py source 子命令（仓副本完整 CLI 链）
       ＋登记扫描模块（staleness.py）的受控改写
输出:  断言结果（原文件正控 exit 0；选择器作被调/取键位、return 内旧 URL
       映射三个假绿断言 真实 exit 1 且 hash_hygiene 是唯一失败检查）；夹具
       只改仓副本，绝不写主仓
"""

# ══════════════════════════════════════════════════════════════════
# 规格（WP1-b1 S5 整改第二波，2026-12-04；S5 收尾波 2026-12-05；设计 §4/§5）：
#   本件是 M4 的常驻执法镜像。敏感边是键/值、调用目标或 lookup-key 的性质
#   而非外层语句的性质：同一可识别表达式放进任何纯宿主，命中不变。① 正
#   控：原登记模块 source exit 0。② 常驻负例（r699 假绿＋收尾波复验 8 探
#   针一一对应）：self.current() 作被调、.get("latest") 的取键位、return
#   内旧→v2 dict、self.current 经别名成调用目标、显式 __getitem__ 取键、
#   字面拼接键、同名重赋值取末次静态值、AnnAssign 下标写、dict/update 静
#   态对序列、静态常量 URL 边、AnnAssign/AugAssign/元组解包/walrus 绑定
#   形态（主控对抗探针 ctl-* 一一对应）、链式赋值与星号解包（主控 v3 终
#   局扩展）——hash_hygiene 必须命中该行，且是报告唯一失败检查（不让别
#   的失败替它变绿）。③ 每例配对正例（合法代码零误报）；陈旧绑定清除正
#   例（重绑不可折叠即清除——修复前红＝旧实现按陈旧值误报，如实记录）。
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

import importlib
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.arch

REPO_ROOT = Path(__file__).resolve().parents[3]
SOURCE_ENTRIES = (
    "waterprint.contracts.canonical_json",
    "waterprint.contracts.preimages_design",
    "waterprint.contracts.preimages_context",
    "waterprint.contracts.derived_preimages",
    "waterprint.contracts.run_fingerprint",
    "waterprint.contracts.request_fingerprint",
    "waterprint.contracts.idempotency_conditional_save",
    "waterprint.contracts.result_fingerprints",
    "waterprint.contracts.source_set",
    "waterprint.contracts.staleness",
    "waterprint.registry.municipal",
    "waterprint.registry.municipal_package",
    "waterprint.registry.municipal_design_revision",
    "waterprint.registry.quantity_policies",
    "waterprint_server.services.openapi_catalog",
    "waterprint_server.services.openapi_schema",
)
ENTRY_MODULE = Path("core/waterprint/contracts/staleness.py")
_IGNORE = shutil.ignore_patterns(
    ".git", ".venv", "node_modules", "__pycache__", ".pytest_cache", "dist",
)


@pytest.fixture(scope="module")
def repo_copy(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """基线仓副本（完整 CLI 链用）：复制整仓，十六入口 source 应 exit 0。"""
    root = tmp_path_factory.mktemp("hygiene-repo") / "repo"
    shutil.copytree(REPO_ROOT, root, ignore=_IGNORE)
    return root


def _stdlib_python() -> str:
    """基座解释器（venv 外系统 Python）。"""
    base = getattr(sys, "_base_executable", "")
    return base if base and Path(base).is_file() else sys.executable


def _run_source(repo: Path) -> tuple[int, dict]:
    """仓副本上跑十六入口 source 子命令（原 CLI 链，子进程隔离）。"""
    args = [
        _stdlib_python(), "-I", str(repo / "scripts/check_municipal_closure.py"), "source",
    ]
    for name in SOURCE_ENTRIES:
        args += [f"--entry={name}"]
    args += [
        "--registry-version=municipal-structure-1.0",
        "--openapi=api-contracts/openapi.json",
        "--data-root=data/municipal",
        "--release-manifest=deploy/municipal-release-manifest.json",
    ]
    proc = subprocess.run(
        args, cwd=repo, capture_output=True, text=True, encoding="utf-8",
        errors="replace", check=False, timeout=300,
    )
    return proc.returncode, json.loads(proc.stdout)


# ── ① 正控 ────────────────────────────────────────────────────────


def test_hygiene_positive_control(repo_copy: Path) -> None:
    """原登记模块（未改写）＝十六入口 source exit 0。"""
    code, report = _run_source(repo_copy)
    assert (code, report["status"]) == (0, "pass"), report


# ── ② 常驻负例（M4 假绿一一对应）─────────────────────────────────

# (nodeid 后缀, 追加体, 命中必须同时含有的片段)
CASES = (
    pytest.param(
        "class Audit:\n    def choose(self):\n        return self.current()\n",
        ("latest/current 来源选择器",),
        id="selector-call-self-current",
    ),
    pytest.param(
        'def audit(sources):\n    return sources.get("latest")\n',
        ("latest", "取键"),
        id="selector-key-get",
    ),
    pytest.param(
        'def audit():\n    return {"/api/project/save": "/api/v2/project/save"}\n',
        ("旧 URL 兼容映射",),
        id="url-edge-in-return",
    ),
    # ── 收尾波复验 8 探针（rework2 §3.1/§3.2 一一对应）────────────────
    pytest.param(
        "class Audit:\n    def choose(self):\n        callback = self.current\n"
        "        return callback()\n",
        ("latest/current",),
        id="selector-alias-call-self-current",
    ),
    pytest.param(
        'def audit(sources):\n    return sources.__getitem__("latest")\n',
        ("latest", "取键"),
        id="selector-explicit-dunder-getitem",
    ),
    pytest.param(
        'def audit(sources):\n    return sources.get("la" + "test")\n',
        ("latest",),
        id="selector-literal-concatenation-key",
    ),
    pytest.param(
        'KEY = "other"\nKEY = "latest"\n\n\ndef audit(sources):\n    return sources.get(KEY)\n',
        ("latest",),
        id="selector-reassigned-static-key",
    ),
    pytest.param(
        'def audit(mapping):\n    mapping["/api/project/save"]: str = "/api/v2/project/save"\n',
        ("旧 URL 兼容映射",),
        id="url-annotated-subscript",
    ),
    pytest.param(
        'def audit():\n    return dict([("/api/project/save", "/api/v2/project/save")])\n',
        ("旧 URL 兼容映射",),
        id="url-dict-pair-sequence",
    ),
    pytest.param(
        'def audit(mapping):\n    mapping.update([("/api/project/save", "/api/v2/project/save")])\n',
        ("旧 URL 兼容映射",),
        id="url-update-pair-sequence",
    ),
    pytest.param(
        'OLD = "/api/project/save"\nNEW = "/api/v2/project/save"\n\n\ndef audit():\n'
        "    return {OLD: NEW}\n",
        ("旧 URL 兼容映射",),
        id="url-static-constants",
    ),
    # ── 退回补全（主控对抗探针 ctl-*：绑定形态不完备，代码体原样）────
    pytest.param(
        'OLD: str = "/api/project/save"\nNEW: str = "/api/v2/project/save"\n'
        "def audit():\n    return {OLD: NEW}\n",
        ("旧 URL 兼容映射",),
        id="ctl-ast-annassign-url-constants",
    ),
    pytest.param(
        'KEY: str = "latest"\ndef audit(sources):\n    return sources.get(KEY)\n',
        ("latest", "取键"),
        id="ctl-ast-annassign-selector-key",
    ),
    pytest.param(
        "class Audit:\n    def choose(self):\n        callback: type = self.current\n"
        "        return callback()\n",
        ("latest/current",),
        id="ctl-ast-annassign-alias-call",
    ),
    pytest.param(
        'KEY = "la"\nKEY += "test"\ndef audit(sources):\n    return sources.get(KEY)\n',
        ("latest", "取键"),
        id="ctl-ast-augassign-selector-key",
    ),
    pytest.param(
        'OLD, NEW = "/api/project/save", "/api/v2/project/save"\ndef audit():\n'
        "    return {OLD: NEW}\n",
        ("旧 URL 兼容映射",),
        id="ctl-ast-tuple-unpack-url-constants",
    ),
    pytest.param(
        'def audit(sources):\n    return sources.get(KEY := "latest")\n',
        ("latest", "取键"),
        id="ctl-ast-walrus-selector-key",
    ),
    # ── 终局扩展（主控对抗探针 v3：链式赋值与星号解包，代码体原样）────
    pytest.param(
        'A = B = "latest"\ndef audit(sources):\n    return sources.get(A)\n',
        ("latest", "取键"),
        id="ctl-ast-chained-assign-selector",
    ),
    pytest.param(
        'FIRST, *REST = "latest", "other", "x"\ndef audit(sources):\n'
        "    return sources.get(FIRST)\n",
        ("latest", "取键"),
        id="ctl-ast-starred-unpack-selector",
    ),
)


@pytest.mark.parametrize(("body", "fragments"), CASES)
def test_hygiene_occurrence_probe(
    repo_copy: Path, body: str, fragments: tuple[str, ...]
) -> None:
    """常驻负例：仅换宿主位置的敏感表达式必须命中；hash_hygiene 是唯一失败。"""
    entry = repo_copy / ENTRY_MODULE
    original = entry.read_bytes()
    try:
        entry.write_bytes(original + b"\n" + body.encode("utf-8"))
        code, report = _run_source(repo_copy)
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
        code, report = _run_source(repo_copy)
    finally:
        official.write_bytes(original)
    assert code == 1, (code, report)
    failed = {c["name"] for c in report["checks"] if c["status"] != "pass"}
    assert failed == {"hash_hygiene"}, failed
    joined = "\n".join(next(c for c in report["checks"] if c["name"] == "hash_hygiene")["hits"])
    assert "ErrorEnvelope 重定义" in joined, joined
