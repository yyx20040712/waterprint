"""closure acceptance 子命令判定规则：JUnit 可读性、outcome 全通过、计数与完整 nodeid 基线双向恰等。

输入:  --junit（JUnit XML 路径×N）＋ --require-complete-baseline（批准的
       nodeid 基线文件；逐行一个完整 pytest nodeid，空行与 # 注释行允许）
输出:  Verdict 判定数据（junit_readable:<path>／acceptance_baseline_present／
       junit_outcomes_all_passed／junit_counts_vs_baseline／
       nodeid_baseline_match：名称/状态/详情/命中/排除/未执行；Check 包装
       与报告归 check_municipal_closure）
"""

# ══════════════════════════════════════════════════════════════════
# 规格（WP1-b1 S5c，2026-12-04；implementation-plan §7.3；U-4；
#   C-03 §7.6.1 拆件形态：入口只留编排与报告，判定规则归本模块）。纯标准库、
#   系统 Python 直跑；xml.etree 解析，不 import pydantic 与 waterprint 包。
#
# 【基线文件＝人审批准面】（U-4）wp1_acceptance_baseline.txt 由 §7.3 三步
#   人审流程生成与批准（草稿自 --collect-only -q，reviewer 核对后批准）；
#   批准前文件不存在——本判定件对其 fail-closed：缺失或 null（无任何
#   nodeid 行）即 fail 且三项比对登记未执行，真实 acceptance 绝不通过。
#   批准计数由基线行数派生（每行恰一 nodeid），判定件不消费
#   wp1/test-manifest.json（manifest 的 expected_collected_nodeids 草稿
#   回填与批准计数登记归 S7a 人审流程；S0 骨架登记名
#   junit_counts_vs_manifest 的实装判定名＝junit_counts_vs_baseline，
#   批准计数经人审后的承载载体＝基线文件）。
#
# 【判定链】逐条：
#   1 junit_readable:<path>：每件 JUnit 可解析；testcase 须带 file/name
#     属性、testsuite 的 tests 属性须为整数（畸形＝该件不可判定）；任一
#     件不可读/畸形 → 三项比对登记未执行（fail-closed，不冒充通过）。
#   2 acceptance_baseline_present：基线文件可读且非 null（≥1 条 nodeid
#     行）；缺失/不可解码/null 基线即 fail 且三项比对登记未执行。
#   3 junit_outcomes_all_passed：全部 testcase 的 outcome==passed；
#     <skipped/>/<failure>/<error> 子元素逐条命中（skip 冒充 passed
#     即拒——基线是「批准的应通过集」，非通过状态不得冒充）。
#   4 junit_counts_vs_baseline：Σ(testsuite tests 属性) == 基线行数
#     （零收集：任一件 tests==0 命中；计数差逐件命中 Σ 与期望值）。
#   5 nodeid_baseline_match：全部 JUnit 的 testcase nodeid 集合（双向）
#     == 基线集合——少收（基线有而 JUnit 无＝消失）、错收（JUnit 有而
#     基线无＝未批准用例）逐条命中。
#
# 【nodeid 重建口径】JUnit 须为 junit_family=xunit1 形态（§7.3 命令追加
#   `-o junit_family=xunit1`——xunit2 缺省族不带 file 属性，且 server 侧
#   `--noconftest` 跑 rootdir 外文件时 classname 为空，结构上无法重建
#   nodeid；S5c 实测事实）。重建规则：
#     nodeid = file 属性（rootdir 相对完整路径）+ "::" ＋ 类段（若有）
#     ＋ name 属性；
#   类段提取＝classname 点分形态以 file 去扩展名的点分形态为前缀时，
#   其尾部余段（core 内类用例：tests.report.test_anchors.TestCleanText →
#   tests/report/test_anchors.py::TestCleanText::name）；server 形态
#   classname 为空 → 无类段。file 缺失＝畸形（fail-closed）。基线草稿
#   （S7a）按同一重建机制生成——不猜 rootdir 归一，形态漂移即集合
#   不等＝红，由 §7.3 人审把关。
#
# 【失败纪律】任一命中即整项 fail；未执行项（JUnit 不可读、基线缺失/null）
#   绝不冒充通过（Verdict FAIL＋not_run 登记，detail 带具体原因，
#   wheel_readable 先例同款）。
#
# 【依赖】依赖方向单一：本模块 → wp1_closure_common（Verdict/_reason）；
#   全仓无循环 import、无函数内 import。自身私有助手：_NON_PASS、
#   _baseline_nodeids、_junit_cases、_nodeid、_outcome_hits、
#   _counts_hits、_match_hits。
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

import sys
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from wp1_closure_common import FAIL, PASS, Verdict, _reason  # noqa: E402

__all__ = ["acceptance_checks"]

_NON_PASS = frozenset({"skipped", "failure", "error"})
_DEFERRED_NAMES = ("junit_outcomes_all_passed", "junit_counts_vs_baseline", "nodeid_baseline_match")


def _baseline_nodeids(path: Path) -> tuple[list[str], str]:
    """读基线文件 → (nodeid 行列表, 失败原因)；成功时原因为空串。

    空行与 ``#`` 注释行跳过（人审批注载体）；非注释非空行即一条 nodeid。
    """
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        return [], f"不可读（{_reason(exc)}）"
    return [
        line.strip()
        for line in text.splitlines()
        if line.strip() and not line.strip().startswith("#")
    ], ""


def _nodeid(file_attr: str, classname: str | None, name: str) -> str:
    """JUnit testcase → 完整 nodeid：file＋类段（classname 余段）＋name。"""
    nodeid = f"{file_attr}::{name}"
    if classname:
        module_dotted = file_attr.removesuffix(".py").replace("/", ".")
        if classname.startswith(module_dotted + "."):
            tail = classname[len(module_dotted) + 1:]
            nodeid = f"{file_attr}::{tail}::{name}"
    return nodeid


def _junit_cases(path: Path) -> tuple[list[tuple[str, str]] | None, int, str]:
    """解析一件 JUnit → ((nodeid, outcome) 列表, 声明 tests 总数, 失败原因)。

    outcome＝passed，或首个 skipped/failure/error 子元素标签；nodeid 重建
    见规格头【nodeid 重建口径】（junit_family=xunit1 的 file 属性为必需）。
    畸形（不可解析、缺属性、tests 属性非整数）时列表为 None。
    """
    try:
        root = ET.parse(path).getroot()
    except (OSError, ET.ParseError) as exc:
        return None, 0, f"缺失或不可解析（{_reason(exc)}）"
    malformed: list[str] = []
    declared = 0
    for suite in root.iter("testsuite"):
        attr = suite.get("tests")
        if attr is None:
            continue
        try:
            declared += int(attr)
        except ValueError:
            malformed.append(f"tests 属性非整数：{attr!r}")
    cases: list[tuple[str, str]] = []
    for case in root.iter("testcase"):
        file_attr, name = case.get("file"), case.get("name")
        if not file_attr or name is None:
            malformed.append(
                f"testcase 缺 file/name 属性（JUnit 须为 junit_family=xunit1 形态）：{case.attrib}"
            )
            continue
        outcome = "passed"
        for child in case:
            if child.tag in _NON_PASS:
                outcome = child.tag
                break
        cases.append((_nodeid(file_attr, case.get("classname"), name), outcome))
    if malformed:
        return None, declared, "；".join(malformed[:5])
    return cases, declared, ""


def _deferred(first_reason: str) -> tuple[Verdict, ...]:
    """前序判定 fail 时三项比对的未执行登记（不冒充通过；detail 带具体原因）。"""
    return tuple(
        Verdict(name, FAIL, f"{first_reason}，本判定未执行", (), (), (f"{name}: {first_reason}",))
        for name in _DEFERRED_NAMES
    )


def acceptance_checks(
    junit_paths: tuple[Path, ...], baseline: Path
) -> tuple[Verdict, ...]:
    """acceptance 子命令判定链（fail-closed；见规格头逐条规则）。"""
    verdicts: list[Verdict] = []
    parsed: list[tuple[str, list[tuple[str, str]], int]] = []
    for path in junit_paths:
        cases, declared, reason = _junit_cases(path)
        label = f"junit_readable:{path}"
        if reason:
            verdicts.append(Verdict(label, FAIL, "JUnit 缺失、畸形或不可解析", (f"{path}: {reason}",), ()))
        else:
            verdicts.append(Verdict(
                label, PASS, f"testcase {len(cases)}（tests 属性合计 {declared}）", (), ()))
            parsed.append((str(path), cases or [], declared))
    nodeids, baseline_reason = _baseline_nodeids(baseline)
    if baseline_reason or not nodeids:
        detail = baseline_reason or "null 基线（无任何已批准 nodeid 行——未批准基线不得通过，U-4）"
        verdicts.append(Verdict("acceptance_baseline_present", FAIL, detail, (f"{baseline}: {detail}",), ()))
        reason = baseline_reason or "null 基线"
        if parsed:
            reason = f"基线不可用（{reason}）"
        else:
            reason = f"JUnit 与基线均不可判定（{reason}）"
        return (*verdicts, *_deferred(reason))
    verdicts.append(Verdict(
        "acceptance_baseline_present", PASS, f"nodeid {len(nodeids)}（空行与注释行不计）", (), ()))
    if not parsed:
        return (*verdicts, *_deferred("全部 JUnit 不可判定"))
    outcomes = _outcome_hits(parsed)
    verdicts.append(Verdict(
        "junit_outcomes_all_passed", FAIL if outcomes else PASS,
        f"outcome 全通过检查（{sum(len(c) for _, c, _ in parsed)} 例）",
        tuple(outcomes), ()))
    counts = _counts_hits(parsed, len(nodeids))
    verdicts.append(Verdict(
        "junit_counts_vs_baseline", FAIL if counts else PASS,
        f"Σ(tests 属性) {sum(d for _, _, d in parsed)} 对照基线行数 {len(nodeids)}"
        + ("；任一件 tests==0＝零收集" if any(d == 0 for _, _, d in parsed) else ""),
        tuple(counts), ()))
    mismatch = _match_hits(parsed, nodeids)
    verdicts.append(Verdict(
        "nodeid_baseline_match", FAIL if mismatch else PASS,
        "nodeid 集合双向恰等（少收/错收逐条命中）", tuple(mismatch), ()))
    return tuple(verdicts)


def _outcome_hits(parsed: list[tuple[str, list[tuple[str, str]], int]]) -> list[str]:
    """非 passed 的 testcase 逐条命中（skip 冒充 passed 即拒）。"""
    return [
        f"{source}: {nodeid} 状态 {outcome}（非 passed）"
        for source, cases, _ in parsed
        for nodeid, outcome in cases
        if outcome != "passed"
    ]


def _counts_hits(parsed: list[tuple[str, list[tuple[str, str]], int]], expected: int) -> list[str]:
    """Σ(tests 属性) 对照基线行数；零收集（任一件 0）与计数差逐条命中。"""
    hits: list[str] = []
    for source, cases, declared in parsed:
        if declared == 0:
            hits.append(f"{source}: tests==0（零收集防护）")
        if declared != len(cases):
            hits.append(f"{source}: tests 属性 {declared} 与 testcase 数 {len(cases)} 不符")
    total = sum(declared for _, _, declared in parsed)
    if total != expected:
        hits.append(f"Σ(tests 属性)={total} 基线行数={expected}（计数差）")
    return hits


def _match_hits(parsed: list[tuple[str, list[tuple[str, str]], int]], expected: list[str]) -> list[str]:
    """nodeid 集合双向恰等：消失（少收）与多出（错收）逐条命中。"""
    actual = {nodeid for _, cases, _ in parsed for nodeid, _ in cases}
    baseline = set(expected)
    missing = sorted(baseline - actual)
    extra = sorted(actual - baseline)
    return [
        *(f"基线 nodeid 未被 JUnit 收集（少收）：{nodeid}" for nodeid in missing),
        *(f"JUnit nodeid 不在基线（错收/未批准）：{nodeid}" for nodeid in extra),
    ]
