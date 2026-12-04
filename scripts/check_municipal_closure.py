"""municipal 新主干闭包门禁：source/wheel/image/acceptance 四子命令 fail-closed 扫描。

输入:  source=--entry×N/--registry-version/--openapi/--data-root/--release-manifest
       [--registry-snapshot]；wheel=--wheel/--require-no-mine-content；
       image=--image/--require-no-mine-content；
       acceptance=--junit×N/--require-complete-baseline
输出:  JSON 报告（stdout：status、逐项 checks〔命中/排除〕、扫描起点、未执行项）
       + 退出码 EXIT_OK=0 全部通过；EXIT_FAIL=1 存在 fail；EXIT_BLOCKED=2 存在
       not_implemented 或输入缺失/不可解析（未执行项绝不冒充通过）
"""

# ══════════════════════════════════════════════════════════════════
# 规格（WP1-b1 S0 骨架，2026-11-23；registry-boundary §4.2～§4.3、
# implementation-plan §7）：U-5 严格口径——新主干 wheel/OCI 契约制品/发布
# 清单不含矿井水功能代码、数据、测试或验收条目，不允许 dormant bytes
# （不可达但物理存在）作放宽口径。
#
# 【四子命令】source=自显式入口递归 AST import 闭包+24 类结构注册目录+
#   OpenAPI/data/发布清单；wheel=archive 成员/RECORD/Python·JSON·YAML 文本
#   结构；image=各层文件与 whiteout；acceptance=精确 nodeid 全集对照批准
#   基线（防参数化用例消失即假绿）。
#
# 【S0 落地面】参数框架；fail-closed 报告结构（Check/Report）；输入校验
#   （缺失/不可解析记 fail）；source 的 AST import 闭包遍历
#   （import_closure——机制起步：只展开、不判定）。判定规则——禁入模块
#   集、结构目录比对、OpenAPI 段、数据引用、wheel/image 文本扫描、
#   nodeid 基线——逐项登记 not_implemented，归实现批 S1（source）、S5
#   （wheel/image）、S7c（acceptance）。在此之前任何子命令都不可能退出
#   EXIT_OK：未执行项不得写成通过。
#
# 【S3b 落地面】（主控裁定 C-11）source 的 registry_catalog（24 类结构注册
#   目录 ↔ 独立快照全等＋manifest/登记文件/结构形状）与 data_package（数据
#   包文件清单恰等＋禁入令牌）接线 wp1_closure_registry，为 pass/fail 实检；
#   运行期 actual_dependency_index 归 WP3，记入 data_package 的 excluded。
#   可选 --registry-snapshot 覆盖独立快照路径（缺省＝契约向量件，§7.2
#   命令形状不变）；缺省下 source 余 openapi_v2_section（S4）、
#   release_manifest_rules（S5）保持 not_implemented。
#
# 【S4a2 落地面】（C-13 第 7 条，主控裁定方案 b 与再拆裁定）registry_catalog
#   与 data_package 两项判定拆为判定模块：判定基座（Verdict、严格 JSON 解析、
#   JSON Pointer、登记路径助手）在 wp1_closure_common；结构文件形状与独立快照
#   全等段在 wp1_closure_registry_structure；manifest 形状与版本、登记文件与
#   registry_catalog 编排在 wp1_closure_registry；data_package 在
#   wp1_closure_data_package。两项判定的编排函数 registry_data_checks（manifest
#   读一次、两项共用）自 wp1_closure_registry 迁入本入口——依 C-03 §7.6.1
#   「入口只留编排与报告」。依赖方向单一：入口 → wp1_closure_registry／
#   wp1_closure_data_package → wp1_closure_registry_structure／
#   wp1_closure_common → （无）。全仓无循环 import、无函数内 import。本入口以
#   私有名取用 wp1_closure_common 的 _read_json 与 _MANIFEST（同目录兄弟模块
#   间的私有 import，先例见下方 wp1_closure_sources._is_entry_module）。
#   run_source 的调用点不变。
#
# 【S4c 落地面】（2026-11-25 主控批复 Q4）source 的 openapi_v2_section 接线
#   scripts/wp1_closure_openapi.py：判定面＝C-14 冻结面字面期望（openapi
#   3.1.1／info 2.0.0；v2 路径恰 32／操作恰 37；驼峰 operationId 恰 37 且
#   全局唯一；securitySchemes 恰 {httpBearer, sseTokenQuery} 且 v2 37 操作
#   全声明 security（单 35＋双 2）；v2 tag 恰 9 名；v2 全部 4xx/5xx 响应引
#   ErrorEnvelope；base_hash/latest 扫描面限定 /api/v2 段内）。run_source 在
#   openapi input_present 后消费其 Verdict（Check 包装＋not_run 透传，形态
#   同 registry_data_checks 两项）；入库件缺失/不可解析由判定模块 fail-closed
#   （fail＋not_run「逐面比对未执行」）。exit 语义不变：release_manifest_rules
#   （S5）保持 not_implemented=1 仍 exit 2。
#
# 【S5a 落地面】（2026-12-04）source 的 release_manifest_rules 接线
#   scripts/wp1_closure_release_manifest.py：发布清单正允许清单逐规则比对
#   （schema/status/artifact 身份/摘要槽空态/entries≡闭包双向恰等/
#   allowlist 包含/public_modules 解析∈entries/包根 shim∈entries/输入槽
#   path＋sha256 篡改即拒）。deploy/municipal-release-manifest.json 同批
#   自骨架填实（status="prepared"＝S5b 构建前合法空态：digests 三槽与
#   artifact.version/image_ref 必须空串——不得虚构摘要）；entries＝16 入口
#   闭包 55 文件实态。prepare_municipal_context.py 消费同一判定面（单源）
#   ——清单外输入在两个消费点均被拒。闭包未展开（入口不可解析）时该项
#   登记 not_implemented＋not_run（fail-closed）。16 入口现态 exit 0。
#
# 【S5b 落地面】（2026-12-04）wheel/image 子命令判定实装（_deferred 登记
#   移除，判定规则归判定模块，入口只留编排）：
#   wheel=wp1_closure_wheel（wheel_readable/archive_members 成员冻结面/
#   record_integrity/text_content 禁入令牌扫描＋可选 --release-manifest 的
#   wheel_closure_equality 与 wheel_digest_reconciliation——released 态对
#   账 digests.wheel_sha256）；
#   image=wp1_closure_image（docker save 经本地 daemon 导出至 ~/.cache，
#   image_layers 顶层冻结面/image_whiteouts 白出零容忍/image_text_content
#   逐层令牌扫描/image_config 无 Cmd·Entrypoint·执行层＋可选
#   --release-manifest 的 image_artifact_presence 登记面恰等与
#   image_digest_reconciliation 三槽对账——镜像内 context-manifest/wheel
#   字节＋docker inspect .Id）。两处对账落实 s5a proposal §7 口径：released
#   摘要值与构建物的对账归 wheel/image 面；§7.2 构建期命令（无清单参数）
#   形状不变。
#
# 【S5c 落地面】（2026-12-04）acceptance 子命令判定实装：接线
#   scripts/wp1_closure_acceptance.py（唯一公开名 acceptance_checks；
#   junit_readable×N／acceptance_baseline_present／junit_outcomes_all_passed／
#   junit_counts_vs_baseline／nodeid_baseline_match——skip 冒充 passed、
#   零收集、null 基线、少收、错收均 fail-closed）。基线文件＝§7.3 三步
#   人审批准面（U-4：批准前不存在——真实 acceptance 不得通过，判定件
#   fail-closed）；批准计数由基线行数派生，判定件不消费 manifest（S0
#   骨架登记名 junit_counts_vs_manifest 的实装判定名＝
#   junit_counts_vs_baseline，见判定件规格头）。同批：无参缺省行为＝
#   manifest 驱动的 source 门（implementation-plan §4 run_gates 行；
#   16 入口与四选项字面写死 _DEFAULT_GATE_*，§7.2 显式命令形状不变），
#   run_gates 以无参 subprocess 调用即命中本门。
#
# 【报告口径】（registry §4.2）扫描必须同时报告命中、排除、扫描起点、
#   产物版本与未执行项；禁止只做 grep 后宣布合规。汇总态取
#   fail > not_implemented > pass；空检查集或存在未执行项即不得为 pass。
#
# 【闭包遍历口径】入口须是仓内具体模块（core/waterprint、server/
#   waterprint_server 两包根之下，裸包根不作入口）；解析到的模块连同其
#   运行期父包 __init__ 一并入闭包。import 语句与 from-import 基模块
#   必须解析到仓内模块，解析不到记 unresolved（fail）；`from X import
#   name` 的 X.name 解析不到文件只是 X 的属性（非子模块），不计；其余
#   顶层模块记 external（stdlib/三方，只登记不入闭包）。函数体内 import
#   （惰性导入，运行期可达）入闭包；`if TYPE_CHECKING:` 块内 import 属
#   静态面依赖、运行期不可达，不入闭包（U-5 禁 dormant bytes；
#   check_module_graph 规则①同口径）；闭包内文件不可解析记 errors。
#
# 【fail-closed】--entry/--junit 可重复且至少一项；缺参由 argparse 退出 2；
#   路径只做存在性/可解析性校验（越界与符号链接逃逸归 S5 的构建上下文
#   生成器）。纯标准库、系统 Python 直跑；YAML 解析如需经 core venv。
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

import argparse
import ast
import json
import sys
from dataclasses import dataclass, field
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
from wp1_closure_acceptance import acceptance_checks  # noqa: E402
from wp1_closure_common import _MANIFEST, Verdict, _read_json  # noqa: E402
from wp1_closure_data_package import data_package_check  # noqa: E402
from wp1_closure_image import image_checks  # noqa: E402
from wp1_closure_openapi import openapi_v2_section_check  # noqa: E402
from wp1_closure_release_manifest import release_manifest_check  # noqa: E402
from wp1_closure_registry import (  # noqa: E402
    DEFAULT_REGISTRY_SNAPSHOT,
    registry_catalog_check,
)
from wp1_closure_sources import (  # noqa: E402
    _is_entry_module,
    import_closure,
    source_verdict_checks,
)
from wp1_closure_wheel import wheel_checks  # noqa: E402

EXIT_OK, EXIT_FAIL, EXIT_BLOCKED = 0, 1, 2
PASS, FAIL, NOT_IMPLEMENTED = "pass", "fail", "not_implemented"
# 仓内 Python 包根 → 源码目录（其余顶层模块=stdlib/三方，不入闭包）
_PACKAGE_DIRS: dict[str, Path] = {
    "waterprint": REPO / "core" / "waterprint",
    "waterprint_server": REPO / "server" / "waterprint_server",
}
# ── 默认 source 门（S5c：run_gates 以无参 subprocess 调用本脚本＝缺省行为
#    即 manifest 驱动的 source 门，implementation-plan §4 run_gates 行）。
#    字面期望写死模块内（wp1_closure_openapi 的 C-14 冻结面先例；不取自
#    TOML/产品代码生成）；显式 §7.2 命令形状不变。
_DEFAULT_GATE_ENTRIES: tuple[str, ...] = (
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
_DEFAULT_GATE_OPTIONS: tuple[str, ...] = (
    "--registry-version=municipal-structure-1.0",
    "--openapi=api-contracts/openapi.json",
    "--data-root=data/municipal",
    "--release-manifest=deploy/municipal-release-manifest.json",
)


@dataclass(frozen=True)
class Check:
    """单项检查：status∈{pass, fail, not_implemented}；hits=命中；excluded=排除项。"""

    name: str
    status: str
    detail: str = ""
    hits: tuple[str, ...] = ()
    excluded: tuple[str, ...] = ()


@dataclass
class Report:
    """fail-closed 报告：汇总态 fail > not_implemented > pass；空检查集=拒绝。"""

    subcommand: str
    inputs: dict[str, object]
    checks: list[Check] = field(default_factory=list)
    not_run: list[str] = field(default_factory=list)

    def add(self, check: Check) -> None:
        self.checks.append(check)

    @property
    def status(self) -> str:
        """汇总态：任一 fail→fail；空集/有未执行项/任一非 pass→not_implemented；否则 pass。"""
        statuses = {check.status for check in self.checks}
        if FAIL in statuses:
            return FAIL
        if not self.checks or self.not_run or statuses != {PASS}:
            return NOT_IMPLEMENTED
        return PASS

    @property
    def exit_code(self) -> int:
        return {PASS: EXIT_OK, FAIL: EXIT_FAIL, NOT_IMPLEMENTED: EXIT_BLOCKED}[self.status]

    def to_dict(self) -> dict[str, object]:
        return {
            "subcommand": self.subcommand,
            "status": self.status,
            "exit_code": self.exit_code,
            "inputs": self.inputs,
            "checks": [
                {
                    "name": check.name,
                    "status": check.status,
                    "detail": check.detail,
                    "hits": list(check.hits),
                    "excluded": list(check.excluded),
                }
                for check in self.checks
            ],
            "not_run": list(self.not_run),
            "summary": {
                state: sum(1 for check in self.checks if check.status == state)
                for state in (PASS, FAIL, NOT_IMPLEMENTED)
            },
        }

    def emit(self) -> None:
        print(json.dumps(self.to_dict(), ensure_ascii=False, indent=2, sort_keys=True))


def _add(report: Report, name: str, ok: bool, detail: str, hits: tuple[str, ...] = ()) -> None:
    """按布尔结果登记一项 pass/fail 检查。"""
    report.add(Check(name, PASS if ok else FAIL, detail, hits=hits))


def _input_present(report: Report, label: str, value: str) -> None:
    """输入在场性校验（fail-closed）：空值或仓库相对路径不存在记 fail。"""
    present = bool(value.strip()) and (REPO / value).exists()
    _add(report, f"input_present:{label}", present, "扫描输入须在场", () if present else (value,))


def _wrap(report: Report, verdict: Verdict) -> None:
    """Verdict → Check 包装并透传未执行项（registry_data_checks 同款形态）。"""
    report.add(Check(
        verdict.name, verdict.status, verdict.detail,
        hits=verdict.hits, excluded=verdict.excluded,
    ))
    report.not_run.extend(verdict.not_run)


def registry_data_checks(
    root: Path, registry_version: str, snapshot: Path
) -> tuple[Verdict, Verdict]:
    """source 的 registry_catalog 与 data_package 两项判定（C-11）：manifest 读一次，两项共用。"""
    manifest, unreadable = _read_json(root / _MANIFEST)
    if not isinstance(manifest, dict):
        manifest, unreadable = None, f"manifest.json: {unreadable or '顶层须为对象'}"
    elif not isinstance(manifest.get("files"), list):
        manifest, unreadable = None, "manifest.json/files: 须为数组"
    return (
        registry_catalog_check(root, registry_version, snapshot, manifest, unreadable),
        data_package_check(root, manifest, unreadable),
    )


def run_source(args: argparse.Namespace) -> int:
    """source：入口可解析 → AST import 闭包展开；注册目录/数据包/OpenAPI/发布清单判定。"""
    report = Report("source", {
        "entries": list(args.entry),
        "registry_version": args.registry_version,
        "openapi": args.openapi,
        "data_root": args.data_root,
        "release_manifest": args.release_manifest,
    })
    unresolvable = tuple(entry for entry in args.entry if not _is_entry_module(entry))
    _add(report, "entries_resolvable", not unresolvable, "扫描起点须为仓内具体模块", unresolvable)
    closure = None
    if unresolvable:
        report.not_run.append("import_closure: 存在不可解析入口，闭包遍历未执行")
    else:
        closure = import_closure(tuple(args.entry))
        # C-14 双区执法：core 入口闭包另算（server 文件在 core 区即 §6.2 命中）
        core_entries = tuple(
            e for e in args.entry if not e.startswith("waterprint_server.")
        )
        core_zone = import_closure(core_entries)
        broken = closure.unresolved + closure.errors
        report.add(Check(
            "import_closure",
            FAIL if broken else PASS,
            "仅展开 AST import 闭包（S0 机制起步，不含禁入判定）",
            hits=broken,
            excluded=closure.external,
        ))
        report.inputs["closure_files"] = list(closure.files)
        for name, status, detail, hits in source_verdict_checks(
            closure, core_zone=core_zone
        ):
            report.add(Check(name, status, detail, hits=hits))
    _input_present(report, "openapi", args.openapi)
    _input_present(report, "data_root", args.data_root)
    _input_present(report, "release_manifest", args.release_manifest)
    snapshot = args.registry_snapshot or DEFAULT_REGISTRY_SNAPSHOT
    report.inputs["registry_snapshot"] = snapshot
    for verdict in registry_data_checks(REPO / args.data_root, args.registry_version, REPO / snapshot):
        report.add(Check(
            verdict.name, verdict.status, verdict.detail,
            hits=verdict.hits, excluded=verdict.excluded,
        ))
        report.not_run.extend(verdict.not_run)
    # S4c（主控批复 Q4）：openapi_v2_section 接线 wp1_closure_openapi（fail-closed，
    # 入库件不可用时判定模块自行登记 fail＋not_run，Check 包装形态同上两项）
    verdict = openapi_v2_section_check(REPO / args.openapi)
    report.add(Check(
        verdict.name, verdict.status, verdict.detail,
        hits=verdict.hits, excluded=verdict.excluded,
    ))
    report.not_run.extend(verdict.not_run)
    # S5a：release_manifest_rules 接线 wp1_closure_release_manifest（正允许清单
    # 比对，entries≡闭包双向恰等；prepare_municipal_context 消费同一判定面）。
    # 闭包未展开（入口不可解析）时保持未执行登记——未执行项不得冒充通过。
    if closure is None:
        report.add(Check(
            "release_manifest_rules", NOT_IMPLEMENTED,
            "闭包未展开，发布清单比对未执行（fail-closed）",
        ))
        report.not_run.append("release_manifest_rules: 闭包未展开，逐规则比对未执行")
    else:
        verdict = release_manifest_check(
            REPO / args.release_manifest, closure.files,
            registry_version=args.registry_version, repo=REPO,
        )
        report.add(Check(
            verdict.name, verdict.status, verdict.detail,
            hits=verdict.hits, excluded=verdict.excluded,
        ))
        report.not_run.extend(verdict.not_run)
    report.emit()
    return report.exit_code


def run_wheel(args: argparse.Namespace) -> int:
    """wheel：S5b 判定接线 wp1_closure_wheel（成员/RECORD/文本＋可选清单对账）。"""
    report = Report(
        "wheel", {"wheel": args.wheel, "require_no_mine_content": args.require_no_mine_content}
    )
    for verdict in wheel_checks(
        Path(args.wheel),
        require_no_mine_content=args.require_no_mine_content,
        release_manifest=Path(args.release_manifest) if args.release_manifest else None,
    ):
        _wrap(report, verdict)
    report.emit()
    return report.exit_code


def run_image(args: argparse.Namespace) -> int:
    """image：S5b 判定接线 wp1_closure_image（分层/whiteout/文本/配置＋可选对账）。"""
    report = Report(
        "image", {"image": args.image, "require_no_mine_content": args.require_no_mine_content}
    )
    for verdict in image_checks(
        args.image,
        require_no_mine_content=args.require_no_mine_content,
        release_manifest=Path(args.release_manifest) if args.release_manifest else None,
        repo=REPO,
    ):
        _wrap(report, verdict)
    report.emit()
    return report.exit_code


def run_acceptance(args: argparse.Namespace) -> int:
    """acceptance：S5c 判定接线 wp1_closure_acceptance（outcome/计数/nodeid 基线 fail-closed）。"""
    report = Report("acceptance", {
        "junit": list(args.junit),
        "require_complete_baseline": args.require_complete_baseline,
    })
    for verdict in acceptance_checks(
        tuple(Path(path) for path in args.junit),
        REPO / args.require_complete_baseline,
    ):
        _wrap(report, verdict)
    report.emit()
    return report.exit_code


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="municipal 新主干闭包门禁（U-5 严格口径；fail-closed）"
    )
    sub = parser.add_subparsers(dest="subcommand", required=True)
    strict = {"action": "store_true", "help": "严格要求不含矿井水内容"}
    source = sub.add_parser("source", help="新入口 AST import 闭包+注册目录+OpenAPI+data+发布清单")
    source.add_argument(
        "--entry", action="append", required=True, metavar="DOTTED",
        help="新主干 Python 入口模块（可重复）",
    )
    source.add_argument(
        "--registry-version", required=True, help="显式 registry_version（禁隐式 latest）"
    )
    source.add_argument("--openapi", required=True, help="OpenAPI 入库件（仓库相对路径）")
    source.add_argument("--data-root", required=True, help="municipal 数据包根（仓库相对路径）")
    source.add_argument("--release-manifest", required=True, help="发布清单（仓库相对路径）")
    source.add_argument(
        "--registry-snapshot", default=None, metavar="PATH",
        help="结构注册目录的独立快照（仓库相对路径；缺省为契约向量件，测试夹具可覆盖）",
    )
    source.set_defaults(run=run_source)
    wheel = sub.add_parser("wheel", help="wheel archive/RECORD/文本结构")
    wheel.add_argument("--wheel", required=True, help="新主干 wheel 路径")
    wheel.add_argument("--require-no-mine-content", **strict)
    wheel.add_argument(
        "--release-manifest", default=None, metavar="PATH",
        help="发布清单（可选；给出时追加闭包 equality 与 wheel 摘要对账，released 态执法）",
    )
    wheel.set_defaults(run=run_wheel)
    image = sub.add_parser("image", help="镜像各层与 whiteout")
    image.add_argument("--image", required=True, help="新主干契约制品镜像引用")
    image.add_argument("--require-no-mine-content", **strict)
    image.add_argument(
        "--release-manifest", default=None, metavar="PATH",
        help="发布清单（可选；给出时追加登记面 presence 与三槽摘要对账，released 态执法）",
    )
    image.set_defaults(run=run_image)
    acceptance = sub.add_parser("acceptance", help="精确 nodeid 全集对照批准基线")
    acceptance.add_argument("--junit", action="append", required=True, help="JUnit XML（可重复）")
    acceptance.add_argument(
        "--require-complete-baseline", required=True, help="批准的 nodeid 基线文件（仓库相对路径）"
    )
    acceptance.set_defaults(run=run_acceptance)
    return parser


def main(argv: list[str] | None = None) -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    args_list = list(argv) if argv is not None else sys.argv[1:]
    if not args_list:  # S5c：无参缺省＝manifest 驱动的 source 门（run_gates 接线形态）
        args_list = [
            "source",
            *("--entry=" + name for name in _DEFAULT_GATE_ENTRIES),
            *_DEFAULT_GATE_OPTIONS,
        ]
    args = _build_parser().parse_args(args_list)
    return int(args.run(args))


if __name__ == "__main__":
    raise SystemExit(main())
