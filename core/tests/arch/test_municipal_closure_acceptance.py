"""架构门禁镜像：municipal 闭包 acceptance 判定链（S5c 实装——outcome/计数/nodeid 基线 fail-closed）。

输入:  scripts/wp1_closure_acceptance.py＋scripts/check_municipal_closure.py
       ＋tmp_path 合成 JUnit XML 与合成基线（夹具绝不向仓内写文件）
输出:  断言结果（正例双执行器 JUnit 全 pass；反例矩阵：少收、错收、skip
       冒充 passed、failure、零收集、null 基线、基线缺失均拒；真实仓未
       批准基线 fail-closed〔U-4〕；CLI 判定名与 summary 现态）
"""

# ══════════════════════════════════════════════════════════════════
# 规格（WP1-b1 S5c，2026-12-04；implementation-plan §7.3；U-4）：
#   ① 正例：合成基线 3 nodeid（core/server 两执行器混合前缀形态）＋
#     合成 JUnit 分列两件（core.xml 2＋server.xml 1）→ 全判定 pass、
#     exit 0、summary 无 not_implemented。
#   ② 反例矩阵（每个反例＝判定面必须红的形态——判定实现漏检即本件红，
#     承担缺陷检出；接线前骨架态的红＝AttributeError 不计）：
#     少收（2/3）／错收（多 1 未批准）／skip 冒充 passed／failure／
#     零收集（tests==0）／null 基线（空文件）／基线缺失（不可读）。
#   ③ 真实仓 fail-closed：真实基线路径（§7.3 人审批准前不存在）＋可读
#     合成 JUnit → exit 1、acceptance_baseline_present fail——未批准
#     nodeid 基线时真实 acceptance 不得通过。基线经 S7a 人审批准后，
#     本例过渡为「批准基线在场→正向对照」形态（wheel/image 过渡先例）。
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
from types import ModuleType

import pytest

pytestmark = pytest.mark.arch

REAL_BASELINE = "core/tests/arch/wp1_acceptance_baseline.txt"
BASELINE_NAME = "wp1_acceptance_baseline.txt"
# 合成基线：3 条 nodeid（两执行器混合前缀形态——core 相对 core/、server 相对 server/）
BASELINE_NODEIDS = (
    "tests/arch/test_demo.py::test_alpha",
    "tests/arch/test_demo.py::test_beta[param-1]",
    "../core/tests/server_contracts/test_demo.py::test_gamma",
)


def _load_fixtures() -> ModuleType:
    """共用助手单一来源装载（importlib 路径加载——既有闭包测试先例同款）。"""
    path = Path(__file__).resolve().parent / "municipal_closure_fixtures.py"
    spec = importlib.util.spec_from_file_location("municipal_closure_fixtures", path)
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


_FIXTURES = _load_fixtures()
closure = _FIXTURES.closure
run = _FIXTURES.run
checks = _FIXTURES.checks


def good_cases() -> list[tuple[str, str, str | None]]:
    """正向 3 例：(file, name, outcome=None=passed)。"""
    return [
        ("tests/arch/test_demo.py", "test_alpha", None),
        ("tests/arch/test_demo.py", "test_beta[param-1]", None),
        ("../core/tests/server_contracts/test_demo.py", "test_gamma", None),
    ]


def make_junit(path: Path, cases: list[tuple[str, str, str | None]], *, tests: int | None = None) -> Path:
    """合成 pytest JUnit XML；tests=None 时属性＝用例数（可注入 0/谎报）。"""
    rows = "".join(
        f'<testcase classname="synthetic" name="{name}" file="{file_}">'
        + ("" if outcome is None else f"<{outcome} message='synthetic'/>")
        + "</testcase>"
        for file_, name, outcome in cases
    )
    declared = len(cases) if tests is None else tests
    path.write_text(
        '<?xml version="1.0" encoding="utf-8"?>\n<testsuites>'
        f'<testsuite name="pytest" tests="{declared}">{rows}</testsuite>'
        "</testsuites>\n",
        encoding="utf-8",
    )
    return path


def make_baseline(path: Path, nodeids: tuple[str, ...] = BASELINE_NODEIDS) -> Path:
    """合成基线（# 注释行＝人审批注载体；空行允许）。"""
    path.write_text("# 合成基线（测试夹具）\n\n" + "\n".join(nodeids) + "\n", encoding="utf-8")
    return path


def acceptance_argv(tmp_path: Path, *, core: Path, server: Path, baseline: str | Path) -> list[str]:
    return [
        "acceptance", "--junit", str(core), "--junit", str(server),
        "--require-complete-baseline", str(baseline),
    ]


def test_positive_two_runner_junits_pass(tmp_path: Path) -> None:
    """正例：双执行器 JUnit 分列＋3 nodeid 基线 → 全判定 pass、exit 0。"""
    core = make_junit(tmp_path / "core.xml", good_cases()[:2])
    server = make_junit(tmp_path / "server.xml", good_cases()[2:])
    baseline = make_baseline(tmp_path / BASELINE_NAME)
    proc = run(acceptance_argv(tmp_path, core=core, server=server, baseline=baseline))
    assert proc.returncode == 0, proc.stdout
    report = json.loads(proc.stdout)
    assert set(checks(report)) == {
        "junit_readable:" + str(core), "junit_readable:" + str(server),
        "acceptance_baseline_present", "junit_outcomes_all_passed",
        "junit_counts_vs_baseline", "nodeid_baseline_match",
    }
    assert (report["status"], report["exit_code"], report["summary"]) == (
        "pass", 0, {"fail": 0, "not_implemented": 0, "pass": 6})
    assert report["not_run"] == []


def _negative_case(name: str, tmp_path: Path) -> tuple[list[str], dict, str]:
    """反例矩阵行 → (argv, 期望失败的判定命中片段, 期望红的判定名)。"""
    core = tmp_path / f"{name}-core.xml"
    server = tmp_path / f"{name}-server.xml"
    baseline = make_baseline(tmp_path / f"{name}-baseline.txt")
    if name == "missing_collection":  # 少收：JUnit 只收 2/3（基线 nodeid 消失）
        make_junit(core, good_cases()[:2])
        make_junit(server, [])
        return (acceptance_argv(tmp_path, core=core, server=server, baseline=baseline),
                "nodeid_baseline_match", "少收")
    if name == "extra_collection":  # 错收：JUnit 多收 1 条未批准 nodeid
        make_junit(core, good_cases()[:2])
        make_junit(server, [("../core/tests/server_contracts/test_demo.py", "test_rogue", None)])
        return (acceptance_argv(tmp_path, core=core, server=server, baseline=baseline),
                "nodeid_baseline_match", "错收")
    if name == "skipped_as_passed":  # skip 冒充 passed：skipped 子元素
        make_junit(core, [("tests/arch/test_demo.py", "test_alpha", None),
                          ("tests/arch/test_demo.py", "test_beta[param-1]", "skipped")])
        make_junit(server, good_cases()[2:])
        return (acceptance_argv(tmp_path, core=core, server=server, baseline=baseline),
                "junit_outcomes_all_passed", "skip")
    if name == "failure_case":  # failure 子元素
        make_junit(core, good_cases()[:2])
        make_junit(server, [("../core/tests/server_contracts/test_demo.py", "test_gamma", "failure")])
        return (acceptance_argv(tmp_path, core=core, server=server, baseline=baseline),
                "junit_outcomes_all_passed", "failure")
    if name == "zero_collection":  # 零收集：tests==0 且无 testcase
        make_junit(core, [], tests=0)
        make_junit(server, good_cases()[2:])
        return (acceptance_argv(tmp_path, core=core, server=server, baseline=baseline),
                "junit_counts_vs_baseline", "零收集")
    if name == "null_baseline":  # null 基线：文件在但零 nodeid 行
        make_junit(core, good_cases()[:2])
        make_junit(server, good_cases()[2:])
        baseline.write_text("# 只有注释\n\n", encoding="utf-8")
        return (acceptance_argv(tmp_path, core=core, server=server, baseline=baseline),
                "acceptance_baseline_present", "null")
    raise AssertionError(name)


@pytest.mark.parametrize("name", [
    "missing_collection", "extra_collection", "skipped_as_passed",
    "failure_case", "zero_collection", "null_baseline",
])
def test_negative_fixtures_fail_closed(name: str, tmp_path: Path) -> None:
    """反例矩阵：每个反例恰使期望判定红、整体 exit 1（判定漏检即本例红）。"""
    argv, check_name, fragment = _negative_case(name, tmp_path)
    proc = run(argv)
    assert proc.returncode == 1, proc.stdout
    report = json.loads(proc.stdout)
    assert report["status"] == "fail"
    check = checks(report)[check_name]
    assert check["status"] == "fail" and any(
        fragment in hit for hit in check["hits"]
    ), (check_name, check["hits"])
    if name == "null_baseline":  # 基线不可用 → 三项比对登记未执行（不冒充通过）
        assert len(report["not_run"]) == 3


def test_missing_baseline_input_fails(tmp_path: Path) -> None:
    """基线文件缺失：input fail＋三项比对登记未执行、exit 1。"""
    core = make_junit(tmp_path / "core.xml", good_cases()[:2])
    server = make_junit(tmp_path / "server.xml", good_cases()[2:])
    proc = run(acceptance_argv(tmp_path, core=core, server=server,
                               baseline=tmp_path / "absent.txt"))
    assert proc.returncode == 1, proc.stdout
    report = json.loads(proc.stdout)
    assert checks(report)["acceptance_baseline_present"]["status"] == "fail"
    assert len(report["not_run"]) == 3


def test_unreadable_junit_blocks_comparison(tmp_path: Path) -> None:
    """JUnit 不可读：readable fail、三项比对登记未执行（不冒充通过）。"""
    baseline = make_baseline(tmp_path / BASELINE_NAME)
    proc = run(acceptance_argv(tmp_path, core=tmp_path / "nope.xml",
                               server=tmp_path / "nope2.xml", baseline=baseline))
    assert proc.returncode == 1, proc.stdout
    report = json.loads(proc.stdout)
    readable = [c for n, c in checks(report).items() if n.startswith("junit_readable:")]
    assert len(readable) == 2 and all(c["status"] == "fail" for c in readable)
    assert len(report["not_run"]) == 3


def test_class_scoped_nodeid_reconstruction(tmp_path: Path) -> None:
    """类段重建（junit_family=xunit1 真实形态）：classname 点分余段并入 nodeid。

    core 内类用例：classname=tests.report.test_anchors.TestCleanText、
    file=tests/report/test_anchors.py → nodeid 含 ::TestCleanText:: 段——
    与 --collect-only 输出同形态；server 形态（classname 空）不带类段。
    """
    nodeid = "tests/report/test_anchors.py::TestCleanText::test_pure_chinese_narrative_passes"
    baseline = make_baseline(tmp_path / BASELINE_NAME, (nodeid,))
    junit = tmp_path / "class.xml"
    junit.write_text(
        '<?xml version="1.0" encoding="utf-8"?>\n<testsuites>'
        '<testsuite name="pytest" tests="1">'
        '<testcase classname="tests.report.test_anchors.TestCleanText"'
        ' name="test_pure_chinese_narrative_passes"'
        ' file="tests/report/test_anchors.py"/>'
        "</testsuite></testsuites>\n",
        encoding="utf-8",
    )
    proc = run(["acceptance", "--junit", str(junit),
                "--require-complete-baseline", str(baseline)])
    assert proc.returncode == 0, proc.stdout
    report = json.loads(proc.stdout)
    assert checks(report)["nodeid_baseline_match"]["status"] == "pass"


def test_real_repo_without_approved_baseline_fails_closed(tmp_path: Path) -> None:
    """U-4：批准基线在场（2026-12-09 U-4 落盘）＋不匹配 JUnit → acceptance exit 1。

    【演化记录】S5c 原例＝批准前基线不存在→acceptance_baseline_present fail；
    基线经 §7.3 三步人审批准（U-4，2026-12-09）后，按本 docstring 预埋说明
    过渡为「批准基线在场→正向对照」：合成 JUnit 与真实批准基线（1886 条）
    不匹配——基线在场 pass，但计数与 nodeid 对照 fail，整体仍 exit 1
    （fail-closed 语义不变：任一 nodeid 消失或计数差均拒绝）。
    函数名保留历史（nodeid 已冻结入批准基线，改名即基线作废——C-22）。
    """
    core = make_junit(tmp_path / "core.xml", good_cases()[:2])
    server = make_junit(tmp_path / "server.xml", good_cases()[:2])
    proc = run(acceptance_argv(tmp_path, core=core, server=server, baseline=REAL_BASELINE))
    assert proc.returncode == 1, proc.stdout
    report = json.loads(proc.stdout)
    verdicts = checks(report)
    assert verdicts["acceptance_baseline_present"]["status"] == "pass"
    assert verdicts["junit_counts_vs_baseline"]["status"] == "fail"
    assert verdicts["nodeid_baseline_match"]["status"] == "fail"
    assert len(report["not_run"]) == 0
