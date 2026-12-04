"""架构门禁镜像：wheel 子命令判定链（物理遍历、RECORD 逐行、文本令牌、清单绑定两态）。

输入:  scripts/wp1_closure_wheel.py＋check_municipal_closure.py 入口＋不变量
       工厂（受控清单副本＋43 条目合成 wheel）＋tmp_path（变异只施加于合成物）
输出:  断言结果（正形两态、成员/RECORD/文本/对账拒绝矩阵、CLI 退出码、旧残
       缺清单常驻负控）；夹具绝不向仓内写文件、不依赖真实构建产物
"""

# ══════════════════════════════════════════════════════════════════
# 规格（WP1-b1 S5b 创建；S5ab 整改 B2/M3 过渡；S5 整改批 5 夹具迁移——
#   主控 2026-12-04 批准的构造输入迁移项）：判定链镜像件。
#   ① 正形：正形合成 wheel（43 core 条目＋dist-info 三件＋RECORD 逐行实算）
#     ＋受控清单副本；prepared 清单＝预扫（reconciliation_scope 显式标注对
#     账未执行）、released 清单＝最终（equality＋摘要对账＋绑定交叉约束）。
#   ② 拒绝矩阵（B2 物理遍历）：重名成员/目录形条目带字节/顶层普通文件/
#     RECORD 缺自身行·负 size·重复行·摘要不符·缺行多行/令牌/不可解码。
#   ③ 清单绑定（M3）：无清单=argparse 拒（exit 2）；skeleton 态拒；released
#     态伪造版本/摘要篡改/交叉约束（公开模块、shim）逐项命中。
#   ④ 常驻负控：迁移前「残缺清单也过」的旧构造输入（缺 allowlist/inputs/
#     install_verify_tests、公开模块削减、artifact 缺键）在新规下必须被拒。
#   负探针自证：变异合成物必被对应判定命中，无 skip/未收集。
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

import base64
import hashlib
import importlib
import importlib.util
import json
import sys
import zipfile
from pathlib import Path
from types import ModuleType

import pytest

pytestmark = pytest.mark.arch


def _load(stem: str) -> ModuleType:
    """共用助手装载（sys.modules 登记——工厂间同目录互 import 可解析）。"""
    path = Path(__file__).resolve().parent / f"{stem}.py"
    spec = importlib.util.spec_from_file_location(stem, path)
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[stem] = module
    spec.loader.exec_module(module)
    return module


_fixtures = _load("municipal_closure_fixtures")
mf = _load("municipal_invariant_manifest_fixtures")
closure = _fixtures.closure
wheel_module = importlib.import_module("wp1_closure_wheel")
WHEEL_FILENAME = _fixtures.WHEEL_FILENAME
DIST_INFO = _fixtures.DIST_INFO


def _record_b64(data: bytes) -> str:
    """RECORD 摘要形态（urlsafe-b64 无填充）——与 fixtures._b64digest 同式。"""
    digest = base64.urlsafe_b64encode(hashlib.sha256(data).digest()).rstrip(b"=").decode()
    return f"sha256={digest}"


REPO_ROOT: Path = mf.REPO_ROOT


def _judge(path: Path, manifest: Path | None) -> dict:
    """判定直调 → {判定名: Verdict}。"""
    verdicts = wheel_module.wheel_checks(
        path, require_no_mine_content=True, release_manifest=manifest, repo=REPO_ROOT
    )
    return {verdict.name: verdict for verdict in verdicts}


def _make(tmp_path: Path, files: dict[str, object] | None = None,
          skip_record: bool = False) -> Path:
    """正形合成 wheel（43 条目＋受控清单派生）；files 注入负例变异成员。"""
    wheel, _bytes = mf.compliant_wheel(
        tmp_path, mf.manifest_document(), files=files, skip_record=skip_record,
    )
    return wheel


def _write_manifest(tmp_path: Path, document: dict) -> Path:
    path = tmp_path / "manifest-probe.json"
    path.write_text(
        json.dumps(document, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return path


def _released_manifest(tmp_path: Path, wheel: Path, **overrides) -> Path:
    """released 正形清单：受控副本＋wheel 摘要独立实算回填＋单变量变异。"""
    document = mf.manifest_document()
    document["digests"]["wheel_sha256"] = hashlib.sha256(wheel.read_bytes()).hexdigest()
    document.update(overrides)
    return _write_manifest(tmp_path, document)


def _prepared_manifest(tmp_path: Path) -> Path:
    """prepared 正形清单：受控副本空态（三摘要＋version/image_ref 全空）。"""
    return _write_manifest(tmp_path, mf.prepared_state(mf.manifest_document()))


# ── ① 正形两态 ────────────────────────────────────────────────────


def test_good_wheel_prepared_pre_scan(tmp_path: Path) -> None:
    """prepared 清单＝预扫：内容＋equality 全 pass；reconciliation_scope 显式标注对账未执行。"""
    wheel = _make(tmp_path)
    verdicts = _judge(wheel, _prepared_manifest(tmp_path))
    assert {name for name, verdict in verdicts.items() if verdict.status != "pass"} == set()
    assert "对账未执行" in verdicts["reconciliation_scope"].detail
    assert any("对账未执行" in item for item in verdicts["reconciliation_scope"].excluded)


def test_good_wheel_released_final(tmp_path: Path) -> None:
    """released 清单＝最终：equality＋摘要对账＋交叉约束全 pass。"""
    wheel = _make(tmp_path)
    verdicts = _judge(wheel, _released_manifest(tmp_path, wheel))
    assert {name for name, verdict in verdicts.items() if verdict.status != "pass"} == set()
    assert verdicts["wheel_digest_reconciliation"].hits == ()


def test_wheel_cli_prepared_exit_zero(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """CLI 正形（预扫，清单必绑）：exit 0、reconciliation_scope 在场、mode 可辨。"""
    wheel = _make(tmp_path)
    manifest = _prepared_manifest(tmp_path)
    code = closure.main(["wheel", "--wheel", str(wheel), "--require-no-mine-content",
                         f"--release-manifest={manifest}"])
    report = json.loads(capsys.readouterr().out)
    names = set(_fixtures.checks(report))
    assert "reconciliation_scope" in names and "wheel_digest_reconciliation" not in names
    assert (report["status"], report["exit_code"], code) == ("pass", 0, 0)


def test_wheel_cli_without_manifest_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """M3 拒绝样本：无 --release-manifest 的最终模式＝argparse 拒（exit 2）。"""
    wheel = _make(tmp_path)
    with pytest.raises(SystemExit) as raised:
        closure.main(["wheel", "--wheel", str(wheel), "--require-no-mine-content"])
    assert raised.value.code == 2


# ── ② archive_members 拒绝矩阵（B2 物理遍历）──────────────────────


@pytest.mark.parametrize(
    ("files", "fragment"),
    [
        pytest.param({"pkg2/__init__.py": "\n"}, "顶层含冻结面之外条目：pkg2",
                     id="extra-top-level"),
        pytest.param({"waterprint/data.json": "{}\n"}, "包内成员后缀须 .py",
                     id="data-file-in-package"),
        pytest.param({"waterprint/contracts/mine_water.py": "\n"}, "成员名含禁入令牌",
                     id="mine-token-name"),
        pytest.param({f"{DIST_INFO}/extra.txt": "\n"}, "dist-info 文件集须恰",
                     id="dist-info-extra-file"),
        pytest.param({f"{DIST_INFO}/METADATA": "Name: other-pkg\nVersion: 0.1.0\n"},
                     "METADATA Name 归一化须为 waterprint-core", id="metadata-name"),
        pytest.param({f"{DIST_INFO}/METADATA": "Name: waterprint-core\nVersion: 9.9.9\n"},
                     "Version 须三处一致", id="version-mismatch"),
    ],
)
def test_member_violations_fail(tmp_path: Path, files: dict, fragment: str) -> None:
    """成员冻结面：顶层/后缀/令牌/dist-info 形状/METADATA 一致性逐面命中。"""
    wheel = _make(tmp_path, files)
    verdict = _judge(wheel, _prepared_manifest(tmp_path))["archive_members"]
    assert verdict.status == "fail"
    assert any(fragment in hit for hit in verdict.hits), verdict.hits


def test_duplicate_physical_members_fail(tmp_path: Path) -> None:
    """B2 拒绝样本：重名物理成员（带字节尾本）逐个可见即命中。"""
    path = tmp_path / WHEEL_FILENAME
    record = (
        f"waterprint/__init__.py,{_record_b64(b'__all__ = []\\n')},14\n"
        f"{DIST_INFO}/RECORD,,\n"
    )
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("waterprint/__init__.py", "__all__ = []\n")
        archive.writestr("waterprint/__init__.py", "# mine_water\n")  # 重名尾本
        archive.writestr(f"{DIST_INFO}/RECORD", record)
    verdict = _judge(path, _prepared_manifest(tmp_path))["archive_members"]
    assert verdict.status == "fail"
    assert any("重名物理成员" in hit for hit in verdict.hits), verdict.hits


def test_directory_shaped_payload_fail(tmp_path: Path) -> None:
    """B2 拒绝样本：目录形条目携带字节即命中（纯目录项只披露不命中）。"""
    wheel = _make(tmp_path, {"outside/frozen/": "# trailer\n"})
    verdict = _judge(wheel, _prepared_manifest(tmp_path))["archive_members"]
    assert verdict.status == "fail"
    assert any("目录形条目携带字节" in hit for hit in verdict.hits), verdict.hits


def test_top_level_plain_file_fail(tmp_path: Path) -> None:
    """B2 拒绝样本：名为 waterprint 的顶层普通文件即命中。"""
    wheel = _make(tmp_path, files={"waterprint": "# not a directory\n"}, skip_record=True)
    verdict = _judge(wheel, _prepared_manifest(tmp_path))["archive_members"]
    assert verdict.status == "fail"
    assert any("名为 waterprint 的顶层普通文件" in hit for hit in verdict.hits), verdict.hits


# ── ③ record_integrity 拒绝矩阵（B2 逐行对账）─────────────────────


@pytest.mark.parametrize(
    ("record_body", "fragment"),
    [
        pytest.param(
            f"waterprint/__init__.py,sha256=AAAA,1\n{DIST_INFO}/RECORD,,\n",
            "RECORD 摘要不符", id="hash-mismatch",
        ),
        pytest.param(
            f"waterprint/__init__.py,{_record_b64(b'\n')},1\n{DIST_INFO}/RECORD,,\n",
            "成员未在 RECORD", id="missing-row",
        ),
        pytest.param(
            f"waterprint/ghost.py,sha256=AAAA,1\n{DIST_INFO}/RECORD,,\n",
            "RECORD 行无对应成员", id="extra-row",
        ),
        pytest.param("broken,row\n", "RECORD 不可解析", id="bad-row"),
        pytest.param(
            f"waterprint/__init__.py,{_record_b64(b'\n')},-777\n{DIST_INFO}/RECORD,,\n",
            "RECORD size 形态非法", id="negative-size",
        ),
        pytest.param(
            f"waterprint/__init__.py,{_record_b64(b'\n')},99\n{DIST_INFO}/RECORD,,\n",
            "RECORD size 与实际不符", id="size-mismatch",
        ),
    ],
)
def test_record_integrity_failures(tmp_path: Path, record_body: str, fragment: str) -> None:
    """RECORD 对账：摘要/缺行/多行/坏行/负 size/size 不符逐面命中。"""
    wheel = _make(tmp_path, {f"{DIST_INFO}/RECORD": record_body}, skip_record=True)
    verdict = _judge(wheel, _prepared_manifest(tmp_path))["record_integrity"]
    assert verdict.status == "fail"
    assert any(fragment in hit for hit in verdict.hits), verdict.hits


def test_record_missing_self_row_fail(tmp_path: Path) -> None:
    """B2 拒绝样本：RECORD 缺自身行即命中。"""
    body = f"waterprint/__init__.py,{_record_b64(b'\n')},1\n"
    wheel = _make(tmp_path, {f"{DIST_INFO}/RECORD": body}, skip_record=True)
    verdict = _judge(wheel, _prepared_manifest(tmp_path))["record_integrity"]
    assert verdict.status == "fail"
    assert any("RECORD 缺自身行" in hit for hit in verdict.hits), verdict.hits


def test_record_conflicting_duplicate_fail(tmp_path: Path) -> None:
    """B2 拒绝样本：同路径冲突重复行即命中。"""
    body = (
        f"waterprint/__init__.py,{_record_b64(b'\n')},1\n"
        "waterprint/__init__.py,sha256=bad,0\n"
        f"{DIST_INFO}/RECORD,,\n"
    )
    wheel = _make(tmp_path, {f"{DIST_INFO}/RECORD": body}, skip_record=True)
    verdict = _judge(wheel, _prepared_manifest(tmp_path))["record_integrity"]
    assert verdict.status == "fail"
    assert any("RECORD 重复行" in hit for hit in verdict.hits), verdict.hits


# ── ④ text_content 与不可读 ───────────────────────────────────────


@pytest.mark.parametrize(
    ("files", "fragment"),
    [
        pytest.param({"waterprint/contracts/demo.py": "TOKEN = 'mine_water'\n"},
                     "文本扫描命中禁入令牌", id="py-token"),
        pytest.param({f"{DIST_INFO}/METADATA": "Name: waterprint-core\nVersion: 0.1.0\n"
                                             "Description: mine_water tracing\n"},
                     "文本扫描命中禁入令牌", id="metadata-token"),
    ],
)
def test_text_content_tokens_fail(tmp_path: Path, files: dict, fragment: str) -> None:
    """文本令牌扫描：.py 与 dist-info 面命中报 成员:行号（大小写不敏感）。"""
    verdict = _judge(_make(tmp_path, files), _prepared_manifest(tmp_path))["text_content"]
    assert verdict.status == "fail"
    assert any(fragment in hit and ":" in hit for hit in verdict.hits), verdict.hits


def test_undecodable_member_fails(tmp_path: Path) -> None:
    """不可解码文本成员即命中（原始字节成员，RECORD 摘要按字节实算）。"""
    path = tmp_path / WHEEL_FILENAME
    body = "X = 1\n"
    record = (
        f"waterprint/contracts/demo.py,{_record_b64(body.encode())},{len(body)}\n"
        f"{DIST_INFO}/RECORD,,\n"
    )
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr(f"{DIST_INFO}/RECORD", record)
        archive.writestr("waterprint/contracts/demo.py", b"X = '\xff'\n")
    verdicts = _judge(path, _prepared_manifest(tmp_path))
    assert verdicts["text_content"].status == "fail"
    assert any("不可解码" in hit for hit in verdicts["text_content"].hits)


def test_unreadable_wheel_fail_closed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """wheel 不可读：readable fail＋三判定登记未执行（CLI exit 1，不冒充通过）。"""
    nope = tmp_path / "nope.whl"
    manifest = _prepared_manifest(tmp_path)
    code = closure.main(["wheel", "--wheel", str(nope), "--require-no-mine-content",
                         f"--release-manifest={manifest}"])
    report = json.loads(capsys.readouterr().out)
    checks = _fixtures.checks(report)
    assert (report["status"], report["exit_code"], code) == ("fail", 1, 1)
    assert checks["wheel_readable"]["status"] == "fail"
    assert len(report["not_run"]) == 3 and all("nope.whl" in item for item in report["not_run"])


# ── ⑤ 清单绑定与对账（M3）────────────────────────────────────────


def test_unbound_module_call_fails_closed(tmp_path: Path) -> None:
    """M3 拒绝样本：模块级无清单调用＝binding fail＋全部判定登记未执行。"""
    verdicts = _judge(_make(tmp_path), None)
    assert set(verdicts) == {"release_manifest_binding"}
    assert verdicts["release_manifest_binding"].status == "fail"
    assert verdicts["release_manifest_binding"].not_run


def test_skeleton_status_rejected(tmp_path: Path) -> None:
    """M3 拒绝样本：skeleton 态清单＝对账拒（预扫仅认 prepared）。"""
    wheel = _make(tmp_path)
    document = {"schema_version": 1, "status": "skeleton", "entries": [], "digests": {}}
    verdict = _judge(wheel, _write_manifest(tmp_path, document))["wheel_digest_reconciliation"]
    assert verdict.status == "fail"
    assert any("status 须为 prepared（预扫）或 released（最终）" in hit for hit in verdict.hits)


def test_manifest_reconciliation_passes(tmp_path: Path) -> None:
    """released 清单＋真实摘要：equality 与 reconciliation 全 pass。"""
    wheel = _make(tmp_path)
    verdicts = _judge(wheel, _released_manifest(tmp_path, wheel))
    assert verdicts["wheel_closure_equality"].status == "pass"
    assert verdicts["wheel_digest_reconciliation"].status == "pass"


def test_forged_version_rejected(tmp_path: Path) -> None:
    """M3 拒绝样本：artifact.version 与 METADATA 不符（伪造 8.8.8）即命中。"""
    wheel = _make(tmp_path)
    manifest = _released_manifest(tmp_path, wheel, artifact={
        **mf.manifest_document()["artifact"], "version": "8.8.8"})
    verdict = _judge(wheel, manifest)["wheel_digest_reconciliation"]
    assert verdict.status == "fail"
    assert any("artifact/version 与 wheel METADATA 不符" in hit for hit in verdict.hits)


def test_cross_constraints_rejected(tmp_path: Path) -> None:
    """M3 拒绝样本：公开模块解析不到/shim 非包根 __init__ 即命中。"""
    wheel = _make(tmp_path)
    manifest = _released_manifest(
        tmp_path, wheel,
        public_modules=["waterprint_server.missing"],
        package_root_shims=["docs/no.py"],
    )
    verdict = _judge(wheel, manifest)["wheel_digest_reconciliation"]
    assert verdict.status == "fail"
    joined = "\n".join(verdict.hits)
    assert "public_modules 解析不到仓内模块：waterprint_server.missing" in joined
    assert "package_root_shims 须为在场的包根 __init__.py：docs/no.py" in joined


def test_closure_equality_rejects_both_directions(tmp_path: Path) -> None:
    """equality 双向恰等：wheel 多于清单（休眠内容）与清单多于 wheel 分别命中。"""
    wheel = _make(tmp_path, {"waterprint/contracts/extra.py": "Y = 2\n"})
    verdict = _judge(wheel, _prepared_manifest(tmp_path))["wheel_closure_equality"]
    assert verdict.status == "fail"
    assert any("wheel 多于清单闭包（休眠内容）" in hit for hit in verdict.hits)
    wheel = _make(tmp_path)
    manifest = _released_manifest(
        tmp_path, wheel,
        entries=[*mf.manifest_document()["entries"], "core/waterprint/contracts/ghost.py"],
    )
    verdict = _judge(wheel, manifest)["wheel_closure_equality"]
    assert verdict.status == "fail"
    assert any("清单闭包未入 wheel" in hit and "ghost.py" in hit for hit in verdict.hits)


def test_digest_reconciliation_rejects_tamper(tmp_path: Path) -> None:
    """摘要对账真实执法：登记摘要篡改即 fail，登记≠实算双值在案。"""
    wheel = _make(tmp_path)
    digests = {**mf.manifest_document()["digests"], "wheel_sha256": "0" * 64}
    digests["wheel_sha256"] = "0" * 64
    manifest = _released_manifest(tmp_path, wheel, digests=digests)
    verdict = _judge(wheel, manifest)["wheel_digest_reconciliation"]
    assert verdict.status == "fail"
    hit = verdict.hits[0]
    assert "疑似被篡改" in hit and f"登记={'0' * 64!r}" in hit
    assert hashlib.sha256(wheel.read_bytes()).hexdigest() in hit  # 实算双值在案


def test_unreadable_manifest_fail_closed(tmp_path: Path) -> None:
    """清单不可用：单张 fail 判定＋两项未执行（不冒充通过）。"""
    wheel = _make(tmp_path)
    broken = tmp_path / "broken.json"
    broken.write_text("{", encoding="utf-8")
    verdicts = _judge(wheel, broken)
    assert "wheel_manifest_readable" in verdicts
    assert verdicts["wheel_manifest_readable"].status == "fail"
    assert any("清单不可用" in item for item in verdicts["wheel_manifest_readable"].not_run)


def test_wheel_cli_reconciliation_exit_codes(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CLI 对账面：released 对账 exit 0；篡改摘要 exit 1。"""
    wheel = _make(tmp_path)
    manifest = _released_manifest(tmp_path, wheel)
    code = closure.main(["wheel", "--wheel", str(wheel), "--require-no-mine-content",
                         f"--release-manifest={manifest}"])
    report = json.loads(capsys.readouterr().out)
    assert code == report["exit_code"] == 0
    assert report["summary"]["pass"] == 6
    digests = {**mf.manifest_document()["digests"], "wheel_sha256": "f" * 64}
    tampered = _released_manifest(tmp_path, wheel, digests=digests)
    code = closure.main(["wheel", "--wheel", str(wheel), "--require-no-mine-content",
                         f"--release-manifest={tampered}"])
    report = json.loads(capsys.readouterr().out)
    assert code == report["exit_code"] == 1


# ── ⑥ 常驻负控：迁移前「残缺清单也过」的旧构造输入在新规下必须被拒 ──


def test_legacy_partial_manifest_now_rejected(tmp_path: Path) -> None:
    """B1 常驻负控：旧 _released_manifest 构造（缺 allowlist/inputs/install_verify_tests、
    单公开模块、artifact 缺键、3 entries）在绑定面全量执法下必须 fail。"""
    wheel = _make(tmp_path)
    legacy = {  # 迁移前的旧构造输入原样保留（负控输入，不是正形）
        "schema_version": 1, "status": "released",
        "entries": [
            "core/waterprint/__init__.py", "core/waterprint/contracts/demo.py",
            "server/waterprint_server/__init__.py",
        ],
        "public_modules": ["waterprint.contracts.canonical_json"],
        "package_root_shims": ["core/waterprint/__init__.py"],
        "artifact": {"version": "0.1.0"},
        "digests": {
            "context_manifest_sha256": "a" * 64,
            "wheel_sha256": hashlib.sha256(wheel.read_bytes()).hexdigest(),
            "oci_image_digest": "b" * 64,
        },
    }
    verdicts = _judge(wheel, _write_manifest(tmp_path, legacy))
    reconciliation = verdicts["wheel_digest_reconciliation"]
    assert reconciliation.status == "fail"
    joined = "\n".join(reconciliation.hits)
    assert "十六入口冻结面" in joined and "五包根冻结面" in joined
    assert "顶层键集" in joined and "inputs 须为对象" in joined
    assert "install_verify_tests 须为非空数组" in joined


def test_legacy_prepared_partial_manifest_now_rejected(tmp_path: Path) -> None:
    """B1 常驻负控：旧 prepared 构造（无 inputs/allowlist/install_verify_tests、
    artifact 缺键）在 prepared 空态执法下 reconciliation_scope fail。"""
    wheel = _make(tmp_path)
    legacy = {
        "schema_version": 1, "status": "prepared",
        "entries": [
            "core/waterprint/__init__.py", "core/waterprint/contracts/demo.py",
            "server/waterprint_server/__init__.py",
        ],
        "digests": {"context_manifest_sha256": "", "wheel_sha256": "", "oci_image_digest": ""},
    }
    verdicts = _judge(wheel, _write_manifest(tmp_path, legacy))
    scope = verdicts["reconciliation_scope"]
    assert scope.status == "fail"
    joined = "\n".join(scope.hits)
    assert "artifact 须为对象" in joined and "inputs 须为对象" in joined
