"""架构门禁镜像：municipal 闭包门禁（source 判定、负夹具、S1 回归、四子命令现状）。

输入:  scripts/check_municipal_closure.py＋wp1_closure_sources.py＋wp1_closure_registry.py
       ＋真实仓数据包与独立快照（只读）＋tmp_path 下的数据包副本与合成模块树
输出:  断言结果（registry_catalog/data_package 判定、S1 禁入与哈希卫生回归、
       wheel/image/acceptance 骨架现状）；夹具绝不向仓内写文件
"""

# ══════════════════════════════════════════════════════════════════
# 规格（WP1-b1 S3b，2026-11-23；registry §4.2～§4.3；test-plan §2.7～§2.8；
#   主控裁定 C-11）：CLOSURE source 行与 REG 第 7 条的 pytest 件。
#   ① 正向：子进程＋系统 Python 对真实仓跑 source（入口集＝s3a 编号 51，
#      含 waterprint.registry.municipal）→ 两项判定 pass、exit=2。
#   ② 负向夹具：数据包复制到 tmp_path 后变异，按需同步 manifest 摘要，
#      使变异只命中被测判定；判定函数直调（仓外路径）。
#   ③ S1 既有 source 判定回归（此前只有原始证据）：合成模块树顶替包根。
#   ④ 骨架现状：wheel/image/acceptance 只断言现有行为，不实装其判定。
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

import ast
import hashlib
import importlib
import json
import shutil
import subprocess
import sys
import zipfile
from collections.abc import Callable
from pathlib import Path

import pytest

pytestmark = pytest.mark.arch

REPO_ROOT = Path(__file__).resolve().parents[3]
DATA = REPO_ROOT / "data" / "municipal"
SNAPSHOT = REPO_ROOT / "core/tests/contracts/vectors/municipal_registry_v1.json"
VERSION = "municipal-structure-1.0"
MANIFEST, STRUCTURE, POLICIES = "manifest.json", "registry-structure-1.0.json", "quantity-policies-1.0.0.json"
closure = importlib.import_module("check_municipal_closure")
sources = importlib.import_module("wp1_closure_sources")
Edit = Callable[[dict], object]


def _source_args(*entries: str, data_root: str = "data/municipal") -> list[str]:
    """source 子命令参数（implementation-plan §7.2 形状）。"""
    return ["source", *("--entry=" + name for name in entries), f"--registry-version={VERSION}",
            "--openapi=api-contracts/openapi.json", f"--data-root={data_root}",
            "--release-manifest=deploy/municipal-release-manifest.json"]


SOURCE_ARGS = _source_args(
    "waterprint.contracts.canonical_json", "waterprint.contracts.preimages_design",
    "waterprint.contracts.preimages_context", "waterprint.contracts.derived_preimages",
    "waterprint.contracts.run_fingerprint", "waterprint.contracts.result_fingerprints",
    "waterprint.contracts.source_set", "waterprint.contracts.staleness",
    "waterprint.registry.municipal", "waterprint.registry.quantity_policies",
)


def _stdlib_python() -> str:
    """基座解释器（venv 外的系统 Python）；取不到时退回当前解释器。"""
    base = getattr(sys, "_base_executable", "")
    return base if base and Path(base).is_file() else sys.executable


def _run(argv: list[str]) -> subprocess.CompletedProcess[str]:
    """子进程隔离模式直跑门禁脚本（真实仓 cwd）。"""
    script = str(REPO_ROOT / "scripts" / "check_municipal_closure.py")
    return subprocess.run([_stdlib_python(), "-I", script, *argv], capture_output=True, text=True,
                          encoding="utf-8", errors="replace", cwd=REPO_ROOT, check=False)


def _checks(report: dict) -> dict:
    return {check["name"]: check for check in report["checks"]}


def _main(argv: list[str], capsys: pytest.CaptureFixture[str]) -> dict:
    """进程内跑入口；报告 JSON 取自 capsys，并核对退出码与报告一致。"""
    code = closure.main(argv)
    report = json.loads(capsys.readouterr().out)
    assert report["exit_code"] == code
    return report


def test_source_real_repo_passes_registry_and_data_checks() -> None:
    """真实仓（十入口）：两项判定 pass、S4/S5 两项 not_implemented、fail=0、exit=2。"""
    result = _run(SOURCE_ARGS)
    assert result.stderr == "", result.stderr
    report = json.loads(result.stdout)
    checks = _checks(report)
    assert checks["registry_catalog"]["status"] == "pass", checks["registry_catalog"]
    assert checks["data_package"]["status"] == "pass", checks["data_package"]
    assert "actual_dependency_index" in "".join(checks["data_package"]["excluded"])  # WP3 范围声明
    assert {n for n, c in checks.items() if c["status"] == "not_implemented"} == {
        "openapi_v2_section", "release_manifest_rules"}
    assert report["summary"] == {"fail": 0, "not_implemented": 2, "pass": 9}  # 既有 7＋本批 2
    assert (report["status"], report["exit_code"], result.returncode) == ("not_implemented", 2, 2)


def test_closure_scripts_import_neither_pydantic_nor_waterprint() -> None:
    """C-11.1：三件闭包脚本纯标准库——全部 import 的顶层名不含 pydantic 与 waterprint*。"""
    for name in ("check_municipal_closure.py", "wp1_closure_sources.py", "wp1_closure_registry.py"):
        tree = ast.parse((REPO_ROOT / "scripts" / name).read_text(encoding="utf-8"))
        roots = {a.name.partition(".")[0] for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
        roots |= {n.module.partition(".")[0] for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) and n.module}
        assert not roots & {"pydantic", "waterprint", "waterprint_server"}, (name, roots)


def test_cli_honours_snapshot_override_and_out_of_repo_data_root(tmp_path: Path) -> None:
    """经 CLI：仓外 data-root 绝路径与 --registry-snapshot 覆盖生效；负夹具 exit=1。"""
    root = tmp_path / "municipal"
    shutil.copytree(DATA, root)
    args = _source_args("waterprint.registry.municipal", data_root=str(root))
    ok = json.loads(_run([*args, f"--registry-snapshot={SNAPSHOT}"]).stdout)
    assert _checks(ok)["registry_catalog"]["status"] == _checks(ok)["data_package"]["status"] == "pass"
    assert ok["inputs"]["registry_snapshot"] == str(SNAPSHOT)
    (root / "dormant.json").write_text("{}", encoding="utf-8")
    (tmp_path / "snapshot.json").write_text("{", encoding="utf-8")
    for extra, name, fragment in (((), "data_package", "dormant.json"),
                                  ((f"--registry-snapshot={tmp_path / 'snapshot.json'}",), "registry_catalog", "独立快照")):
        result = _run([*args, *extra])
        check = _checks(json.loads(result.stdout))[name]
        assert (check["status"], str(check["hits"]).count(fragment), result.returncode) == ("fail", 1, 1)


@pytest.fixture()
def registry():
    """判定模块（延迟导入：S3b 新建件）。"""
    return importlib.import_module("wp1_closure_registry")


@pytest.fixture()
def pkg(tmp_path: Path) -> Path:
    """数据包副本（仓外）：夹具只改副本。"""
    root = tmp_path / "municipal"
    shutil.copytree(DATA, root)
    return root


def _judge(registry, root: Path, snapshot: Path = SNAPSHOT) -> dict:
    """两项判定直调 → {判定名: Verdict}。"""
    return {v.name: v for v in registry.registry_data_checks(root, VERSION, snapshot)}


def _edit(root: Path, name: str, edit: Edit) -> None:
    """改写副本内一个 JSON 文件并同步在场登记文件的摘要——变异只命中被测判定。"""
    path = root / name
    document = json.loads(path.read_text(encoding="utf-8"))
    edit(document)
    path.write_text(json.dumps(document, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    manifest = document if name == MANIFEST else json.loads((root / MANIFEST).read_text(encoding="utf-8"))
    for entry in manifest["files"]:
        if isinstance(entry, dict) and isinstance(entry.get("path"), str) and (root / entry["path"]).is_file():
            entry["sha256"] = hashlib.sha256((root / entry["path"]).read_bytes()).hexdigest()
    (root / MANIFEST).write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _hit(verdict, *fragments: str) -> None:
    """断言判定为 fail 且存在同时含全部片段的命中。"""
    assert verdict.status == "fail", (verdict.detail, verdict.hits)
    assert any(all(fragment in hit for fragment in fragments) for hit in verdict.hits), (fragments, verdict.hits)


def _definition(document: dict, index: int = 0) -> dict:
    return document["definitions"][index]


_REF = {"ref_kind": "PendingSpecRef", "expected_spec_kind": "formula", "expected_spec_key": None,
        "status": "pending_formal_text", "since": "2026-11-23"}
_STRUCTURE_CASES = (
    ("drop_one", lambda d: d["definitions"].pop(5), "定义数量 23 ≠ 独立快照 24"),
    ("add_one", lambda d: d["definitions"].append({**_definition(d), "unit_type": "extra_unit"}), "定义数量 25 ≠ 独立快照 24"),
    ("swap_one", lambda d: _definition(d, 5).update(unit_type="aao_tank"), "definitions/5/unit_type: 与独立快照不符"),
    ("duplicate_type", lambda d: _definition(d, 5).update(unit_type=_definition(d, 4)["unit_type"]), "unit_type 须全目录唯一"),
    ("business_line", lambda d: _definition(d).update(business_line="sludge"), "definitions/0/business_line: 须为"),
    ("status", lambda d: _definition(d).update(definition_status="resolved"), "definitions/0/definition_status: 须为"),
    ("label_empty", lambda d: _definition(d).update(label_zh=""), "/label_zh: 须为非空字符串"),
    ("label_mine", lambda d: _definition(d).update(label_zh="粗格栅（mine）"), "/label_zh: 含矿井水标识"),
    ("type_mine", lambda d: _definition(d).update(unit_type="mine_cugeshan"), "/unit_type: 含矿井水标识"),
    ("version_mix", lambda d: _definition(d).update(registry_version="municipal-structure-2.0"), "definitions/0/registry_version"),
    ("own_hash", lambda d: _definition(d).update(unit_definition_hash="0" * 64), "不得自带摘要"),
    ("no_ports", lambda d: _definition(d).update(ports=[]), "/ports: 须为非空数组"),
    ("numeric_leaf", lambda d: _definition(d).update(default=0), "definitions/0/default: 结构版本不得出现数值"),
    ("definition_extra_key", lambda d: _definition(d).update(note="x"), "definitions/0: 定义键集须精确"),
    ("definition_not_object", lambda d: d["definitions"].__setitem__(3, "pending"), "definitions/3: 定义须为对象"),
    ("bare_string", lambda d: _definition(d).update(formula_spec_refs="pending"), "/formula_spec_refs: 规格槽须为引用数组"),
    ("bare_null", lambda d: _definition(d).update(constraint_spec_refs=None), "/constraint_spec_refs: 规格槽须为引用数组"),
    ("bare_object", lambda d: _definition(d).update(condition_mapping_spec_refs={}), "规格槽须为引用数组"),
    ("bare_bool", lambda d: _definition(d).update(parameter_spec_refs=True), "规格槽须为引用数组"),
    ("formula_zero", lambda d: _definition(d).update(formula_spec_refs=[]), "/formula_spec_refs: 公式槽须恰一条"),
    ("constraint_two", lambda d: _definition(d).update(constraint_spec_refs=[dict(_REF), dict(_REF)]), "/constraint_spec_refs: 约束槽须恰一条"),
    ("mapping_zero", lambda d: _definition(d).update(condition_mapping_spec_refs=[]), "工况映射槽数 0 ≠ 快照 1"),
    ("mapping_two", lambda d: _definition(d)["condition_mapping_spec_refs"].append(dict(_REF, expected_spec_kind="condition_mapping")), "工况映射槽数 2 ≠ 快照 1"),
    ("kind_mismatch", lambda d: _definition(d)["formula_spec_refs"][0].update(expected_spec_kind="constraint"), "/formula_spec_refs/0/expected_spec_kind: 须为 'formula'"),
    ("port_extra_key", lambda d: _definition(d)["ports"][0].update(recycle=True), "/ports/0: 端口须恰为三键"),
    ("port_missing_key", lambda d: _definition(d)["ports"][0].pop("fluid"), "/ports/0: 端口须恰为三键"),
    ("port_bad_fluid", lambda d: _definition(d)["ports"][0].update(fluid="GAS"), "/ports/0/fluid: 须为"),
    ("port_bad_direction", lambda d: _definition(d)["ports"][0].update(direction="THROUGH"), "/ports/0/direction: 须为"),
    ("port_empty_id", lambda d: _definition(d)["ports"][0].update(port_id=""), "/ports/0/port_id: 须为非空字符串"),
    ("port_duplicate_id", lambda d: _definition(d)["ports"][1].update(port_id=_definition(d)["ports"][0]["port_id"]), "/ports/1/port_id: 定义内重复"),
    ("port_order", lambda d: _definition(d)["ports"].reverse(), "/ports: 与独立快照不符"),
    ("parameter_key_drift", lambda d: _definition(d)["parameter_spec_refs"][2].update(expected_spec_key="coarse_bar_screen.other"), "参数槽键与序"),
    ("parameter_order_drift", lambda d: _definition(d)["parameter_spec_refs"].reverse(), "参数槽键与序"),
    ("source_clause", lambda d: _definition(d)["source_refs"][0].update(clause="§9.9"), "/source_refs: 与独立快照不符"),
    ("source_extra_key", lambda d: _definition(d)["source_refs"][0].update(norm="GB"), "/source_refs/0: 来源引用须恰为两键"),
    ("label_drift", lambda d: _definition(d).update(label_zh="细格栅"), "/label_zh: 与独立快照不符"),
    ("envelope_extra_key", lambda d: d.update(note="x"), "结构文件: 顶层键集须精确为"),
    ("envelope_missing_key", lambda d: d.pop("schema_version"), "结构文件: 顶层键集须精确为"),
    ("envelope_version_mix", lambda d: d.update(registry_version="municipal-structure-1.1"), "结构文件/registry_version"),
    ("definitions_not_list", lambda d: d.update(definitions={}), "结构文件/definitions: 须为数组"),
)
_REF_CASES = (
    ("extra_key", lambda ref: ref.update(note="x"), "引用键集须精确为五键"),
    ("missing_key", lambda ref: ref.pop("since"), "引用键集须精确为五键"),
    ("forged_spec_key", lambda ref: ref.update(spec_key="aao.k"), "伪造 VersionedSpecRef"),
    ("forged_version", lambda ref: ref.update(version="1.0.0"), "伪造 VersionedSpecRef"),
    ("forged_spec_hash", lambda ref: ref.update(spec_hash="0" * 64), "伪造 VersionedSpecRef"),
    ("wrong_ref_kind", lambda ref: ref.update(ref_kind="VersionedSpecRef"), "/ref_kind: 须为 'PendingSpecRef'"),
    ("wrong_status", lambda ref: ref.update(status="formal"), "/status: 须为 'pending_formal_text'"),
    ("since_timestamp", lambda ref: ref.update(since="2026-11-23T00:00:00Z"), "/since: 须为 ISO 日期字符串"),
    ("since_bad_calendar", lambda ref: ref.update(since="2026-02-30"), "/since: 须为 ISO 日期字符串"),
    ("empty_key", lambda ref: ref.update(expected_spec_key=""), "/expected_spec_key: 须为 null 或非空字符串"),
    ("numeric_leaf", lambda ref: ref.update(default=0), "结构版本不得出现数值"),
)
_SLOTS = ("parameter_spec_refs", "formula_spec_refs", "constraint_spec_refs", "condition_mapping_spec_refs")


def _cases(table: tuple) -> dict:
    return {"argvalues": [c[1:] for c in table], "ids": [c[0] for c in table]}


@pytest.mark.parametrize(("mutation", "expected"), **_cases(_STRUCTURE_CASES))
def test_structure_mutation_fails_closed(registry, pkg: Path, mutation: Edit, expected: str) -> None:
    """结构文件任一变异（目录成员/字面量/规格槽/端口/快照投影/信封）→ registry_catalog 拒；数据包判定不受影响。"""
    _edit(pkg, STRUCTURE, mutation)
    verdicts = _judge(registry, pkg)
    _hit(verdicts["registry_catalog"], expected)
    assert verdicts["data_package"].status == "pass"


@pytest.mark.parametrize("slot", _SLOTS)
@pytest.mark.parametrize(("mutation", "expected"), **_cases(_REF_CASES))
def test_reference_shape_fail_closed(registry, pkg: Path, slot: str, mutation: Edit, expected: str) -> None:
    """四类规格槽的每条引用恰五键＋字面量：额外键/缺键/伪造 VersionedSpecRef/数值叶等一律拒。"""
    _edit(pkg, STRUCTURE, lambda document: mutation(_definition(document)[slot][0]))
    _hit(_judge(registry, pkg)["registry_catalog"], f"definitions/0/{slot}/0", expected)


def test_pristine_copy_passes_both_judgments(registry, pkg: Path) -> None:
    """夹具自证：未变异副本两项判定均 pass（否则负夹具的 fail 不具归因力）。"""
    verdicts = _judge(registry, pkg)
    assert list(verdicts) == ["registry_catalog", "data_package"]
    assert all(v.status == "pass" and not v.hits and not v.not_run for v in verdicts.values())


_MANIFEST_CASES = (
    ("extra_key", lambda m: m.update(note="x"), "manifest.json: 键集须精确为"),
    ("missing_key", lambda m: m.pop("schema_version"), "manifest.json: 键集须精确为"),
    ("entry_extra_key", lambda m: m["files"][0].update(bytes=1), "files/0: 登记项键集须精确为"),
    ("no_policies", lambda m: m["files"].pop(), "须至少登记一条 quantity_policies"),
    ("two_definitions", lambda m: m["files"].append(dict(m["files"][0])), "unit_definitions 须恰登记一条"),
    ("unknown_role", lambda m: m["files"][1].update(role="notes"), "files/1/role: 未知 role"),
    ("entry_not_object", lambda m: m["files"].__setitem__(1, "x"), "files/1: 登记项须为对象"),
)


@pytest.mark.parametrize(("mutation", "expected"), **_cases(_MANIFEST_CASES))
def test_manifest_shape_fail_closed(registry, pkg: Path, mutation: Edit, expected: str) -> None:
    """manifest 键集/登记项键集/角色规则 → 拒，并如实登记未执行项。"""
    _edit(pkg, MANIFEST, mutation)
    verdict = _judge(registry, pkg)["registry_catalog"]
    _hit(verdict, expected)
    assert verdict.not_run


def test_registry_version_must_match_explicit_argument(registry, pkg: Path) -> None:
    """manifest 绑定版本 ≠ 显式 registry_version → 拒（不回退到其他版本）。"""
    verdicts = {v.name: v for v in registry.registry_data_checks(pkg, "municipal-structure-0.9", SNAPSHOT)}
    _hit(verdicts["registry_catalog"], "manifest.json/registry_version", "municipal-structure-0.9")


def test_registered_digest_mismatch_fails(registry, pkg: Path) -> None:
    """登记文件摘要不符（改文件不同步 manifest）→ 拒；只动策略文件故数据包判定不受影响。"""
    (pkg / POLICIES).write_bytes((pkg / POLICIES).read_bytes() + b"\n")
    verdicts = _judge(registry, pkg)
    _hit(verdicts["registry_catalog"], "files/1/sha256", "摘要不符")
    assert verdicts["data_package"].status == "pass"


def test_registered_file_missing_fails(registry, pkg: Path) -> None:
    """登记文件不在场 → 两项判定均拒。"""
    (pkg / POLICIES).unlink()
    verdicts = _judge(registry, pkg)
    _hit(verdicts["registry_catalog"], "files/1", "不在场")
    _hit(verdicts["data_package"], "登记文件不在场")


def _escaped_policy(root: Path, kind: str) -> str:
    """策略文件移到越界位置并返回其登记路径；目标在场且字节不变（去掉路径约束即放行）。"""
    name = {"absolute": "policies.json", "dotdot": "../policies.json", "backslash": "..\\policies.json",
            "symlink": "../policies.json"}[kind]
    data = (root / POLICIES).read_bytes()
    (root / POLICIES).unlink()
    (root / name).write_bytes(data)
    if kind == "symlink":
        (root / "link.json").symlink_to(root / name)
        return "link.json"
    return str(root / name) if kind == "absolute" else name


@pytest.mark.parametrize("kind", ["absolute", "dotdot", "backslash", "symlink"])
def test_registered_path_escape_fails_closed(registry, pkg: Path, kind: str) -> None:
    """路径逃逸（绝对路径/../反斜杠/符号链接）→ registry_catalog 拒。"""
    _edit(pkg, MANIFEST, lambda m: m["files"][1].update(path=_escaped_policy(pkg, kind)))
    verdicts = _judge(registry, pkg)
    _hit(verdicts["registry_catalog"], "files/1/path", "登记文件路径须为数据包内相对路径")
    assert verdicts["data_package"].status == ("fail" if kind == "symlink" else "pass")  # 符号链接名即未登记文件


@pytest.mark.parametrize("content", [None, b"{not json", b'{"a": 1, "a": 2}', b"[]", b'{"schema_version": "1.0.0", "files": {}}'], ids=["missing", "unparseable", "duplicate_key", "top_level_array", "files_not_array"])
def test_manifest_unusable_fails_closed_with_not_run(registry, pkg: Path, content: bytes | None) -> None:
    """manifest 缺失/不可解析/重复键 → 两项判定 fail 且登记未执行项（绝不冒充通过）。"""
    if content is None:
        (pkg / MANIFEST).unlink()
    else:
        (pkg / MANIFEST).write_bytes(content)
    verdicts = _judge(registry, pkg)
    assert all(v.status == "fail" and v.hits and v.not_run for v in verdicts.values())


@pytest.mark.parametrize("content", [None, b"{not json", b'{"definitions": "x"}'], ids=["missing", "unparseable", "bad_shape"])
def test_snapshot_unusable_fails_closed(registry, pkg: Path, tmp_path: Path, content: bytes | None) -> None:
    """独立快照缺失/不可解析/形状不合 → registry_catalog 拒；数据包判定不受影响。"""
    snapshot = tmp_path / "snapshot.json"
    if content is not None:
        snapshot.write_bytes(content)
    verdicts = _judge(registry, pkg, snapshot)
    _hit(verdicts["registry_catalog"], "独立快照")
    assert verdicts["data_package"].status == "pass"


def _register(root: Path, name: str, content: bytes) -> None:
    """向副本放入新文件并登记为 quantity_policies（清单合规），只测内容判定。"""
    (root / name).write_bytes(content)
    _edit(root, MANIFEST, lambda m: m["files"].append({"role": "quantity_policies", "path": name, "sha256": ""}))


_PACKAGE_CASES = (
    ("mine_key", lambda r: _register(r, "extra.json", b'{"mine_water_in": null}'), "/mine_water_in 键含禁入令牌"),
    ("factor_key", lambda r: _register(r, "extra.json", b'{"factor.mine_a1": 1}'), "/factor.mine_a1 键含禁入令牌"),
    ("removal_value", lambda r: _register(r, "extra.json", b'{"rows": [{"note": "see removal.mine_x"}]}'), "/rows/0/note 字符串值含禁入令牌"),
    ("seed_value", lambda r: _register(r, "extra.json", b'{"project": "mine_43836"}'), "/project 字符串值含禁入令牌"),
    ("unit_kinds", lambda r: _register(r, "extra.json", b'{"unit_kinds": ["municipal_aao", "mine_water_aao"]}'), "/unit_kinds/1 unit_kinds 条目含矿井水标识"),
    ("escaped_pointer", lambda r: _register(r, "extra.json", b'{"a~b/c": "MINE_WATER"}'), "/a~0b~1c 字符串值含禁入令牌"),
    ("unparseable", lambda r: _register(r, "extra.json", b"{not json"), "JSON 不可解析"),
    ("duplicate_key", lambda r: _register(r, "extra.json", b'{"note": "a", "note": "b"}'), "JSON 不可解析"),
    ("not_utf8", lambda r: _register(r, "extra.bin", b"\xff\xfe\x00"), "UTF-8"),
    ("text_token", lambda r: _register(r, "notes.md", b"notes about mine_water\n"), "文本扫描"),
    ("unregistered", lambda r: (r / "dormant.json").write_text("{}", encoding="utf-8"), "未登记文件（休眠内容）：dormant.json"),
    ("symlinked_dir", lambda r: (r / "loop").symlink_to(r.parent, target_is_directory=True), "未登记文件（休眠内容）：loop"),
)


@pytest.mark.parametrize(("mutation", "expected"), **_cases(_PACKAGE_CASES))
def test_data_package_mutation_fails_closed(registry, pkg: Path, mutation: Edit, expected: str) -> None:
    """未登记文件（休眠内容）/禁入令牌/unit_kinds 含 mine/不可解析/不可解码 → data_package 拒；注册目录比对不受影响。"""
    mutation(pkg)
    verdicts = _judge(registry, pkg)
    _hit(verdicts["data_package"], expected)
    assert verdicts["registry_catalog"].status == "pass"


def test_clean_registered_text_file_passes_with_text_scan_scope(registry, pkg: Path) -> None:
    """非 JSON 文本文件只做文本扫描，并在 detail 如实标注文本扫描范围。"""
    _register(pkg, "notes.md", "municipal 数据包说明\n".encode())
    verdict = _judge(registry, pkg)["data_package"]
    assert verdict.status == "pass" and "文本扫描 1 个（notes.md）" in verdict.detail


@pytest.fixture()
def fake_tree(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """仓外合成模块树顶替包根与仓根；正向允许清单只含本树三件。"""
    root = tmp_path / "repo"
    package = root / "core" / "waterprint"
    for relative in ("core/waterprint/__init__.py", "core/waterprint/contracts/__init__.py",
                     "core/waterprint/contracts/newmod.py", "api-contracts/openapi.json",
                     "deploy/municipal-release-manifest.json"):
        (root / relative).parent.mkdir(parents=True, exist_ok=True)
        (root / relative).write_text("", encoding="utf-8")
    allow = frozenset(("core/waterprint/__init__.py", "core/waterprint/contracts/__init__.py",
                       "core/waterprint/contracts/newmod.py"))
    for target, name, value in ((sources, "_PACKAGE_DIRS", {"waterprint": package}), (sources, "_REPO", root),
                                (sources, "WP1_NEW_TRUNK_ALLOWLIST", allow), (closure, "REPO", root)):
        monkeypatch.setattr(target, name, value)
    return package


def test_forbidden_import_reports_import_chain(fake_tree: Path) -> None:
    """S1 回归：闭包内清单外文件（units_lib）→ forbidden_imports 拒，命中含 import 链与 §6.2 归因。"""
    (fake_tree / "units_lib").mkdir()
    (fake_tree / "units_lib" / "__init__.py").write_text("", encoding="utf-8")
    (fake_tree / "contracts" / "newmod.py").write_text(
        "from waterprint.units_lib import discover_units\nfrom waterprint.contracts import quantity\n", encoding="utf-8")
    verdicts = {name: (status, hits) for name, status, _, hits in
                sources.source_verdict_checks(sources.import_closure(("waterprint.contracts.newmod",)))}
    assert verdicts["hash_hygiene"] == ("pass", ())
    status, hits = verdicts["forbidden_imports"]
    assert status == "fail" and len(hits) == 1
    assert "core/waterprint/units_lib/__init__.py（implementation-plan §6.2：新主干禁入 units_lib" in hits[0]
    assert "链：core/waterprint/contracts/newmod.py -> core/waterprint/units_lib/__init__.py" in hits[0]


def test_unresolved_import_fails_closure_check(fake_tree: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """S1 回归：import 的仓内模块解析不到 → import_closure 拒，source 子命令 exit=1。"""
    (fake_tree / "contracts" / "newmod.py").write_text("import waterprint.nope\n", encoding="utf-8")
    assert sources.import_closure(("waterprint.nope",)).unresolved == ("waterprint.nope",)  # 入口直调分支
    report = _main(_source_args("waterprint.contracts.newmod", data_root=str(DATA)), capsys)
    check = _checks(report)["import_closure"]
    assert (check["status"], check["hits"], report["exit_code"]) == ("fail", ["waterprint.nope"], 1)


_HYGIENE_DIRTY = (
    ("sha1", "import hashlib\nhashlib.sha1(b'x')\n", "hashlib.sha1 禁用"),
    ("sorted_dumps", "import json\njson.dumps({}, sort_keys=True)\n", "json.dumps(sort_keys=True)"),
    ("round", "VALUE = round(1.234, 2)\n", "round( 哈希预处理"),
    ("latest", "def pick(registry):\n    return registry.latest\n", "latest/current 来源选择器"),
    ("current", "def pick(registry):\n    return registry.current\n", "latest/current 来源选择器"),
    ("base_hash_compare", "def same(left, right):\n    return left.base_hash == right.base_hash\n", "base_hash 并发比较"),
    ("base_hash_mapping", "base_hash = '0' * 64\n", "base_hash 兼容映射标识"),
    ("sha256_elsewhere", "import hashlib\nhashlib.sha256(b'x')\n", "hashlib.sha256 语义摘要只在 canonical_json"),
    ("second_envelope", "class ErrorEnvelope:\n    pass\n", "第二 ErrorEnvelope 定义"),
)
_HYGIENE_CLEAN = (
    ("c07_field_declaration", "class Draft:\n    base_hash: str | None = None\n"),
    ("self_current", "def get(self):\n    return self.current\n"),
    ("version_token_compare", "def same(self, other):\n    return self.base_version_token == other.base_version_token\n"),
)
_HYGIENE_PREFIX = "core/waterprint/contracts/"


@pytest.mark.parametrize(("source", "expected"), **_cases(_HYGIENE_DIRTY))
def test_hash_hygiene_black_faces_fail(fake_tree: Path, source: str, expected: str) -> None:
    """S1/C-07 回归：哈希卫生黑面逐面命中（公开 hash_hygiene_checks 扫合成登记模块，带 文件:行号）。"""
    (fake_tree / "contracts" / "ai_schema.py").write_text(source, encoding="utf-8")
    (verdict,) = sources.hash_hygiene_checks()
    assert (verdict[1], verdict[2]) == ("fail", "新 L0/L1 模块哈希卫生（扫描 1 个已创建登记模块）")
    assert verdict[3] and all(hit.startswith(_HYGIENE_PREFIX + "ai_schema.py:") for hit in verdict[3])
    assert any(expected in hit for hit in verdict[3])


@pytest.mark.parametrize(("source",), **_cases(_HYGIENE_CLEAN))
def test_hash_hygiene_clean_sources_pass(fake_tree: Path, source: str) -> None:
    """S1/C-07 回归：类体内 AnnAssign base_hash 字段声明、self.current、版本 token 比较均不命中。"""
    (fake_tree / "contracts" / "condition_plan.py").write_text(source, encoding="utf-8")
    (verdict,) = sources.hash_hygiene_checks()
    assert verdict[1:] == ("pass", "新 L0/L1 模块哈希卫生（扫描 1 个已创建登记模块）", ())


def test_hash_hygiene_allows_sha256_only_in_canonical_json(fake_tree: Path) -> None:
    """S1 回归：hashlib.sha256 仅 canonical_json 可调；同码落他模块即命中。"""
    for name in ("canonical_json.py", "ai_schema.py"):
        (fake_tree / "contracts" / name).write_text("import hashlib\nhashlib.sha256(b'x')\n", encoding="utf-8")
    (verdict,) = sources.hash_hygiene_checks()
    assert verdict[1] == "fail" and [hit.split(":")[0] for hit in verdict[3]] == [_HYGIENE_PREFIX + "ai_schema.py"]


@pytest.mark.parametrize("argv", [["wheel"], ["image"], ["acceptance"], ["source", "--entry=x"]])
def test_missing_arguments_exit_2(argv: list[str]) -> None:
    """骨架现状：缺参由 argparse 退出 2。"""
    with pytest.raises(SystemExit) as raised:
        closure.main(argv)
    assert raised.value.code == 2


def test_wheel_image_acceptance_skeleton_statuses(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """骨架现状：不可读即 fail（exit 1）；可读只登记 not_implemented（exit 2）；不实装其判定。"""
    blocked = ({"fail": 0, "not_implemented": 3, "pass": 1}, 2)
    nope = str(tmp_path / "nope")
    wheel = _main(["wheel", "--wheel", nope], capsys)
    assert set(_checks(wheel)) == {"wheel_readable", "archive_members", "record_integrity", "text_content"}
    assert (wheel["status"], wheel["exit_code"], wheel["not_run"]) == ("fail", 1, ["archive 成员扫描：wheel 不可读，未执行"])
    with zipfile.ZipFile(tmp_path / "pkg.whl", "w") as archive:
        archive.writestr("pkg/__init__.py", "")
    readable = _main(["wheel", "--wheel", str(tmp_path / "pkg.whl"), "--require-no-mine-content"], capsys)
    assert (_checks(readable)["wheel_readable"]["status"], readable["summary"], readable["exit_code"]) == ("pass", *blocked)
    image = _main(["image", "--image", "waterprint-municipal-contracts:wp1", "--require-no-mine-content"], capsys)
    assert (_checks(image)["image_reference"]["status"], image["summary"], image["exit_code"]) == ("pass", *blocked)
    empty = _main(["image", "--image", ""], capsys)
    assert (_checks(empty)["image_reference"]["status"], empty["exit_code"]) == ("fail", 1)
    args = ["acceptance", "--require-complete-baseline", "api-contracts/openapi.json"]
    bad = _main([*args, "--junit", nope], capsys)
    assert (bad["summary"]["fail"], bad["exit_code"]) == (1, 1)
    junit = tmp_path / "junit.xml"
    junit.write_text('<testsuite name="s"><testcase name="a"/><testcase name="b"/></testsuite>', encoding="utf-8")
    good = _main([*args, "--junit", str(junit)], capsys)
    assert (good["summary"], good["exit_code"]) == ({"fail": 0, "not_implemented": 2, "pass": 2}, 2)
