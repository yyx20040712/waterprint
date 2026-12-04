"""架构门禁镜像：municipal 闭包门禁（source 子命令端到端、四子命令现状、S1 闭包规则回归）。

输入:  scripts/check_municipal_closure.py＋wp1_closure_sources.py＋wp1_closure_common.py
       ＋wp1_closure_registry.py＋wp1_closure_registry_structure.py＋
       wp1_closure_data_package.py＋wp1_closure_openapi.py＋
       wp1_closure_openapi_structure.py（S4c-R 拆出遍历件，纯标准库执法面同批）＋
       wp1_closure_acceptance.py（S5c 判定件，纯标准库执法面同批）＋
       真实仓数据包与独立快照（只读）＋tmp_path 下的数据包副本与合成模块树
输出:  断言结果（CLI 与真实仓、缺参退出码、wheel/image/acceptance 实装态
       CLI 现状〔wheel/image=S5b、acceptance=S5c 过渡，逐规则镜像件另列〕、
       S1 禁入与哈希卫生回归）；夹具绝不向仓内写文件
"""

# ══════════════════════════════════════════════════════════════════
# 规格（WP1-b1 S3b，2026-11-23；registry §4.2～§4.3；test-plan §2.7～§2.8；
#   主控裁定 C-11）：CLOSURE source 行的 pytest 件（拆分见 C-13 第 7 条）。
#   ① 正向：子进程＋系统 Python 对真实仓跑 source（入口集＝14 个可执行入口）
#      → 两项判定 pass、exit=2。
#   ② 负向夹具：数据包复制到 tmp_path 后变异，按需同步 manifest 摘要，
#      使变异只命中被测判定；判定经入口 registry_data_checks 直调（仓外路径）。
#   ③ S1 既有 source 判定回归（此前只有原始证据）：合成模块树顶替包根。
#   ④ 骨架现状：wheel/image/acceptance 只断言现有行为，不实装其判定。
#   两项判定的逐规则用例见 test_municipal_closure_registry.py、
#   test_municipal_closure_registry_structure.py 与
#   test_municipal_closure_data_package.py；共用助手见 municipal_closure_fixtures.py。
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

import ast
import importlib.util
import json
import shutil
from pathlib import Path
from types import ModuleType

import pytest

pytestmark = pytest.mark.arch


def _load_fixtures() -> ModuleType:
    """共用助手单一来源装载（importlib 路径加载——condition_mapping_facts.py 先例同款）。"""
    path = Path(__file__).resolve().parent / "municipal_closure_fixtures.py"
    spec = importlib.util.spec_from_file_location("municipal_closure_fixtures", path)
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


_FIXTURES = _load_fixtures()
closure = _FIXTURES.closure
sources = _FIXTURES.sources
REPO_ROOT: Path = _FIXTURES.REPO_ROOT
DATA: Path = _FIXTURES.DATA
SNAPSHOT: Path = _FIXTURES.SNAPSHOT
# 局部别名：沿用原私有名，使用例体保持拆分前的断言原文
_source_args = _FIXTURES.source_args
SOURCE_ARGS = _FIXTURES.SOURCE_ARGS
_run = _FIXTURES.run
_checks = _FIXTURES.checks
_main = _FIXTURES.main
_make_wheel = _FIXTURES.make_wheel
_make_image_tar = _FIXTURES.make_image_tar
_fake_docker = _FIXTURES.fake_docker
IMAGE_REF = _FIXTURES.IMAGE_REF


def _write_manifest(tmp_path: Path, document: dict) -> Path:
    """清单副本写入 tmp（M3 两态判定的 CLI 用例用）。"""
    path = tmp_path / "cli-manifest-probe.json"
    path.write_text(
        json.dumps(document, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return path

# 闭包门禁的脚本集（入口＋判定/基座/遍历/生成器/制品判定模块）：全部须纯标准库。
# S4c-R（2026-12-04）补 wp1_closure_openapi_structure.py——自判定入口按职责
# 拆出的 OpenAPI 遍历件（公开名 openapi_walk，只依赖 wp1_closure_common）；
# S5a（2026-12-04）补 wp1_closure_release_manifest.py（发布清单判定）与
# prepare_municipal_context.py（上下文生成器，消费同一判定面）；S5b
# （2026-12-04）补 wp1_closure_wheel.py／wp1_closure_image.py（制品判定件，
# 标准库 subprocess/tarfile/zip 面——image 件的 docker 交互经 subprocess
# 仍属纯标准库范畴）；纳入纯标准库执法面属加强：既有断言零改零删。
CLOSURE_SCRIPTS = (
    "check_municipal_closure.py",
    "wp1_closure_sources.py",
    "wp1_closure_common.py",
    "wp1_closure_registry.py",
    "wp1_closure_registry_structure.py",
    "wp1_closure_data_package.py",
    "wp1_closure_openapi.py",
    "wp1_closure_openapi_structure.py",
    "wp1_closure_release_manifest.py",
    "wp1_closure_wheel.py",
    "wp1_closure_image.py",
    "wp1_closure_acceptance.py",
    "prepare_municipal_context.py",
)


def test_source_real_repo_passes_registry_and_data_checks() -> None:
    """真实仓（十六入口）：全部判定 pass（S5a 起 release_manifest_rules 实检）、fail=0、exit=0。"""
    result = _run(SOURCE_ARGS)
    assert result.stderr == "", result.stderr
    report = json.loads(result.stdout)
    checks = _checks(report)
    assert checks["registry_catalog"]["status"] == "pass", checks["registry_catalog"]
    assert checks["data_package"]["status"] == "pass", checks["data_package"]
    assert "actual_dependency_index" in "".join(checks["data_package"]["excluded"])  # WP3 范围声明
    assert {n for n, c in checks.items() if c["status"] == "not_implemented"} == set()
    assert report["summary"] == {"fail": 0, "not_implemented": 0, "pass": 11}  # 既有 10＋S5a 1
    assert (report["status"], report["exit_code"], result.returncode) == ("pass", 0, 0)
    assert len(report["inputs"]["closure_files"]) == 55  # entries≡闭包比对的闭包实态口径


def test_closure_scripts_import_neither_pydantic_nor_waterprint() -> None:
    """C-11.1：八件闭包脚本纯标准库——全部 import 的顶层名不含 pydantic 与 waterprint*。"""
    for name in CLOSURE_SCRIPTS:
        tree = ast.parse((REPO_ROOT / "scripts" / name).read_text(encoding="utf-8"))
        roots = {
            a.name.partition(".")[0]
            for n in ast.walk(tree)
            if isinstance(n, ast.Import)
            for a in n.names
        }
        roots |= {n.module.partition(".")[0] for n in ast.walk(tree)
                  if isinstance(n, ast.ImportFrom) and n.module}
        assert not roots & {"pydantic", "waterprint", "waterprint_server"}, (name, roots)


def test_cli_honours_snapshot_override_and_out_of_repo_data_root(tmp_path: Path) -> None:
    """经 CLI：仓外 data-root 绝路径与 --registry-snapshot 覆盖生效（两项判定 pass）。"""
    root = tmp_path / "municipal"
    shutil.copytree(DATA, root)
    args = _source_args("waterprint.registry.municipal", data_root=str(root))
    ok = json.loads(_run([*args, f"--registry-snapshot={SNAPSHOT}"]).stdout)
    assert (
        _checks(ok)["registry_catalog"]["status"]
        == _checks(ok)["data_package"]["status"]
        == "pass"
    )
    assert ok["inputs"]["registry_snapshot"] == str(SNAPSHOT)


def test_cli_negative_fixtures_exit_1(tmp_path: Path) -> None:
    """经 CLI：负夹具（未登记文件、独立快照不可解析）使对应判定 fail 且 exit=1。"""
    root = tmp_path / "municipal"
    shutil.copytree(DATA, root)
    args = _source_args("waterprint.registry.municipal", data_root=str(root))
    (root / "dormant.json").write_text("{}", encoding="utf-8")
    (tmp_path / "snapshot.json").write_text("{", encoding="utf-8")
    bad_snapshot = f"--registry-snapshot={tmp_path / 'snapshot.json'}"
    for extra, name, fragment in (
        ((), "data_package", "dormant.json"),
        ((bad_snapshot,), "registry_catalog", "独立快照"),
    ):
        result = _run([*args, *extra])
        check = _checks(json.loads(result.stdout))[name]
        assert (
            check["status"],
            str(check["hits"]).count(fragment),
            result.returncode,
        ) == ("fail", 1, 1)


@pytest.fixture()
def fake_tree(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """仓外合成模块树顶替包根与仓根；正向允许清单只含本树三件。"""
    root = tmp_path / "repo"
    package = root / "core" / "waterprint"
    for relative in (
        "core/waterprint/__init__.py",
        "core/waterprint/contracts/__init__.py",
        "core/waterprint/contracts/newmod.py",
        "api-contracts/openapi.json",
        "deploy/municipal-release-manifest.json",
    ):
        (root / relative).parent.mkdir(parents=True, exist_ok=True)
        (root / relative).write_text("", encoding="utf-8")
    allow = frozenset({
        "core/waterprint/__init__.py",
        "core/waterprint/contracts/__init__.py",
        "core/waterprint/contracts/newmod.py",
    })
    for target, name, value in (
        (sources, "_PACKAGE_DIRS", {"waterprint": package}),
        (sources, "_REPO", root),
        (sources, "WP1_NEW_TRUNK_ALLOWLIST", allow),
        (closure, "REPO", root),
    ):
        monkeypatch.setattr(target, name, value)
    return package


def test_forbidden_import_reports_import_chain(fake_tree: Path) -> None:
    """S1 回归：闭包内清单外文件（units_lib）→ forbidden_imports 拒，命中含 import 链与 §6.2 归因。"""
    (fake_tree / "units_lib").mkdir()
    (fake_tree / "units_lib" / "__init__.py").write_text("", encoding="utf-8")
    (fake_tree / "contracts" / "newmod.py").write_text(
        "from waterprint.units_lib import discover_units\n"
        "from waterprint.contracts import quantity\n",
        encoding="utf-8",
    )
    verdicts = {name: (status, hits) for name, status, _, hits in
                sources.source_verdict_checks(sources.import_closure(("waterprint.contracts.newmod",)))}
    assert verdicts["hash_hygiene"] == ("pass", ())
    status, hits = verdicts["forbidden_imports"]
    assert status == "fail" and len(hits) == 1
    assert "core/waterprint/units_lib/__init__.py（implementation-plan §6.2：新主干禁入 units_lib" in hits[0]
    assert "链：core/waterprint/contracts/newmod.py -> core/waterprint/units_lib/__init__.py" in hits[0]


def test_unresolved_import_fails_closure_check(
    fake_tree: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """S1 回归：import 的仓内模块解析不到 → import_closure 拒，source 子命令 exit=1。"""
    (fake_tree / "contracts" / "newmod.py").write_text("import waterprint.nope\n", encoding="utf-8")
    assert sources.import_closure(("waterprint.nope",)).unresolved == (  # 入口直调分支
        "waterprint.nope",
    )
    report = _main(_source_args("waterprint.contracts.newmod", data_root=str(DATA)), capsys)
    check = _checks(report)["import_closure"]
    assert (check["status"], check["hits"], report["exit_code"]) == ("fail", ["waterprint.nope"], 1)


# 哈希卫生黑面：源码 → 期望命中的面名
_HYGIENE_DIRTY = (
    (
        "sha1",
        "import hashlib\nhashlib.sha1(b'x')\n",
        "hashlib.sha1 禁用",
    ),
    (
        "sorted_dumps",
        "import json\njson.dumps({}, sort_keys=True)\n",
        "json.dumps(sort_keys=True)",
    ),
    (
        "round",
        "VALUE = round(1.234, 2)\n",
        "round( 哈希预处理",
    ),
    (
        "latest",
        "def pick(registry):\n    return registry.latest\n",
        "latest/current 来源选择器",
    ),
    (
        "current",
        "def pick(registry):\n    return registry.current\n",
        "latest/current 来源选择器",
    ),
    (
        "base_hash_compare",
        "def same(left, right):\n    return left.base_hash == right.base_hash\n",
        "base_hash 并发比较",
    ),
    (
        "base_hash_mapping",
        "base_hash = '0' * 64\n",
        "base_hash 兼容映射标识",
    ),
    (
        "sha256_elsewhere",
        "import hashlib\nhashlib.sha256(b'x')\n",
        "hashlib.sha256 语义摘要只在 canonical_json",
    ),
    (
        "second_envelope",
        "class ErrorEnvelope:\n    pass\n",
        "第二 ErrorEnvelope 定义",
    ),
)

# 哈希卫生白面（C-07 豁免面）：源码不得命中
_HYGIENE_CLEAN = (
    ("c07_field_declaration", "class Draft:\n    base_hash: str | None = None\n"),
    ("self_current", "def get(self):\n    return self.current\n"),
    (
        "version_token_compare",
        "def same(self, other):\n    return self.base_version_token == other.base_version_token\n",
    ),
)
_HYGIENE_PREFIX = "core/waterprint/contracts/"


@pytest.mark.parametrize(("source", "expected"), **_FIXTURES.cases(_HYGIENE_DIRTY))
def test_hash_hygiene_black_faces_fail(fake_tree: Path, source: str, expected: str) -> None:
    """S1/C-07 回归：哈希卫生黑面逐面命中（公开 hash_hygiene_checks 扫合成登记模块，带 文件:行号）。"""
    (fake_tree / "contracts" / "ai_schema.py").write_text(source, encoding="utf-8")
    (verdict,) = sources.hash_hygiene_checks()
    assert (verdict[1], verdict[2]) == (
        "fail", "新主干登记模块哈希卫生（扫描 1 个已创建登记模块：core＋server）",
    )
    assert verdict[3] and all(
        hit.startswith(_HYGIENE_PREFIX + "ai_schema.py:") for hit in verdict[3]
    )
    assert any(expected in hit for hit in verdict[3])


@pytest.mark.parametrize(("source",), **_FIXTURES.cases(_HYGIENE_CLEAN))
def test_hash_hygiene_clean_sources_pass(fake_tree: Path, source: str) -> None:
    """S1/C-07 回归：类体内 AnnAssign base_hash 字段声明、self.current、版本 token 比较均不命中。"""
    (fake_tree / "contracts" / "condition_plan.py").write_text(source, encoding="utf-8")
    (verdict,) = sources.hash_hygiene_checks()
    assert verdict[1:] == (
        "pass", "新主干登记模块哈希卫生（扫描 1 个已创建登记模块：core＋server）", (),
    )


def test_hash_hygiene_allows_sha256_only_in_canonical_json(fake_tree: Path) -> None:
    """S1 回归：hashlib.sha256 仅 canonical_json 可调；同码落他模块即命中。"""
    for name in ("canonical_json.py", "ai_schema.py"):
        (fake_tree / "contracts" / name).write_text(
            "import hashlib\nhashlib.sha256(b'x')\n", encoding="utf-8"
        )
    (verdict,) = sources.hash_hygiene_checks()
    assert verdict[1] == "fail" and [
        hit.split(":")[0] for hit in verdict[3]
    ] == [_HYGIENE_PREFIX + "ai_schema.py"]


# 四子命令各缺必填参数（一次缺多个）：缺参由 argparse 退出 2
_MISSING_ARGUMENTS = (
    ("wheel", ["wheel"]),
    ("image", ["image"]),
    ("acceptance", ["acceptance"]),
    ("source", ["source", "--entry=x"]),
)


@pytest.mark.parametrize(("argv",), [(item[1],) for item in _MISSING_ARGUMENTS],
                         ids=[item[0] for item in _MISSING_ARGUMENTS])
def test_missing_arguments_exit_2(argv: list[str]) -> None:
    """骨架现状：缺参由 argparse 退出 2。"""
    with pytest.raises(SystemExit) as raised:
        closure.main(argv)
    assert raised.value.code == 2


def test_wheel_cli_statuses(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """S5b 实装态（wheel）：合成合法 wheel 全判定 pass exit 0；不可读 fail＋未执行 exit 1。

    【过渡记录】骨架态（S0）本例断言 wheel_readable pass＋三判定
    not_implemented（exit 2）——S5b 判定实装（wp1_closure_wheel）后按同
    命令形状过渡为实检断言；逐规则拒绝矩阵见 test_municipal_closure_wheel.py。
    """
    wheel = _make_wheel(tmp_path / "waterprint_core-0.1.0-py3-none-any.whl")
    manifest = _write_manifest(tmp_path, {  # prepared 预扫面（M3：CLI 清单必绑）
        "schema_version": 1, "status": "prepared",
        "entries": ["core/waterprint/__init__.py", "core/waterprint/contracts/demo.py",
                    "server/waterprint_server/__init__.py"],
        "digests": {"context_manifest_sha256": "", "wheel_sha256": "", "oci_image_digest": ""}})
    report = _main(["wheel", "--wheel", str(wheel), "--require-no-mine-content",
                    f"--release-manifest={manifest}"], capsys)
    assert {"wheel_readable", "archive_members", "record_integrity", "text_content",
            "wheel_closure_equality", "reconciliation_scope"} <= set(_checks(report))
    assert (report["status"], report["exit_code"], report["summary"]) == (
        "pass", 0, {"fail": 0, "not_implemented": 0, "pass": 6})
    nope = _main(["wheel", "--wheel", str(tmp_path / "nope"), "--require-no-mine-content",
                  f"--release-manifest={manifest}"], capsys)
    assert (nope["status"], nope["exit_code"]) == ("fail", 1)
    assert len(nope["not_run"]) == 3  # 不可读时三判定登记未执行（不冒充通过）
    try:  # M3 拒绝样本：无清单＝argparse 拒（exit 2）
        _main(["wheel", "--wheel", str(wheel), "--require-no-mine-content"], capsys)
        raise AssertionError("无清单预扫应被拒")
    except SystemExit as exit_code:
        assert exit_code.code == 2


def test_image_cli_statuses(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """S5b 实装态（image）：docker 替身正形 pass exit 0；空引用 fail exit 1。

    【过渡记录】骨架态（S0）本例断言 image_reference pass＋三判定
    not_implemented（exit 2）——S5b 判定实装（wp1_closure_image）后过渡为
    实检断言；判定链测试用 docker 替身（不依赖 daemon），逐面拒绝矩阵见
    test_municipal_closure_image.py。
    """
    trusted = {  # 受信 context-manifest 逐件登记（B4 字节复核基准）
        "api-contracts/openapi.json": (REPO_ROOT / "api-contracts/openapi.json").read_bytes(),
        **{
            f"data/municipal/{node.relative_to(REPO_ROOT / 'data/municipal').as_posix()}":
                node.read_bytes()
            for node in sorted((REPO_ROOT / "data/municipal").rglob("*")) if node.is_file()
        },
        **{
            f"core/tests/contracts/vectors/{node.relative_to(REPO_ROOT / 'core/tests/contracts/vectors').as_posix()}":
                node.read_bytes()
            for node in sorted((REPO_ROOT / "core/tests/contracts/vectors").rglob("*"))
            if node.is_file()
        },
    }
    import hashlib as _hashlib
    context_member = json.dumps({
        "schema_version": 1, "status": "prepared",
        "files": [{"path": rel, "sha256": _hashlib.sha256(data).hexdigest()}
                  for rel, data in sorted(trusted.items())],
    }, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    layer_files = {  # 登记面完整层（presence 期望自真实仓目录枚举）
        "artifacts/openapi/openapi.json": trusted["api-contracts/openapi.json"],
        "artifacts/context-manifest.json": context_member.encode("utf-8"),
        "artifacts/wheel/waterprint_core-0.1.0-py3-none-any.whl": b"PK\x03\x04",
        **{
            f"artifacts/data/municipal/{node.relative_to(REPO_ROOT / 'data/municipal').as_posix()}":
                node.read_bytes()
            for node in sorted((REPO_ROOT / "data/municipal").rglob("*")) if node.is_file()
        },
        **{
            f"artifacts/vectors/{node.relative_to(REPO_ROOT / 'core/tests/contracts/vectors').as_posix()}":
                node.read_bytes()
            for node in sorted((REPO_ROOT / "core/tests/contracts/vectors").rglob("*"))
            if node.is_file()
        },
    }
    save_tar, image_id = _make_image_tar(tmp_path / "good.tar", layer_files)
    module, save, inspect = _fake_docker(save_tar, image_id)
    monkeypatch.setattr(module, "_docker_save", save)
    monkeypatch.setattr(module, "_docker_image_id", inspect)
    manifest = _write_manifest(tmp_path, {  # prepared 预扫面（M3：CLI 清单必绑）
        "schema_version": 1, "status": "prepared",
        "digests": {"context_manifest_sha256": "", "wheel_sha256": "", "oci_image_digest": ""},
        "inputs": {"openapi": {"path": "api-contracts/openapi.json", "sha256": "0" * 64},
                   "municipal_data": {"path": "data/municipal", "sha256": "0" * 64},
                   "public_vectors": {"path": "core/tests/contracts/vectors",
                                      "sha256": "0" * 64}}})
    report = _main(["image", f"--image={IMAGE_REF}", "--require-no-mine-content",
                    f"--release-manifest={manifest}"], capsys)
    assert {"image_reference", "docker_export", "image_layers", "image_whiteouts",
            "image_text_content", "image_config", "image_artifact_presence",
            "reconciliation_scope"} <= set(_checks(report))
    assert (report["status"], report["exit_code"], report["summary"]) == (
        "pass", 0, {"fail": 0, "not_implemented": 0, "pass": 8})
    empty = _main(["image", "--image", "", "--require-no-mine-content",
                   f"--release-manifest={manifest}"], capsys)
    assert (_checks(empty)["image_reference"]["status"], empty["exit_code"]) == ("fail", 1)
    try:  # M3 拒绝样本：无清单＝argparse 拒（exit 2）
        _main(["image", f"--image={IMAGE_REF}", "--require-no-mine-content"], capsys)
        raise AssertionError("无清单预扫应被拒")
    except SystemExit as exit_code:
        assert exit_code.code == 2


def test_acceptance_cli_statuses(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """S5c 实装态（acceptance）：判定面接线 wp1_closure_acceptance——基线缺失即
    fail（exit 1）＋三项比对登记未执行；正形（合成基线＋可读 JUnit）全判定
    pass（exit 0）。逐规则拒绝矩阵见 test_municipal_closure_acceptance.py。

    【过渡记录】骨架态（S0）本例断言判定只登记 not_implemented（exit 2）——
    S5c 判定实装后过渡为实检断言；无参缺省行为＝manifest 驱动的 source 门
    （run_gates 接线形态，§4 run_gates 行）另经真实仓 source 门全绿实证。
    """
    nope = str(tmp_path / "nope")
    baseline = tmp_path / "baseline.txt"
    baseline.write_text("tests/x.py::test_a\n", encoding="utf-8")
    args = ["acceptance", "--require-complete-baseline", str(baseline)]
    bad = _main([*args, "--junit", nope], capsys)
    assert (bad["summary"]["fail"], bad["exit_code"]) == (4, 1)  # readable 1＋三项比对未执行态 3
    assert len(bad["not_run"]) == 3  # JUnit 不可读：三项比对登记未执行（不冒充通过）
    junit = tmp_path / "junit.xml"
    junit.write_text(
        '<testsuites><testsuite name="pytest" tests="1">'
        '<testcase classname="c" name="test_a" file="tests/x.py"/></testsuite></testsuites>',
        encoding="utf-8",
    )
    good = _main([*args, "--junit", str(junit)], capsys)
    assert (good["summary"], good["exit_code"]) == (
        {"fail": 0, "not_implemented": 0, "pass": 5}, 0)
