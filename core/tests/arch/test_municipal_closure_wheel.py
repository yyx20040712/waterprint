"""架构门禁镜像：wheel 子命令判定链（archive 成员冻结面、RECORD、文本令牌、清单对账）。

输入:  scripts/wp1_closure_wheel.py＋check_municipal_closure.py 入口
       ＋tmp_path 合成 wheel 与清单副本（变异只施加于合成物）
输出:  断言结果（正形全 pass、成员/RECORD/文本/对账拒绝矩阵、CLI 退出码）；
       夹具绝不向仓内写文件、不依赖真实构建产物
"""

# ══════════════════════════════════════════════════════════════════
# 规格（WP1-b1 S5b，2026-12-04；implementation-plan §7.2、§8 S5b 行；
#   红绿纪律）：S0 骨架态 wheel 子命令只登记 not_implemented（骨架现状
#   测试见 test_municipal_closure.py 过渡记录）；S5b 实装后的判定链镜像件。
#   ① 正形：合成合法 wheel 四判定全 pass（CLI exit 0）。
#   ② 拒绝矩阵：成员顶层/包内后缀/令牌名/dist-info 形状/METADATA 一致性/
#     RECORD 缺行·多行·摘要不符·自身行/文本令牌·不可解码——逐面命中。
#   ③ 清单对账（--release-manifest）：闭包 equality 双向恰等、wheel 摘要
#     released 态真实对账（篡改必 fail、登记≠实算双值在案、prepared 拒）。
#   负探针自证：变异合成物必被对应判定命中，无 skip/未收集。
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

import base64
import hashlib
import importlib
import importlib.util
import json
import zipfile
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


_fixtures = _load_fixtures()
closure = _fixtures.closure
wheel_module = importlib.import_module("wp1_closure_wheel")
WHEEL_FILENAME = _fixtures.WHEEL_FILENAME
DIST_INFO = _fixtures.DIST_INFO


def _record_b64(data: bytes) -> str:
    """RECORD 摘要形态（urlsafe-b64 无填充）——与 fixtures._b64digest 同式。"""
    digest = base64.urlsafe_b64encode(hashlib.sha256(data).digest()).rstrip(b"=").decode()
    return f"sha256={digest}"

_CHECK_NAMES = {"wheel_readable", "archive_members", "record_integrity", "text_content"}


def _judge(path: Path, manifest: Path | None = None) -> dict:
    """判定直调 → {判定名: Verdict}。"""
    verdicts = wheel_module.wheel_checks(
        path, require_no_mine_content=True, release_manifest=manifest
    )
    return {verdict.name: verdict for verdict in verdicts}


def _make(tmp_path: Path, files: dict[str, str] | None = None, **kwargs) -> Path:
    return _fixtures.make_wheel(tmp_path / WHEEL_FILENAME, files, **kwargs)


def _write_manifest(tmp_path: Path, document: dict) -> Path:
    path = tmp_path / "manifest-probe.json"
    path.write_text(
        json.dumps(document, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return path


def _released_manifest(tmp_path: Path, wheel_sha256: str) -> Path:
    document = {
        "schema_version": 1, "status": "released",
        "entries": [
            "core/waterprint/__init__.py", "core/waterprint/contracts/demo.py",
            "server/waterprint_server/__init__.py",
        ],
        "digests": {"context_manifest_sha256": "a" * 64, "wheel_sha256": wheel_sha256,
                    "oci_image_digest": "b" * 64},
    }
    return _write_manifest(tmp_path, document)


# ── ① 正形 ────────────────────────────────────────────────────────


def test_good_wheel_passes_all_rules(tmp_path: Path) -> None:
    """合成合法 wheel：四判定全 pass，RECORD 对账成员数如实登记。"""
    verdicts = _judge(_make(tmp_path))
    assert {name for name, verdict in verdicts.items() if verdict.status != "pass"} == set()
    assert verdicts["record_integrity"].detail  # 对账详情非空
    assert verdicts["text_content"].hits == ()


def test_wheel_cli_exit_zero(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """CLI 正形（§7.2 命令形状，无清单参数）：exit 0、检查集恰四。"""
    wheel = _make(tmp_path)
    code = closure.main(["wheel", "--wheel", str(wheel), "--require-no-mine-content"])
    report = json.loads(capsys.readouterr().out)
    assert set(_fixtures.checks(report)) == _CHECK_NAMES
    assert (report["status"], report["exit_code"], code, report["summary"]) == (
        "pass", 0, 0, {"fail": 0, "not_implemented": 0, "pass": 4},
    )


# ── ② archive_members 拒绝矩阵 ────────────────────────────────────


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
    verdict = _judge(_make(tmp_path, files))["archive_members"]
    assert verdict.status == "fail"
    assert any(fragment in hit for hit in verdict.hits), verdict.hits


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
    ],
)
def test_record_integrity_failures(tmp_path: Path, record_body: str, fragment: str) -> None:
    """RECORD 对账：摘要不符/缺行/多行/坏行逐面命中（skip_record 精确控制行面）。"""
    verdict = _judge(_make(tmp_path, {f"{DIST_INFO}/RECORD": record_body}, skip_record=True))[
        "record_integrity"
    ]
    assert verdict.status == "fail"
    assert any(fragment in hit for hit in verdict.hits), verdict.hits


# ── ③ text_content 与不可读 ───────────────────────────────────────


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
    """文本令牌扫描：.py 与 dist-info 面命中报 成员:行号（MINE_WATER 大小写不敏感）。"""
    verdict = _judge(_make(tmp_path, files))["text_content"]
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
    verdicts = _judge(path)
    assert verdicts["text_content"].status == "fail"
    assert any("不可解码" in hit for hit in verdicts["text_content"].hits)


def test_unreadable_wheel_fail_closed(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """wheel 不可读：readable fail＋三判定登记未执行（CLI exit 1，不冒充通过）。"""
    nope = tmp_path / "nope.whl"
    code = closure.main(["wheel", "--wheel", str(nope), "--require-no-mine-content"])
    report = json.loads(capsys.readouterr().out)
    checks = _fixtures.checks(report)
    assert (report["status"], report["exit_code"], code) == ("fail", 1, 1)
    assert checks["wheel_readable"]["status"] == "fail"
    assert len(report["not_run"]) == 3 and all("nope.whl" in item for item in report["not_run"])


# ── ④ 发布清单对账（--release-manifest）──────────────────────────


def test_manifest_reconciliation_passes(tmp_path: Path) -> None:
    """released 清单＋真实摘要：equality 与 reconciliation 全 pass。"""
    wheel = _make(tmp_path)
    digest = hashlib.sha256(wheel.read_bytes()).hexdigest()
    verdicts = _judge(wheel, _released_manifest(tmp_path, digest))
    assert verdicts["wheel_closure_equality"].status == "pass"
    assert verdicts["wheel_digest_reconciliation"].status == "pass"


def test_closure_equality_rejects_both_directions(tmp_path: Path) -> None:
    """equality 双向恰等：wheel 多于清单（休眠内容）与清单多于 wheel 分别命中。"""
    wheel = _make(tmp_path, {"waterprint/contracts/extra.py": "Y = 2\n"})
    digest = hashlib.sha256(wheel.read_bytes()).hexdigest()
    verdict = _judge(wheel, _released_manifest(tmp_path, digest))["wheel_closure_equality"]
    assert verdict.status == "fail"
    assert any("wheel 多于清单闭包（休眠内容）" in hit for hit in verdict.hits)
    document = {
        "schema_version": 1, "status": "released",
        "entries": ["core/waterprint/__init__.py", "core/waterprint/contracts/demo.py",
                    "core/waterprint/contracts/ghost.py"],
        "digests": {"wheel_sha256": digest},
    }
    verdict = _judge(wheel, _write_manifest(tmp_path, document))["wheel_closure_equality"]
    assert verdict.status == "fail"
    assert any("清单闭包未入 wheel" in hit and "ghost.py" in hit for hit in verdict.hits)


def test_digest_reconciliation_rejects_tamper(tmp_path: Path) -> None:
    """摘要对账真实执法：登记摘要篡改即 fail，登记≠实算双值在案。"""
    wheel = _make(tmp_path)
    verdict = _judge(wheel, _released_manifest(tmp_path, "0" * 64))[
        "wheel_digest_reconciliation"]
    assert verdict.status == "fail"
    hit = verdict.hits[0]
    assert "疑似被篡改" in hit and f"登记={'0' * 64!r}" in hit
    assert hashlib.sha256(wheel.read_bytes()).hexdigest() in hit  # 实算双值在案


@pytest.mark.parametrize(
    ("status", "fragment"),
    [pytest.param("prepared", "对账须 released 态", id="prepared-state"),
     pytest.param("skeleton", "对账须 released 态", id="skeleton-state")],
)
def test_digest_reconciliation_requires_released(tmp_path: Path, status: str, fragment: str) -> None:
    """prepared/skeleton 态无登记基准：对账拒绝（不虚构、不冒充）。"""
    wheel = _make(tmp_path)
    document = {"schema_version": 1, "status": status, "entries": [], "digests": {}}
    verdict = _judge(wheel, _write_manifest(tmp_path, document))[
        "wheel_digest_reconciliation"]
    assert verdict.status == "fail"
    assert any(fragment in hit for hit in verdict.hits)


def test_unreadable_manifest_fail_closed(tmp_path: Path) -> None:
    """清单不可用：单张 fail 判定＋两项未执行（不冒充通过）。"""
    wheel = _make(tmp_path)
    broken = tmp_path / "broken.json"
    broken.write_text("{", encoding="utf-8")
    verdicts = _judge(wheel, broken)
    assert set(verdicts) == {"wheel_readable", "archive_members", "record_integrity",
                             "text_content", "wheel_manifest_readable"}
    assert verdicts["wheel_manifest_readable"].status == "fail"
    assert any("清单不可用" in item for item in verdicts["wheel_manifest_readable"].not_run)


def test_wheel_cli_manifest_reconciliation_exit_codes(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CLI 对账面：released 对账 exit 0；篡改摘要 exit 1。"""
    wheel = _make(tmp_path)
    digest = hashlib.sha256(wheel.read_bytes()).hexdigest()
    manifest = _released_manifest(tmp_path, digest)
    code = closure.main(["wheel", "--wheel", str(wheel), "--require-no-mine-content",
                         f"--release-manifest={manifest}"])
    report = json.loads(capsys.readouterr().out)
    assert code == report["exit_code"] == 0
    assert report["summary"]["pass"] == 6
    tampered = _released_manifest(tmp_path, "f" * 64)
    code = closure.main(["wheel", "--wheel", str(wheel), "--require-no-mine-content",
                         f"--release-manifest={tampered}"])
    report = json.loads(capsys.readouterr().out)
    assert code == report["exit_code"] == 1
